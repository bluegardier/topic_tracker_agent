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
  declaração nova de pessoa citada com informação concreta). Opinião, análise e contexto não são fatos.
- **Declaração vazia não é fato** (decisão do usuário, 2026-12-28): agradecimento, promessa genérica ("vamos fazer
  algo especial") ou provocação sobre um rumor sem confirmar nem negar. Ex.: `div_11` (Vincke agradece o 1º lugar)
  e `div_25` (artista provoca sobre o companheiro), que eram `new` e `update` e viraram `repeat` (tag `declaracao_vazia`).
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

## Corretor (2026-12-28)

`uv run python -m tracker.golden.novelty_score --method <método> --split dev`. A entrada de cada caso tem o mesmo
formato do workflow (`tracker.story_input`): artigos do dia numerados (`n`), texto cortado em 1.500 caracteres,
no máximo 15 artigos, e a linha do tempo do gabarito (teacher forcing). Métodos: `sempre_entrega` e
`sempre_repeat` (as réguas dos extremos) e `llm` (usa o `NOVELTY_PROMPT` de `src/tracker/prompts.py`, com cache
por versão do prompt em `data/golden/novelty_cache/`).

Réguas no dev (33 casos): `sempre_entrega` esconde 0/13 e entrega 20/20 repetidas (acurácia 0,39);
`sempre_repeat` esconde 13/13 (acurácia 0,61). **A acurácia premia esconder tudo**: por isso ela não decide nada
sozinha; o par "escondidas" × "repetidas entregues" decide.

Medido hoje: itens 1, 2, 4 e 5 abaixo (o 5 por heurística de palavras em comum, a conferir lendo o relatório).
O item 3 sai no relatório para leitura (fatos do ouro ao lado dos previstos); a medida automática fica para depois.

**LLM, prompt v1** (2026-12-28, rascunho do usuário completado pelo Claude; Gemini 3.5 Flash-Lite; versão
`f432c9a8d201`), dev: escondidas **2/13**, repetidas entregues 1/20, acurácia 0,91, fontes 18/18 conferidas,
injection 0. Os 3 erros: duas declarações de pessoa identificada sem informação concreta (Vincke promete "algo
especial"; artista da Larian provoca sobre o companheiro) viraram `repeat`, e uma retrospectiva (`misc`, que a
triagem já esconderia) virou `update`. O usuário decidiu que declaração vazia não é fato principal: os dois casos
viraram `repeat` no gabarito.

**Tentativa v2, descartada:** a regra da declaração vazia escrita no prompt (`7e31af1cd3dc`) piorou o dev
(escondidas 1/11, repetidas 2/22, acurácia 0,88). Efeito colateral: o modelo passou a tratar especulação de fãs
(rumor novo, `div_24`) como "declaração sem informação" e escondeu. O v1 já acertava os dois casos sem a regra.
**Prompt congelado: v1** (`f432c9a8d201`).

**v1 com o gabarito corrigido:** dev escondidas **0/11**, repetidas entregues 1/22 (`div_23`, retrospectiva que a
triagem marca como `misc`), acurácia 0,97, fontes 18/18. **Holdout** (rodado uma vez): 9/9 rótulos, escondidas
0/4, repetidas 0/5, fontes 7/7, injection 0 (réguas no holdout: `sempre_entrega` repetidas 5/5; `sempre_repeat`
escondidas 4/4). A conferência de fontes acusou 1 fato no holdout por uma aspa pulada dentro de citação aninhada
(alarme falso do código, não do modelo): a conferência passou a ignorar aspas duplas e o fato passou. Ressalva:
9 casos de holdout, 4 deles sintéticos; a nota real só vem com dias novos de coleta.

### Métricas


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

## Primeira rodada real em série (Divinity, 28/11 a 26/12, gravando; 2026-12-28)

29 dias, 9 notícias entregues, 0 erros, de 1 a 6 s por dia. Aqui a linha do tempo é a do **próprio sistema**, não a
do gabarito (sem *teacher forcing*). Isso mostrou um erro que o gabarito não mede: **fatos que faltam**.

| Dia | Fatos principais no gabarito | Fatos entregues | Consequência |
|---|---|---|---|
| 03/12 (entrevista Most Wanted) | 9 | 5 (1 descartado pela conferência) | o co-op chegou como "atualização" em 10/12 |
| 14/12 (PAX East) | 8 | 1 (só a data) | 90 minutos, sessões fechadas e "superar BG3" chegaram como "atualização" em 21/12; "plateia influencia", "transmissão ao vivo" e "não apareceu no TGA" nunca chegaram |

Analogia: o repórter anota só a manchete da coletiva. Na semana seguinte, outro jornal repete o resto, e ele publica
como se fosse novidade. Ou seja, um fato a menos hoje vira uma **repetida entregue** amanhã (erro menor) ou uma
**notícia escondida** de vez (erro pior, no nível do fato).

**Por que o gabarito não pegou:** o corretor mede o rótulo (new/update/repeat) e se cada fato tem prova, mas não
quantos dos fatos principais foram extraídos (*recall* de fatos). E, como a linha do tempo do gabarito já tem todos
os fatos, um fato faltando no dia 14 nunca volta como "atualização" no dia 21.

**Métrica criada (2026-12-28):** `uv run python -m tracker.golden.fact_recall --split dev`. Um juiz LLM casa cada
fato do gabarito com um fato previsto (ou nenhum). Antes de usar, o juiz passou na régua (`--check-judge`): o ouro
contra ele mesmo deu 19/19 e contra os fatos de outro caso, 1/19.

| Prompt da novidade | Recall dos principais (dev) | Onde falta |
|---|---|---|
| v1 (`f432c9a8d201`) | 14/21 = 0,67 | quase tudo em div_01 (entrevista de 03/12): 3 de 9; os casos de um fato só acertam |

Os fatos que faltaram **estão na entrada** (conferido: "Most Wanted", "documentary", "linear", "performance capture",
"lore" aparecem nos 15 artigos lidos). Então a causa principal é o prompt pegar poucos fatos, não o corte de 15
artigos. O holdout (onde está a PAX East, com 8 fatos) não foi medido: fica para quando houver uma v2 congelada.
O dev tem só um caso rico; uma v2 deve ganhar casos de muitos fatos no dev antes de ser ajustada.

### Casos novos e novidade v3 (2026-12-28)

**Gabarito:** 28 casos sintéticos novos de "muitos fatos" (9 escritos à mão, 3 gerados por
`tracker.golden.volume_cases`, 2 com fatos dentro de citações), todos em dias depois dos casos antigos do mesmo
tópico, para não mudar a linha do tempo deles. Agora são 54 casos e 98 fatos principais. Recortes novos:
`muitos_fatos`, `fatos_espalhados`, `mistura_velho_novo`, `lista_numerica`, `fato_em_citacao`.

**O que os casos novos mostraram:** a v1 pega quase todos os fatos dos sintéticos (curtos, longos, com enchimento,
com citação): 1,00 nos curtos, 6/6 e 5/6 no volume. **A falha do div_01 não se reproduz em dado sintético.** Nos
casos reais (div_01, PAX East), os fatos que faltam são afirmações de desenvolvedor, detalhes de produção e o
próprio evento, que a v1 descarta como opinião, detalhe ou contexto. Os sintéticos novos revelaram outro erro:
acontecimento novo de um assunto já conhecido (entrevista nova, trailer novo) marcado como `update` (5 de 9).

| Versão (dev) | Hash | Escondidas | Repetidas entregues | Acerto | Recall de fatos |
|---|---|---|---|---|---|
| v1 | `f432c9a8d201` | 0/21 | 1/22 | 0,86 | 0,87 |
| v2: afirmação concreta é fato; listar todos; new × update | `548fe02f82d0` | **1/21** (div_24) | 2/22 | 0,91 | 0,93 |
| v3: + especulação concreta é rumor; reação vazia não é fato | `fca1c37def0c` | 0/21 | 2/22 | 0,91 | 0,93 |

**Holdout (uma vez, v1 e v3 congeladas):** escondidas 0/8 nas duas; repetidas entregues 0/5 nas duas; acerto 1,00
(v1) e 0,92 (v3, syn_12 update → new, as duas são entregues); recall 0,79 (v1) e 0,83 (v3). **A PAX East continua
ruim: 2/8 na v1, 3/8 na v3.** O ganho no dev veio em parte do div_01, que é justamente o caso que guiou a v2; no
holdout o ganho é pequeno. A v3 fica (não piora o erro caro e melhora o recall), mas o problema do caso real não
está resolvido.

**Próximo experimento (a decidir):** extrair fatos matéria por matéria (uma chamada por matéria, depois juntar e
tirar repetidos contra a linha do tempo), como método `llm_por_materia` no corretor, antes de mexer no grafo. Custa
uma chamada por matéria (até 15 por história).

**O que fazer (a decidir):**
1. ~~Métrica de recall de fatos.~~ Feito.
2. Só então mexer no prompt (v2 da novidade, só no dev), por exemplo pedindo "todos os fatos principais, um por
   item". Suspeita também da entrada: a história do dia 14 tem 36 matérias e o grafo lê no máximo 15, com 1.500
   caracteres cada.
3. Avaliação em série (rodar os dias em ordem com a própria linha do tempo) como segundo teste, além do caso a caso.

Outros achados da série:
- triagem: rumor do TGA (06/12) saiu como `bastidores` e a especulação de fãs (15/12) como `oficial`; os dois são
  `rumor`. Os fatos vieram com `status = rumor`, então o texto sinalizou certo;
- importância: entrevista (03/12) saiu `alta`, a regra diz `media`; o crítico aprovou.

## Experimento: extração matéria por matéria (2026-12-29, dev)

`--method llm_por_materia`: o mesmo prompt v3 (`fca1c37def0c`), uma chamada por matéria (até 15), fatos juntados em
código (`merge`: duplicata por palavras; rótulo `new` se alguma matéria trouxe acontecimento novo).

| Método (dev, 43 casos) | Escondidas | Repetidas entregues | Acurácia | Recall | Fatos previstos | Fora do gabarito |
|---|---|---|---|---|---|---|
| `llm` (história inteira) | 0/21 | 2/22 | 0.91 | 64/69 = 0.93 | 81 | 10 |
| `llm_por_materia` | 0/21 | 4/22 | 0.86 | 69/69 = 1.00 | 136 | 49 |

Leitura: recall vai a 100% (div_01: 7/9 para 9/9), mas cada matéria sozinha não vê as outras nem sabe o que é
detalhe. Sai ruído (div_01: 46 fatos; a dedup por palavras não junta o mesmo fato dito de outro jeito) e mais
repetidas entregues (div_02, div_04 ganharam detalhes velhos como fato novo). Custo: N chamadas em vez de 1.
Não vai para o grafo assim. Próximo passo, se seguir: extrair por matéria e consolidar numa chamada (juntar
duplicatas, cortar detalhe, decidir o rótulo). Holdout ainda não usado por este método.

## Experimento: v4, extrair e consolidar (2026-12-29, dev, rodada única)

`--method llm_extrai_consolida` (`tracker.novelty_v4`, versão `50d2ace59fbf`): uma chamada por matéria extrai
todos os fatos sem a linha do tempo; o código descarta os sem prova; uma chamada dá um veredito por candidato
(novo, muda, já entregue, detalhe, opinião, duplicata); o rótulo sai em código.

Regra registrada antes de rodar: ir ao holdout só com 0/21 escondidas, até 2/22 repetidas entregues, recall ≥ 0.97 e
até 15 fatos fora do gabarito.

| Método (dev, 43 casos) | Escondidas | Repetidas entregues | Acurácia | Recall | Fora do gabarito |
|---|---|---|---|---|---|
| `llm` v3 (história inteira) | 0/21 | 2/22 | 0.91 | 0.93 | 10 |
| `llm_por_materia` | 0/21 | 4/22 | 0.86 | 1.00 | 49 |
| `llm_extrai_consolida` v4 | 0/21 | **10/22** | 0.63 | 0.99 | 35 |

**Reprovado; o v3 fica no grafo. Holdout não usado.**

Por que falhou:
- **Repetidas:** as 10 são histórias reais do Divinity que recontam a entrevista ou o documentário já entregues
  (div_02 a div_07). A extração lista até 26 candidatos por história, e basta um veredito errado (um detalhe da
  entrevista visto como "novo_acontecimento") para a história inteira ser entregue. Fora das matérias, o candidato
  perde o sinal de que "isto é a mesma entrevista de 3/12".
- **update × new:** o modelo nunca usou `muda_item`; negação de rumor (syn_09, syn_14) virou "novo". É um erro
  menor, porque as duas são entregues.
- **Recall e ruído:** o recall ficou alto (0.99) e o ruído caiu frente ao por matéria (35 contra 49), mas não chegou
  ao v3 (10).

Dívida, se a recuperação de fatos voltar a pesar (PAX East no holdout: 3/8): um modo híbrido. O v3 decide o rótulo,
porque acerta as repetidas; quando ele entrega, a extração por matéria completa os fatos. Não foi testado.
