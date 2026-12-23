@echo off
title Boli-Bani-Buddy
cd /d "%~dp0"
set "URL=http://127.0.0.1:8000"

if not exist ".venv\Scripts\python.exe" (
  echo The .venv folder is missing. Follow the setup steps in README.md first.
  pause
  exit /b 1
)

curl -s -o nul %URL%/api/status
if not errorlevel 1 (
  echo The server is already running. Opening %URL%
  start "" %URL%
  exit /b 0
)

echo Starting the server. The browser opens when it is ready.
echo Keep this window open. Close it to stop the server.
start "" /b powershell -NoProfile -Command "for ($i = 0; $i -lt 300; $i++) { curl.exe -s -o NUL %URL%/api/status; if ($LASTEXITCODE -eq 0) { Start-Process '%URL%'; break }; Start-Sleep 1 }"
".venv\Scripts\python.exe" -m bolibani.server --preload
pause
