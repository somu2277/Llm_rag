@echo off
setlocal
cd /d "%~dp0"
if exist "models\vosk-model-small-en-us-0.15\am\final.mdl" (
 echo Bundled offline English recognition model is already installed.
 pause
 exit /b 0
)
echo Downloading official Vosk English speech recognition model once.
powershell -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; New-Item -ItemType Directory -Force 'models' | Out-Null; Invoke-WebRequest -Uri 'https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip' -OutFile 'models\vosk-model.zip'; Expand-Archive -Path 'models\vosk-model.zip' -DestinationPath 'models' -Force; Remove-Item 'models\vosk-model.zip'"
if errorlevel 1 (
 echo Model installation failed. See https://alphacephei.com/vosk/models for manual installation.
 pause
 exit /b 1
)
echo Offline speech model ready.
pause
