@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-local-python.ps1"
if errorlevel 1 goto failed
echo Installation complete.
pause
exit /b 0
:failed
echo Installation failed. Check your network connection and the message above, then retry.
pause
exit /b 1
