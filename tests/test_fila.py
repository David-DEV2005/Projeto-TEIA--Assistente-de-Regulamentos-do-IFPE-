from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import agente, fila, worker
from src.agente import Sessao


def test_api_protegida(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "segredo-apenas-para-teste")
    cliente = TestClient(agente.app)
    assert cliente.get("/live").json() == {"status": "ok"}
    assert cliente.get("/health").status_code == 401
    assert cliente.get("/").status_code == 401
    assert cliente.get("/", auth=("demo", "segredo-apenas-para-teste")).status_code == 200
    assert cliente.post("/agente", json={}).status_code == 401


def test_worker_offline(monkeypatch):
    monkeypatch.setattr(fila, "ultimo_contato", 0)
    with pytest.raises(HTTPException) as erro:
        fila.processar("Olá", Sessao())
    assert erro.value.status_code == 503


def test_reserva_e_retorno(monkeypatch):
    api = FastAPI()
    api.include_router(fila.rotas)
    token = "x" * 40
    monkeypatch.setenv("WORKER_TOKEN", token)
    monkeypatch.setattr(fila, "ultimo_contato", monotonic())
    cliente = TestClient(api)
    assert cliente.post("/worker/reservar").status_code == 401
    cliente.headers["Authorization"] = "Bearer " + token
    estado = Sessao()
    with ThreadPoolExecutor() as pool:
        futuro = pool.submit(fila.processar, "Gerar pedido", estado)
        t = cliente.post("/worker/reservar").json()
        assert t["pergunta"] == "Gerar pedido"
        retorno = dict(id=t["id"], reserva="incorreta", resposta="Revise", pendente="Texto")
        assert cliente.post("/worker/concluir", json=retorno).status_code == 409
        retorno["reserva"] = t["reserva"]
        assert cliente.post("/worker/concluir", json=retorno).status_code == 200
        assert futuro.result() == "Revise"
        assert estado.pendente == "Texto"
        assert cliente.post("/worker/concluir", json=retorno).status_code == 409


def test_worker_recusa_http_externo():
    with pytest.raises(ValueError):
        worker.trabalhar("http://example.org", "x" * 40, None)
