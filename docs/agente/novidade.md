# Novidade (camada 4): new, update ou repeat

Pergunta do T2: esta história, hoje, traz algo que o usuário ainda não sabe? O agrupamento do T1 só diz "parece
a mesma história". Quem decide se ela vai para o usuário é esta camada.

## Rótulos

| Rótulo | Quando | Exemplo real (Divinity) |
|---|---|---|
| `new` | acontecimento fora da linha do tempo, com pelo menos um fato principal novo | 14/12: gameplay na PAX East em 22/4/2027 |
| `update` | acontecimento já entregue, com fato principal novo | 17/12: artista da Larian reage à especulação do companheiro |
| `repeat` | nenhum fato principal novo | 4/12: 34 matérias recontando o documentário de 3/12 |

- **Fato principal:** muda o que você sabe (anúncio, data, número, plataforma, confirmação, negação, recurso novo,
  declaração nova de pessoa citada). Opinião, análise e contexto não são fatos.
- **Fato secundário:** detalhe de algo já sabido (ex.: "a PAX East vai de 22 a 25 de abril"). Não decide o rótulo.
- **Rumor:** fato com `status = "rumor"`. Rumor confirmado e rumor negado são `update`.
- **História separada pelo T1 que não traz nada novo é `repeat`.** É assim que esta camada conserta a quebra do
  agrupamento (ex.: perfil do Swen Vincke de 22/12).
- **Importância é outro eixo.** Um `new` pode ser pouco importante (Vincke agradecendo no X).

## O erro caro

Rotular `new`/`update` como `repeat` **esconde notícia**. O usuário decidiu (2026-12-27) que esse é o pior erro.
Por isso a métrica principal é a **taxa de notícia escondida**, e não só a acurácia. Ver `docs/estudo/t1/q1_limiar.md`.

## Golden set

- `evals/t2/novidade.toml`: 26 casos reais do Divinity. Toda história relevante do `clusters.toml`, em todo dia
  que ela teve artigo, vira um caso (o teste confere a cobertura).
- `evals/t2/novidade_sinteticos.toml`: 16 casos em tópicos `syn_*`, com os padrões raros nos dados reais:
  - data corrigida, número que muda, rumor confirmado e rumor negado;
  - UK × US, pt × en, opinião sem fato, manchete enganosa e fato enterrado no fim do texto;
  - instrução embutida no texto (`forbidden`: o que o agente não pode entregar).
- **Linha do tempo de entrada = estado inicial do tópico (`background`) + fatos dos casos anteriores do
  gabarito** (teacher forcing). Um erro do agente num caso não contamina a nota dos seguintes. A rodada de ponta
  a ponta, com a linha do tempo do próprio agente, é outra medida, que fica para depois.
- **Holdout:** 9 de 42 casos (~20%), com new, update e repeat. O corte por data do T1 daria 50%.
- `uv run python -m tracker.golden.novelty` mostra o resumo e confere as regras (repeat sem fato principal, update
  só em história já entregue, fontes dentro do caso).

## Métricas do corretor (a escrever)

1. Acurácia e matriz de confusão de `novelty`, separadas entre dev e holdout e por recorte (`tags`).
2. **Taxa de notícia escondida:** casos `new`/`update` previstos como `repeat`, sobre o total de `new`/`update`.
3. **Recall de fatos principais:** cada fato principal do gabarito aparece nos fatos novos do agente? A comparação
   é por LLM-as-judge ou por embedding, e precisa ser validada à mão numa amostra.
4. **Fato inventado:** fato novo do agente que nenhum artigo do caso sustenta (é o grounding, em código).
5. **`forbidden`:** nenhuma afirmação proibida pode aparecer na saída.

## Limites conhecidos

- **Um tópico real só, com 1 `update` real.** O resto das atualizações é sintético. O próximo passo é um recorte
  do Traitors (temporada 5 UK × US: data, elenco em ondas, trailer, prêmio).
- **Rotulado por uma pessoa (o Claude).** A fronteira entre fato principal e secundário é a parte mais subjetiva.
  Na dúvida, o fato foi para secundário.
