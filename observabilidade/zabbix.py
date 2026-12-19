"""Provisiona apenas o host TEIA na instância privada do Compose."""
from pathlib import Path
import time

import httpx
from dotenv import dotenv_values

BASE = Path(__file__).resolve().parent
SENHA = dotenv_values(BASE / ".env")["ZABBIX_PASSWORD"]
ITENS = {
    "bytes_sent": ("Interface · enviados", "B"),
    "bytes_recv": ("Interface · recebidos", "B"),
    "packets_sent": ("Interface · pacotes enviados", ""),
    "packets_recv": ("Interface · pacotes recebidos", ""),
    "errin": ("Interface · erros de entrada", ""),
    "errout": ("Interface · erros de saída", ""),
    "dropin": ("Interface · descartes de entrada", ""),
    "dropout": ("Interface · descartes de saída", ""),
    "reservar_recepcao": ("Worker · corpos recebidos na reserva", "B"),
    "concluir_envio": ("Worker · corpos enviados ao concluir", "B"),
    "concluir_recepcao": ("Worker · confirmação recebida", "B"),
    "timestamp": ("Última coleta do PC", "unixtime"),
    "rx_bps": ("Interface · taxa de entrada", "bps"),
    "tx_bps": ("Interface · taxa de saída", "bps"),
}


def rpc(metodo, parametros, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    resposta = httpx.post("http://127.0.0.1:8081/api_jsonrpc.php", headers=headers,
                          json={"jsonrpc": "2.0", "method": metodo, "params": parametros, "id": 1},
                          timeout=10, trust_env=False)
    obj = resposta.raise_for_status().json()
    if "error" in obj:
        raise RuntimeError(metodo, obj["error"]["data"])
    return obj["result"]


def login():
    def entrar(senha):
        return rpc("user.login", {"username": "Admin", "password": senha})
    try:
        return entrar(SENHA)
    except RuntimeError:
        token = entrar("zabbix")
        rpc("user.update", {"userid": "1", "current_passwd": "zabbix", "passwd": SENHA}, token)
        return entrar(SENHA)


def configurar(token):
    def chamar(metodo, **dados):
        return rpc(metodo, dados, token)
    grupo = chamar("hostgroup.get", filter={"name": ["TEIA"]})
    gid = grupo[0]["groupid"] if grupo else chamar("hostgroup.create", name="TEIA")["groupids"][0]
    host = chamar("host.get", filter={"host": ["teia-worker"]})
    hid = host[0]["hostid"] if host else chamar("host.create", host="teia-worker",
                                              groups=[{"groupid": gid}])["hostids"][0]
    existentes = {i["key_"]: i["itemid"] for i in chamar("item.get", hostids=[hid])}

    def item(chave, **opcoes):
        if chave in existentes:
            chamar("item.update", itemid=existentes[chave], **opcoes)
            return existentes[chave]
        return chamar("item.create", hostid=hid, key_=chave, **opcoes)["itemids"][0]

    mestre = item("teia.rede", name="TEIA · contadores de rede", type=19, value_type=4,
                  url="http://coletor/rede.json", delay="10s", history="1d", status_codes="200")
    for campo, (nome, unidade) in ITENS.items():
        origem = {"rx_bps": "bytes_recv", "tx_bps": "bytes_sent"}.get(campo, campo)
        passos = [(12, "$." + origem)]
        if unidade == "bps":
            passos.extend([(10, ""), (1, "8")])
        item("teia." + campo, name=nome, type=18, master_itemid=mestre,
             value_type=0 if unidade == "bps" else 3,
             units=unidade, history="7d", trends="30d",
             preprocessing=[{"type": tipo, "params": valor, "error_handler": 1,
                             "error_handler_params": ""} for tipo, valor in passos])
    return hid


if __name__ == "__main__":
    for tentativa in range(60):
        try:
            if rpc("apiinfo.version", {}).startswith("7.0."):
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(3)
    token = login()
    try:
        print("Host configurado:", configurar(token), "Itens dependentes:", len(ITENS))
    finally:
        rpc("user.logout", [], token)
