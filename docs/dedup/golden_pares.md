# Golden set do T1: "mesma história?"

Rotulado pelo Claude (decisão do usuário, 2026-12-26: o foco dele é o agente). **Só artigos em pt e en**
(decisão de 2026-12-26: o usuário lê só essas línguas). Arquivos em `evals/t1/`:

| Arquivo | O que tem |
|---|---|
| `pares.toml` | pares rotulados `same_story` com estrato, holdout e nota do porquê |
| `clusters.toml` | blocos de dias com **todos** os artigos de um tópico agrupados em histórias |
| `sinteticos.toml` | artigos inventados para casos que faltam nos dados reais |

Corretor: `uv run python -m tracker.golden.score --method lexical` (relatório em `saida/`).
Sorteio: `uv run python -m tracker.golden.sample` (candidatos em `data/golden/`, fora do git: têm manchetes).

## Regra: o que é "mesma história"

**História = um assunto específico que seria uma linha na timeline do tópico**, com atualizações.
Dois artigos são a mesma história se você esperaria vê-los agrupados nessa linha.

| Caso | Rótulo | Exemplo |
|---|---|---|
| Mesmo acontecimento, outro veículo, outro idioma | mesma | "Divinity gameplay reveal at PAX East" (IGN) × "Divinity terá gameplay na PAX East" (veículo brasileiro) |
| Ângulos diferentes do mesmo anúncio ou entrevista | mesma | "Divinity terá customização de lagartos" × "escolhas farão BG3 parecer linear" (os dois saem da entrevista do PC Gaming Show de 3/12) |
| Mesma matéria republicada por agregador | mesma | GamesRadar+ × Yahoo Tech com a mesma manchete |
| Rumor e a confirmação dele | mesma (a confirmação é `update`, camada 4) | "Luana Piovani é cotada para apresentar" × "Universal+ confirma Luana Piovani" |
| Mesmo tópico, acontecimento diferente | diferente | "Traitors Brasil abre seleção de elenco" × "Luana Piovani cotada para apresentar" |
| Mesmo tipo de acontecimento, edição/temporada diferente | diferente | trailer da série 5 do UK × trailer da temporada 5 dos EUA |
| Análise ou opinião sobre um acontecimento | mesma, se o acontecimento é o assunto principal | "Por que o gameplay de Divinity na PAX importa" × "Larian mostra Divinity na PAX" |
| Matéria-resumo (lista, "tudo que sabemos", retrospectiva) | história própria; mesma só com outra matéria-resumo do mesmo recorte | "Everything we know about Divinity" × "Divinity: data, plataformas e tudo que sabemos" |
| Jogo antigo da mesma série | diferente, `relevant = false` | Divinity: Original Sin 2 ganha multiplayer entre gerações |
| Fora do tópico (a busca trouxe por acaso) | agrupa normal entre si; marcado `relevant = false` no bloco | discurso "gaddar" (traidor em hindi) no tópico The Traitors |

Na dúvida entre "mesma" e "diferente", a pergunta é: **entregar os dois seria repetição para o usuário?**
Se sim, mesma história.

## Como os pares são sorteados (e por quê)

Pares possíveis = dois artigos do mesmo tópico com até 3 dias de diferença. No The Traitors são 113.647 pares:
84% com manchetes sem nada em comum (similaridade < 0,10), 15% baixa, 1,3% média, 0,15% alta. Um sorteio
uniforme de 150 pares traria ~126 pares óbvios de "diferente" e quase nenhum positivo: não mede nada.

Por isso o sorteio é **estratificado**: uma cota fixa de cada faixa, para ter casos onde a decisão é difícil.

| Estrato | Cota por tópico | Para que serve |
|---|---|---|
| `alta` (≥ 0,50) | 8 | quase cópias; mede se o método junta o óbvio e se erra em falsos parecidos |
| `media` (0,25–0,50) | 12 | a zona onde o limiar é decidido |
| `baixa` (0,10–0,25) | 8 | paráfrases que a régua lexical não vê |
| `quase0` (< 0,10) | 4 | controle: o método não pode juntar o que não tem nada em comum |
| `idiomas` (pt × en com gancho comum: número ou palavra com 4+ letras) | 10 | positivos entre línguas |
| `idiomas_sem_gancho` | 3 | controle entre línguas |
| `sintetico` | — | casos raros fabricados (ver abaixo) |

O sorteio usa a régua lexical, então ele tende a esconder os positivos que essa régua não enxerga. A correção são
os **blocos agrupados inteiros**: todos os artigos pt/en do Divinity em 4 semanas, sem sorteio. Ali o recall é
verdadeiro. No T1, quando houver embeddings, entra mais um estrato sorteado por faixa de similaridade semântica.

## Holdout

- Pares: 20% de cada estrato, sorteado com semente fixa antes de qualquer ajuste de limiar.
- Blocos: Divinity de 29/11 a 12/12 é desenvolvimento; de 13/12 a 24/12 é holdout.
- O limiar é escolhido só no desenvolvimento; o holdout dá a nota.

## Sintéticos

Artigos inventados (`syn:*`) para casos que os dados reais têm pouco: o mesmo fato em pt e en com
palavras diferentes ("Divinity" × "sucessor de Baldur's Gate 3"); números trocados (patch 27.1 × 27.2); molde de manchete igual com evento
diferente ("evento X começa hoje" × "evento Y começa hoje"); rumor seguido de confirmação. Eles ficam marcados
e o relatório mostra a nota separada (`stratum = "sintetico"`): sintético mede casos difíceis, não a vida real.

## Limitações conhecidas

- Rótulos de uma pessoa só (o Claude), sem segunda rotulagem: concordância não medida (dívida aceita).
- Rotulado só pela manchete. Texto completo existe para poucos artigos (Traitors 69 de 1.022, Divinity 84 de 256, Apex 93
  de 1.065 em 2026-12-26, contando também ja/zh), porque só 100 links por tópico foram resolvidos. Pares com confiança média estão marcados em `notes`.
- O idioma vem da edição do Google News, não do texto: artigo em inglês achado na edição pt fica `pt` (ex.: IMDb).
- Granularidade: ângulos diferentes do mesmo anúncio contam como mesma história. Assim, a entrevista do PC Gaming Show
  vira uma história de ~95 artigos. É escolha de produto: o usuário quer um resumo por acontecimento.
- Blocos só do Divinity (volume pequeno); The Traitors e Apex entram só por pares.

## Arquivos e números (2026-12-26)

| Arquivo | Conteúdo |
|---|---|
| `evals/t1/pares.toml` | 158 pares (75 positivos, 35 pt × en, 33 no holdout): 116 sorteados por faixa de letras + 18 do estrato `semantica` + 24 sintéticos |
| `evals/t1/clusters.toml` | Divinity pt/en inteiro: 212 artigos; dev 107 artigos/17 histórias, holdout 105/27 |
| `evals/t1/sinteticos.toml` | 23 artigos inventados (pt, en) |
| `data/golden/t1_candidatos*.toml` | Pares com manchetes, para leitura humana (fora do git) |

Pares do Divinity herdam o rótulo dos blocos (mesma história no bloco = par positivo), para as duas peças não se
contradizerem. Estrato `semantica`: pares com embedding ≥ 0,80 e letras < 0,25, sorteados depois do primeiro
`embed` (`uv run python -m tracker.golden.sample --semantic`). Ele corrige o viés de sortear só pela régua de letras.

## Resultados (2026-12-26)

Embedding `gemini-embedding-2-preview`, 768 dimensões, `SEMANTIC_SIMILARITY`. Limiar (e peso do híbrido)
escolhidos no dev; holdout medido uma vez. Relatórios em `saida/t1_golden_*` e `saida/t1_historias_golden_*`.

### 1. Pares: "mesma história?" (158 pares, holdout 33)

`uv run python -m tracker.golden.score --method lexical|semantic|hybrid [--input title_text]`

| Método | Entrada | F1 dev | Holdout P / R / F1 |
|---|---|---|---|
| lexical (letras) | manchete | 0,76 | 0,47 / 0,82 / 0,60 |
| semantic (embedding) | manchete | 0,77 | 0,46 / 1,00 / 0,63 |
| hybrid (0,75 letras) | manchete | 0,79 | 0,50 / 1,00 / 0,67 |
| hybrid (0,25 letras) | manchete + texto quando os dois têm | 0,81 | 0,55 / 1,00 / **0,71** |

No recorte em que os dois artigos têm texto (100 pares, `--only-text`), o texto é o que mais ajuda:
semantic vai de 0,50 / 0,67 (precisão / F1 no holdout) para **0,70 / 0,78**. Ele separa "Stage 3 round three" de
"round four", que têm manchetes quase iguais. Por isso foram resolvidos todos os links do golden (384) e depois
o resto (T1).

### 2. Histórias: agrupar o período inteiro (bloco Divinity, B-cubed)

`uv run python -m tracker.golden.score --stories <método>`. Limiar pelo bloco dev; o holdout é o bloco de 13/12 a 24/12.

| Método (`tracker.stories.assign`) | Compara com | Limiar | Dev F1 | Holdout P / R / F1 | Mês inteiro F1 (maior história) |
|---|---|---|---|---|---|
| `hybrid-v2` | líder (1º artigo), janela fixa de 72 h | 0,61 | 0,71 | 0,81 / 0,65 / 0,72 | — |
| `centroid-v1` | média da história, janela deslizante | 0,63 | 0,89 | 0,76 / 0,84 / 0,80 | 0,71 (130) |
| **`centroid-v2`** (padrão) | média + teto de 7 dias desde o líder | 0,63 | 0,88 | 0,76 / 0,81 / **0,79** | **0,83** (85) |

Checagem nos três tópicos com as histórias gravadas no banco, contra os pares rotulados (F1):

| Método | Traitors | Apex | Divinity |
|---|---|---|---|
| `hybrid-v2` | 0,64 | 0,35 | 0,81 |
| `centroid-v2` (texto de ~25% dos artigos) | **0,85** | **0,44** | **0,93** |
| `centroid-v2` (texto de ~80%, depois de resolver todos os links) | 0,69 | 0,44 | 0,93 |

Com mais texto, o Traitors caiu (recall 1,00 → 0,71). Os erros se dividem em três tipos: UK × US da temporada 5,
matéria "tudo sobre a temporada" × trailer, e outros realities juntados (Sky, Dancing with the Stars). O limiar
não foi reajustado nesses pares: isso seria calibrar na prova. Próximo passo: mais pares do Traitors com texto no
dev (`tracker.golden.review`) e só então reescolher o limiar.

### O que aprendemos

- **Comparar com o líder separa ângulos do mesmo acontecimento.** A entrevista do PC Gaming Show tem 79 artigos
  sobre lagartos, diálogos e "BG3 parece linear", e cada um parece pouco com o primeiro. A média da história resolve.
- **A média sem teto deriva.** Uma história coberta todo dia nunca fecha e vira "o tópico inteiro" (Traitors:
  267 artigos em 4 semanas). Os blocos de 2 semanas não mostravam isso; o B-cubed ainda premia juntar demais
  quando a história principal do gabarito é enorme. O teto de 7 dias corrigiu (`centroid-v2`).
- **O limiar é um precipício.** No dev, o recall do centroide cai de 0,78 para 0,37 entre 0,67 e 0,69. Mexer no
  limiar exige medir de novo.
- **Apex segue fraco (precisão 0,28):** metade dos artigos não é do tópico (CS2, Halo, guias). Quem resolve é a
  triagem de relevância do T2, não o agrupamento.
- **Custo:** 1.887 manchetes = ~33 mil tokens; 1.612 manchetes + texto = ~740 mil tokens (até 2.000 caracteres de
  texto). A US$ 0,20 por milhão de tokens (preço do Gemini Embedding 2), dá ~US$ 0,000004 por artigo só com manchete
  e ~US$ 0,00009 com texto. O caro é o tempo de resolver o link do Google (~4 s por artigo), não o embedding.
- **Ressalva:** o holdout tem 33 pares e um bloco de 105 artigos de um tópico só. Diferenças menores que ~0,05
  estão dentro do ruído.

## Revisão contínua

`uv run python -m tracker.golden.review make` sorteia pares novos perto do limiar do método em produção (logo
abaixo, logo acima e bem acima) e grava em `data/golden/t1_revisao.toml`. Depois de marcar `same_story = "s"`
ou `"n"`, `review merge` junta os marcados a `pares.toml` (`stratum = "revisao"`).
