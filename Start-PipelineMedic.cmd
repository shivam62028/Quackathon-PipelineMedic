@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "$env:PRODUCK_API_KEY=[Environment]::GetEnvironmentVariable('PRODUCK_API_KEY','User'); python -m uvicorn app:app --host 127.0.0.1 --port 8067"
pause
