"""Interface local. Cada aba recebe um identificador aleatório de sessão."""
import base64
import json
import os
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app import fila
from src.agente import Sessao, executar, resolver

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
REMOTO = os.getenv("MODO_FILA") == "1"
if REMOTO:
    if len(os.getenv("WORKER_TOKEN", "")) < 32 or len(os.getenv("DEMO_PASSWORD", "")) < 16:
        raise RuntimeError("Configure WORKER_TOKEN e DEMO_PASSWORD para a API com fila.")
    app.include_router(fila.rotas)
sessoes = OrderedDict()
trava = Lock()
LOG = Path(__file__).resolve().parents[1] / "data/logs/trajetorias.jsonl"


@app.middleware("http")
async def proteger(request, call_next):
    senha = os.getenv("DEMO_PASSWORD")
    if senha and request.url.path not in ("/live", "/worker/reservar", "/worker/concluir"):
        esperado = b"Basic " + base64.b64encode(f"demo:{senha}".encode())
        if not compare_digest(request.headers.get("Authorization", "").encode(), esperado):
            return JSONResponse({"detail": "Acesso restrito."}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="Chat IFPE"'})
    resposta = await call_next(request)
    resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["X-Frame-Options"] = "DENY"
    return resposta


def registrar(acao, passos):
    registro = dict(data=datetime.now(timezone.utc).isoformat(), acao=acao,
                    total=len(passos), passos=passos)
    with trava:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(registro, ensure_ascii=False) + "\n")


@app.get("/live")
def vivo():
    """Sonda do Render. A API deve iniciar mesmo antes de ligar o worker."""
    return {"status": "ok"}


@app.get("/health")
def saude():
    if REMOTO:
        if fila.ativo():
            return {"status": "ok", "busca": "worker"}
        return JSONResponse({"status": "worker offline"}, status_code=503)
    import ollama
    try:
        modelos = {m.model.removesuffix(":latest") for m in ollama.Client(timeout=4).list().models}
        if os.getenv("LLM_MODEL", "llama3.2").removesuffix(":latest") not in modelos:
            raise RuntimeError
        modo = os.getenv("RETRIEVAL", "hibrida")
        estrategia = os.getenv("CHUNKING", "titulo")
        if modo != "vetorial":
            from src.indice.busca_hibrida import indice_bm25
            if not indice_bm25(estrategia)[1]:
                raise RuntimeError
        if modo != "bm25":
            import chromadb
            from src.indice.busca import DB
            modelo = os.getenv("EMBEDDING_MODEL", "bge-m3")
            colecao = chromadb.PersistentClient(path=DB).get_collection(f"edital_{estrategia}")
            if (modelo.removesuffix(":latest") not in modelos or not colecao.count()
                    or colecao.metadata["modelo_embedding"] != modelo):
                raise RuntimeError
    except Exception:
        return JSONResponse({"status": "indisponível"}, status_code=503)
    return {"status": "ok", "busca": modo}


class Pedido(BaseModel):
    acao: Literal["perguntar", "confirmar", "cancelar", "limpar"]
    sessao: str = Field(default="", max_length=64)
    pergunta: str = Field(default="", max_length=1000)
    previa: str = Field(default="", max_length=1600)


@app.get("/")
def inicio():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/agente")
def atender(p: Pedido):
    with trava:
        chave = p.sessao
        if chave and chave not in sessoes:
            raise HTTPException(409, "Sessão expirada. Recarregue a página.")
        if p.acao == "limpar":
            sessoes.pop(chave, None)
            return {}
        if not chave:
            if p.acao != "perguntar":
                raise HTTPException(409, "Sessão ausente.")
            chave = token_urlsafe()
            if len(sessoes) >= 100:
                sessoes.popitem(last=False)
            sessoes[chave] = (Sessao(), Lock())
        estado, bloqueio = sessoes[chave]
        sessoes.move_to_end(chave)
    with bloqueio:
        download = None
        if p.acao == "perguntar":
            resposta = (fila.processar if REMOTO else executar)(p.pergunta, estado)
        else:
            if not estado.pendente or p.previa != estado.pendente:
                raise HTTPException(409, "Prévia inválida ou já resolvida.")
            resposta, salvo = resolver(estado, p.acao == "confirmar")
            if salvo:
                download = p.previa
                resposta = "Requerimento salvo. Você já pode baixar o arquivo. Nada foi enviado à comissão."
        registrar(p.acao, estado.passos)
        fontes = []
        if p.acao == "perguntar":
            for passo in estado.passos:
                if isinstance(passo.get("decisao"), dict) and passo["decisao"].get("acao") == "buscar_regulamento":
                    _, _, referencias = passo["resultado"].partition("\nFontes: ")
                    if referencias:
                        fontes.extend(referencias.split(" • "))
        return dict(sessao=chave, resposta=resposta.partition("\n\nConsultas realizadas\n")[0],
                    previa=estado.pendente or "", fontes=list(dict.fromkeys(fontes)), download=download)
