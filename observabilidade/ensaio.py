"""Ensaio local com processos separados e credenciais descartáveis. Execute na raiz."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import httpx

URL = "http://127.0.0.1:17861"
K6 = "grafana/k6@sha256:2072ea9eafa596532d9aee0cc0e0a50cfb0e7fb703981a46179af5f4f22c5ea4"


def main():
    senha = secrets.token_urlsafe(24)
    env = dict(os.environ, MODO_FILA="1", WORKER_TOKEN=secrets.token_urlsafe(),
               DEMO_PASSWORD=senha, TEIA_RASTROS="1", OLLAMA_HOST="http://127.0.0.1:11434",
               ANONYMIZED_TELEMETRY="False", PYTHONUTF8="1")
    filhos = []
    def executar(*args):
        filhos.append(subprocess.Popen([sys.executable, *args], env=env))

    try:
        executar("-m", "uvicorn", "app.agente:app", "--port", "17861", "--no-access-log")
        executar("-c", "import os, threading; from app.worker import preparar, trabalhar; "
                 "preparar(); trabalhar('http://127.0.0.1:17861', os.environ['WORKER_TOKEN'], threading.Event())")
        with httpx.Client(base_url=URL, auth=("demo", senha), trust_env=False) as api:
            for _ in range(100):
                if any(p.poll() is not None for p in filhos):
                    raise RuntimeError("Processo encerrado durante a preparação")
                try:
                    if api.get("/health").status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(1)
            else:
                raise TimeoutError("Worker indisponível")
        env.update(TESTAR_DEMO_URL=URL, TESTAR_DEMO_SENHA=senha, TESTAR_CHROMA="1")
        env.pop("MODO_FILA")
        env.pop("DEMO_PASSWORD")
        env.pop("WORKER_TOKEN")
        subprocess.run([sys.executable, "-m", "pytest", "-q"], env=env, check=True)
        carga = Path(__file__).with_name("carga.js").resolve()
        subprocess.run(["docker", "run", "--rm", "-e", "SENHA_TESTE",
                        "-v", f"{carga}:/carga.js:ro", K6, "run", "--quiet", "--no-usage-report",
                        "/carga.js"], env=dict(os.environ, SENHA_TESTE=senha), check=True)
        time.sleep(7)
    finally:
        for p in filhos:
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=15)


if __name__ == "__main__":
    main()
