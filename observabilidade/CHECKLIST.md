# Checklist de observabilidade do TEIA

## 1. Levantamento
- [x] Mapear navegador → FastAPI → fila → worker → Ollama e ChromaDB → fila → navegador.
- [x] Identificar o PC Windows, 32 GB de RAM, GPU NVIDIA, Docker Desktop e as portas disponíveis.
- [x] Separar contadores de interface, corpos HTTP e tempos da aplicação. Não capturar conteúdo, cookies ou tokens.

## 2. Instalação
- [x] Instalar prometheus-client e psutil no ambiente Python 3.14.
- [x] Obter as imagens e validar Docker Compose.

## 3. Implementação
- [x] Instrumentar a API, a fila, o navegador e o worker.
- [x] Coletar CPU, RAM, disco, GPU e interfaces do PC.
- [x] Provisionar Prometheus, painel Grafana, Zabbix e banco separado.

## 4. Testes
- [x] Executar testes automatizados e consultas com a IA real.
- [x] Confirmar amostras no Prometheus e histórico no Zabbix.
- [x] Conferir o painel e validar que os endpoints internos não estão públicos.

## 5. Entrega
- [x] Revisar a seleção dos arquivos, criar commits separados e verificar o push.
- [x] Confirmar versão implantada no Render e repetir a verificação remota.

## Operação no PC do worker

1. Instale o Docker Desktop com contêineres Linux e as dependências de `requirements.txt` na venv `.venv/hibrida`. Configure o worker conforme o README. Confira o destino em `prometheus.yml` antes de iniciar. O script usa a senha de `.demo/acesso.txt` na primeira execução. Se ela mudar, atualize `observabilidade/runtime/api-pass` sem quebra de linha.
2. Execute `observabilidade\iniciar.cmd` e depois `observabilidade\worker-monitorado.cmd` para incluir os rastros. Para outra placa, defina `TEIA_INTERFACE` antes de iniciar o worker. O padrão do Zabbix é Ethernet. O Prometheus recebe todas as interfaces.
3. Abra [Grafana](http://127.0.0.1:3000/d/teia) como `admin` e [Zabbix](http://127.0.0.1:8081) como `Admin`. As senhas GRAFANA_PASSWORD e ZABBIX_PASSWORD ficam em `observabilidade/.env`. Preserve esse arquivo junto com os volumes e mantenha os segredos privados.
4. Envie uma pergunta pelo chat. Aguarde até 90 segundos e rode `.venv\hibrida\Scripts\python.exe observabilidade\verificar.py` na raiz. Em [Prometheus](http://127.0.0.1:9090/targets), confira os dois alvos. No Zabbix, filtre Monitoring → Latest data por `teia-worker`. Confira a última coleta do PC porque o servidor interno pode continuar servindo a última amostra após a parada do worker.
5. Execute `observabilidade\encerrar.cmd` e `encerrar-worker.cmd` ao terminar. As consultas periódicas podem manter o Render ativo e consumir horas do plano. Os volumes preservam o histórico.

## Como analisar uma pergunta

No navegador, abra Rede nas ferramentas do desenvolvedor e consulte o cabeçalho `Server-Timing` da resposta do chat. Compare a espera na fila, o processamento e o restante do ciclo com a duração total. O restante inclui serialização e comunicação. A medição do navegador termina na leitura do JSON. Os histogramas agregam várias perguntas.

O worker mede corpos HTTP na reserva e conclusão. A API usa Content-Length quando disponível. Esses totais excluem cabeçalhos e custos de TCP e TLS. A interface inclui outros aplicativos. Compare as taxas de entrada e saída com o intervalo da pergunta. Erros e descartes locais não medem perdas em todos os roteadores. O PC coleta sensores a cada 5 segundos, o Zabbix consulta a cada 10 segundos e o Prometheus consulta a API a cada 30 segundos.

Hardware é medido no PC. O navegador e o worker têm conexões HTTPS separadas com o Render. Não há captura de conteúdo, rastreamento de pacotes salto a salto ou acesso aos sensores do notebook remoto.
