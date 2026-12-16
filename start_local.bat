@echo off
cd /d "%~dp0"
if not exist .env (copy config.example .env >nul & echo Renseigne les cles privees dans .env puis relance. & pause & exit /b 1)
docker build -t nexa22-livekit . || (pause & exit /b 1)
docker run --rm --gpus all --env-file .env -e NEXA_RUN_MODE=pc -p 127.0.0.1:8011:8011 nexa22-livekit
pause