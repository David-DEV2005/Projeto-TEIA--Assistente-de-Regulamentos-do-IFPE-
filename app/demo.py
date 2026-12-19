"""Supervisão da demonstração. Execute a partir da raiz do repositório."""
import argparse
import ctypes
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, Thread

import httpx
import uvicorn
from dotenv import load_dotenv

load_dotenv()
PASTA = Path(".demo")
LOCAL = "http://127.0.0.1:7861"


def iniciar(modo, emails):
    filhos = []
    parar = Event()
    servidor = None
    pasta = PASTA
    pasta.mkdir(exist_ok=True)
    sinal = pasta / "parar"
    trava = (pasta / "ativo").open("a")
    import msvcrt
    msvcrt.locking(trava.fileno(), msvcrt.LK_NBLCK, 1)
    sinal.unlink(missing_ok=True)

    def abrir(*cmd):
        with (pasta / (Path(cmd[0]).stem + ".log")).open("w", encoding="utf8") as log:
            p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        filhos.append(p)

    def verificar():
        if sinal.exists():
            raise KeyboardInterrupt
        if any(p.poll() is not None for p in filhos) or (servidor and servidor.should_exit):
            raise RuntimeError("Serviço encerrado. Confira os logs em .demo/.")

    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        os.environ["ANONYMIZED_TELEMETRY"] = "False"
        if modo != "api":
            os.environ["OLLAMA_HOST"] = "http://127.0.0.1:11434"
            iniciado = False
            limite = time.monotonic() + 90
            while time.monotonic() < limite:
                verificar()
                try:
                    httpx.get("http://127.0.0.1:11434/api/tags", timeout=5).raise_for_status()
                    break
                except httpx.ConnectError:
                    if not iniciado:
                        abrir("ollama", "serve")
                        iniciado = True
                except httpx.TimeoutException:
                    # O servidor pode aceitar a conexão antes de concluir a inicialização.
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Ollama indisponível após 90 segundos.")
            from app.worker import preparar, trabalhar
            preparar()
            if modo == "worker":
                from app.coletor import publicar
                Thread(target=publicar, args=(parar,), daemon=True).start()
                print("Aguardando tarefas. Nenhuma porta pública no PC.", flush=True)
                worker = Thread(target=trabalhar, args=(os.environ["WORKER_URL"],
                                os.environ["WORKER_TOKEN"], parar), daemon=True)
                worker.start()
                while worker.is_alive():
                    verificar()
                    time.sleep(1)
                raise RuntimeError("Worker encerrado.")
        os.environ["MODO_FILA"] = "1" if modo != "chat" else "0"
        if modo in ("ensaio", "local"):
            os.environ["WORKER_TOKEN"] = token_urlsafe(32)
        if modo != "chat":
            emails = ""
        if emails:
            if modo != "chat" or not all(re.fullmatch(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", e)
                                         for e in emails.split(",")):
                raise ValueError("Use -Emails somente no modo chat, separados por vírgula.")
            os.environ.pop("DEMO_PASSWORD", None)
        else:
            os.environ["DEMO_PASSWORD"] = os.getenv("DEMO_PASSWORD") or token_urlsafe(24)
            if len(os.environ["DEMO_PASSWORD"]) < 16:
                raise ValueError("Use uma senha de pelo menos 16 caracteres.")
        from app.agente import app
        servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=7861, access_log=False))
        thread = Thread(target=servidor.run, daemon=True)
        thread.start()
        for _ in range(100):
            if servidor.started:
                break
            if not thread.is_alive():
                raise RuntimeError("A porta 7861 está ocupada.")
            time.sleep(.1)
        else:
            raise RuntimeError("Falha ao iniciar a API.")
        auth = None if emails else ("demo", os.environ["DEMO_PASSWORD"])
        with httpx.Client(auth=auth, timeout=20) as cliente:
            cliente.get(LOCAL + "/").raise_for_status()
            if modo == "chat":
                cliente.get(LOCAL + "/health").raise_for_status()
        if modo == "local":
            print("URL:", LOCAL, flush=True)
            print("Usuário: demo | Senha:", auth[1], flush=True)
            Thread(target=trabalhar, args=(LOCAL, os.environ["WORKER_TOKEN"], parar),
                   daemon=True).start()
            while not parar.wait(1):
                verificar()
            return
        exe = Path(".venv/cloudflared.exe")
        cf = str(exe) if exe.exists() else shutil.which("cloudflared")
        if not cf:
            raise RuntimeError("Instale cloudflared ou coloque o executável em .venv/.")
        args = ["--allowed-mail", emails] if emails else []
        abrir(cf, "tunnel", "--no-autoupdate", "--url", LOCAL, *args)
        for _ in range(60):
            time.sleep(1)
            verificar()
            log = (pasta / "cloudflared.log").read_text(encoding="utf8", errors="replace")
            url = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", log)
            if url and "Registered tunnel connection" in log:
                break
        else:
            raise RuntimeError("Túnel indisponível. Confira .demo/cloudflared.log.")
        remoto = url.group()
        # Evita que uma consulta imediata armazene NXDOMAIN no cache local.
        time.sleep(12)
        with httpx.Client(timeout=12, follow_redirects=False) as cliente:
            for _ in range(55):
                verificar()
                try:
                    r = cliente.get(remoto + "/")
                    if emails and "Chat do candidato" in r.text:
                        raise RuntimeError("A proteção por e-mail não foi aplicada.")
                    if emails and r.status_code in (200, 302, 303, 307, 401, 403):
                        break
                    if not emails and r.status_code == 401:
                        cliente.get(remoto + "/", auth=auth).raise_for_status()
                        break
                except httpx.RequestError:
                    pass
                time.sleep(2)
            else:
                raise RuntimeError("Não foi possível verificar a proteção do túnel.")
        print("URL:", remoto, flush=True)
        if auth:
            print("Usuário: demo | Senha:", auth[1], flush=True)
        if modo == "ensaio":
            # O worker usa a URL pública, inclusive quando ambos estão na mesma máquina.
            Thread(target=trabalhar, args=(remoto, os.environ["WORKER_TOKEN"], parar),
                   daemon=True).start()
        while not parar.wait(1):
            verificar()
    except KeyboardInterrupt:
        pass
    finally:
        parar.set()
        if servidor:
            servidor.should_exit = True
        for filho in reversed(filhos):
            if filho.poll() is None:
                filho.terminate()
                filho.wait(timeout=10)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        trava.close()
        sinal.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("modo", choices=["chat", "worker", "api", "ensaio", "local"])
    parser.add_argument("--emails", default=os.getenv("DEMO_EMAILS", ""))
    args = parser.parse_args()
    iniciar(args.modo, args.emails)
