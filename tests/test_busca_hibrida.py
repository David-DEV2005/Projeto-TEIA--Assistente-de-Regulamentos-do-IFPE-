"""Teste de integração local com Ollama e as duas coleções já indexadas."""
import json
import os

import pytest

from src.indice.busca_hibrida import ARQUIVOS, PROC, buscar_com_modo

pytestmark = pytest.mark.skipif(
    os.getenv("TESTAR_CHROMA") != "1",
    reason="Ative TESTAR_CHROMA=1 após indexar as duas coleções com o Ollama.",
)


@pytest.mark.parametrize("estrategia", ["titulo", "fixo"])
def test_colecao_e_fusao(estrategia):
    import chromadb
    from src.indice.busca import DB

    colecao = chromadb.PersistentClient(path=DB).get_collection(f"edital_{estrategia}")
    dados = json.loads((PROC / ARQUIVOS[estrategia]).read_text(encoding="utf-8"))
    ids = {c["id"] for c in dados["chunks"] if c["indexar"]}
    assert set(colecao.get(include=[])["ids"]) == ids
    assert colecao.metadata["modelo_embedding"] == os.getenv("EMBEDDING_MODEL", "bge-m3")
    resultados = buscar_com_modo("Até quando posso pagar a taxa de inscrição?",
                                estrategia=estrategia, modo="hibrida")
    assert len({r["id"] for r in resultados}) == 5
    assert any("v" in r["origem"] and "b" in r["origem"] for r in resultados)
    assert any("13/11/2026" in r["texto"] for r in resultados)
    assert all(r["id"] in ids and r["score"] > 0 for r in resultados)


@pytest.mark.parametrize("selecao", ["prova", "historico"])
def test_filtro_hibrido(selecao):
    resultados = buscar_com_modo("Calendário do processo de seleção", selecao=selecao)
    tipos = {r["meta"]["tipo_selecao"] for r in resultados}
    assert selecao in tipos
    assert tipos <= {selecao, "geral"}
