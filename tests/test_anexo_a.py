"""Conferência independente da extração pdfplumber com PyMuPDF."""
import json
import re
from pathlib import Path

import pytest

from src.rag.ofertas import TABELAS, consultar_ofertas

pytestmark = pytest.mark.skipif(not TABELAS.exists(), reason="Requer edital processado")


def linhas():
    return [r for r in json.loads(TABELAS.read_text(encoding="utf-8"))["itens"] if r["anexo"] == "A"]


def test_confronto_com_pdf():
    pdf = pytest.importorskip("pymupdf")
    arquivo = Path("data/raw") / json.loads(TABELAS.read_text(encoding="utf-8"))["arquivo"]
    if not arquivo.exists():
        pytest.skip("Requer PDF do edital")
    colunas = "AC AC_PCD AA LB_PPI LB_Q LB_PCD LB_EP LI_PPI LI_Q LI_PCD LI_EP".split()
    def chave(s):
        return re.sub(r"[\s-]", "", s).lower()

    esperado = []
    campus = ""
    with pdf.open(arquivo) as doc:
        for n in range(54, 60):
            pagina = doc[n - 1]
            for tabela in pagina.find_tables().tables:
                for row in tabela.extract():
                    if len(row) == 15 and str(row[-1]).isdigit():
                        if row[0]:
                            campus = re.sub(r"\d+$", "", row[0].strip())
                        esperado.append((n, chave(campus), chave(row[1]), chave(row[2]), *map(int, row[3:])))
    obtido = [(r["pagina"], chave(r["campus"]), chave(r["curso"]), chave(r["turno"]),
               *(r["grupos"][g] for g in colunas), r["total_vagas"]) for r in linhas()]
    assert len(esperado) == 127
    assert obtido == esperado


@pytest.mark.parametrize("campo,pergunta", [("curso", "Onde tem {}?"), ("campus", "Quais cursos em {}?")])
def test_catalogo_completo(campo, pergunta):
    dados = linhas()
    assert sum(r["total_vagas"] for r in dados) == 4585
    for nome in {r[campo] for r in dados}:
        selecao = [r for r in dados if r[campo] == nome]
        resposta = consultar_ofertas(pergunta.format(nome))
        assert resposta.count("\n- ") == len(selecao), nome
        assert f"{sum(r['total_vagas'] for r in selecao)} vagas em " in resposta, nome
        for r in selecao:
            assert r["campus"] in resposta and r["curso"] in resposta
            assert f"Anexo A (p. {r['pagina']})" in resposta


@pytest.mark.parametrize("pergunta,esperado", [
    ("Quais cursos de graduação em Paulista?", "80 vagas"),
    ("Quantas vagas de ADS LB_PPI em Paulista?", "LB_PPI 8"),
    ("Onde tem Sistemas para Internet?", "Igarassu"),
    ("Onde tem Segurança do Trabalho à noite em Abreu e Lima?", "40 vagas"),
    ("Quais cursos EaD?", "Polo Recife"),
    ("Onde tem Administração?", "Bacharelado em Administração"),
    ("Onde tem Administração?", "Técnico em Administração"),
    ("Quais vagas em ADS no Recife?", "Não encontrei oferta"),
    ("Quais cursos no campus de Nárnia?", "Não identifiquei o campus"),
    ("Qual o total de vagas de graduação?", "940 vagas"),
    ("Qual o total de vagas?", "4585 vagas"),
    ("Quantas vagas de Medicina em Paulista?", "Não identifiquei o curso"),
    ("Quantas vagas para ADS em Nárnia?", "Não identifiquei o campus"),
    ("Quantas vagas de ampla concorrência para ADS em Paulista?", "AC 15"),
    ("Quantas vagas LB_X em ADS?", "Não identifiquei o código"),
    ("Onde tem Engenharia?", "Engenharia Civil"),
    ("Quais cursos no campus Recife?", "605 vagas"),
    ("Quais cursos no polo Recife?", "30 vagas"),
])
def test_filtros(pergunta, esperado):
    assert esperado in consultar_ofertas(pergunta)
