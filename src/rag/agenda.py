"""Calendário e critérios de isenção extraídos dos anexos B e C."""
import json
import re
from functools import lru_cache

from src.rag.ofertas import TABELAS, catalogo, consultar_ofertas, localizar, modalidade, normalizar

ISENCAO = r"\b(isencao|isent\w*|dispensa do pagamento|nao pagar a taxa)\b"
TEMPO = r"\b(quando|datas?|prazos?|que horas|ate as|que dia|qual dia|periodo|cronograma|calendario|termina\w*|encerra\w*|comeca\w*|abre\w*|fecha\w*|dia da prova)\b"
GRUPOS = {
    "cadunico": r"cad ?unico|cadastro unico|baixa renda|nis",
    "proeja": r"proeja",
    "proifpe": r"proifpe(?: acesso)?",
    "mulheres mil": r"mulheres mil",
    "povos do campo": r"povos? do campo|agricultor\w*|pescador\w*|assentad\w*|ribeirinh\w*",
    "indigena": r"indigenas?|quilombolas?",
    "50": r"50|cinquenta|idade|(?:[5-9]\d|1\d\d) anos",
    "partiuif": r"partiu ?if",
}


@lru_cache(maxsize=2)
def carregar(arquivo, versao):
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    agenda = [r for r in dados["itens"] if r["anexo"] == "B"]
    return agenda, dados["isencoes"], dados["inscricao"]


def inscricao(texto, requisitos):
    if re.search(r"document|identificacao|\bcpf\b|\brg\b", texto):
        doc = requisitos["documentos"]
        return doc["texto"] + f"\nFontes: Item 4.1 (p. {doc['pagina']})"
    regras = requisitos["criterios"]
    tipos = set(re.findall(r"\b(integrado|subsequente|graduacao)\b", texto))
    if not tipos:
        linhas, cursos, _, _ = catalogo(TABELAS, TABELAS.stat().st_mtime_ns)
        nomes, _ = localizar(texto, cursos)
        tipos = {normalizar(modalidade(r)).split()[0] for r in linhas if r["curso"] in nomes}
    if tipos:
        regras = [r for r in regras if tipos.intersection(normalizar(r["curso"]).split())]
    elif "tecnico" in texto:
        regras = [r for r in regras if "tecnico" in normalizar(r["curso"])]
    resposta = "\n".join(f"- {r['curso']} — {r['regra']}" for r in regras)
    return resposta + f"\nFontes: Item 3 (p. {regras[0]['pagina']})"


def fontes(anexo, linhas):
    return "\nFontes: " + " • ".join(
        f"Anexo {anexo} (p. {p})" for p in sorted({r["pagina"] for r in linhas}))


def isencao(texto, linhas):
    chaves = [nome for nome, regra in GRUPOS.items() if re.search(rf"\b(?:{regra})\b", texto)]
    grupos = [r for r in linhas if any(k in normalizar(r["grupo"]) for k in chaves)]
    if not grupos:
        lista = "\n".join("- " + r["grupo"] for r in linhas)
        return ("A documentação para isenção depende do grupo. O Anexo C lista estes grupos.\n"
                + lista + "\n\nQual é o seu grupo? Posso mostrar os critérios e os documentos exigidos."
                + fontes("C", linhas))
    blocos = [f"{r['grupo']}\nQuem pode solicitar — {r['publico']}\n\nDocumentação — {r['documentos']}"
              for r in grupos]
    return "\n\n".join(blocos) + fontes("C", grupos)


def aulas(texto, agenda):
    linhas = [r for r in agenda if "campus" in r]
    locais = [r for r in linhas if re.search(r"\b" + re.escape(normalizar(r["campus"])) + r"\b", texto)]
    if re.search(r"\b(ead|distancia)\b", texto):
        locais = [r for r in linhas if "ead" in normalizar(r["campus"])]
    if not locais:
        return "Para qual campus ou polo você quer a previsão de início das aulas?"
    return "Previsão de início das aulas\n" + "\n".join(
        f"- {r['campus']} — {r['data']}" for r in locais) + fontes("B", locais)


def atividade(texto):
    """Seleciona a etapa e a fase da atividade, sem confundir prova com classificação."""
    revisao = re.search(r"revisao|recurso|contestar|recorrer", texto)
    if re.search(ISENCAO, texto):
        etapa, inicial = "dispensa", "pedido de isencao"
    elif re.search(r"gabarito", texto):
        etapa, inicial = "prova", "gabarito"
    elif re.search(r"musica|\baem\b", texto):
        etapa, inicial = "avaliacao especifica", "aplicacao"
    elif re.search(r"condicoes especificas|atendimento especial", texto):
        etapa, inicial = "condicoes especificas", "solicitacao de condicoes"
    elif re.search(r"verificacao|heteroidentificacao|etnico", texto):
        etapa, inicial = "verificacao", "envio"
    elif re.search(r"analise de documentos|resultado da analise|enviar|envio|anexar|mandar", texto) and re.search(
            r"historico|enem|desempenho|documentos", texto):
        etapa, inicial = "analise de historico", "envio"
    elif re.search(r"local da[s]? prova|cartao", texto):
        return "prova", "local das provas"
    elif re.search(r"aprovad|classificacao|resultado (?:final )?da selecao", texto):
        return "resultado final", "classificacao" if "classificacao" in texto else "aprovados"
    elif "concorrencia" in texto:
        return "concorrencia", "concorrencia"
    elif re.search(r"pagamento|pagar|boleto|taxa", texto):
        return "inscricao", "pagamento da taxa"
    elif re.search(r"inscri|inscrev", texto):
        return "inscricao", "^inscricao$"
    elif re.search(r"\bprovas?\b", texto):
        etapa, inicial = "prova", "aplicacao da prova"
    elif "publicacao do edital" in texto:
        return "abertura", "publicacao"
    else:
        return None
    if revisao:
        return etapa, "^pedido de revisao.*" + ("gabarito" if inicial == "gabarito" else "")
    if inicial == "gabarito":
        return etapa, "^divulgacao do gabarito" + (
            " preliminar" if "preliminar" in texto else " definitivo" if re.search("final|definitivo", texto) else "")
    if "preliminar" in texto:
        return etapa, r"^(?!pedido).*preliminar"
    if "final" in texto or "definitiv" in texto:
        return etapa, r"^(?!pedido).*final"
    if re.search(r"resultado|lista", texto):
        return etapa, r"^(?!pedido).*(?:preliminar|final)"
    return etapa, inicial


def calendario(texto, agenda):
    partes = re.split(r" e (?:a |o |da |do )?(?=inscri|pagamento|isencao|prova\b|gabarito)", texto)
    if len(partes) > 1 and all(atividade(p) for p in partes):
        respostas = [calendario(p, agenda) for p in partes]
        if all(r and "\nFontes: " in r for r in respostas):
            textos = [r.partition("\nFontes: ")[0] for r in respostas]
            refs = [f for r in respostas for f in r.partition("\nFontes: ")[2].split(" • ")]
            return "\n".join(dict.fromkeys(textos)) + "\nFontes: " + " • ".join(dict.fromkeys(refs))
    if "aula" in texto:
        return aulas(texto, agenda)
    if re.search(r"matricula|reclassifica", texto):
        notas = [r for r in agenda if "atividade" not in r and "matricula" in normalizar(r["texto"])]
        return notas[0]["texto"] + fontes("B", notas) if notas else None
    eventos = [r for r in agenda if "atividade" in r]
    # Um título completo tem precedência sobre palavras compartilhadas entre etapas.
    linhas = [r for r in eventos if normalizar(r["atividade"]) != "inscricao"
              and texto.endswith(" " + normalizar(r["atividade"]))]
    filtro = atividade(texto)
    if not linhas and not filtro:
        if "resultado" in texto:
            return "Qual resultado você procura? Há datas distintas para provas, isenção e relação de aprovados."
        if not re.search("cronograma|calendario", texto):
            return None
        return "Qual etapa do calendário deseja consultar? Por exemplo, inscrição, isenção, prova ou classificação."
    if linhas:
        tamanho = max(len(normalizar(r["atividade"])) for r in linhas)
        linhas = [r for r in linhas if len(normalizar(r["atividade"])) == tamanho]
    else:
        etapa, evento = filtro
        linhas = [r for r in eventos if normalizar(r["etapa"]).startswith(etapa)
                  and re.search(evento, normalizar(r["atividade"]))]
    prova = re.search(r"\bprovas?\b", texto)
    if re.search(r"historico|enem|analise de desempenho", texto) and not prova:
        linhas = [r for r in linhas if "analise" in normalizar(r["modalidade"])]
    elif prova and not re.search(r"historico|enem|analise de desempenho", texto):
        linhas = [r for r in linhas if "prova" in normalizar(r["modalidade"])]
    if not linhas:
        return "Não localizei essa combinação de etapa e modalidade no calendário. Pode especificar a etapa?"
    return "\n".join(f"- {r['modalidade']} — {r['atividade']}: {r['data']}" for r in linhas) + fontes("B", linhas)


def consultar_tabelas(pergunta, historico=()):
    texto = normalizar(pergunta)
    if re.search(r"\b(requerimento|redija|escreva|calcule|simule|rascunho)\b", texto):
        return None
    anterior = historico[-1]["content"] if historico else ""
    if "previsão de início das aulas?" in anterior and len(texto.split()) <= 6:
        texto = "quando comecam as aulas " + texto
    contexto = "Anexo C (p." in anterior and len(texto.split()) <= 12
    if "Qual resultado você procura?" in anterior and len(texto.split()) <= 6:
        texto = "quando sai o resultado " + texto
    grupo = any(re.search(rf"\b(?:{v})\b", texto) for v in GRUPOS.values())
    prazo = re.search(TEMPO, texto)
    pedido = re.search(ISENCAO, texto) or (contexto and grupo)
    if contexto and prazo and not re.search(r"inscri|prova|matricula|aula|taxa|resultado", texto):
        texto += " isencao"
    requisitos = (re.search(r"inscri|inscrev|integrado|subsequente|graduacao|curso|\bidade\b", texto)
                  and re.search(r"quem pode|requisito|\bidade\b|\banos\b|ensino (medio|fundamental)|escolaridade|posso me inscrever|document|identificacao|\bcpf\b|\brg\b", texto)
                  and not re.search(r"cota|matricula|prova|historico|enem|perdi|corrigir|alterar", texto))
    if not (prazo or pedido or requisitos):
        return consultar_ofertas(pergunta)
    try:
        agenda, grupos, dados = carregar(TABELAS, TABELAS.stat().st_mtime_ns)
        if prazo:
            return calendario(texto, agenda)
        if requisitos and not pedido:
            return inscricao(texto, dados)
        if grupo or re.search(r"document|comprov|quem|direito|elegiv|criterio|requisito|posso|grupos?|preciso", texto):
            return isencao(texto, grupos)
    except (OSError, ValueError, KeyError, TypeError):
        return "Não consegui consultar as tabelas do edital. Confira os anexos B e C."
    return None
