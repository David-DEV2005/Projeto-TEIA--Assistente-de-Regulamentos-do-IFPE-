"""Verifica que um mesmo trace passou pela API e pela IA, via fontes do Grafana."""
from pathlib import Path
import re
import httpx
from dotenv import dotenv_values


def verificar():
    senha = dotenv_values(Path(__file__).with_name(".env"))["GRAFANA_PASSWORD"]
    with httpx.Client(base_url="http://127.0.0.1:3000/api/datasources/proxy/uid/",
                      auth=("admin", senha), trust_env=False, timeout=10) as cliente:
        logs = cliente.get("teia-loki/loki/api/v1/query_range", params={
            "query": '{service_name="teia-api"} |= "etapa=chat" |= "status=ok"',
            "limit": 40, "since": "30m"}).raise_for_status().json()
        for stream in logs["data"]["result"]:
            for _, linha in stream["values"]:
                match = re.search(r"trace_id=([a-f0-9]{32})", linha)
                if not match:
                    continue
                resposta = cliente.get("teia-tempo/api/traces/" + match[1],
                                       headers={"Accept": "application/json"})
                if resposta.status_code == 404:
                    continue
                dados = resposta.raise_for_status().json()
                etapas = {s["name"] for b in dados.get("batches", dados.get("resourceSpans", []))
                          for escopo in b.get("scopeSpans", []) for s in escopo["spans"]}
                if {"chat", "fila", "worker", "busca", "ollama.resposta", "entrega"} <= etapas:
                    print("Rastro correlacionado no Loki e Tempo:", sorted(etapas))
                    return
    raise RuntimeError("Nenhuma consulta ao edital com rastro completo nos últimos 30 minutos.")


if __name__ == "__main__":
    verificar()
