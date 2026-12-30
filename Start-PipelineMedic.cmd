@echo off
cd /d "%~dp0"
rem Live repairs need Produck's local service. Start it when the plugin is installed and it is not running.
set "PRODUCK=%USERPROFILE%\.produck\bin\produck.cmd"
netstat -an | findstr /c:"127.0.0.1:7457 " | findstr LISTENING >nul
if errorlevel 1 if exist "%PRODUCK%" start "Produck local service" /min "%PRODUCK%" daemon --no-service
powershell -NoProfile -Command "$env:PRODUCK_API_KEY=[Environment]::GetEnvironmentVariable('PRODUCK_API_KEY','User'); python -m uvicorn app:app --host 127.0.0.1 --port 8067"
pause
