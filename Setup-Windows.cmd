@echo off
setlocal
cd /d "%~dp0"
echo VaultSearch PDF + Voice - installing local dependencies
py -3.12 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m backend.app.cli demo
if errorlevel 1 goto failed
echo.
echo IMPORTANT: Save the generated passwords shown above privately.
echo Setup complete. Run Start-VaultSearch.cmd to open the application.
pause
exit /b 0
:failed
echo Setup failed. Check Python 3.12 and the error above.
pause
exit /b 1
