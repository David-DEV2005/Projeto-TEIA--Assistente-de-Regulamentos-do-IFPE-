from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from app import fila, rastros
from src.avaliacao.qualidade import avaliar_item


def test_correlacao_sem_conteudo(monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", "a"*40)
    api = FastAPI()
    api.include_router(fila.rotas)
    c = TestClient(api)
    rastros.retirar()
    with rastros.etapa("chat", rastros.api):
        pai = rastros.contexto()
    with pytest.raises(ValueError):
        with rastros.etapa("worker", context=rastros.propagador.extract({"traceparent": pai})):
            raise ValueError("dado-confidencial")
    rastros.navegador(pai, 1)
    assert c.post("/worker/rastros").status_code == 401
    c.headers["Authorization"] = "Bearer " + "a"*40
    lote = c.post("/worker/rastros").content
    assert b"dado-confidencial" not in lote
    assert not c.post("/worker/rastros").content
    pedidos = []
    def registrar(req):
        pedidos.append(req)
        return httpx.Response(200)
    with httpx.Client(transport=httpx.MockTransport(registrar)) as local:
        rastros.publicar(local, lote)
    assert len(pedidos) == 2
    assert pedidos[1].content.count(pai.split("-")[1].encode()) == 3
    assert b"status=erro" in pedidos[1].content
    assert all("authorization" not in r.headers for r in pedidos)


@pytest.mark.parametrize("horario,correto", [("8h", True), ("8h45", False), ("9h", False)])
def test_horario(horario, correto):
    q = dict(id="q12", deve_conter=["Abertura dos portões"])
    r = dict(encontrou=True, resposta="Os portões abrem às "+horario, fontes=[1],
             recuperados=[dict(texto="Abertura dos portões")])
    assert avaliar_item(q, r)["correto"] is correto
