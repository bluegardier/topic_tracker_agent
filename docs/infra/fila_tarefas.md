# Fila de tarefas em segundo plano (T3)

Coletar um tópico novo leva minutos. Medido no Silksong, 7 dias: ~10 min, a maior parte resolvendo 100 links do
Google News a ~2,5 s cada. Por isso a API responde `202` na hora, e a coleta roda numa fila.

## Como funciona

- **Fila no banco:** `agent.job` (migration 0011).
  - `jobs.enqueue` grava a tarefa como `queued`.
  - `jobs.claim_next` toma a mais antiga com `FOR UPDATE SKIP LOCKED`, de modo que dois workers nunca pegam a mesma
    tarefa. A tarefa passa a `running` e `attempts` sobe 1.
- **Worker** (`api/worker.py`): roda dentro da API, no `lifespan`, numa thread (`asyncio.to_thread`), porque o
  pipeline é síncrono. Uma tarefa por vez, consultando a fila a cada 2 s.
- **Tarefa `bootstrap_topic`** (`tracker.pipeline`): é o mesmo código do `tracker.cli run`.
  - Coleta, transform, links, páginas, embeddings e histórias, com commit por etapa.
  - Depois, o grafo do dia de hoje com `save=True`.
  - Cada etapa vira `jobs.set_step`: `step` = **última etapa concluída** e `progress` = o resultado de cada etapa.
- **Falha:** a exceção vira `failed`, com a mensagem em `error`. O worker segue para a próxima tarefa.
- **Órfãs:** ao subir, `jobs.requeue_stale` faz duas coisas com as tarefas `running` deixadas por uma queda:
  - as que estão abaixo de 3 tentativas voltam para `queued`;
  - as que já têm 3 tentativas viram `failed`, para não entrar em laço com uma tarefa que derruba o processo.

Exemplo (`GET /api/v1/jobs/14`, Silksong): o `step` passou por `coleta`, `transform`, `transform_links`,
`embeddings_title`... até `pronto`. O `progress.grafo_do_dia` terminou em `{historias: 9, entregues: 0, ocultas: 9}`.

## Limites (e o que muda no T4)

- Um processo, uma tarefa por vez: suficiente para uso pessoal.
- Uma coleta longa bloqueia as outras. Não há prazo por tarefa nem cancelamento.
- No T4 (rodar sozinho todo dia), duas possibilidades ficam em aberto em `docs/arquitetura/stack.md`:
  - um worker separado da API;
  - uma fila de verdade (Redis/RabbitMQ), com retry com espera e DLQ.

  O `agent.job` continua útil como registro do que rodou.
