"""Fila de demonstração para uma instância de API e um worker."""
import os
import time
from secrets import compare_digest, token_urlsafe
from threading import Condition

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import Response
from app import metricas, rastros

rotas = APIRouter(prefix="/worker")
condicao = Condition()
tarefas = {}
ultimo_contato = 0.0


def autenticar(authorization):
    segredo = os.getenv("WORKER_TOKEN", "")
    if len(segredo) < 32 or not compare_digest(authorization.encode(), f"Bearer {segredo}".encode()):
        raise HTTPException(401, "Acesso negado.")


@rotas.post("/rastros")
def coletar(authorization: str = Header("")):
    autenticar(authorization)
    return Response(rastros.retirar(), media_type="application/x-protobuf")


def ativo():
    return bool(ultimo_contato and time.monotonic() - ultimo_contato < 45)


def processar(pergunta, estado, tempos=None):
    with condicao:
        if not ativo():
            raise HTTPException(503, "O computador de processamento está offline.")
        if len(tarefas) >= 4:
            raise HTTPException(429, "Fila cheia. Aguarde alguns segundos.")
        chave = token_urlsafe()
        tarefa = {"pergunta": pergunta, "historico": estado.historico, "inicio": time.monotonic()}
        tarefa["pai"] = rastros.contexto()
        tarefas[chave] = tarefa
        condicao.notify_all()
        try:
            if not condicao.wait_for(lambda: "resultado" in tarefa, timeout=85):
                raise HTTPException(504, "Tempo de processamento excedido. Tente novamente.")
            resultado = tarefa["resultado"]
            if resultado.erro:
                raise HTTPException(503, "Falha no processamento da pergunta.")
            estado.historico = resultado.historico
            estado.passos = resultado.passos
            estado.pendente = resultado.pendente
            if tempos is not None:
                tempos["fila"] = tarefa["espera"]
                tempos["ciclo"] = tarefa["ciclo"]
                if resultado.processamento is not None:
                    tempos["worker"] = resultado.processamento
            return resultado.resposta
        finally:
            tarefas.pop(chave, None)


@rotas.post("/reservar")
def reservar(authorization: str = Header("")):
    global ultimo_contato
    autenticar(authorization)
    with condicao:
        ultimo_contato = time.monotonic()
        condicao.wait_for(lambda: any("reserva" not in t for t in tarefas.values()), timeout=10)
        for chave, t in tarefas.items():
            if "reserva" not in t:
                t["reserva"] = token_urlsafe()
                t["reservado"] = time.monotonic()
                t["espera"] = t["reservado"] - t.pop("inicio")
                metricas.espera.observe(t["espera"])
                fim = time.time_ns()
                rastros.api.start_span("fila", context=rastros.propagador.extract({"traceparent": t["pai"]}),
                                       start_time=fim-int(t["espera"]*1e9)).end(end_time=fim)
                return {"id": chave, "reserva": t["reserva"], "pergunta": t["pergunta"],
                        "historico": t["historico"], "traceparent": t["pai"]}
    return {}


class Resultado(BaseModel):
    id: str
    reserva: str
    resposta: str = ""
    historico: list[dict] = Field(default_factory=list, max_length=8)
    passos: list[dict] = Field(default_factory=list, max_length=6)
    pendente: str | None = Field(default=None, max_length=1600)
    erro: bool = False
    processamento: float | None = Field(default=None, ge=0, le=3600)


@rotas.post("/concluir")
def concluir(r: Resultado, authorization: str = Header("")):
    global ultimo_contato
    autenticar(authorization)
    with condicao:
        ultimo_contato = time.monotonic()
        t = tarefas.get(r.id)
        if not t or t.get("reserva") != r.reserva or "resultado" in t:
            raise HTTPException(409, "Reserva expirada.")
        t["ciclo"] = time.monotonic() - t["reservado"]
        if r.processamento is not None and t["ciclo"] >= r.processamento:
            metricas.transporte.observe(t["ciclo"] - r.processamento)
        t["resultado"] = r
        condicao.notify_all()
    return {"ok": True}
