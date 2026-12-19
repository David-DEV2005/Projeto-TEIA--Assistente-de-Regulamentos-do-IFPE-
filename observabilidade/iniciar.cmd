@echo off
cd /d "%~dp0.."
set "PY=.venv\hibrida\Scripts\python.exe"
docker info >nul 2>&1 || docker desktop start || exit /b 1
"%PY%" observabilidade\preparar.py || exit /b 1
docker compose -f observabilidade/compose.yaml up -d || exit /b 1
"%PY%" observabilidade\zabbix.py || exit /b 1
echo Grafana http://127.0.0.1:3000/d/teia e Zabbix http://127.0.0.1:8081
