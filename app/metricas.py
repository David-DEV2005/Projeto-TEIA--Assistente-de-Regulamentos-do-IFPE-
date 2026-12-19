"""Métricas agregadas. Nunca usar valores de sessão, texto ou IDs como rótulos."""
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

api = CollectorRegistry()
worker = CollectorRegistry()
FAIXAS = (.01, .05, .1, .25, .5, 1, 2, 5, 10, 20, 40, 60, 85, 120)
pedidos = Counter("teia_http", "Respostas da API", ["rota", "status"], registry=api)
duracao = Histogram("teia_http_seconds", "Tempo do servidor", ["rota"], buckets=FAIXAS, registry=api)
corpos = Counter("teia_http_bytes", "Bytes HTTP sem cabeçalhos", ["rota", "sentido"], registry=api)
espera = Histogram("teia_fila_seconds", "Entrada até reserva", buckets=FAIXAS, registry=api)
transporte = Histogram("teia_transporte_seconds", "Ciclo de reserva menos processamento, inclui serialização",
                        buckets=FAIXAS, registry=api)
navegador = Histogram("teia_navegador_seconds", "Envio até leitura do JSON no navegador",
                      buckets=FAIXAS, registry=api)
pendentes = Gauge("teia_pendentes", "Tarefas ainda sem resultado", registry=api)
online = Gauge("teia_worker_online", "Contato recente com o worker", registry=api)
tempo_worker = Histogram("teia_processamento_seconds", "Execução local do agente",
                          buckets=FAIXAS, registry=worker)
erros = Counter("teia_worker_erros", "Falhas do worker", ["etapa"], registry=worker)
bytes_worker = Counter("teia_worker_bytes", "Bytes dos corpos HTTP vistos pelo worker",
                       ["operacao", "sentido"], registry=worker)
tempo_rede = Histogram("teia_worker_http_seconds", "Ida e volta HTTP, incluindo espera na reserva",
                        ["operacao"], buckets=FAIXAS, registry=worker)
contato = Gauge("teia_worker_contato_seconds", "Último sucesso HTTP em tempo Unix", registry=worker)
