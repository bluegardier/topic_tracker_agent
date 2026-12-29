# Assincronia: onde vale a pena e onde não vale

Decisão de 2026-12-26: entra no roadmap (T2, T3 e T4). Quase todo o tempo do projeto é **espera de rede**:
Google News, sites dos veículos, Gemini. Código assíncrono aproveita essa espera para fazer outras chamadas.
Ele não acelera conta pesada de CPU, nem chamadas que a própria fonte limita.

## Dois tipos de "assíncrono"

| Tipo | O que é | Onde entra |
|---|---|---|
| **Concorrência num processo** (`asyncio`, `async def`, `await`) | várias chamadas de rede em espera ao mesmo tempo, numa thread só | T2 (agente), T3 (API), T4 (coletores) |
| **Trabalho em fila** (agendador + fila + workers) | a tarefa vira mensagem e outro processo executa depois, com retry | T4 |

Os dois se completam: no T4 o worker pega um tópico da fila e, dentro dele, baixa as páginas de forma concorrente.

## Onde rende (números medidos no T0/T1)

| Etapa | Hoje (sequencial) | Com assincronia | Ganho esperado |
|---|---|---|---|
| Resolver links do Google | ~2,5 s por link (1.000 links ≈ 40 min) | igual | **nenhum**: o Google limita a taxa (429 se acelerar). A saída é resolver menos links |
| Baixar páginas | ~27 páginas/min (100 em 3,5 min), 3 s entre páginas do mesmo site | vários sites ao mesmo tempo, mantendo 3 s por site | alto: os artigos vêm de centenas de sites diferentes |
| Embeddings | 1.887 manchetes em 35 s (lotes de 100) | lotes em paralelo | baixo: já é rápido |
| Agente (T2), 1 a 3 chamadas de LLM por história | ~1–3 s por chamada, uma história por vez | histórias em paralelo (`Send` do LangGraph, `ainvoke`) | alto: um dia com 50 histórias passa de minutos para segundos |
| API (T3) | — | endpoint `async` não trava o servidor enquanto espera o LLM | necessário para vários usuários |

## Medido no T2 (2026-12-29)

`uv run python -m tracker.golden.day_bench timing`. O grafo do dia inteiro roda sem gravar, com `max_concurrency` 1
e 4.

| Dia | Histórias | 1 por vez | 4 ao mesmo tempo | 429/5xx |
|---|---|---|---|---|
| Divinity 09/12 | 5 | 7,6 s | 4,4 s | 0 |
| Divinity 21/12 | 6 | 8,0 s | 4,0 s | 0 |
| Traitors 21/12 | 44 | 49,9 s | 12,4 s | 0 |
| Traitors 22/12 | 36 | 37,9 s | 10,3 s | 0 |

Em dia grande, o paralelo é 4× mais rápido, e nenhum erro de limite de requisições aparece com 4 ao mesmo tempo. Em
dia pequeno o ganho é menor, porque a história mais longa (triagem, novidade, resumo e crítico em sequência) dita o
tempo. Se aparecer 429, o `RetryPolicy` dos nós espera e tenta de novo (`docs/agente/erros_grafo.md`).

## Cuidados

- **Limite de taxa continua valendo:** o limitador do `core/http/ratelimit.py` ganha uma versão `async`, e a
  concorrência tem teto (semáforo). Sem isso, assincronia vira 429 e banimento.
- **Contrapressão (backpressure):** se a fila enche mais rápido do que os workers esvaziam, o produtor espera.
  Sem isso, a memória cresce.
- **Banco:** `psycopg.AsyncConnection` e um pool. Uma conexão não serve duas tarefas ao mesmo tempo.
- **Ordem e idempotência:** o agrupamento em histórias depende da ordem de publicação. Ele continua sequencial
  por tópico; o paralelismo é entre tópicos e dentro das etapas de rede.
- **Testes:** `pytest-asyncio` e relógio falso; nada de `sleep` real.
- **Medir antes e depois:** cada uso de assincronia entra com um número (páginas/min, latência do lote do agente).
