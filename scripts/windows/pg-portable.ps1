<#
.SYNOPSIS
  Portable PostgreSQL 16 + PostGIS for FloodFront on Windows: no installer, no admin rights.

.DESCRIPTION
  Everything lives under -Root (default %LOCALAPPDATA%\FloodFront). Delete that folder to remove it.
  The server listens on localhost only and every login needs a password (scram-sha-256).

  install : unpack PostgreSQL + PostGIS, create the cluster, the floodfront role and the
            floodfront + floodfront_test databases with PostGIS, and write DATABASE_URL,
            TEST_DATABASE_URL and FLOODFRONT_SECRET_KEY into the repo's git-ignored .env when
            missing. Safe to re-run: it skips what already exists.
  start | stop | status : control the server.

  Downloads (once, with internet):
    https://get.enterprisedb.com/postgresql/postgresql-16.16-1-windows-x64-binaries.zip
    https://download.osgeo.org/postgis/windows/pg16/postgis-bundle-pg16-3.7.0x64.zip

  The PostGIS bundle also ships a few DLLs that PostgreSQL has (libcurl, OpenSSL, zlib...).
  Its libcurl needs libnghttp2, which the bundle doesn't include, so PostgreSQL's own copies are kept.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\windows\pg-portable.ps1 install -PgZip <zip> -PostgisZip <zip>
  powershell -ExecutionPolicy Bypass -File scripts\windows\pg-portable.ps1 start
#>
param(
    [Parameter(Position = 0)][ValidateSet('install', 'start', 'stop', 'status')][string]$Action = 'status',
    [string]$PgZip,
    [string]$PostgisZip,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'FloodFront'),
    [int]$Port = 5432
)

$ErrorActionPreference = 'Stop'
$PgDir = Join-Path $Root 'pgsql'
$DataDir = Join-Path $Root 'data'
$LogFile = Join-Path $Root 'postgres.log'
$SuperuserFile = Join-Path $Root 'postgres-superuser.txt'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$EnvFile = Join-Path $RepoRoot '.env'
$Bin = Join-Path $PgDir 'bin'
$Tar = Join-Path $env:SystemRoot 'System32\tar.exe'

function New-Secret([int]$Bytes = 24) {
    $buf = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buf)
    $rng.Dispose()
    return -join ($buf | ForEach-Object { $_.ToString('x2') })
}

function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit code $LASTEXITCODE" }
}

function Invoke-Psql([string]$Database, [string]$Sql) {
    # Returns the query's rows as text (-At). Throws on any SQL error.
    $env:PGPASSWORD = (Get-Content $SuperuserFile -Raw).Trim()
    try {
        $out = & (Join-Path $Bin 'psql.exe') -h localhost -p "$Port" -U postgres -d $Database -v ON_ERROR_STOP=1 -q -At -c $Sql
        if ($LASTEXITCODE -ne 0) { throw "psql failed on: $Sql" }
        return $out
    } finally {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    }
}

function Get-EnvValue([string]$Key) {
    if (-not (Test-Path $EnvFile)) { return $null }
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^\s*$Key\s*=" } | Select-Object -First 1
    if ($line) { return ($line -split '=', 2)[1].Trim() }
    return $null
}

function Set-EnvValue([string]$Key, [string]$Value) {
    if (Get-EnvValue $Key) {
        Write-Host "  .env already has $Key; left unchanged"
        return
    }
    Add-Content -Path $EnvFile -Value "$Key=$Value" -Encoding ascii
    Write-Host "  wrote $Key to .env"
}

function Test-Running {
    & (Join-Path $Bin 'pg_ctl.exe') -D $DataDir status *> $null
    return ($LASTEXITCODE -eq 0)
}

function Start-Server {
    if (Test-Running) { Write-Host 'PostgreSQL is already running.'; return }
    # Start pg_ctl in its own hidden window so the server doesn't inherit this console's handles.
    $proc = Start-Process -FilePath (Join-Path $Bin 'pg_ctl.exe') -WindowStyle Hidden -PassThru `
        -ArgumentList @('-D', "`"$DataDir`"", '-l', "`"$LogFile`"", '-w', '-t', '60', 'start')
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) { throw "pg_ctl start failed (exit $($proc.ExitCode)). See $LogFile" }
    Write-Host "PostgreSQL is running on localhost:$Port."
}

function Install-Binaries {
    if (Test-Path (Join-Path $Bin 'postgres.exe')) { Write-Host 'PostgreSQL binaries already unpacked.'; return }
    if (-not $PgZip -or -not (Test-Path $PgZip)) { throw 'Pass -PgZip <postgresql-16.x-windows-x64-binaries.zip>' }
    if (-not $PostgisZip -or -not (Test-Path $PostgisZip)) { throw 'Pass -PostgisZip <postgis-bundle-pg16-*.zip>' }
    New-Item -ItemType Directory -Force $Root | Out-Null

    Write-Host 'Unpacking PostgreSQL (bin, lib, share only)...'
    $stage = Join-Path $Root 'unpack-pg'
    New-Item -ItemType Directory -Force $stage | Out-Null
    Invoke-Native $Tar @('-xf', $PgZip, '-C', $stage, 'pgsql/bin', 'pgsql/lib', 'pgsql/share')
    Move-Item (Join-Path $stage 'pgsql') $PgDir
    Remove-Item $stage -Recurse -Force

    Write-Host 'Unpacking PostGIS (keeping PostgreSQL''s own copy of any shared file)...'
    $stage = Join-Path $Root 'unpack-postgis'
    New-Item -ItemType Directory -Force $stage | Out-Null
    Invoke-Native $Tar @('-xf', $PostgisZip, '-C', $stage)
    $bundle = (Get-ChildItem $stage -Directory | Select-Object -First 1).FullName
    foreach ($part in 'bin', 'lib', 'share') {
        $src = Join-Path $bundle $part
        if (-not (Test-Path $src)) { continue }
        Get-ChildItem $src -Recurse -File | ForEach-Object {
            $relative = $_.FullName.Substring($src.Length).TrimStart('\')
            $target = Join-Path (Join-Path $PgDir $part) $relative
            if (-not (Test-Path $target)) {
                New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
                Copy-Item $_.FullName $target
            }
        }
    }
    Remove-Item $stage -Recurse -Force
}

function Initialize-Cluster {
    if (Test-Path (Join-Path $DataDir 'PG_VERSION')) { Write-Host 'Cluster already initialised.'; return }
    Write-Host 'Creating the cluster...'
    (New-Secret) | Set-Content -Path $SuperuserFile -NoNewline -Encoding ascii
    Invoke-Native (Join-Path $Bin 'initdb.exe') @('-D', $DataDir, '-U', 'postgres', '-A', 'scram-sha-256',
        "--pwfile=$SuperuserFile", '-E', 'UTF8', '--locale=C')
    Add-Content -Path (Join-Path $DataDir 'postgresql.conf') -Encoding ascii -Value @(
        '', '# FloodFront portable settings',
        "listen_addresses = 'localhost'", "port = $Port", 'max_connections = 40',
        'shared_buffers = 64MB', 'work_mem = 8MB', "timezone = 'UTC'", "log_timezone = 'UTC'"
    )
    Set-Content -Path (Join-Path $DataDir 'pg_hba.conf') -Encoding ascii -Value @(
        '# TYPE  DATABASE  USER  ADDRESS        METHOD',
        'host    all       all   127.0.0.1/32   scram-sha-256',
        'host    all       all   ::1/128        scram-sha-256'
    )
}

function Initialize-Databases {
    $hasRole = Invoke-Psql 'postgres' "SELECT 1 FROM pg_roles WHERE rolname = 'floodfront'"
    $url = Get-EnvValue 'DATABASE_URL'
    if (-not $hasRole) {
        $password = New-Secret
        Invoke-Psql 'postgres' "CREATE ROLE floodfront LOGIN PASSWORD '$password'" | Out-Null
    } elseif (-not $url) {
        $password = New-Secret  # the role exists but its password was never saved: set a new one
        Invoke-Psql 'postgres' "ALTER ROLE floodfront PASSWORD '$password'" | Out-Null
    }
    foreach ($db in 'floodfront', 'floodfront_test') {
        if (-not (Invoke-Psql 'postgres' "SELECT 1 FROM pg_database WHERE datname = '$db'")) {
            Invoke-Psql 'postgres' "CREATE DATABASE $db OWNER floodfront" | Out-Null
        }
        Invoke-Psql $db 'CREATE EXTENSION IF NOT EXISTS postgis' | Out-Null
    }
    Write-Host ("PostGIS " + (Invoke-Psql 'floodfront' 'SELECT postgis_lib_version()') + ' is enabled.')
    if ($password) {
        Set-EnvValue 'DATABASE_URL' "postgresql+asyncpg://floodfront:$password@localhost:$Port/floodfront"
        Set-EnvValue 'TEST_DATABASE_URL' "postgresql+asyncpg://floodfront:$password@localhost:$Port/floodfront_test"
    }
    Set-EnvValue 'FLOODFRONT_SECRET_KEY' (New-Secret 32)
}

switch ($Action) {
    'install' {
        Install-Binaries
        Initialize-Cluster
        Start-Server
        Initialize-Databases
        Write-Host "Done. Data is in $DataDir; the superuser password is in $SuperuserFile."
    }
    'start' { Start-Server }
    'stop' { Invoke-Native (Join-Path $Bin 'pg_ctl.exe') @('-D', $DataDir, '-m', 'fast', 'stop') }
    'status' { & (Join-Path $Bin 'pg_ctl.exe') -D $DataDir status }
}
