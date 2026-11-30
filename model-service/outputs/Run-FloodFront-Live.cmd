@echo off
setlocal
pushd "%~dp0.."
if errorlevel 1 exit /b 1

set "FF_SHARED=%~dp0..\..\2026-11-23\hey\work"
if exist "%FF_SHARED%\floodfront-env\Scripts\python.exe" if exist "%FF_SHARED%\floodfront-libs\onnxruntime" goto shared
if exist ".venv\Scripts\python.exe" goto localenv

echo Install Python 3.12 and create the environment using README.md in the FloodFront-Live folder.
set "FF_STATUS=1"
goto done

:shared
"%FF_SHARED%\floodfront-env\Scripts\python.exe" -B -c "import runpy, site, sys; site.addsitedir(sys.argv.pop(1)); runpy.run_module('floodfront_live', run_name='__main__')" "%FF_SHARED%\floodfront-libs" %*
set "FF_STATUS=%errorlevel%"
goto done

:localenv
".venv\Scripts\python.exe" -B -m floodfront_live %*
set "FF_STATUS=%errorlevel%"

:done
popd
if not "%FF_STATUS%"=="0" pause
exit /b %FF_STATUS%
