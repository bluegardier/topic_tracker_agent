# Fila de tarefas em segundo plano (T3, T4)

Coletar um tópico leva minutos. Medido no Silksong, 7 dias: ~10 min, a maior parte resolvendo 100 links do Google
News a ~2,5 s cada. Por isso a API responde `202` na hora e a coleta roda numa fila. No T4, a rodada diária usa a
mesma fila.

## Como funciona

- **Fila no banco:** `agent.job` (migrations 0011 e 0013).
  - `jobs.enqueue` grava a tarefa como `queued`.
  - `jobs.claim_next(conn, kinds)` toma a mais antiga já liberada (`not_before` vencido) com `FOR UPDATE SKIP LOCKED`,
    de modo que dois workers nunca pegam a mesma tarefa. A tarefa passa a `running` e `attempts` sobe 1.
- **Tipos e donos** (`tracker.worker`):
  - `bootstrap_topic`: o tópico recém-criado pela página. O dono é o worker da API (`worker_loop`, no `lifespan`).
  - `daily_topic`: a rodada diária (`docs/infra/agendador.md`). O dono é o `tracker.scheduler` (`drain`).
  - Cada dono só toma e só devolve à fila as tarefas do seu tipo. Assim o agendador não mexe na coleta que a API está
    rodando.
- **Progresso:** cada etapa vira `jobs.set_step`. `step` é a **última etapa concluída**; `progress` guarda o resultado
  de cada etapa e os segundos que ela levou (`progress.segundos`).

## Falha, nova tentativa e caixa de falhas (T4)

"Pelo menos uma vez": uma tarefa pode rodar mais de uma vez, então ela precisa ser idempotente.

`jobs.fail` decide o destino da tarefa:
- 1ª falha: volta para `queued` com `not_before` = agora + 1 min.
- 2ª falha: volta com espera de 5 min.
- 3ª falha (`MAX_ATTEMPTS`): `dead`, a caixa de falhas (DLQ). Sai da fila e fica visível na página "Tarefas" para
  alguém olhar.
- `PermanentError` (ex.: chave do Gemini inválida) vai direto para `failed`, porque tentar de novo não resolve.

**Órfãs:** ao subir, o dono chama `requeue_stale(kinds)`. As tarefas `running` deixadas por uma queda voltam para a
fila; as que já estão na 3ª tentativa vão para `dead`, para não entrar em laço com uma tarefa que derruba o processo.

**Chave única:** o índice `job_daily_once (topic_id, params->>'run_date')` garante uma tarefa diária por tópico e
data. `jobs.enqueue_once` usa `ON CONFLICT DO NOTHING`: rodar o agendador duas vezes no mesmo dia não duplica nada.

**Idempotência da tarefa diária:**
- a coleta pula janela já fechada e baixada;
- o grafo pula dia que já tem `agent.day_run`;
- um dia que caiu no meio retoma do checkpoint (`docs/agente/erros_grafo.md`).

Exemplo real (2026-12-29):
1. A tarefa 87 (Apex) levou SIGKILL no meio do grafo de 26/12.
2. O agendador religado devolveu a tarefa à fila (tentativa 2).
3. Ela pulou 22–25/12 (já com `day_run`), retomou 26/12 com 1 chamada ao Gemini (16 já feitas) e seguiu. Nenhuma
   entrega duplicada.

## Por que Postgres, e não Redis (decisão de 2026-12-29)

Os conceitos de fila desta etapa estão todos aqui, com pouco volume:
- pelo menos uma vez;
- nova tentativa com espera;
- DLQ;
- chave de idempotência;
- dono por tipo.

O Redis traria um serviço a mais sem resolver nenhum problema atual. A parte "Redis em si" (streams, consumer groups,
persistência) fica para depois.

## Limites

- Uma tarefa por vez em cada dono. Uma coleta pela página no mesmo horário da rodada diária faz duas sequências de
  pedidos ao Google ao mesmo tempo (raro; o 429 é tratado com espera).
- Não há cancelamento de tarefa em andamento.
