@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3.13 -I -B install.py
set "result=%errorlevel%"
echo.
pause
exit /b %result%
