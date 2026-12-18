import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.agente import app
from src import agente

cliente = TestClient(app)


def acao(nome, **args):
    return {"acao": nome, "argumentos": args}


fim = acao("finalizar", resposta="Resultado da simulação.")
renda = acao("calcular_renda", total=3000, pessoas=4)
pedido = acao("gerar_requerimento", assunto="Renda", pedido="Como comprovar a renda?")


def test_calculo_sem_conclusoes_sobre_inscricao(monkeypatch):
    final = acao("finalizar", resposta="Você pode prosseguir com a inscrição.")
    monkeypatch.setattr(agente, "decidir", Mock(side_effect=[renda, final]))
    s = agente.Sessao()
    texto = agente.executar("Qual a renda por pessoa?", s)
    assert "750,00" in texto and "3.000,00 ÷ 4" in texto
    assert "inscrição" not in s.historico[-1]["content"]


def test_multietapas(monkeypatch):
    decidir = Mock(side_effect=[renda, acao("buscar_regulamento", pergunta="Como comprovar?"), fim])
    monkeypatch.setattr(agente, "decidir", decidir)
    consultar = agente.consultar
    monkeypatch.setattr(agente, "consultar", lambda e:
                        "Item 2, pág. 4" if isinstance(e, agente.Busca) else consultar(e))
    s = agente.Sessao()
    texto = agente.executar("Calcule e consulte", s)
    assert "750,00" in texto and "pág. 4" in texto
    assert len(s.passos) == 3
    assert "750,00" in decidir.call_args.args[0][3]["content"]


@pytest.mark.parametrize("invalida", [
    acao("calcular_renda", total=-1, pessoas=2),
    acao("calcular_renda", total=1, pessoas=0),
    acao("calcular_renda", total=1, pessoas=True),
    acao("gravar", caminho="qualquer"),
    acao("gerar_requerimento", assunto="Teste", pedido="Teste", caminho="../x"),
])
def test_limite(monkeypatch, invalida):
    monkeypatch.setattr(agente, "decidir", lambda _: invalida)
    s = agente.Sessao()
    assert "Limite" in agente.executar("Teste", s)
    assert len(s.passos) == agente.LIMITE and not s.pendente


def test_janela(monkeypatch):
    monkeypatch.setattr(agente, "decidir", lambda _: fim)
    s = agente.Sessao()
    for i in range(6):
        agente.executar(str(i), s)
    assert [m["content"] for m in s.historico[::2]] == ["2", "3", "4", "5"]
    assert not agente.Sessao().historico


@pytest.mark.parametrize("escolha", ["confirmar", "cancelar"])
def test_interface(monkeypatch, tmp_path, escolha):
    monkeypatch.setattr(agente, "decidir", lambda _: pedido)
    monkeypatch.setattr(agente, "PASTA", tmp_path)
    assert cliente.get("/").status_code == 200
    dados = cliente.post("/agente", json={"acao": "perguntar", "pergunta": "Gere pedido"}).json()
    assert dados["previa"] and not list(tmp_path.iterdir())
    base = {"sessao": dados["sessao"], "acao": escolha}
    assert cliente.post("/agente", json=base).status_code == 409
    base["previa"] = dados["previa"]
    assert cliente.post("/agente", json=base).status_code == 200
    assert cliente.post("/agente", json=base).status_code == 409
    arquivos = list(tmp_path.iterdir())
    if escolha == "confirmar":
        assert len(arquivos) == 1
        assert arquivos[0].read_text(encoding="utf-8") == dados["previa"]
    else:
        assert not arquivos


def test_rag_bm25_com_um_trecho(tmp_path, monkeypatch):
    from src.indice import busca_hibrida
    from src.rag import gerar

    trecho = dict(id="teste", indexar=True, texto_indexado="inscrição gratuita",
                  texto="Inscrição gratuita.", pagina_inicio=7, pagina_fim=7,
                  caminho="Item fictício", tipo_selecao="geral")
    (tmp_path / "chunks.json").write_text(json.dumps({"chunks": [trecho]}), encoding="utf-8")
    monkeypatch.setattr(busca_hibrida, "PROC", tmp_path)
    monkeypatch.setattr(busca_hibrida, "_cache", {})
    monkeypatch.setenv("RETRIEVAL", "bm25")
    monkeypatch.setenv("CHUNKING", "titulo")
    retorno = SimpleNamespace(encontrou=True, resposta=trecho["texto"], trechos_usados=[])
    monkeypatch.setattr(gerar, "gerar_validado", lambda *_: (retorno, 1, ""))
    assert "Item fictício (p. 7)" in agente.consultar(agente.Busca(pergunta="inscrição"))
