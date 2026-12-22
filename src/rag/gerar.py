"""Etapas 3.1 a 3.4: pergunta -> busca -> prompt -> resposta validada + fontes.

Uso:
  python src/rag/gerar.py "pergunta" [prova|historico|-] [v1|v2|v3]
No codigo:
  from src.rag.gerar import responder
"""
import os
import re
from decimal import Decimal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402
from app.rastros import etapa  # noqa: E402

from src.indice.busca_hibrida import buscar_com_modo  # noqa: E402
from src.rag.llm import gerar  # noqa: E402
from src.rag.saida import validar  # noqa: E402

load_dotenv()
PROMPTS = Path(__file__).parent / "prompts"
TENTATIVAS = 3
LEMBRETE = (
    "Sua resposta não era um JSON válido no formato pedido. Responda de novo, somente com o JSON: "
    '{"encontrou": true, "resposta": "...", "trechos_usados": [1]}'
)


def rotulo_fonte(meta):
    """Texto de citacao montado a partir dos metadados (nunca pelo LLM)."""
    pi, pf = meta["pagina_inicio"], meta["pagina_fim"]
    pagina = f"p. {pi}" if pi == pf else f"pp. {pi}-{pf}"
    return f"{meta.get('caminho') or meta['tipo']} ({pagina})"


def montar_contexto(resultados):
    return "\n\n".join(
        f"[{n}] Fonte: {rotulo_fonte(r['meta'])}\n{r['texto']}" for n, r in enumerate(resultados, 1)
    )


@etapa("ollama.resposta")
def gerar_validado(prompt, n_trechos):
    """Chama o LLM em modo JSON e valida; tenta de novo se a saida for invalida."""
    mensagens = [{"role": "user", "content": prompt}]
    erro = ""
    for tentativa in range(1, TENTATIVAS + 1):
        bruto = gerar(mensagens, json_mode=True)
        try:
            return validar(bruto, n_trechos), tentativa, ""
        except Exception as e:                       # JSON quebrado ou campos errados
            erro = f"{type(e).__name__}: {str(e)[:160]}"
            mensagens += [{"role": "assistant", "content": bruto}, {"role": "user", "content": LEMBRETE}]
    return None, TENTATIVAS, erro


def valores(texto):
    return {Decimal(v.replace(".", "").replace(",", ".")) for v in
            re.findall(r"R\$\s*(\d+(?:\.\d{3})*(?:,\d{1,2})?)", texto)}


def conferir_resposta(r, resultados, pergunta):
    """Confere o suporte das citações antes de publicar uma resposta afirmativa."""
    if not r.encontrou:
        return
    textos = [" ".join(resultados[n - 1]["texto"].split()) for n in r.trechos_usados]
    if not textos or not valores(r.resposta) <= valores(" ".join(textos)):
        r.encontrou = False
        r.resposta = "Não consegui confirmar essa informação nos trechos citados."
        return
    # Preservar a redação da condição do CadÚnico quando a resposta tratar desse grupo.
    geral = (re.search(r"isen[çc][ãa]o", pergunta, re.I)
             and re.search(r"document|comprovan", pergunta, re.I)
             and not re.search(r"PROEJA|PROIFPE|Mulheres Mil|campo|ind[íi]gen|quilomb|50|Partiu", pergunta, re.I))
    if geral or re.search(r"\b(?:NIS|Cad[ÚU]nico|Cadastro Único)\b", r.resposta, re.I):
        for texto in textos:
            regra = re.search(r"Ao acessar a Área da Pessoa Candidata,[^.]*CPF[^.]*\. O NIS poderá [^.]+\.", texto)
            if regra:
                if geral:
                    r.resposta = (
                        "Os documentos para isenção variam conforme o grupo do Anexo C.\n\n"
                        "Para famílias de baixa renda inscritas no CadÚnico, vale a seguinte regra.\n"
                        + regra.group() +
                        "\n\nSe você faz parte de outro grupo, qual é ele? Assim posso consultar "
                        "os documentos específicos para o seu caso."
                    )
                    break
                linhas = [linha for linha in r.resposta.splitlines()
                          if not re.search(r"\bNIS\b", linha, re.I)]
                linhas.append("\nCadÚnico — " + regra.group())
                r.resposta = "\n".join(linhas).strip()
                break


def responder(pergunta, selecao=None, versao=None, k=None):
    versao = versao or os.getenv("PROMPT_VERSION", "v3")
    k = k or int(os.getenv("TOP_K", "5"))
    estrategia = os.getenv("CHUNKING", "titulo")
    modo = os.getenv("RETRIEVAL", "hibrida")

    t0 = time.time()
    with etapa("busca"):
        resultados = buscar_com_modo(pergunta, k, estrategia, selecao, modo)
    t_busca = time.time() - t0

    modelo_prompt = (PROMPTS / f"{versao}.txt").read_text(encoding="utf-8")
    prompt = modelo_prompt.replace("{contexto}", montar_contexto(resultados)).replace("{pergunta}", pergunta)

    t1 = time.time()
    saida = {"pergunta": pergunta, "versao": versao, "tentativas": 1, "erro": "", "prompt": prompt}
    if versao == "v1":
        saida.update(encontrou=None, resposta=gerar([{"role": "user", "content": prompt}]).strip())
        usados = list(range(1, len(resultados) + 1))
    else:
        r, tentativas, erro = gerar_validado(prompt, len(resultados))
        saida.update(tentativas=tentativas, erro=erro)
        if r is None:
            saida.update(encontrou=False, resposta="Não consegui montar uma resposta válida. Tente reformular a pergunta.")
            usados = []
        else:
            conferir_resposta(r, resultados, pergunta)
            saida.update(encontrou=r.encontrou, resposta=r.resposta.strip())
            usados = r.trechos_usados if r.encontrou else []
    t_llm = time.time() - t1

    vistos, fontes = set(), []
    for n in usados:
        r = resultados[n - 1]
        rotulo = rotulo_fonte(r["meta"])
        if rotulo not in vistos:                     # evita citar duas vezes o mesmo item
            vistos.add(rotulo)
            fontes.append({"id": r["id"], "rotulo": rotulo})
    saida.update(
        fontes=fontes,
        recuperados=[{"id": r["id"], "rotulo": rotulo_fonte(r["meta"]), "texto": r["texto"]} for r in resultados],
        tempos={"busca": round(t_busca, 1), "llm": round(t_llm, 1)},
    )
    return saida


def main():
    if len(sys.argv) < 2:
        sys.exit('Uso: python src/rag/gerar.py "pergunta" [prova|historico|-] [v1|v2|v3]')
    selecao = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "-" else None
    versao = sys.argv[3] if len(sys.argv) > 3 else None
    s = responder(sys.argv[1], selecao, versao)
    print(f"\nPERGUNTA: {s['pergunta']}  [prompt {s['versao']}]\n")
    print(s["resposta"])
    if s["fontes"]:
        print("\nFontes:")
        for f in s["fontes"]:
            print(f"  - {f['rotulo']}")
    print(f"\n(busca {s['tempos']['busca']}s | LLM {s['tempos']['llm']}s | tentativas: {s['tentativas']}"
          + (f" | erro: {s['erro']}" if s["erro"] else "")
          + ")")


if __name__ == "__main__":
    main()
