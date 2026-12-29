@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Run Setup-Windows.cmd first.
 pause
 exit /b 1
)
echo Installing the optional local CPU embedding engine...
.venv\Scripts\python.exe -m pip install -r requirements-semantic.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m backend.app.setup_semantic
if errorlevel 1 goto failed
echo Semantic search ready. Stop and restart VaultSearch to build the dense index.
pause
exit /b 0
:failed
echo Semantic setup failed. Keyword search remains available. See README.
pause
exit /b 1
