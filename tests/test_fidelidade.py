import json
from unittest.mock import Mock

import pytest

from src import agente
from src.rag import gerar


def consulta(monkeypatch, trecho, resposta, indices, pergunta="Teste"):
    fonte = dict(id="qa", texto=trecho, meta=dict(tipo="Teste", pagina_inicio=1, pagina_fim=1))
    monkeypatch.setattr(gerar, "buscar_com_modo", lambda *args: [fonte])
    bruto = json.dumps(dict(encontrou=True, resposta=resposta, trechos_usados=indices))
    monkeypatch.setattr(gerar, "gerar", lambda *args, **kwargs: bruto)
    return gerar.responder(pergunta, versao="v3")


def test_isencao_geral_pede_grupo_sem_inventar_lista(monkeypatch):
    trecho = ("Ao acessar a Área da Pessoa Candidata, informar o CPF registrado no "
              "CadÚnico. O NIS poderá ser solicitado quando necessário.")
    dados = consulta(monkeypatch, trecho, "50+ exige apenas idade.", [1],
                     "Quais documentos preciso para pedir isenção da taxa?")
    assert "apenas idade" not in dados["resposta"]
    assert "quando necessário" in dados["resposta"] and "outro grupo" in dados["resposta"]


@pytest.mark.parametrize("indices,valor", [([], "55"), ([88], "55"), ([1], "550"), ([1], "99")])
def test_sem_suporte_nao_publica(monkeypatch, indices, valor):
    dados = consulta(monkeypatch, "Taxa R$ 55,00", f"Custa R$ {valor}.", indices)
    assert not dados["encontrou"] and not dados["fontes"]
    assert "Custa" not in dados["resposta"]


def test_valor_equivalente(monkeypatch):
    dados = consulta(monkeypatch, "Taxa R$ 55,00", "Custa R$ 55.", [1])
    assert dados["encontrou"] and dados["fontes"]


@pytest.mark.parametrize("resumo", ["CadÚnico exige CPF e NIS.", "CadÚnico exige CPF."])
def test_condicao_com_outros_grupos(monkeypatch, resumo):
    trecho = ("Ao acessar a Área da Pessoa Candidata, informar o CPF registrado no\n"
              "CadÚnico. O NIS poderá ser solicitado adicionalmente quando necessário.")
    dados = consulta(monkeypatch, trecho, resumo + "\nPROEJA exige identificação.", [1])
    assert "quando necessário" in dados["resposta"]
    assert "CPF e NIS" not in dados["resposta"]
    assert "PROEJA" in dados["resposta"]


def test_agente_preserva_consulta_na_resposta_e_memoria(monkeypatch):
    decisoes = [
        dict(acao="buscar_regulamento", argumentos=dict(pergunta="Qual a taxa?")),
        dict(acao="finalizar", argumentos=dict(resposta="Custa R$ 99.")),
    ]
    monkeypatch.setattr(agente, "decidir", Mock(side_effect=decisoes))
    monkeypatch.setattr(agente, "consultar", lambda _: "Custa R$ 55.\nFontes: Edital")
    sessao = agente.Sessao()
    texto = agente.executar("Qual a taxa?", sessao)
    assert texto.partition("\n\nConsultas realizadas")[0] == "Custa R$ 55."
    assert "99" not in sessao.historico[-1]["content"]
