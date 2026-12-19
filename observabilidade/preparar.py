"""Gera credenciais locais na primeira execução. Não sobrescreve as senhas."""
from pathlib import Path
from secrets import token_urlsafe

BASE = Path(__file__).resolve().parent
runtime = BASE / "runtime"
(runtime / "amostras").mkdir(parents=True, exist_ok=True)
(BASE / "dashboards").mkdir(exist_ok=True)
arquivo = BASE / ".env"
if not arquivo.exists():
    with arquivo.open("x", encoding="utf8") as f:
        for nome in ("GRAFANA_PASSWORD", "DB_PASSWORD", "ZABBIX_PASSWORD"):
            f.write(f"{nome}={token_urlsafe(24)}\n")
senha = runtime / "api-pass"
if not senha.exists():
    acesso = BASE.parent / ".demo/acesso.txt"
    if not acesso.exists():
        raise SystemExit("Crie runtime/api-pass com a senha do chat antes de iniciar.")
    senha.write_text(acesso.read_text(encoding="utf8").split("Senha: ")[1].splitlines()[0], encoding="utf8")
(runtime / "prometheus.yml").write_bytes((BASE / "prometheus.yml").read_bytes())
