@echo off
setlocal
cd /d "%~dp0"
rem Use the same interpreter as the README's virtual environment installation.
set "PIPELINEMEDIC_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PIPELINEMEDIC_PYTHON=%CD%\.venv\Scripts\python.exe"
netstat -an | findstr /c:":8067 " | findstr LISTENING >nul
if not errorlevel 1 (
  echo Port 8067 already has a server. Stop the previous PipelineMedic window with Ctrl+C, then start again.
  echo This launcher will not terminate an unknown process.
  pause
  exit /b 1
)
rem Live repairs need Produck's local service. Start it when the plugin is installed and it is not running.
set "PRODUCK=%USERPROFILE%\.produck\bin\produck.cmd"
netstat -an | findstr /c:"127.0.0.1:7457 " | findstr LISTENING >nul
if errorlevel 1 if exist "%PRODUCK%" start "Produck local service" /min "%PRODUCK%" daemon --no-service
powershell -NoProfile -Command "if (-not $env:PRODUCK_API_KEY) {$env:PRODUCK_API_KEY=[Environment]::GetEnvironmentVariable('PRODUCK_API_KEY','User')}; & $env:PIPELINEMEDIC_PYTHON -m uvicorn app:app --host 127.0.0.1 --port 8067"
pause
