@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3.13 -I -B install.py --launch
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
