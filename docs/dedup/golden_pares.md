# Golden set do T1: "mesma história?"

Rotulado pelo Claude (decisão do usuário, 2026-12-26: o foco dele é o agente). Arquivos em `evals/t1/`:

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
| Mesmo acontecimento, outro veículo, outro idioma | mesma | "Divinity terá gameplay na PAX East" (IGN) × 「Divinity」PAX Eastで公開 (4Gamer) |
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
| `idiomas` (idiomas diferentes com gancho comum: número ou palavra latina) | 10 | positivos entre idiomas |
| `idiomas_sem_gancho` | 3 | controle entre idiomas |
| `sintetico` | — | casos raros fabricados (ver abaixo) |

O sorteio usa a régua lexical, então ele tende a esconder os positivos que essa régua não enxerga. A correção são
os **blocos agrupados inteiros**: todos os artigos do Divinity em 4 semanas, sem sorteio. Ali o recall é
verdadeiro. No T1, quando houver embeddings, entra mais um estrato sorteado por faixa de similaridade semântica.

## Holdout

- Pares: 20% de cada estrato, sorteado com semente fixa antes de qualquer ajuste de limiar.
- Blocos: Divinity de 29/11 a 12/12 é desenvolvimento; de 13/12 a 24/12 é holdout.
- O limiar é escolhido só no desenvolvimento; o holdout dá a nota.

## Sintéticos

Artigos inventados (`syn:*`) para casos que os dados reais têm pouco: o mesmo fato em pt, en, ja e zh com
nomes locais (神諭 × Divinity); números trocados (patch 27.1 × 27.2); molde de manchete igual com evento
diferente ("evento X começa hoje" × "evento Y começa hoje"); rumor seguido de confirmação. Eles ficam marcados
e o relatório mostra a nota separada (`stratum = "sintetico"`): sintético mede casos difíceis, não a vida real.

## Limitações conhecidas

- Rótulos de uma pessoa só (o Claude), sem segunda rotulagem: concordância não medida (dívida aceita).
- Rotulado só pela manchete. Texto completo existe para poucos artigos (Traitors 69/1022, Divinity 84/256, Apex 93/1065
  em 2026-12-26), porque só 100 links por tópico foram resolvidos. Pares com confiança média estão marcados em `notes`.
- O idioma vem da edição do Google News, não do texto: artigo em inglês achado na edição pt fica `pt` (ex.: IMDb).
- Granularidade: ângulos diferentes do mesmo anúncio contam como mesma história. Assim, a entrevista do PC Gaming Show
  vira uma história de ~95 artigos. É escolha de produto: o usuário quer um resumo por acontecimento.
- Blocos só do Divinity (volume pequeno); The Traitors e Apex entram só por pares.

## Arquivos e números (2026-12-26)

| Arquivo | Conteúdo |
|---|---|
| `evals/t1/pares.toml` | 159 pares (74 positivos, 51 entre idiomas, 35 no holdout): 135 reais sorteados + 24 sintéticos |
| `evals/t1/clusters.toml` | Divinity inteiro: 256 artigos; dev 128 artigos/21 histórias, holdout 128/29 |
| `evals/t1/sinteticos.toml` | 23 artigos inventados (pt, en, ja, zh) |
| `data/golden/t1_candidatos.toml` | Pares com manchetes, para leitura humana (fora do git) |

Pares do Divinity herdam o rótulo dos blocos (mesma história no bloco = par positivo), para as duas peças não se
contradizerem. Gerar de novo: `uv run python -m tracker.golden.sample` (semente fixa); medir:
`uv run python -m tracker.golden.score --method lexical`.

## Baseline lexical (2026-12-26)

Limiar escolhido no dev: 0,15 (Jaccard de 3-gramas de caracteres da manchete).

| Recorte | Precisão | Recall | F1 |
|---|---|---|---|
| Pares, dev | 0,69 | 0,76 | 0,72 |
| Pares, holdout | 0,47 | 0,82 | 0,60 |
| Entre idiomas (`cross_lang`) | 0,83 | 0,45 | 0,59 |
| Sintéticos | 0,62 | 0,53 | 0,57 |
| Bloco Divinity holdout, B-cubed | 0,90 | 0,51 | 0,65 |

Leitura: o lexical acerta cópias e erra em dois lados. Junta moldes de manchete iguais ("10 best Fuse skins" ×
"10 best Wattson skins"). Separa a mesma história escrita de outro jeito ou em outro idioma. No bloco ele cria
histórias demais (recall de B-cubed 0,51). É a meta que os embeddings do T1 têm de bater.
