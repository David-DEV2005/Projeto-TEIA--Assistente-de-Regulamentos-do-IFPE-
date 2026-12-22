# Agente de Ingresso IFPE 2027.1

[Monitoramento do chat e do worker com Prometheus, Grafana e Zabbix](observabilidade/CHECKLIST.md)

[Arquitetura, rastreamento com Tempo e Loki, alertas, avaliação da IA e teste de carga](observabilidade/ARQUITETURA.md)

Um candidato precisa entender o edital, calcular a renda familiar por pessoa
e esclarecer dúvidas com a comissão. Na 2ª unidade de TEIA, o candidato pode
fazer essas tarefas na mesma conversa e revisar um pedido antes de salvá-lo.

[Assistir à demonstração em MP4 (34 s, Full HD)](docs/demonstracao.mp4) ·
[Requisitos da segunda unidade](https://drive.google.com/file/d/1mEDwIXNhg1vb2J1I66L_v0REcKuhY4aj/view)

O vídeo mostra uma conversa no navegador com o Chat do candidato. O agente
consulta a taxa de graduação no edital, calcula a renda por pessoa e prepara
um requerimento sobre a comprovação dessa renda. Após a revisão, o clique em
“Confirmar e salvar TXT” grava o rascunho localmente, sem enviar à comissão.
Os tempos de espera foram encurtados na edição.

## Executar o agente

Com o Ollama em execução e um ambiente virtual ativo, rode na raiz do projeto.
Use `ollama list` para escolher um modelo local em `LLM_MODEL` no arquivo
`.env` (copie `.env.example` se necessário). O padrão é `qwen3.5:9b`.

```bash
python -m pip install -r requirements-agente.txt
python -m uvicorn app.agente:app --host 127.0.0.1 --port 7860
```

Abra [o agente local](http://127.0.0.1:7860). A instalação acima permite
simular renda e criar rascunhos. Para perguntas sobre o edital, siga a
instalação completa e a preparação do índice abaixo. Para a busca híbrida no
Windows, use um ambiente virtual com Python 3.14. O ChromaDB 1.5.9 depende do
ONNX Runtime, cuja versão 1.32.0 não oferece pacote Windows para Python 3.15.
O Python 3.15 do sistema pode continuar instalado.
Para usar apenas a busca lexical com os chunks já gerados em
`data/processed/chunks.json`, configure `RETRIEVAL=bm25` e `CHUNKING=titulo`.
Esse modo dispensa ChromaDB e o modelo de embeddings.

## Arquitetura e decisões

### Do navegador ao computador da equipe

Na demonstração remota, o navegador e o worker iniciam conexões HTTPS com o
Render. O worker usa a biblioteca HTTPX para buscar tarefas e devolver as
respostas. O Ollama permanece acessível apenas no PC da equipe.

```mermaid
flowchart TD
    U["Notebook ou celular do candidato"] --> N["Chat em HTML, CSS e JavaScript"]
    N -->|"Fetch API · POST /agente"| A
    subgraph nuvem["Render"]
        A["FastAPI e Uvicorn"] <--> S["Sessões em RAM"]
        A <--> F["Fila em memória"]
    end
    subgraph localpc["PC da equipe"]
        W["Worker Python"] --> G["Agente"]
        G <--> O["Ollama · Qwen3.5 9B"]
        G <--> B["Busca híbrida · BM25 e ChromaDB"]
    end
    W -->|"HTTPX · reservar e concluir"| F
    F -.->|"Tarefa na resposta da reserva"| W
    A -->|"Resposta em JSON"| N
```

### Como o agente escolhe uma ferramenta

O modelo propõe uma ação em JSON. O Python valida os argumentos antes de
executá-la. Uma consulta ou um cálculo pode levar a outra decisão. O limite
é de seis passos por solicitação, incluindo tentativas inválidas.

```mermaid
flowchart TD
    U[Candidato] --> W[Interface web FastAPI]
    W --> S[Memória da sessão]
    S --> L{Ollama escolhe uma ação}
    L --> V[Validação Pydantic]
    V --> B[buscar_regulamento · RAG v3]
    V --> C[calcular_renda]
    B --> L
    C --> L
    V --> P[gerar_requerimento · prévia]
    P --> H{Confirmação humana}
    H -->|Sim| F[API salva o TXT e libera o download]
    H -->|Não| D[Descartar]
    V -->|Finalizar| W
```

| Ferramenta | Entrada | Resultado |
|---|---|---|
| `buscar_regulamento` | Pergunta sobre o edital | Resposta do RAG com referências de tópico e página ou indicação de informação ausente. |
| `calcular_renda` | Renda mensal total em reais e número de pessoas | Divisão arredondada em centavos. A simulação não decide elegibilidade. |
| `gerar_requerimento` | Assunto e pedido de esclarecimento | Prévia para revisão. A confirmação grava um TXT em `data/rascunhos/`, sem envio externo. |

Em [src/agente.py](src/agente.py), o modelo escolhe a cada passo uma
ferramenta ou a resposta final. O limite de seis decisões inclui tentativas
inválidas. A API registra argumentos, resultados e número de passos no
arquivo local `data/logs/trajetorias.jsonl`. A interface mostra as fontes
e oferece o download do TXT após a confirmação. O modelo não pode confirmar.

### Memória da conversa

```mermaid
flowchart TD
    A["Renda de R$ 3.000 para quatro pessoas"] --> B["Cálculo por pessoa de R$ 750"]
    B --> C["A sessão guarda a pergunta e a resposta"]
    C --> D["Nova pergunta na mesma aba · E se fossem cinco?"]
    D --> E["O agente recupera o total e atualiza o número de pessoas"]
    E --> F["Novo cálculo por pessoa de R$ 600"]
    F --> G["A sessão mantém os quatro pares mais recentes"]
```

A janela mantém quatro pares de pergunta e resposta por sessão para retomar
valores recentes sem reenviar toda a conversa ao modelo. Os detalhes dos
passos ficam fora da memória enviada nos turnos seguintes. A interface local
usa um processo e guarda até 100 sessões em RAM, descartando primeiro a menos
recentemente usada. Recarregar a página inicia outra conversa. Limpar a
sessão remove o histórico e preserva os arquivos já salvos. Use somente
dados fictícios ou anonimizados. As trajetórias exibem os textos informados.

## Roteiro da demonstração em sala

1. Pergunte “Calcule a renda mensal por pessoa para R$ 3.000 e 4 pessoas”.
   Confira R$ 750,00. Para mostrar a trajetória ao professor, use
   `Get-Content data/logs/trajetorias.jsonl -Tail 1 -Encoding utf8` no servidor.
2. Peça “Gere um requerimento perguntando como comprovar essa renda”.
   Confira a retomada do valor, cancele e repita para demonstrar a confirmação.
3. Com o índice preparado, pergunte “Até quando posso pagar a taxa de inscrição?”.
   Confira o tópico e a página da resposta no PDF.

Execute `python -m pytest -q` para avaliar o fluxo com decisões controladas,
incluindo chamadas encadeadas, argumentos inválidos, limite, janela, busca
BM25 com trecho sintético e proteção contra confirmação repetida. Os testes
de ingestão que exigem os arquivos processados são pulados se eles faltarem.

## Demonstração remota

No PowerShell, execute os scripts na raiz do projeto. No computador com
Ollama, prepare os modelos e o índice conforme as seções abaixo. O script
verifica o modelo de geração, testa a busca e pré-carrega o modelo antes
de iniciar. Mantenha o terminal aberto e o computador ligado. A solicitação
para evitar suspensão por inatividade dura apenas durante a demonstração.

### Opção com worker e endereço estável

O arquivo [render.yaml](render.yaml) configura um serviço web gratuito no
Render. Ao criar um Blueprint, informe WORKER_TOKEN e DEMO_PASSWORD como
segredos. A rota pública `/live` confirma que a API está no ar, inclusive
quando o PC está desligado. A rota protegida `/health` verifica o contato
recente do worker. Inicie o worker antes da apresentação e encerre-o ao
terminar, pois suas consultas periódicas mantêm o serviço em atividade.

O navegador conversa com a API. A API enfileira a pergunta e os quatro
turnos recentes. O worker do PC reserva tarefas por HTTPS, executa o agente
com Ollama e ChromaDB e devolve o resultado. O servidor da API mantém as
sessões, registra a trajetória e salva o TXT após a confirmação do candidato.
O PC que processa não precisa aceitar conexões externas.

### Como o worker recebe uma tarefa

Na reserva, a API aguarda até dez segundos por uma tarefa (*long polling*).
Se a fila continuar vazia, o worker faz outra reserva. O navegador usa
autenticação HTTP Basic e o worker usa um token Bearer próprio.

```mermaid
sequenceDiagram
    participant N as Navegador
    participant A as FastAPI no Render
    participant W as Worker no PC
    participant M as Agente e Ollama
    W->>A: POST /worker/reservar
    N->>A: POST /agente com a pergunta
    A->>A: Recupera a sessão e enfileira o pedido
    A-->>W: Responde à reserva com tarefa e histórico
    W->>M: Executa a solicitação
    M-->>W: Resposta, histórico e passos
    W->>A: POST /worker/concluir
    A-->>W: Confirma o recebimento
    A->>A: Atualiza a sessão e registra a trajetória
    A-->>N: Responde ao pedido original em JSON
```

### Configuração da demonstração remota

1. Em uma hospedagem com HTTPS, instale `requirements-agente.txt`.
   Use uma única instância com um processo e configure os segredos no painel.
   Defina `MODO_FILA=1`, `WORKER_TOKEN` e `DEMO_PASSWORD`. Gere cada segredo
   separadamente com `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Inicie a API com `python -m uvicorn app.agente:app --host 0.0.0.0 --port $PORT`
   em um serviço que fornece a variável PORT. A API exige autenticação.
3. No PC, acrescente ao `.env` apenas `WORKER_URL` com a origem HTTPS da API
   e `WORKER_TOKEN` com o mesmo token do servidor. No Windows, abra
   `iniciar-worker.cmd` e deixe a janela aberta. Para finalizar, abra
   `encerrar-worker.cmd`. Os atalhos usam o ambiente `.venv/hibrida` e
   dispensam alterações na política do PowerShell. O token é exclusivo do worker.
4. No notebook, abra a URL da API com usuário `demo` e a senha DEMO_PASSWORD.
   Confira `/health` antes da apresentação. A fila é mantida em memória,
   admite quatro pedidos simultâneos e expira cada pedido em 85 segundos.
   Reiniciar a API perde sessões e tarefas pendentes. Em hospedagem com disco
   temporário, baixe os arquivos antes de reiniciar.

### Ensaio e túnel temporário

Para os modos com túnel, instale o `cloudflared` oficial no PATH ou coloque
`cloudflared.exe` em `.venv/`. Os scripts usam a porta local 7861. Nenhum
túnel aponta para a porta do Ollama.

| Comando | Comportamento |
|---|---|
| `.\iniciar-demo.ps1 -Modo local` | Ensaio com fila e worker na máquina, sem túnel. |
| `.\iniciar-demo.ps1 -Modo ensaio` | Ensaio com API e worker na máquina, com o worker consultando a URL HTTPS do túnel. |
| `.\iniciar-demo.ps1 -Modo chat` | Chat e processamento no PC. O colega usa o endereço temporário e a senha impressos no terminal. |
| `.\iniciar-demo.ps1 -Modo api` | API com fila no notebook e túnel. Configure WORKER_TOKEN nos dois computadores. Atualize WORKER_URL no PC a cada novo túnel. |
| `.\encerrar-demo.ps1` | Solicita o encerramento dos serviços iniciados pelo script neste computador. |

No modo chat, a alternativa `-Emails 'nome@example.org'` usa autenticação
por e-mail do Quick Tunnel (cloudflared 2026.9.2 ou posterior). Sem e-mails,
o acesso usa usuário `demo` e senha aleatória por execução, salvo se houver
DEMO_PASSWORD configurada. Compartilhe a senha em canal privado e use HTTPS.
O endereço temporário depende do DNS da Cloudflare e muda a cada execução.
Teste em uma segunda rede antes de sair de casa. Leve o vídeo offline e
atualize as abas antigas do chat após reiniciar o servidor.

### Como investigar uma resposta lenta

O arquivo de trajetória mostra as decisões do agente. Para investigar o
tempo gasto em cada etapa, abra o evento no Grafana e siga o campo
`TraceID` até o rastro correspondente no Tempo.

```mermaid
flowchart TD
    A["API no Render"] --> J["Trajetória em JSONL"]
    A -->|Métricas| P["Prometheus"]
    C["Coletor do PC"] -->|Hardware e worker| P
    C -->|Contadores da interface| Z["Zabbix"]
    A -->|Lotes retirados pelo worker| W["Worker monitorado"]
    W -->|Eventos por etapa| L["Loki"]
    W -->|Rastros OpenTelemetry| T["Tempo"]
    P --> G["Grafana"]
    L --> G
    T --> G
```

## Base de consulta da primeira unidade

Assistente de perguntas e respostas sobre o Edital de Ingresso do IFPE (curso técnico,
2027.1), construído com RAG (*Retrieval-Augmented Generation*) e executado **100% em
ambiente local**: o modelo de linguagem e o modelo de embeddings rodam no Ollama, sem
envio de dados para serviços externos.

O assistente responde **usando apenas o conteúdo do próprio edital**, cita a fonte de
cada resposta (tópico e página) e se recusa a responder quando a informação não está no
documento — em vez de inventar uma resposta.

## Como funciona

### Preparação do edital e busca híbrida

O índice é preparado antes da conversa. Na segunda unidade, o agente aciona
este fluxo de consulta quando escolhe `buscar_regulamento`.

```mermaid
flowchart TD
    subgraph base["Preparação do edital"]
        PDF["PDF"] --> T["Extração de texto e tabelas"]
        T --> C["Trechos com título e página"]
        C --> L["Índice lexical BM25"]
        C --> E["Embeddings com BGE-M3"]
        E --> V["ChromaDB"]
    end
    Q["Pergunta da ferramenta de busca"] --> B["Busca por palavras"]
    Q --> S["Busca por significado com BGE-M3"]
    L --> B
    V --> S
    B --> R["RRF combina os dois rankings"]
    S --> R
    R --> K["Até cinco trechos no contexto"]
    K --> M["Ollama gera a resposta"]
    M --> A["Validação da saída e das referências"]
    A --> F["Retorno ao agente com fontes ou indicação de informação ausente"]
```

O pipeline tem três etapas, mapeadas nos diretórios de `src/`:

1. **Ingestão** (`src/ingestion/`) — extrai o texto do PDF, limpa, reconstrói as tabelas
   e divide o edital em trechos (*chunks*) por títulos numerados (capítulos e itens do
   edital), preservando o caminho do título e a página como metadados.
2. **Índice** (`src/indice/`) — gera os embeddings dos chunks com o modelo `bge-m3` e os
   grava no ChromaDB. A busca é **híbrida**: BM25 (palavras-chave) + busca vetorial
   (semântica) combinadas por *Reciprocal Rank Fusion* (RRF).
3. **Geração** (`src/rag/`) — recupera os trechos mais relevantes, monta o prompt com
   instruções de fidelidade (responder só com base nos trechos, citar fontes, recusar
   quando não houver respaldo) e gera a resposta com o `qwen3.5:9b` via Ollama, em
   temperatura baixa (0.1). As fontes citadas na resposta são verificadas contra os
   metadados dos trechos recuperados.

A interface web (`app/`, em Gradio) expõe o `responder()` com a resposta formatada, as
fontes e um painel de detalhes com os trechos recuperados, tempos e número de tentativas.

## Estrutura do repositório

| Caminho | Conteúdo |
|---|---|
| `app/app.py` | Interface web (Gradio) |
| `src/ingestion/` | Extração de texto, tabelas e chunking do PDF |
| `src/indice/` | Indexação no ChromaDB e busca (vetorial, BM25, híbrida) |
| `src/rag/` | Geração com o LLM, prompts (v1–v3) e formatação da saída |
| `src/avaliacao/` | Avaliação da busca e das respostas geradas |
| `data/raw/` | PDF do edital (não versionado no git) |
| `data/processed/` | Saídas intermediárias: páginas, tabelas, chunks (não versionado) |
| `data/curado/` | Conteúdo corrigido à mão, incorporado aos chunks |
| `data/avaliacao/` | Perguntas de teste (dentro e fora do escopo) e resultados |
| `tests/` | Testes automatizados (`pytest`) |

## Requisitos

- Python 3.14 de 64 bits para a instalação completa no Windows
- [Ollama](https://ollama.com) rodando localmente, com os modelos:
  - `qwen3.5:9b` (geração)
  - `bge-m3` (embeddings)
- O PDF do edital (ou edital equivalente) para a ingestão

## Instalação

```bash
# Na raiz do repositório, no PowerShell com Python 3.14 instalado
py -3.14 -m venv .venv/hibrida
.venv\hibrida\Scripts\Activate.ps1

python -m pip install -r requirements.txt

if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

As configurações do `.env` (com os valores usados no desenvolvimento):

```
LLM_PROVIDER=ollama       # único provedor suportado
LLM_MODEL=qwen3.5:9b
EMBEDDING_MODEL=bge-m3
CHUNKING=titulo            # estratégia de chunk (titulo | fixo)
RETRIEVAL=hibrida         # modo de busca (vetorial | bm25 | hibrida)
TOP_K=5                    # trechos recuperados por pergunta
PROMPT_VERSION=v3
NUM_CTX=8192               # contexto do qwen3.5:9b
TEMPERATURE=0.1
```

## Preparação do índice

Coloque o PDF do edital em `data/raw/` e, com o Ollama rodando:

```bash
# Se necessário, execute ollama serve em outro terminal
ollama pull qwen3.5:9b
ollama pull bge-m3

python src/ingestion/extrair_texto.py     # data/processed/paginas.json
python src/ingestion/tabelas.py           # data/processed/tabelas.json
python src/ingestion/chunker.py           # data/processed/chunks.json
python src/ingestion/chunker_fixo.py      # data/processed/chunks_fixos.json
python src/indice/indexar.py titulo       # chroma_db/ (coleção edital_titulo)
python src/indice/indexar.py fixo         # comparação com edital_fixo
```

Todos os comandos devem ser executados **a partir da raiz do projeto** (os caminhos de
`data/` e `chroma_db/` são relativos ao diretório de trabalho). Rodar o `indexar.py`
de novo recria a coleção do zero.

### Consultas de cursos e vagas

Para atualizar um worker de uma versão anterior, rode `python src/ingestion/tabelas.py`
na raiz com apenas o PDF vigente em `data/raw/` e reinicie o worker. O arquivo
`data/processed/tabelas.json` é gerado localmente e não acompanha o Git.
Se o edital mudar, execute toda a sequência de ingestão e indexação acima.

O agente consulta as linhas do Anexo A diretamente para perguntas de oferta.
Os nomes, as siglas derivadas, os locais, os turnos e os grupos de vagas vêm da
tabela. A consulta percorre todas as ofertas que atendem aos filtros e cita as
páginas correspondentes. Cursos com nomes compartilhados, como Administração,
aparecem separados por formação e modalidade. As perguntas sobre regras seguem
para a busca documental quando não há uma consulta estruturada aplicável.

Exemplos de consultas

- Onde tem Engenharia Civil?
- Quais cursos de graduação existem em Paulista?
- Quantas vagas LB_PPI de ADS em Paulista?
- Quais cursos existem no polo Recife?

Para conferir a extração de 2027.1, execute
`python -m pytest tests/test_anexo_a.py tests/test_ofertas.py -q -rs`.
O confronto independente das páginas 54 a 59 requer PyMuPDF e o edital local.
Quando houver nova edição, valide as páginas, os códigos e os totais de referência
antes de atualizar os testes.

### Calendário, inscrição e isenção

O comando `python src/ingestion/tabelas.py` também extrai os requisitos do item 3,
os documentos do item 4.1 e os anexos B e C. Execute-o novamente ao atualizar um
worker antigo e reinicie o processo. Os dados processados ficam no computador do
worker. A API em modo fila recebe a resposta e as referências.

- O calendário mantém a atividade e sua modalidade de seleção. O resultado das
  provas e a relação de aprovados são eventos diferentes.
- O início das aulas é uma previsão. Informe o campus para consultar a data.
  Recife tem previsões distintas conforme a modalidade.
- A consulta de isenção permite perguntar pelos documentos e depois informar
  apenas o grupo, como “50+” ou “CadÚnico”. O chat exibe os critérios e a
  documentação da mesma linha do Anexo C.
- A consulta de inscrição apresenta as regras de escolaridade e idade.
  A aprovação e o deferimento da isenção dependem da avaliação do IFPE.

Execute `python -m pytest tests/test_agenda.py -q -rs` para testar o diálogo,
os prazos e os grupos. A conferência independente usa PyMuPDF e as páginas
60 a 63 do edital retificado 2027.1. Para uma nova edição, confira os títulos,
as páginas e a estrutura antes de substituir os dados.

### Testar a integração no PowerShell

Com as duas coleções prontas, o Ollama ativo e `RETRIEVAL=hibrida` no
`.env`, execute na raiz do projeto. O caminho explícito seleciona o ambiente
3.14 mesmo quando o comando global `python` abre o 3.15.

```powershell
$env:TESTAR_CHROMA = "1"
.venv\hibrida\Scripts\python.exe -m pytest -q
.venv\hibrida\Scripts\python.exe src/avaliacao/avaliar_busca.py ambos
.venv\hibrida\Scripts\python.exe -m uvicorn app.agente:app --host 127.0.0.1 --port 7860
```

### Resultados da recuperação no edital 41/2026

Rodada de 18/12/2026 com as 14 perguntas de referência, Python 3.14.11,
ChromaDB 1.5.9, ONNX Runtime 1.32.0 e embeddings locais `bge-m3`.
A busca híbrida combina até 20 candidatos de cada método por RRF.

| Divisão | Busca | Top 1 | Top 3 | Top 5 | MRR@10 |
|---|---|---:|---:|---:|---:|
| Títulos | BM25 | 11/14 | 11/14 | 12/14 | 0,82 |
| Títulos | Vetorial | 11/14 | 13/14 | 14/14 | 0,86 |
| Títulos | Híbrida | 12/14 | 14/14 | 14/14 | 0,92 |
| Tamanho fixo | BM25 | 5/14 | 10/14 | 11/14 | 0,55 |
| Tamanho fixo | Vetorial | 10/14 | 14/14 | 14/14 | 0,85 |
| Tamanho fixo | Híbrida | 8/14 | 11/14 | 13/14 | 0,71 |

O melhor MRR foi obtido com `CHUNKING=titulo` e `RETRIEVAL=hibrida`.
Um acerto indica que pelo menos um trecho entre os primeiros resultados
contém todas as expressões esperadas. A correção da resposta redigida pelo
modelo é avaliada separadamente.

## Uso

### Interface original de consulta (Gradio)

```bash
python app/app.py
```

Abre em `http://localhost:7860`: digite a pergunta (ou clique em uma das perguntas de
exemplo), veja a resposta com as fontes e expanda "Detalhes da busca e da geração" para
os trechos recuperados, tempos e tentativas.

### Linha de comando

```bash
python src/rag/gerar.py "Até quando posso pagar a taxa de inscrição?"
python src/rag/gerar.py "Quem tem direito à isenção?" prova     # só seleção por prova
python src/rag/gerar.py "Quem tem direito à isenção?" -         # sem filtro
python src/rag/gerar.py "Pergunta" - v2                         # outra versão de prompt
```

## Avaliação e testes

```bash
# 20 perguntas de teste: rodada completa com o LLM, salva resultados em data/avaliacao/
python src/avaliacao/avaliar_respostas.py v3

# 6 perguntas fora do escopo (verificação de recusa)
python src/avaliacao/avaliar_respostas.py v3 --fora

# Métricas só da recuperação: acerto@1/@3/@5 e MRR@10, sem gastar LLM
python src/avaliacao/avaliar_busca.py            # estratégia do .env
python src/avaliacao/avaliar_busca.py --sem-vetor   # só BM25 (não precisa do Ollama)

# Testes automatizados (27 testes)
pytest -q
```

Resultado da última rodada completa (prompt v3, busca híbrida, top-5): 14/20 respostas
com todos os itens exigidos + 4 paráfrases válidas, 6/6 recusas corretas para perguntas
fora do escopo.

## Limitações conhecidas

- **Siglas não são expandidas na busca**: perguntas com "ADS" (Análise e Desenvolvimento
  de Sistemas) não recuperam os trechos certos; use o nome completo do curso.
- Três perguntas do conjunto de teste têm resposta incompleta ou imprecisa:
  - *documentos para o pedido de isenção* (omite o grupo do CadÚnico);
  - *a que horas abrem os portões* (cita o item 9.2 em vez do 9.1);
  - *data da lista final de isentos* (não informa a data 9/11/2026).
- Apenas o provedor `ollama` é suportado; `LLM_PROVIDER` com outro valor levanta
  `ValueError`.
- O índice e o PDF não são versionados: em um clone novo é preciso refazer a ingestão
  e a indexação (etapas acima).
