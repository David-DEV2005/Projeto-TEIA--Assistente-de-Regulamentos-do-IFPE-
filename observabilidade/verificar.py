"""Verifica o painel, todas as consultas PromQL e a coleta de rede real."""
import time
import httpx
from zabbix import BASE, ITENS, dotenv_values, login, rpc

senha = dotenv_values(BASE / ".env")["GRAFANA_PASSWORD"]
with httpx.Client(base_url="http://127.0.0.1:3000", auth=("admin", senha), trust_env=False) as grafana:
    painel = grafana.get("/api/dashboards/uid/teia").raise_for_status().json()["dashboard"]
    print("Painéis Grafana:", len(painel["panels"]))
    fonte = grafana.get("/api/datasources/uid/teia-prom/health").raise_for_status().json()
    print("Fonte Grafana:", fonte["status"])
    assert fonte["status"] == "OK"
with httpx.Client(base_url="http://127.0.0.1:9090/api/v1", trust_env=False) as prom:
    def consulta(expr):
        return prom.get("/query", params={"query": expr}).raise_for_status().json()["data"]["result"]
    total = 0
    for painel in painel["panels"]:
        if painel["datasource"]["type"] != "prometheus":
            continue
        for alvo in painel["targets"]:
            consulta(alvo["expr"])
            total += 1
    print("Consultas válidas:", total)
    alvos = {r["metric"]["job"]: r["value"][1] for r in consulta("up")}
    print("Alvos:", alvos)
    idade = consulta("time() - teia_pc_amostra_seconds")
    assert idade and float(idade[0]["value"][1]) < 45, "Amostra local ausente ou antiga"
    print("Processamentos:", consulta("teia_processamento_seconds_count")[0]["value"][1])
token = login()
try:
    host = rpc("host.get", {"filter": {"host": ["teia-worker"]}}, token)[0]
    itens = rpc("item.get", {"hostids": [host["hostid"]], "output": ["key_", "lastclock", "state"]}, token)
    recentes = {i["key_"] for i in itens if i["state"] == "0" and time.time()-int(i["lastclock"]) < 90}
    faltam = {"teia."+k for k in ITENS} - recentes
    print("Zabbix, itens recentes:", len(recentes), "ausentes:", sorted(faltam))
    assert not faltam
finally:
    rpc("user.logout", [], token)
assert alvos.get("api") == alvos.get("worker") == "1", "Alvo indisponível"
