"""Regressão das tabelas B e C do edital 2027.1 com dados locais."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import agente as web
from src import agente
from src.rag import agenda


@pytest.fixture(scope="module")
def tabelas():
    if not agenda.TABELAS.exists():
        pytest.skip("Requer o edital processado")
    return agenda.carregar(agenda.TABELAS, agenda.TABELAS.stat().st_mtime_ns)


def test_pdf_independente(tabelas):
    pdf = pytest.importorskip("pymupdf")
    arquivo = Path("data/raw") / json.loads(agenda.TABELAS.read_text(encoding="utf8"))["arquivo"]
    if not arquivo.exists():
        pytest.skip("Requer o PDF local")
    calendario, grupos, _ = tabelas
    eventos, aulas, criterios = [], [], []
    with pdf.open(arquivo) as doc:
        for n in range(60, 64):
            pagina = doc[n - 1]
            for tabela in pagina.find_tables().tables:
                for row in tabela.extract():
                    a, b, c, *resto = [" ".join((x or "").split()) for x in row]
                    if n == 63 and a != "GRUPO":
                        criterios.append((a, b, c))
                    elif re.search(r"\d+º?/\d+/\d+", b):
                        aulas.extend([(n, a, b), (n, c, resto[0])])
                    elif re.search(r"\d+º?/\d+/\d+", c):
                        # Na p. 61 a URL da concorrência está na célula da data.
                        eventos.append((n, b, c.partition("https://")[0].strip()))
    assert (len(eventos), len(aulas), len(criterios)) == (52, 18, 8)
    assert eventos == [(r["pagina"], r["atividade"], r["data"]) for r in calendario if "atividade" in r]
    assert aulas == [(r["pagina"], r["campus"], r["data"]) for r in calendario if "campus" in r]
    assert criterios == [(r["grupo"], r["publico"], r["documentos"]) for r in grupos]


def test_todas_as_atividades_e_previsoes(tabelas):
    for r in tabelas[0]:
        if "atividade" in r:
            consulta = "Qual a data de " + r["atividade"]
            esperado = f"{r['modalidade']} — {r['atividade']}: {r['data']}"
        elif "campus" in r:
            consulta = "Quando começam as aulas em " + r["campus"]
            esperado = r["data"]
        else:
            continue
        saida = agenda.consultar_tabelas(consulta)
        assert esperado in saida, (consulta, saida)
        assert f"Anexo B (p. {r['pagina']})" in saida


def test_todos_os_grupos(tabelas):
    for r in tabelas[1]:
        resposta = agenda.consultar_tabelas("Posso pedir isenção? " + r["grupo"])
        assert r["publico"] in resposta and r["documentos"] in resposta
        assert "Anexo C (p. 63)" in resposta


@pytest.mark.parametrize("texto,esperado,ausente", [
    ("Até que dia posso pagar a taxa?", "13/11/2026", "12/11/2026"),
    ("Qual o prazo de inscrição por prova?", "12/11/2026", "6/12/2026"),
    ("Quando sai o resultado final das provas?", "21/12/2026", "29/12/2026"),
    ("Quando sai a relação de aprovados?", "29/12/2026", "21/12/2026"),
    ("Quando é a matrícula?", "Edital de Matrícula", "2027"),
    ("Quando sai a lista final de isentos?", "9/11/2026", "26/10/2026"),
    ("Até que dia posso pedir isenção?", "26/10/2026", "13/11/2026"),
    ("Qual o prazo de envio do histórico?", "13/11/2026", "Aplicação de Provas"),
    ("Quando começa a inscrição por histórico?", "Análise de Desempenho", "Aplicação de Provas"),
    ("Qual a data de revisão do gabarito?", "7/12/2026", "14/12/2026"),
    ("Quais documentos para isenção 50+?", "com foto", "NIS"),
    ("Preciso do NIS para isenção?", "quando necessário", "50+"),
    ("Quais documentos para isenção de dependentes do Mulheres Mil?", "dependência", "NIS"),
    ("Quais documentos preciso para fazer a inscrição?", "CPF", "outros61"),
    ("Quem pode se inscrever no integrado?", "menos de 18 anos", "matrícula15"),
    ("Quem pode se inscrever em ADS?", "Não tem limite de idade", "9º ano"),
    ("Qual a escolaridade para o subsequente?", "ensino médio", "integrado"),
    ("Qual o prazo de revisão da isenção?", "4/11/2026", "26/10/2026"),
    ("Quando sai a concorrência?", "1º/12/2026", "13/11/2026"),
    ("Até que horas posso me inscrever?", "23h59", "9º ano"),
    ("Qual a idade mínima para ADS?", "Não tem limite de idade", "integrado"),
    ("Quais cursos de graduação na unidade Paulista?", "80 vagas", "limite de idade"),
])
def test_distingue_eventos_e_grupos(tabelas, texto, esperado, ausente):
    resposta = agenda.consultar_tabelas(texto)
    assert esperado in resposta and ausente not in resposta


def test_prazos_conjuntos(tabelas):
    texto = agenda.consultar_tabelas("Qual o prazo da isenção e da inscrição e do pagamento?")
    assert all(data in texto for data in ["26/10/2026", "12/11/2026", "13/11/2026"])
    assert texto.count("Fontes:") == 1


def test_dialogo_api(tabelas, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "LOG", tmp_path / "qa.jsonl")
    monkeypatch.setattr(agente, "decidir", lambda _: pytest.fail("Não deve depender do modelo"))
    cliente = TestClient(web.app)
    sessao = ""
    for texto, esperado in [
        ("Quais documentos para pedir isenção?", ["50+", "PARTIUIF"]),
        ("CadÚnico", ["CPF", "quando necessário"]),
        ("E qual o prazo?", ["26/10/2026", "23h59"]),
        ("Quando começam as aulas?", ["campus ou polo"]),
        ("Recife", ["15/2/2027", "23/2/2027"]),
    ]:
        dados = cliente.post("/agente", json=dict(acao="perguntar", pergunta=texto, sessao=sessao)).json()
        sessao = dados["sessao"]
        assert all(p in dados["resposta"] for p in esperado), dados["resposta"]
        if texto != "Quando começam as aulas?":
            assert dados["fontes"]


def test_nao_intercepta_outras_tarefas():
    for pergunta in ["Gere um requerimento sobre o prazo de inscrição", "Quanto custa a inscrição?",
                     "Como faço minha matrícula?", "Quais os documentos para matrícula?"]:
        assert agenda.consultar_tabelas(pergunta) is None
