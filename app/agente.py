"""Interface local. Cada aba recebe um identificador aleatório de sessão."""
from collections import OrderedDict
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.agente import Sessao, executar, resolver

app = FastAPI()
sessoes = OrderedDict()
trava = Lock()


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
        if p.acao == "perguntar":
            resposta = executar(p.pergunta, estado)
        else:
            if not estado.pendente or p.previa != estado.pendente:
                raise HTTPException(409, "Prévia inválida ou já resolvida.")
            resposta, _ = resolver(estado, p.acao == "confirmar")
        return dict(sessao=chave, resposta=resposta, previa=estado.pendente or "",
                    passos=list(estado.passos))
