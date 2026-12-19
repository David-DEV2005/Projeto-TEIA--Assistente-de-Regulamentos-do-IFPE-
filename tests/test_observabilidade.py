from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import httpx
from fastapi.testclient import TestClient

from app import agente, fila, worker


def test_metricas_privadas_sem_dados(monkeypatch, tmp_path):
    senha = "senha-exclusiva-teste"
    monkeypatch.setenv("DEMO_PASSWORD", senha)
    monkeypatch.setattr(agente, "LOG", tmp_path / "eventos.jsonl")
    monkeypatch.setattr(agente, "executar", lambda q, s: "Resposta particular")
    c = TestClient(agente.app)
    assert c.get("/metrics").status_code == 401
    c.auth = ("demo", senha)
    r = c.post("/agente", json={"acao":"perguntar","pergunta":"consulta secreta"})
    assert "api;dur=" in r.headers["server-timing"]
    assert c.post("/telemetria", json={"segundos": 1.2}).status_code == 204
    assert c.post("/telemetria", json={"segundos": -1}).status_code == 422
    texto = c.get("/metrics").text
    assert 'teia_http_total{rota="/agente",status="200"}' in texto
    assert "teia_navegador_seconds_count" in texto
    assert all(v not in texto for v in [senha, r.json()["sessao"], "consulta secreta", "Resposta particular"])


def test_tempo_da_fila_e_worker(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKER_TOKEN", "z"*36)
    monkeypatch.setattr(fila, "ultimo_contato", monotonic())
    monkeypatch.setattr(agente, "REMOTO", True)
    monkeypatch.setattr(agente, "LOG", tmp_path / "execucao.jsonl")
    monkeypatch.setattr(worker, "executar", lambda q, s: "ok")
    c = TestClient(agente.app)
    from fastapi import FastAPI
    api = FastAPI()
    api.include_router(fila.rotas)
    with ThreadPoolExecutor() as pool:
        futuro = pool.submit(c.post, "/agente", json={"acao":"perguntar","pergunta":"teste"})
        worker.ciclo(TestClient(api, headers={"Authorization":"Bearer " + "z"*36}))
        tempos = futuro.result().headers["server-timing"]
    for etapa in ["fila", "ciclo", "worker", "api"]:
        assert etapa + ";dur=" in tempos


def test_contagem_de_corpos():
    from app import metricas
    contador = metricas.bytes_worker.labels("concluir", "recepcao")
    antes = contador._value.get()
    with httpx.Client(base_url="https://example.org", transport=httpx.MockTransport(
            lambda req: httpx.Response(200, content=b"abc"))) as cliente:
        worker.enviar(cliente, "concluir", json={"id": "exemplo"})
    assert contador._value.get() == antes + 3
