@echo off
rem Run once from the VS Code terminal: .\setup.bat
cd /d "%~dp0"
py -3.12 -m venv .venv || goto :fail
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
.venv\Scripts\python -m playwright install chromium || goto :fail
if not exist models mkdir models
for %%f in (kokoro-v1.0.onnx voices-v1.0.bin) do if not exist models\%%f (
  curl.exe -fL -o models\%%f.part https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/%%f || goto :fail
  ren models\%%f.part %%f
)
where ffmpeg >nul 2>nul || echo ffmpeg not found: run  winget install Gyan.FFmpeg  and reopen VS Code.
echo Setup finished.
exit /b 0
:fail
echo Setup failed. Copy the messages above and send them to Claude.
exit /b 1
