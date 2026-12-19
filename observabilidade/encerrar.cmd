@echo off
cd /d "%~dp0.."
docker compose -f observabilidade/compose.yaml stop
