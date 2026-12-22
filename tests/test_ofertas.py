import json

import pytest
from fastapi.testclient import TestClient

from app import agente as web
from src import agente
from src.rag import ofertas


@pytest.mark.parametrize("pergunta", [
    "Onde são ofertados os cursos de ADS?",
    "Quais campi oferecem Análise e Desenvolvimento de Sistemas?",
    "onde sao ofertados os cursos de ads ou analise e desenvolvimento de sistemas",
])
def test_ofertas_sem_limite_de_trechos(tmp_path, monkeypatch, pergunta):
    linhas = [dict(anexo="A", curso="Tecnologia em Análise e Desenvolvimento de Sistemas",
                   grupos={**dict.fromkeys("ABCDEFGHIJ", 0), "AC": 10},
                   tabela="Graduação", local="campus", campus=f"Campus {i}", turno="noite",
                   total_vagas=10, pagina=58 + i // 3) for i in range(6)]
    linhas.append(dict(linhas[0], curso="Tecnologia em Sistemas para Internet", campus="Outro"))
    tabela = tmp_path / "tabelas.json"
    tabela.write_text(json.dumps({"itens": linhas}), encoding="utf-8")
    monkeypatch.setattr(ofertas, "TABELAS", tabela)
    monkeypatch.setattr(web, "LOG", tmp_path / "log.jsonl")
    monkeypatch.setattr(agente, "decidir", lambda _: pytest.fail("Consulta deve usar a tabela"))
    dados = TestClient(web.app).post("/agente", json=dict(acao="perguntar", pergunta=pergunta)).json()
    assert dados["fontes"] == ["Anexo A (p. 58)", "Anexo A (p. 59)"]
    assert "60 vagas em 6 campi" in dados["resposta"]
    assert "Outro" not in dados["resposta"]
    assert all(f"Campus {i}" in dados["resposta"] for i in range(6))
    assert "Campus 5" in web.sessoes[dados["sessao"]][0].historico[-1]["content"]


@pytest.mark.parametrize("pergunta", [
    "Onde faço a inscrição para ADS?", "Gere um requerimento sobre ADS no campus Paulista",
    "Qual o prazo para matrícula?", "Onde será minha prova de ADS?",
])
def test_outras_intencoes_seguem_para_agente(pergunta):
    assert ofertas.consultar_ofertas(pergunta) is None


@pytest.mark.skipif(not ofertas.TABELAS.exists(), reason="Requer edital processado")
def test_ads_edital_2027_1():
    resposta = ofertas.consultar_ofertas("Onde tem ADS?")
    assert "177 vagas em 5 campi" in resposta
    for campus in ["Belo Jardim", "Garanhuns", "Jaboatão dos Guararapes", "Palmares", "Paulista"]:
        assert resposta.count(campus) == 1
    assert "Igarassu" not in resposta
