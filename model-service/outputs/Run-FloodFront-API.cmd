@echo off
rem Starts the FloodFront MODEL API (no webpage) for a teammate's website backend.
rem The access token is kept in outputs\api-token.txt (created the first time). Share it only with the backend.
rem Extra options are passed on, e.g.:  Run-FloodFront-API.cmd --risk-model floodfront_risk\weak_data\weak_flood_model.json
setlocal
pushd "%~dp0.."
if errorlevel 1 exit /b 1

set "FF_SHARED=%~dp0..\..\2026-11-23\hey\work"
set "FF_PY="
set "FF_LIBS="
if exist "%FF_SHARED%\floodfront-env\Scripts\python.exe" if exist "%FF_SHARED%\floodfront-libs\onnxruntime" (
  set "FF_PY=%FF_SHARED%\floodfront-env\Scripts\python.exe"
  set "FF_LIBS=%FF_SHARED%\floodfront-libs"
)
if not defined FF_PY if exist ".venv\Scripts\python.exe" set "FF_PY=.venv\Scripts\python.exe"
if not defined FF_PY (
  echo Install Python 3.12 and create the environment using README.md in the FloodFront-Live folder.
  set "FF_STATUS=1"
  goto done
)

if not exist "outputs\api-token.txt" "%FF_PY%" -c "import secrets; open(r'outputs\api-token.txt','w').write(secrets.token_urlsafe(32))"
set /p FLOODFRONT_API_TOKEN=<"outputs\api-token.txt"
echo Access token (give this to the website backend): %FLOODFRONT_API_TOKEN%

if defined FF_LIBS (
  "%FF_PY%" -B -c "import runpy, site, sys; site.addsitedir(sys.argv.pop(1)); sys.path.insert(0, '.'); runpy.run_module('floodfront_api', run_name='__main__')" "%FF_LIBS%" %*
) else (
  "%FF_PY%" -B -m floodfront_api %*
)
set "FF_STATUS=%errorlevel%"

:done
popd
if not "%FF_STATUS%"=="0" pause
exit /b %FF_STATUS%
