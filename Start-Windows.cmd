@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
py -3 -X utf8 -c "import sys; sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -X utf8 -B start.py
  goto finish
)
python -X utf8 -c "import sys; sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -X utf8 -B start.py
  goto finish
)
echo Please install Python 3.10 or newer from python.org and retry.
popd
pause
exit /b 1
:finish
set "status=%errorlevel%"
popd
pause
exit /b %status%
