"""Consulta exata às ofertas do Anexo A, independente do ranking semântico."""
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from src.indice.busca_hibrida import sem_acento

TABELAS = Path(__file__).resolve().parents[2] / "data/processed/tabelas.json"
FORA = r"\b(requerimento|pedido|inscricoes|inscricao|provas?|matricula|renda|taxa|documentos?|prazo|resultado|isencao|calcule|quando|endereco|telefone|duracao|nota de corte|como|requisitos?)\b"
OFERTA = r"\b(onde|campus|campi|cidades?|unidades?|polos?|ofert\w*|oferec\w*|vagas?|turnos?|tem|ha|disponiveis|cursos|cotas?)\b"
PERIODO = {"noturno": "noite", "matutino": "manha", "vespertino": "tarde"}
NIVEIS = {
    "integrado": "integrado", "subsequente": "subsequente",
    "graduacao": "graduacao", "superior": "graduacao", "superiores": "graduacao", "tecnico": "tecnico",
    "ead": "ead", "distancia": "ead", "presencial": "presencial",
}


def normalizar(texto):
    return " ".join(re.findall(r"[a-z0-9]+", sem_acento(texto.lower())))


def nomes(curso):
    nome = normalizar(curso)
    curto = re.sub(r"^(tecnico|tecnologia|bacharelado|licenciatura) em ", "", nome)
    yield nome
    yield curto
    sigla = "".join(p[0] for p in curto.split() if p not in {"e", "do", "da", "de", "para", "em"})
    if len(sigla) >= 3 and "(" not in curso:
        yield sigla
    if "(" in curso:
        yield normalizar(curso.split("(")[0].split(" em ")[-1])


def localizar(texto, opcoes):
    # O nome mais longo prevalece sobre um curso contido nele.
    if not opcoes:
        return set(), texto
    padrao = r"\b(?:" + "|".join(map(re.escape, sorted(opcoes, key=len, reverse=True))) + r")\b"
    valores = {valor for chave in re.findall(padrao, texto) for valor in opcoes[chave]}
    return valores, re.sub(padrao, "@", texto)


@lru_cache(maxsize=2)
def catalogo(caminho, versao):
    linhas = [r for r in json.loads(caminho.read_text(encoding="utf-8"))["itens"] if r["anexo"] == "A"]
    cursos, locais, grupos = defaultdict(set), defaultdict(set), defaultdict(set)
    if not linhas:
        raise ValueError("Anexo A vazio")
    familias = defaultdict(set)
    for r in linhas:
        if len(r["grupos"]) != 11 or sum(r["grupos"].values()) != r["total_vagas"]:
            raise ValueError("Distribuição de vagas inconsistente")
        for nome in nomes(r["curso"]):
            cursos[nome].add(r["curso"])
        principal = normalizar(r["curso"].split(" em ")[-1]).split()[0]
        familias[principal].add(r["curso"])
        locais[normalizar(r["campus"])].add(r["campus"])
        for grupo in r["grupos"]:
            grupos[normalizar(grupo)].add(grupo)
    for nome, opcoes in familias.items():
        if len(opcoes) > 1:
            cursos.setdefault(nome, opcoes)
    return linhas, cursos, locais, grupos


def modalidade(r):
    titulo = normalizar(r["tabela"])
    if "graduacao" in titulo:
        return "Graduação"
    if "integrado" in titulo:
        return "Integrado"
    return "Subsequente EaD" if "ead" in titulo else "Subsequente presencial"


def consultar_ofertas(pergunta):
    texto = normalizar(pergunta)
    if re.search(FORA, texto) or not re.search(OFERTA, texto):
        return None
    try:
        linhas, cursos, locais, grupos = catalogo(TABELAS, TABELAS.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError, TypeError):
        if re.search(r"\b(cursos?|vagas?|campi|campus|ofert\w*|onde|turnos?)\b", texto):
            return "A tabela de ofertas está indisponível. Consulte o Anexo A do edital."
        return None
    curso, resto = localizar(texto, cursos)
    local, resto = localizar(resto, locais)
    grupo, resto = localizar(resto.replace("ampla concorrencia", "ac"), grupos)
    turno = set(re.findall(r"\b(manha|tarde|noite|integral|noturno|matutino|vespertino)\b", texto))
    turno = {PERIODO.get(t, t) for t in turno}
    nivel = {v for k, v in NIVEIS.items() if re.search(rf"\b{k}s?\b", texto)}
    # Só ampliar a consulta se nenhum filtro solicitado ficou sem identificação.
    complemento = re.search(r"\b(?:cursos?|vagas?) (?:de|para) (\w+)", resto)
    genericos = {"o", "a", "grupo", "grupos", "cada", "todos", "todas", "ensino", "nivel",
                 "cota", "cotas", "turno", "campus", "curso", "cursos", "ingresso", "pessoas"}
    if not curso and complemento and not (nivel or turno) and complemento[1] not in genericos:
        return "Não identifiquei o curso. Informe o nome completo conforme o Anexo A."
    if not local and (re.search(r"\b(?:no|do) campus (?:de )?\w+", resto)
                      or (curso and re.search(r"\bem (?!qual|que |quais|cada|todos|todo|2027|turno|tempo)\w+", resto))):
        return "Não identifiquei o campus. Informe o nome completo conforme o Anexo A."
    if re.search(r"\b(?:lb|li) \w+", resto):
        return "Não identifiquei o código do grupo de vagas no Anexo A."
    if not (curso or local or nivel or grupo or turno):
        if re.search(r"\b(total de vagas|vagas no total|quantas vagas no ifpe)\b", texto):
            return formatar(linhas, set(), resumir=True)
        if re.search(r"\b(cursos|vagas|campi|ofert\w*)\b", texto):
            return "Qual curso, campus ou modalidade você quer consultar no Anexo A?"
        return None
    if not curso and not local and not re.search(r"\b(cursos?|vagas?|campi|turnos?)\b", texto):
        return None

    def corresponde(r):
        tipo = normalizar(r["tabela"])
        if "polo" in texto.split() and r["local"] != "polo":
            return False
        if local and "campus" in texto.split() and "ead" not in nivel and r["local"] != "campus":
            return False
        return (not curso or r["curso"] in curso) and (not local or r["campus"] in local) and (
            not turno or normalizar(r["turno"]).split()[0] in turno
        ) and all(n in tipo or (n == "presencial" and "ead" not in tipo) for n in nivel)

    filtradas = [r for r in linhas if corresponde(r)]
    if not filtradas:
        return "Não encontrei oferta com essa combinação de filtros no Anexo A."
    if not grupo and re.search(r"\b(cotas?|grupos de vagas|distribuicao)\b", texto):
        grupo = set(filtradas[0]["grupos"])
    return formatar(filtradas, grupo)


def formatar(linhas, grupos, resumir=False):
    paginas = sorted({r["pagina"] for r in linhas})
    fontes = " • ".join(f"Anexo A (p. {p})" for p in paginas)
    cursos = {r["curso"] for r in linhas}
    locais = {(r["local"], r["campus"]) for r in linhas}
    tipo = {r["local"] for r in linhas}
    plural = "campi" if tipo == {"campus"} else "polos" if tipo == {"polo"} else "locais"
    unidade = next(iter(tipo)) if len(locais) == 1 else plural
    total = sum(r["total_vagas"] for r in linhas)
    resumo = next(iter(cursos)) if len(cursos) == 1 else f"{len(cursos)} cursos"
    texto = [f"{resumo} — {total} vagas em {len(locais)} {unidade}."]
    if resumir:
        for tabela in dict.fromkeys(r["tabela"] for r in linhas):
            vagas = sum(r["total_vagas"] for r in linhas if r["tabela"] == tabela)
            texto.append(f"- {tabela} — {vagas} vagas")
        return "\n".join(texto) + "\nFontes: " + fontes
    if grupos:
        texto.append("Vagas por grupo no recorte consultado — " + ", ".join(
            f"{g} {sum(r['grupos'][g] for r in linhas)}" for g in sorted(grupos)))
    for r in linhas:
        curso = r["curso"] + ", " if len(cursos) > 1 else ""
        local = ("Polo " if r["local"] == "polo" else "") + r["campus"]
        detalhe = f"- {local} — {curso}{modalidade(r)}, {r['turno']}, {r['total_vagas']} vagas"
        if grupos and len(linhas) > 1:
            detalhe += " (" + ", ".join(f"{g} {r['grupos'][g]}" for g in sorted(grupos)) + ")"
        texto.append(detalhe)
    return "\n".join(texto) + "\nFontes: " + fontes
