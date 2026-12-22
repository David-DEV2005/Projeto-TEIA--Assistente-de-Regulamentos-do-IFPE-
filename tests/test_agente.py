import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.agente import app
from app import agente as web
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
    monkeypatch.setattr(web, "LOG", tmp_path / "logs/execucao.jsonl")
    pagina = cliente.get("/")
    assert pagina.status_code == 200 and "Trajetória" not in pagina.text
    dados = cliente.post("/agente", json={"acao": "perguntar", "pergunta": "Gere pedido"}).json()
    assert dados["previa"] and not list(tmp_path.glob("*.txt"))
    assert dados["download"] is None and "passos" not in dados
    assert json.loads(web.LOG.read_text(encoding="utf-8"))["total"] == 1
    base = {"sessao": dados["sessao"], "acao": escolha}
    assert cliente.post("/agente", json=base).status_code == 409
    base["previa"] = dados["previa"]
    retorno = cliente.post("/agente", json=base)
    assert retorno.status_code == 200
    assert cliente.post("/agente", json=base).status_code == 409
    arquivos = list(tmp_path.glob("*.txt"))
    if escolha == "confirmar":
        assert len(arquivos) == 1
        assert arquivos[0].read_text(encoding="utf-8") == dados["previa"]
        assert retorno.json()["download"] == dados["previa"]
    else:
        assert not arquivos
        assert retorno.json()["download"] is None


def test_fontes_sem_trajetoria(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "LOG", tmp_path / "log.jsonl")
    monkeypatch.setattr(agente, "decidir", Mock(side_effect=[
        acao("buscar_regulamento", pergunta="Quanto custa?"), fim]))
    monkeypatch.setattr(agente, "consultar", lambda _: "R$ 55\nFontes: Item 4.3 (p. 15)")
    r = cliente.post("/agente", json={"acao": "perguntar", "pergunta": "Quanto custa?"})
    assert r.json()["fontes"] == ["Item 4.3 (p. 15)"]
    assert "passos" not in r.json() and "Consultas realizadas" not in r.json()["resposta"]


@pytest.mark.parametrize("escolha", ["confirmar", "cancelar"])
def test_log_indisponivel_nao_invalida_operacao(monkeypatch, tmp_path, escolha):
    monkeypatch.setattr(agente, "decidir", lambda _: pedido)
    monkeypatch.setattr(agente, "PASTA", tmp_path)
    monkeypatch.setattr(web, "LOG", tmp_path)  # diretório não aceita append
    dados = cliente.post("/agente", json={"acao": "perguntar", "pergunta": "Pedido"}).json()
    corpo = dict(acao=escolha, sessao=dados["sessao"], previa=dados["previa"])
    retorno = cliente.post("/agente", json=corpo)
    assert retorno.status_code == 200
    assert retorno.json()["download"] == (dados["previa"] if escolha == "confirmar" else None)
    assert cliente.post("/agente", json=corpo).status_code == 409
    assert len(list(tmp_path.glob("*.txt"))) == int(escolha == "confirmar")


def test_gravacao_interrompida_permite_repetir(monkeypatch, tmp_path):
    monkeypatch.setattr(agente, "PASTA", tmp_path)
    estado = agente.Sessao(pendente="Pedido", passos=[{}], historico=[{"content": ""}])
    with monkeypatch.context() as m:
        m.setattr(agente.os, "fsync", Mock(side_effect=OSError))
        assert agente.resolver(estado, True)[1] is None
    assert estado.pendente == "Pedido" and not list(tmp_path.iterdir())
    assert agente.resolver(estado, True)[1]
    assert next(tmp_path.glob("*.txt")).read_text(encoding="utf-8") == "Pedido"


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
    retorno = SimpleNamespace(encontrou=True, resposta=trecho["texto"], trechos_usados=[1])
    monkeypatch.setattr(gerar, "gerar_validado", lambda *_: (retorno, 1, ""))
    assert "Item fictício (p. 7)" in agente.consultar(agente.Busca(pergunta="inscrição"))
