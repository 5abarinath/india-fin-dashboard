@echo off
setlocal
title India Dashboard refresh helper
cd /d "%~dp0"

rem ---- find a working Python 3.8+ (skips the Microsoft Store placeholder "python") ----
set "PY="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; raise SystemExit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul && set "PY=python"
if not defined PY python3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul && set "PY=python3"
if not defined PY goto nopython

echo Using %PY%
%PY% --version
echo Starting helper in "%CD%"
echo.
%PY% server.py
echo.
echo ------------------------------------------------------------
echo The helper stopped (exit code %ERRORLEVEL%). Any error is shown above
echo and saved to data\helper_error.log.
echo ------------------------------------------------------------
pause
goto :eof

:nopython
echo ------------------------------------------------------------
echo Python 3.8 or newer was not found.
echo.
echo 1. Install it from https://www.python.org/downloads/
echo    (on the first installer screen, tick "Add python.exe to PATH")
echo 2. Close this window and double-click this file again.
echo.
echo Until then you can open India_Dashboard.html directly to view
echo the last saved data (Refresh and Check stay disabled).
echo ------------------------------------------------------------
pause
