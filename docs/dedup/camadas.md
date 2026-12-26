# As 4 camadas de "já vi isso"

O problema central do projeto. Cada camada pega um tipo de repetição que a anterior deixa passar,
e cada uma tem métrica própria. Uma camada mais cara só roda no que sobrou da mais barata.

| # | Camada | Pega | Custo | Estágio |
|---|---|---|---|---|
| 1 | URL canônica | o mesmo link vindo de duas fontes ou com `utm_*` | zero | T0 |
| 2 | Quase-cópia lexical | texto de agência replicado com manchete trocada | baixo, sem modelo | T1 |
| 3 | Semântica (embeddings) | mesma história com texto diferente ou em outro idioma | embedding por artigo | T1 |
| 4 | Novidade (LLM) | mesma história **com fato novo** × repetição pura | chamada de LLM por história | T2 |

## 1. URL canônica

Normalizar esquema, host, remover `utm_*`/`fbclid`, `/amp`. Chave única no `core`. Antes de o link do Google News
ser resolvido, a identidade é o `gn_id` (medido: 1 `gn_id` = 1 par domínio+manchete); quando resolve, o artigo ganha
a URL canônica ou é fundido no que já a tem. Resolver é caro (~2,5 s), então só vale para o que precisa de texto. Exemplo: `g1.globo.com/...?utm_source=twitter` e o mesmo link via Google News viram um artigo só.

## 2. Quase-cópia lexical (baseline)

Reaproveita a ideia do `story-v1` do market (`../market_events_agent/src/market/dedup.py`): Jaccard de trigramas
de palavras, agrupamento por líder (cada artigo é comparado só com o relato mais antigo de cada história, numa janela
de horas). Barato e reprodutível. Falha em paráfrase e em idioma diferente: é o baseline que o T1 precisa bater.

## 3. Semântica

Embedding de manchete + primeiro parágrafo no pgvector (índice HNSW). Agrupamento incremental: artigo novo busca
os vizinhos entre histórias ativas na janela; acima do limiar entra na história, senão abre uma nova.
Exemplo: "Reality X estreia em março" (PT) e "Reality X premieres in March" (EN) caem na mesma história.
Cuidado: tópico com muitas histórias parecidas (ex.: dez eliminações num reality) confunde similaridade com
igualdade. Por isso o golden set do T1 tem pares parecidos que são histórias diferentes.

Implementado no T1 (2026-12-26): vetores em `core.article_embedding` (HNSW por cosseno; manchete e manchete + texto),
histórias em `core.story` / `core.story_article` por `tracker.stories.assign`. Método padrão `centroid-v2`: o artigo
novo é comparado com a **média** da história (0,25 letras com a manchete do líder + 0,75 embedding), com janela de
72 h desde o último artigo e teto de 7 dias desde o primeiro. B-cubed no holdout do Divinity: 0,79 (líder: 0,72).
Números e lições (deriva, limiar sensível) em `docs/dedup/golden_pares.md`.

## 4. Novidade

A história nova é comparada com a **timeline do tópico** (fatos já entregues). Saída: `new | update | repeat` e,
em `update`, só os fatos novos. Exemplo: "elenco confirmado" já entregue; artigo que repete o elenco e acrescenta
"estreia adiada" é `update` com um fato novo, não repetição.

## Métricas

- Camadas 2–3: precisão, recall e F1 sobre pares rotulados; B-cubed sobre os clusters; limiar escolhido por curva.
- Camada 4: acurácia de `new/update/repeat`; grounding (todo fato novo tem trecho de fonte).
- Produção: taxa de feedback "repetido" por semana (T3–T4).
