"""Consultas de oferta que exigem todas as linhas de um curso, sem corte por top-k."""
import json
import re
from pathlib import Path

from src.indice.busca_hibrida import sem_acento

TABELAS = Path(__file__).resolve().parents[2] / "data/processed/tabelas.json"
ADS = "Tecnologia em Análise e Desenvolvimento de Sistemas"


def curso_consultado(pergunta):
    texto = " ".join(sem_acento(pergunta.lower()).split())
    if not re.search(r"\b(ads|analise e desenvolvimento de sistemas)\b", texto):
        return None
    if re.search(r"\b(requerimento|pedido|inscricao|prova|matricula|cotas?|renda|taxa|documentos?)\b", texto):
        return None
    if re.search(r"\b(onde|campus|campi|cidades?|unidades?|ofertad[oa]s?)\b", texto):
        return ADS
    return None


def listar_ofertas(curso):
    itens = json.loads(TABELAS.read_text(encoding="utf-8"))["itens"]
    linhas = [r for r in itens if r.get("anexo") == "A" and r.get("curso") == curso]
    if not linhas:
        return "Não localizei as ofertas desse curso no Anexo A."
    paginas = sorted({r["pagina"] for r in linhas})
    fontes = " • ".join(f"Anexo A (p. {p})" for p in paginas)
    vagas = sum(r["total_vagas"] for r in linhas)
    campi = len({r["campus"] for r in linhas})
    locais = "1 campus" if campi == 1 else f"{campi} campi"
    detalhes = "\n".join(f"- {r['campus']} — {r['turno']}, {r['total_vagas']} vagas" for r in linhas)
    return (f"{curso} tem {vagas} vagas em {locais} no IFPE 2027.1.\n\n"
            f"{detalhes}\nFontes: {fontes}")
