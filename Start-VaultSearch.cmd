@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup-Windows.cmd first.
  pause
  exit /b 1
)
echo VaultSearch PDF + Voice - private local application
echo Open http://127.0.0.1:8000 in your browser.
echo Press Ctrl+C to stop. Do not expose this prototype to a public network.
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
pause
