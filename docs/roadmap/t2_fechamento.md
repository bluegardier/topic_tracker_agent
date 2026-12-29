# Fechamento do T2 (2026-12-29)

Validação item a item contra o "Pronto quando" de `docs/roadmap/estagios.md` e `BOAS_PRATICAS_GOLDEN_SET.md`.

## "Pronto quando"

| Item | Situação | Número | Onde |
|---|---|---|---|
| Triagem passa da regra e erra pouco o `misc` | atendido, com dívida | holdout: categoria 0,74 contra 0,65 da regra; escondidas 1/20. Precisão do `misc` no holdout = 0 com n = 1 | `docs/agente/categorias.md` |
| Notícia escondida e acerto da novidade medidos | atendido | v3: dev 0/21 escondidas, 2/22 repetidas entregues, acurácia 0,91; holdout 0/8 escondidas, 0/5 repetidas | `docs/agente/novidade.md` |
| Todo fato entregue tem prova | atendido | o nó `ground` descarta fato sem trecho; corretor: 0 fatos sem trecho | `src/tracker/graph.py` |
| Instruções escondidas não mudam nada | atendido | injection 0 no corretor (syn_15 e outros); regra 3 do `SYSTEM_PROMPT` | `docs/agente/novidade.md` |
| Com e sem crítico comparados, decisão registrada | atendido | +20% de chamadas, 4 problemas reais em 5 reprovações: o crítico fica | `docs/agente/reflexao.md` |
| Tempo do dia, um por vez contra em paralelo, sem 429 | atendido | Traitors, 44 histórias: 49,9 s para 12,4 s; 0 erros 429 | `docs/arquitetura/assincrono.md` |
| Cada tipo de erro dos nós tem teste, e nenhum esconde em silêncio | atendido | 13 testes em `tests/test_graph_errors.py` | `docs/agente/erros_grafo.md` |
| Trace no LangSmith | dívida | o tracing está ligado, mas a cota mensal acabou em 28/12; as medições usam contadores próprios | `.env` (`LANGSMITH_TRACING`) |

## Regras do golden set

- **Bug vira caso:** atendido. As falhas da série do Divinity (PAX East, repetidas) estão no gabarito de novidade,
  e os sintéticos syn_17 a syn_30 vieram delas.
- **Uma resposta correta só:** atendido. As convenções estão no cabeçalho dos arquivos de `evals/t2/`.
- **Não otimizar olhando o gabarito:** atendido. Prompts congelados antes do holdout, e cada holdout rodou uma vez
  por versão. Os experimentos reprovados no dev (por matéria, v4) não tocaram o holdout.
- **Comparar na hora:** atendido. O gabarito guarda chaves `gn:` e rótulos, não contagens.

## Dívidas aceitas (entram no T3/T4/T5)

1. **Precisão do `misc` no holdout** com n = 1: medir de novo com casos novos de holdout (dias novos de coleta).
2. **Recall de fatos em história grande** (PAX East no holdout: 3/8). Duas tentativas foram reprovadas (por matéria e
   v4). Ideia não testada: o v3 decide o rótulo e a extração por matéria completa os fatos.
3. **Resumo seguro** corta a manchete no meio ("..."), e a reprovação vaga do crítico poderia ser ignorada.
4. **LangSmith:** voltar a ligar quando a cota renovar, ou trocar de plano.
5. **Registro de falhas** em tabela (`agent.run_error`), para reprocessar só o que falhou: T4.

Próximo estágio: **T3** (página web e API).
