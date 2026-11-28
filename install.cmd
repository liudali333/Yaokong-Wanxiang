@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.12 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Installation complete. Open "启动 Daly Deck.vbs" to start.
pause
exit /b 0
:failed
echo Installation failed. Check the messages above.
pause
exit /b 1
