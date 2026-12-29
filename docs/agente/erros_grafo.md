# Tratamento de erros nos grafos

Regra: uma falha não esconde notícia em silêncio, não duplica entrega e não passa despercebida.
Código: `src/tracker/node_errors.py` e os nós de `src/tracker/graph.py`. Testes: `tests/test_graph_errors.py`.

Analogia: o entregador que volta com o pacote diz se o portão estava fechado (tente mais tarde), se o endereço não
existe (não adianta voltar) ou se o pacote veio quebrado (refaça o pacote).

## Os quatro tipos (`classify`)

| Tipo | Exemplo | Reação |
|---|---|---|
| **Passageiro** | 429, 5xx, timeout, conexão | `RetryPolicy` do LangGraph no nó: 4 tentativas, espera de 2 s, 4 s, 8 s… até 30 s. Se esgotar: a história vai para "erro" (visível) |
| **Malformado** | JSON fora do formato, resposta `None` | `ask_structured`: uma nova tentativa mostrando o erro ao LLM; se falhar de novo, o caminho seguro do nó (abaixo) e um aviso |
| **Permanente** | chave inválida (401/403), modelo inexistente (404), `KeyError` (lacuna errada no prompt) | `PermanentError`: o dia para, `save_day` não roda, `tracker.daily` sai com código 1. Tentar de novo não resolve e esconderia tudo |
| **Desconhecido** | qualquer outro, inclusive contexto grande demais numa história | só a história falha: `hidden = "erro"` e a mensagem em `errors` |

Classificação pela hierarquia de `langchain_core.exceptions` (`ModelRateLimitError`, `ModelAuthenticationError`…),
que o `langchain-google-genai` 4.6 já preenche. O `max_retries` do modelo caiu para 1, para não multiplicar com o
`RetryPolicy` (3 × 4 tentativas).

## Caminho seguro de cada nó (malformado duas vezes)

| Nó | Caminho seguro | Por quê |
|---|---|---|
| triagem | do tópico, categoria `oficial` | mostrar é o lado seguro; esconder é o pior erro |
| novidade | `raw_delivery`: manchetes cruas, `verified = false`, confiança 0, importância baixa, marcada "sem verificação" | sem fatos conferidos não dá para resumir, mas esconder seria pior |
| resumo | textos dos próprios fatos (todos com prova), sem passar pelo crítico | o mesmo do resumo seguro do crítico |
| crítico | aprovado | as regras em código já passaram e os fatos têm prova |

Todo caminho seguro escreve em `warnings`; o resumo do dia mostra a seção "Avisos".

## Dado ruim

`check_input`, antes da triagem: história sem artigos ou sem nenhuma manchete vai para `hidden = "sem_dados"`, sem
chamar o LLM.

## Grafo de conversa

O nó `draft` tem o mesmo `RetryPolicy`. Ficha malformada (`ValidationError`, `OutputParserException` ou `None`) vira
pergunta ao usuário, e não reaproveita a ficha antiga.

## Já existia

- Uma história falha, o dia segue (`process_story`).
- Gravação idempotente: rodar o mesmo dia de novo substitui a entrega (`agent.delivery`), não duplica. Uma história
  que falhou não apaga a entrega anterior dela.

## T4: registro das falhas e retomada depois de uma queda

- **`agent.run_error`:** cada história que falhou no dia (tipo de `classify`, mensagem, `story_id`). Vem de
  `DayState.failures` e é gravada pelo `save_day`. Rodar o dia de novo substitui as falhas daquele dia.
- **Retomada:** `pipeline.run_day` usa o checkpointer Postgres (`tracker.checkpointer`, schema `agent_graph`), com
  `thread_id = day:{slug}:{dia}`.
  - Se o processo caiu no meio (checkpoint com `next` pendente), roda de novo com input `None`. Cada história que já
    tinha terminado está gravada como *pending write* e não chama o LLM de novo.
  - Se a rodada anterior terminou, o thread é apagado antes de começar. Sem isso, os reducers (`updates:
    operator.add`) somariam as entregas velhas às novas.
  - O grafo da história roda sem checkpoint próprio: a unidade de retomada é a história inteira.
- **Testado:**
  - `tests/test_day_resume.py`: queda simulada por `BaseException`, que os nós não pegam, com `MemorySaver` e com
    Postgres;
  - na rodada real, um `kill -9` (`docs/infra/fila_tarefas.md`).
