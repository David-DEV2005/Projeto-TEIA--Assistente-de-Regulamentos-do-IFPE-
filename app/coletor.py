"""Publica apenas séries numéricas na pasta montada pelo servidor interno."""
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

import psutil
from prometheus_client import Gauge, generate_latest

from app.metricas import worker

PASTA = Path(__file__).resolve().parents[1] / "observabilidade/runtime/amostras"
SENSORES = {
    "cpu_percent": "Uso de CPU", "ram_bytes": "RAM usada", "ram_percent": "Uso de RAM",
    "disco_livre_bytes": "Espaço livre no volume do projeto",
    "processo_bytes": "Memória residente do worker", "gpu_percent": "Uso da GPU NVIDIA",
    "gpu_temp_celsius": "Temperatura da GPU", "gpu_watts": "Potência da GPU",
    "vram_bytes": "Memória de vídeo usada", "amostra_seconds": "Horário Unix da coleta",
}
medidas = {k: Gauge("teia_pc_" + k, v, registry=worker) for k, v in SENSORES.items()}
rede = Gauge("teia_rede", "Contadores da interface desde a inicialização", ["interface", "contador"],
             registry=worker)
CAMPOS = ("bytes_sent", "bytes_recv", "packets_sent", "packets_recv", "errin", "errout",
          "dropin", "dropout")


def atualizar():
    memoria = psutil.virtual_memory()
    valores = dict(cpu_percent=psutil.cpu_percent(), ram_bytes=memoria.used,
                   ram_percent=memoria.percent, disco_livre_bytes=shutil.disk_usage(PASTA).free,
                   processo_bytes=psutil.Process().memory_info().rss, amostra_seconds=time.time())
    for chave in ("gpu_percent", "gpu_temp_celsius", "gpu_watts", "vram_bytes"):
        valores[chave] = float("nan")
    if shutil.which("nvidia-smi"):
        try:
            saida = subprocess.check_output([
                "nvidia-smi", "-i", "0",
                "--query-gpu=utilization.gpu,temperature.gpu,power.draw,memory.used",
                "--format=csv,noheader,nounits"], text=True, timeout=3,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for k, v in zip(("gpu_percent", "gpu_temp_celsius", "gpu_watts", "vram_bytes"),
                            saida.strip().split(",")):
                if v.strip().replace(".", "", 1).isdigit():
                    valores[k] = float(v) * (1048576 if k == "vram_bytes" else 1)
        except (OSError, subprocess.SubprocessError):
            logging.warning("Falha ao consultar a GPU.")
    for chave, valor in valores.items():
        medidas[chave].set(valor)
    interfaces = psutil.net_io_counters(pernic=True)
    principal = os.getenv("TEIA_INTERFACE", "Ethernet")
    rede.clear()
    for nome, dados in interfaces.items():
        for campo in CAMPOS:
            rede.labels(nome, campo).set(getattr(dados, campo))
    pacote = {"timestamp": int(time.time())}
    if principal in interfaces:
        pacote.update({k: getattr(interfaces[principal], k) for k in CAMPOS})
    for serie in worker.collect():
        for amostra in serie.samples:
            if amostra.name == "teia_worker_bytes_total":
                chave = amostra.labels["operacao"] + "_" + amostra.labels["sentido"]
                pacote[chave] = int(amostra.value)
    for nome, conteudo in (("metrics.txt", generate_latest(worker)),
                           ("rede.json", json.dumps(pacote).encode())):
        destino = PASTA / nome
        temporario = destino.with_suffix(".tmp")
        temporario.write_bytes(conteudo)
        temporario.replace(destino)


def publicar(parar):
    while not parar.is_set():
        try:
            PASTA.mkdir(parents=True, exist_ok=True)
            atualizar()
        except Exception as erro:
            logging.warning("Falha de coleta: %s", type(erro).__name__)
        parar.wait(5)
