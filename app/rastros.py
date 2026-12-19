"""Spans sem conteúdo do chat. A fila de telemetria é limitada e independente das tarefas."""
import logging
from contextlib import contextmanager
import time
from collections import deque
from threading import Lock

import httpx
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

propagador = TraceContextTextMapPropagator()
pendentes = deque(maxlen=512)
trava = Lock()


class Buffer(SpanProcessor):
    def on_end(self, span):
        with trava:
            pendentes.append(span)


def tracer(servico):
    provider = TracerProvider(resource=Resource({"service.name": servico}))
    provider.add_span_processor(Buffer())
    return provider.get_tracer("teia")


api = tracer("teia-api")
worker = tracer("teia-worker")


@contextmanager
def etapa(nome, origem=worker, **opcoes):
    with origem.start_as_current_span(nome, record_exception=False,
                                      set_status_on_exception=False, **opcoes) as span:
        try:
            yield span
        except Exception:
            span.set_status(trace.StatusCode.ERROR)
            raise


def contexto():
    headers = {}
    propagador.inject(headers)
    return headers.get("traceparent", "")


def navegador(pai, segundos):
    ctx = propagador.extract({"traceparent": pai})
    if trace.get_current_span(ctx).get_span_context().is_valid:
        fim = time.time_ns()
        api.start_span("navegador", context=ctx, start_time=fim-int(segundos*1e9)).end(end_time=fim)


def retirar():
    with trava:
        spans = [pendentes.popleft() for _ in range(min(128, len(pendentes)))]
    return encode_spans(spans).SerializeToString() if spans else b""


def publicar(local, dados):
    if not dados:
        return
    lote = ExportTraceServiceRequest.FromString(dados)
    streams = []
    for recurso in lote.resource_spans:
        nome = next(a.value.string_value for a in recurso.resource.attributes if a.key == "service.name")
        for scope in recurso.scope_spans:
            for span in scope.spans:
                ms = (span.end_time_unix_nano-span.start_time_unix_nano)/1e6
                status = "erro" if span.status.code == 2 else "ok"
                linha = f"trace_id={span.trace_id.hex()} etapa={span.name} duracao_ms={ms:.2f} status={status}"
                streams.append({"stream": {"service_name": nome, "status": status},
                                "values": [[str(span.end_time_unix_nano), linha]]})
    for url, corpo in [
        ("http://127.0.0.1:4318/v1/traces", dict(content=dados, headers={"Content-Type": "application/x-protobuf"})),
        ("http://127.0.0.1:3100/loki/api/v1/push", dict(json={"streams": streams})),
    ]:
        try:
            local.post(url, **corpo).raise_for_status()
        except httpx.HTTPError:
            logging.warning("Destino de telemetria indisponível: %s", url)


def encaminhar(url, token, parar):
    # Clientes separados evitam encaminhar a autorização do worker ao Loki ou Tempo.
    with httpx.Client(timeout=3, trust_env=False) as local, httpx.Client(
            base_url=url, headers={"Authorization": "Bearer "+token}, timeout=5) as remoto:
        while not parar.wait(5):
            try:
                publicar(local, retirar())
                r = remoto.post("/worker/rastros").raise_for_status()
                publicar(local, r.content)
            except Exception as exc:
                logging.warning("Coleta de rastros interrompida neste ciclo: %s", type(exc).__name__)
