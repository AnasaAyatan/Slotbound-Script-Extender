@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3.13 -I -B start.py
if not errorlevel 1 exit /b 0
echo.
echo SBSE needs standard 64-bit Python 3.13 with Tk and the Windows py launcher.
echo Use https://www.python.org/downloads/windows/ and extract the entire ZIP.
pause
exit /b 1
