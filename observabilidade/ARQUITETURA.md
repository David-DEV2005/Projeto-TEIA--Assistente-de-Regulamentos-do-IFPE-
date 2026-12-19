# Operação e diagnóstico do chat

## Caminho de uma pergunta

```mermaid
flowchart LR
  N[Navegador] <-->|HTTPS| A[FastAPI no Render]
  A <--> F[Fila em memória]
  W[Worker no PC] -->|Reserva e conclusão via HTTPS| F
  W --> B[BM25 e ChromaDB]
  W --> O[Ollama]
  W -->|Busca lotes autenticados| A
  W -->|OTLP| T[Tempo]
  W -->|Eventos por etapa| L[Loki]
  P[Prometheus] -->|Métricas| A
  P --> C[Coletor do PC]
  Z[Zabbix] --> C
  G[Grafana] --> P
  G --> T
  G --> L
```

A API mantém uma fila em memória. Use uma instância e um processo Uvicorn. Reiniciar a API descarta tarefas, sessões e rastros ainda não retirados. Para publicar esta versão após a demonstração anterior, implante a master no serviço existente antes de ativar o worker monitorado. O pacote da API usa `requirements-agente.txt`. O PC usa `requirements.txt`.

## Como investigar uma resposta lenta

1. Siga o [checklist](CHECKLIST.md). O atalho monitorado define `TEIA_RASTROS=1` apenas para o processo iniciado. O atalho normal continua disponível para demonstrações sem exportação.
2. Faça uma pergunta sobre o edital. Em [Grafana](http://127.0.0.1:3000/d/teia), expanda uma linha em **Eventos do chat** e abra **TraceID**. Em Explore, selecione Loki TEIA e procure `{service_name=~"teia-api|teia-worker",status="erro"}` para filtrar falhas.
3. No Tempo, compare a espera na fila com busca, decisão, geração e entrega. A duração informada pelo navegador é aproximada no eixo do tempo, pois seu fim é estimado na chegada da telemetria. Ela se sobrepõe ao processamento. Não some durações aninhadas. Mantenha os relógios sincronizados.
4. Após uma consulta com busca e geração, aguarde a exportação e rode `.venv\hibrida\Scripts\python.exe observabilidade\conferir_rastros.py`. A verificação procura uma consulta correlacionada nos últimos 30 minutos. Uma simulação de renda pode dispensar a busca.

O worker retira até 128 spans a cada cinco segundos de um buffer de 512 por processo. A rota `/worker/rastros` exige o token do worker. A exportação é assíncrona e admite perdas se o buffer encher ou o destino falhar. O Loki guarda eventos de etapa por sete dias e o Tempo guarda rastros por 24 horas. Os serviços usam portas locais 3100, 3200 e 4318. Não exponha essas portas. A telemetria exclui as mensagens e os textos das exceções. O arquivo anterior de trajetórias segue separado.

## Alertas locais

Consulte [Prometheus](http://127.0.0.1:9090/alerts) ou o painel de alertas. As regras em `alertas.yml` são avaliadas a cada 30 segundos e exigem um minuto de persistência. Os limites iniciais são GPU a partir de 85 °C, RAM a partir de 90%, média do chat acima de 30 s em cinco minutos, três falhas HTTP em cinco minutos, API sem coleta ou worker sem contato por mais de 45 s. Ajuste conforme o equipamento e a carga. Não há envio externo de notificações.

## Validação reproduzível

Use a raiz do repositório, Docker Desktop, Ollama local com os modelos configurados e os dois índices do edital gerados. Execute uma etapa por vez. Para testar sem consultar o Render, mantenha o worker habitual e o Prometheus de demonstração desligados.

```powershell
.venv\hibrida\Scripts\python.exe -m pip install -r requirements.txt
.venv\hibrida\Scripts\python.exe -m src.avaliacao.qualidade
.venv\hibrida\Scripts\python.exe observabilidade/preparar.py
docker compose -f observabilidade/compose.yaml up -d tempo loki grafana
.venv\hibrida\Scripts\python.exe observabilidade/ensaio.py
.venv\hibrida\Scripts\python.exe observabilidade/conferir_rastros.py
observabilidade\encerrar.cmd
```

O preparo do ambiente de demonstração requer a senha local do chat. O ensaio gera suas próprias credenciais e usa a porta 17861 apenas no PC. O k6 usa host.docker.internal do Docker Desktop. Não use esse teste contra a API pública. O cliente de carga envia uma medição simulada do navegador.

### Resultados locais de referência

- Busca híbrida com C4YP70N1C/neo e prompt v3. Houve 14 acertos de recuperação entre os cinco primeiros trechos em 14 perguntas. Seis perguntas fora de escopo foram recusadas. O relatório em `data/logs/qualidade.json` resume 20 casos e não contém o texto das mensagens.
- Na primeira execução, 19 respostas passaram no critério textual. Para q12, a tabela é localizada pelo título e a resposta é avaliada pela abertura às 8h. A segunda execução passou em 20 casos. Os testes rejeitam 8h45 e 9h. A presença de termos e fontes não garante fidelidade semântica. A amostra é pequena.
- O ensaio executou 55 testes e seis perguntas em três usuários virtuais. Todas as 18 verificações do k6 passaram. O percentil 95 por iteração foi 16,64 s. Esse valor inclui o envio de telemetria e descreve apenas este ensaio local.

## Integração e entrega

GitHub Actions executa os testes que dispensam os índices locais, valida os alertas com promtool e prepara um ZIP da API em pushes aprovados na master. A publicação no Render continua manual para controlar o consumo do plano. Depois de implantar, confira os alvos e repita a validação de rastros. Para economizar horas, encerre o worker e o monitoramento após a demonstração.
