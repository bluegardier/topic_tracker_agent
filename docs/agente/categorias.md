# Categorias de notícia (`categories-v2`)

Decisão do usuário em 2026-12-26: 6 categorias, refinadas conforme o projeto amadurece. Em 2026-12-27 entrou a 7ª,
`patch_notes` (pedido do usuário).
Cada **história** recebe uma categoria. O classificador entra no T2, junto com a triagem de relevância.

| Categoria | O que é | Exemplos reais |
|---|---|---|
| `oficial` | Anúncio confirmado: data, trailer, plataforma, elenco, temporada, decisão da empresa | "Larian anuncia gameplay de Divinity na PAX East"; "BBC confirma a grade da série 5"; "Record descarta Luana Piovani" |
| `rumor` | Vazamento, especulação, "pode aparecer", cotado | "Leak suggests 3rd person mode coming to Apex"; "Luana Piovani é cotada para apresentar The Traitors Brasil"; fãs acham companheiro no vídeo |
| `bastidores` | Entrevista, produção, declaração de criador, apresentador ou participante | entrevista da Larian no PC Gaming Show; "Alan Cumming quis sair do personagem com participante" |
| `patch_notes` | Atualização de um jogo já lançado: patch, hotfix, notas da atualização, nerf, buff, balanceamento | "Apex Legends Patch Notes: C.A.R. Nerf, Nemesis, Crypto EMP"; "Nemesis and C.A.R. Nerf: exact numbers and why Respawn did it" |
| `andamento` | O que acontece no jogo ou no programa (fora patch): evento, episódio, eliminação, resultado, prêmio | "Evento Winter Express disponível"; "Celebrity Traitors ganha prêmio" |
| `polemica` | Briga, crítica pesada, processo, demissão, cancelamento, banimento, trapaça | "Jogadores relatam trapaça mesmo após banimentos"; "streamer de Apex banido" |
| `misc` | Conteúdo sem fato novo: guia, lista, tier list, códigos, "tudo que sabemos", "como assistir", retrospectiva, promoção | "10 best Fuse skins"; "Apex tier list"; "Traitors: quando estreia e como assistir" |

Antes da categoria vem outra pergunta: **o artigo é do tópico?** Se não for, recebe `relevant = false` e fica sem
categoria. Exemplos de fora do tópico: ex-participante em outro programa, carreira pessoal da apresentadora, outro
jogo da mesma empresa.

## Regras de desempate

- Vale o **fato principal** da história, não o tom da manchete.
- Matéria-resumo ou lista é `misc`, mesmo que cite um anúncio. Exceção: lista de vazamentos de um evento específico
  e próximo é `rumor`; um compilado permanente de vazamentos é `misc`.
- Uma análise ou opinião leva a categoria do acontecimento analisado. Especulação sem acontecimento é `misc`.
- Rumor confirmado ou negado pela empresa vira `oficial`. Na camada 4 ele entra como `update` da história do rumor.
- "Pela empresa" quer dizer a empresa em nome próprio (comunicado, perfil oficial, porta-voz identificado). Negativa ou confirmação de "fonte ligada à emissora" sem nome continua `rumor` (2026-12-28, caso "Record descarta Luana").
- `oficial` × `andamento`: anúncio de algo que ainda não existia (data, temporada, personagem) é `oficial`; evento do jogo começando ou voltando é `andamento`, mesmo anunciado pela empresa (2026-12-28).
- Um resultado de esports ou um prêmio é `andamento`. O calendário oficial de um torneio também.
- `patch_notes` é a atualização **já publicada**. Plano de balanceamento futuro dito por dev é `bastidores`;
  conteúdo da próxima temporada anunciado (lenda nova, mapa) é `oficial`; patch vazado é `rumor`.
- Análise de um patch ("por que a Respawn nerfou") é `patch_notes`; tier list depois do patch é `misc`.
- Onda de banimento ou anti-cheat é `polemica`, mesmo com "update" na manchete. Patch de outro jogo é fora do tópico.

## No resumo

- `misc` não entra no resumo. No lugar dele aparece uma linha "N notícias misc ocultas", que pode ser aberta.
  Assim dá para notar quando o classificador está escondendo coisa demais.
- **O erro caro é o `misc` errado**, porque esconde notícia boa. Por isso a métrica principal do misc é a precisão.

## Golden e medição

- **Golden:** `evals/t2/categorias.toml` tem 130 artigos do The Traitors e do Apex, rotulados pela manchete:
  - 80 sorteados ao acaso (40 por tópico), que medem a distribuição real das categorias;
  - 40 dirigidos (20 por tópico), buscados por palavras de rumor e polêmica para ter casos raros;
  - 10 dirigidos por palavras de patch (v2): 5 `patch_notes` e os vizinhos que confundem (tier list pós-nerf,
    plano de balanceamento, banimento, patch de outro jogo). Todos do mesmo patch de 10/12;
  - 7 avisos oficiais da Steam (`sampled = oficial`, 2026-12-28): 3 notas de patch (a de 15/12 no holdout, patch
    diferente dos do dev), evento, teste de matchmaking, banimentos e promoção;
  - as 7 histórias relevantes do Divinity ficam em `evals/t1/clusters.toml` (campo `category`).
- **Corretor:** `uv run python -m tracker.golden.categories score --method regras`. Mostra acurácia, F1 macro,
  matriz de confusão e P/R por categoria, com dev e holdout separados.
- **Baseline `regras`** (palavras-chave, 2026-12-26): acurácia 0,59 no dev e 0,61 no holdout; F1 macro 0,54 e 0,64.
  - Acerta bem rumor e polêmica.
  - Erra bastidores (recall 0) e acha poucos misc (recall 0,30 no dev).
  - O holdout tem só 18 casos: a nota oscila muito.
- **Baseline `regras` v2** (2026-12-27, 63 casos relevantes): acurácia 0,62 no dev e 0,67 no holdout; F1 macro
  0,57 e 0,69. `patch_notes` sai com 1,00, mas isso é viés de seleção: os casos foram buscados pelas mesmas palavras
  ("patch", "nerf") que a regra usa. O número só vale quando entrar um patch achado por sorteio.
- **Com os avisos oficiais** (2026-12-28, 70 casos): acurácia 0,62 / 0,65, F1 macro 0,55 / 0,66. A regra erra as
  notas oficiais ("Latest Update 12/15/2026" vira `andamento`): o 1,00 de `patch_notes` caiu, como esperado.
- **Triagem com LLM** (2026-12-28, `uv run python -m tracker.golden.triage --split dev`; Gemini 3.5 Flash-Lite,
  prompts em `src/tracker/prompts.py`, fichas em `evals/t2/topic_specs.toml`). Mede relevância e categoria juntas,
  em 124 casos do dev (47 do tópico):
  - categoria: acurácia 0,81 e F1 macro 0,74, contra 0,62 e 0,55 da regra nos mesmos 47 casos;
  - `misc`: precisão 1,00 e recall 0,58. Os erros vão para o lado seguro (misc virou `oficial`, então aparece);
  - relevância: precisão 0,88 e recall 0,98; **notícias escondidas: 0 de 35**;
  - erros que importam: fofoca de ex-participante e prévias do TGA entregues como notícia; "Record descarta Luana"
    como `rumor` (a regra "rumor negado vira oficial" não pegou); evento no jogo como `oficial`.
  - Rodada 2 (mesmo dia): 4 regras novas no prompt (exclusão vale com o nome na manchete; tópico como item de lista é
    fora; `oficial` × `andamento`; negativa de fonte anônima é `rumor`) e o caso "Record descarta Luana" corrigido para
    `rumor` pelo texto. Dev: categoria 0,83 / F1 macro 0,84; relevância P 0,94 / R 0,96; escondidas 0/35. As
    diferenças entre rodadas (±2 casos) já são ruído: o prompt foi congelado aqui (versão `4686cb67fc09`).
  - **Holdout** (rodado uma vez, prompt congelado): categoria 0,74 / F1 macro 0,73, contra 0,65 / 0,66 da regra;
    relevância P 0,92 / R 0,96; **escondidas 1/20** ("ALGS Year 6 Schedule and Winners", `andamento` virou `misc`).
    Precisão do `misc` no holdout: 0 (um único misc previsto, errado), contra 1,00 da regra (um único acerto):
    critério não atendido, com n = 1. Dívida aceita: medir de novo com casos novos.
  - O holdout está gasto para esta versão: um prompt novo precisa de casos novos de holdout (dias novos de coleta).
- **Achado:** no sorteio aleatório, só 17 de 40 artigos do Traitors e 9 de 40 do Apex são do tópico. A busca do
  Google traz muito ruído (CS2, Halo, outros realities), então a triagem de relevância vale tanto quanto a categoria.

## Histórico de versões

| Versão | Data | Mudança | De/para |
|---|---|---|---|
| `categories-v1` | 2026-12-26 | 6 categorias | — |
| `categories-v2` | 2026-12-27 | + `patch_notes` (pedido do usuário) | `andamento` de patch vira `patch_notes` (2 casos); o resto continua `andamento` |

## Como refinar (versões seguintes)

- Uma categoria que concentra a matriz de confusão com outra é candidata a junção. Uma categoria com mais de 40%
  dos casos é candidata a divisão (ex.: `oficial` virar `anuncio` e `data_estreia`).
- O feedback "categoria errada" (T3) vira caso novo no golden.
- Toda mudança cria uma versão nova (`categories-v3`) e é medida de novo. Rótulos antigos são convertidos por
  tabela de/para, nunca apagados.
