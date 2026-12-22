"""Cliente de saída. Só executa consultas e gera prévias, nunca confirma."""
import os
import time
from urllib.parse import urlsplit

import httpx
import ollama

from src.agente import Sessao, executar
from app import metricas, rastros
from threading import Thread


def enviar(api, operacao, **dados):
    with metricas.tempo_rede.labels(operacao).time():
        r = api.post("/worker/" + operacao, **dados)
    metricas.bytes_worker.labels(operacao, "envio").inc(len(r.request.content))
    metricas.bytes_worker.labels(operacao, "recepcao").inc(len(r.content))
    r.raise_for_status()
    metricas.contato.set_to_current_time()
    return r


def preparar():
    from src.indice.busca_hibrida import buscar_com_modo
    modelo = os.getenv("LLM_MODEL", "qwen3.5:9b")
    modo = os.getenv("RETRIEVAL", "hibrida")
    cliente = ollama.Client(timeout=120)
    cliente.show(modelo)
    if modo != "bm25":
        cliente.show(os.getenv("EMBEDDING_MODEL", "bge-m3"))
    if not buscar_com_modo("taxa de inscrição", k=1, modo=modo,
                            estrategia=os.getenv("CHUNKING", "titulo")):
        raise RuntimeError("Índice do edital vazio.")
    cliente.chat(model=modelo, messages=[], keep_alive="30m",
                 options={"num_ctx": int(os.getenv("NUM_CTX", "8192"))})
    print("Modelo e índice prontos.", flush=True)


def ciclo(api):
    r = enviar(api, "reservar")
    tarefa = r.json()
    if not tarefa:
        return
    with rastros.etapa("worker", context=rastros.propagador.extract(tarefa)) as span:
        resolver_tarefa(api, tarefa, span)


def resolver_tarefa(api, tarefa, span):
    resultado = {"id": tarefa["id"], "reserva": tarefa["reserva"]}
    try:
        estado = Sessao(historico=tarefa["historico"])
        inicio = time.perf_counter()
        with metricas.tempo_worker.time():
            resposta = executar(tarefa["pergunta"], estado)
        resultado["processamento"] = time.perf_counter() - inicio
        resultado.update(resposta=resposta, historico=estado.historico,
                         passos=estado.passos, pendente=estado.pendente)
    except Exception as erro:
        metricas.erros.labels("execucao").inc()
        print("Erro de processamento:", type(erro).__name__, flush=True)
        span.set_status(rastros.trace.StatusCode.ERROR)
        resultado["erro"] = True
    with rastros.etapa("entrega"):
        enviar(api, "concluir", json=resultado)


def trabalhar(url, token, parar):
    destino = urlsplit(url)
    local = destino.scheme == "http" and destino.hostname in {"localhost", "127.0.0.1"}
    if (not destino.hostname or (not local and destino.scheme != "https") or destino.username
            or destino.password or destino.query or destino.fragment or destino.path not in ("", "/")
            or len(token) < 32):
        raise ValueError("Confira WORKER_URL (origem HTTPS) e WORKER_TOKEN.")
    if os.getenv("TEIA_RASTROS") == "1":
        Thread(target=rastros.encaminhar, args=(url, token, parar), daemon=True).start()
    with httpx.Client(base_url=url, headers={"Authorization": "Bearer " + token},
                      timeout=25, follow_redirects=False) as api:
        while not parar.is_set():
            try:
                ciclo(api)
            except httpx.HTTPError as erro:
                metricas.erros.labels("http").inc()
                print("Fila indisponível:", type(erro).__name__, flush=True)
                parar.wait(5)
