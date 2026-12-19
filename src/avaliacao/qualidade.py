"""Avalia o RAG local sem gravar prompts ou substituir relatórios anteriores."""
import json
import os
import statistics
import re
import time
from pathlib import Path

from src.avaliacao.avaliar_respostas import conferir, PERGUNTAS, FORA_ESCOPO
from src.avaliacao.avaliar_busca import acerta
from src.rag.gerar import responder


def avaliar_item(q, resposta):
    ok, _ = conferir(q, resposta)
    edital = "deve_conter" in q
    # O título da linha na tabela é critério de recuperação. A resposta deve informar a hora.
    if q["id"] == "q12":
        ok = bool(resposta["encontrou"] and re.search(
            r"\b(?:abrem|abertura|abertos|abre)\b[^.;\d]{0,45}0?8(?:h(?:00)?|:00)\b",
            resposta["resposta"], re.I))
    return dict(id=q["id"], edital=edital, correto=ok,
                recuperou=edital and any(acerta(r["texto"], q["deve_conter"])
                                         for r in resposta["recuperados"][:5]),
                sem_fonte=bool(resposta["encontrou"] and not resposta["fontes"]))


def main():
    linhas = []
    os.environ["RETRIEVAL"] = "hibrida"
    for arquivo in (PERGUNTAS, FORA_ESCOPO):
        for q in json.loads(Path(arquivo).read_text(encoding="utf8"))["perguntas"]:
            inicio = time.perf_counter()
            item = avaliar_item(q, responder(q["pergunta"], versao="v3", k=5))
            linhas.append(dict(item, segundos=round(time.perf_counter()-inicio, 3)))
    resumo = dict(modelo=os.getenv("LLM_MODEL"), total=len(linhas),
                  edital=sum(r["edital"] for r in linhas),
                  acertos_top5=sum(r["recuperou"] for r in linhas),
                  corretas=sum(r["correto"] for r in linhas),
                  recusas_corretas=sum(r["correto"] and not r["edital"] for r in linhas),
                  sem_fonte=sum(r["sem_fonte"] for r in linhas),
                  mediana_s=statistics.median(r["segundos"] for r in linhas),
                  revisar=[r["id"] for r in linhas if not r["correto"]])
    print(json.dumps(resumo))
    destino = Path("data/logs/qualidade.json")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(dict(resumo=resumo, itens=linhas), indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
