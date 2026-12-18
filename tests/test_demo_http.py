"""Ensaio opcional na API em execução, sem expor os dados de acesso."""
import os
from urllib.parse import urlsplit

import httpx
import pytest


@pytest.mark.skipif(not os.getenv("TESTAR_DEMO_URL"), reason="Requer a URL da demonstração")
def test_chat_remoto():
    url = os.environ["TESTAR_DEMO_URL"]
    destino = urlsplit(url)
    assert destino.scheme == "https" or destino.hostname in {"127.0.0.1", "localhost"}
    with httpx.Client(base_url=url, timeout=95, follow_redirects=False) as c:
        assert c.get("/").status_code == 401
        assert c.post("/worker/reservar").status_code in (401, 404)
        c.auth = ("demo", os.environ["TESTAR_DEMO_SENHA"])
        assert c.get("/health").json()["status"] == "ok"
        pagina = c.get("/").text
        assert "Baixar requerimento" in pagina and "Trajetória" not in pagina
        sessao = ""
        for pergunta, esperado in [
            ("Quanto custa a inscrição para graduação?", "55"),
            ("Minha família tem 4 pessoas e renda de R$ 3.000. Qual a renda por pessoa?", "750"),
            ("Gere um requerimento perguntando como comprovar essa renda.", ""),
        ]:
            pedido = {"acao": "perguntar", "sessao": sessao, "pergunta": pergunta}
            dados = c.post("/agente", json=pedido).raise_for_status().json()
            assert esperado in dados["resposta"] and "passos" not in dados
            if not sessao:
                assert dados["fontes"]
            sessao = dados["sessao"]
        assert dados["previa"] and not dados["download"]
        confirmar = {"acao": "confirmar", "sessao": sessao, "previa": dados["previa"]}
        assert c.post("/agente", json=confirmar).json()["download"] == dados["previa"]
        assert c.post("/agente", json=confirmar).status_code == 409
        c.post("/agente", json={"sessao": sessao, "acao": "limpar"}).raise_for_status()
