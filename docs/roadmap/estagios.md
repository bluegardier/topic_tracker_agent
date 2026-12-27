# Estágios do topic_tracker_agent (T0–T8)

Quem implementa é o usuário (com a exceção da camada de dados, ver `CLAUDE.md`). Cada estágio diz **o que**
construir e **o que** estudar, sem código. Nível: 1 (fácil) a 5 (muito difícil). Cada estágio roda de ponta a
ponta antes do próximo.

**Decisão de 2026-12-26:** este projeto é a prioridade principal; `../lol_agent` (L1 com pendências) e
`../market_events_agent` (N2 redesenhado) ficam em pausa.

## Hábitos em todo estágio

- Bug encontrado vira caso no golden set (`BOAS_PRATICAS_GOLDEN_SET.md`).
- Uma decisão por linha em `docs/arquitetura/stack.md`, com data e motivo.
- No fim do estágio, 5 linhas do que aprendeu (material de entrevista).

---

## T0: Fundação de dados (nível 1–2, sem LLM)

- **Construir:** Docker Compose com Postgres + pgvector; schemas `raw`/`core`/`agent`; roles `ingestor_rw`,
  `agent_ro`, `agent_rw`; tabela `core.topic` (termos de busca, idiomas, exclusões, criado à mão por enquanto);
  coletor Google News RSS com rate limit (GDELT opcional: medido quase vazio); resolução do link do Google News
  (opcional, com limite); extração de texto;
  URL canônica (camada 1); transformação `raw → core` idempotente; CLI de coleta manual por tópico.
- **Estudar:** RSS/Atom, normalização de URL, `published_at` × `fetched_at`, idempotência, extração de conteúdo de HTML.
- **Pronto quando:** 3 tópicos reais (ex.: um reality, um jogo, um tema político) com 2–4 semanas de backfill e
  relatório de cobertura (artigos/dia, fontes, idiomas, % com texto completo, diferença entre datas).
- **Docs:** `docs/dados/fontes.md`, `docs/dados/schema_postgres.md` (novo).

## T1: Agrupamento de histórias (nível 3, embeddings, sem LLM gerativo)

**Estado (2026-12-26): construído pelo Claude.** Lexical × semântico × híbrido e líder × centroide medidos;
padrão `centroid-v2` (B-cubed holdout 0,79). Falta a validação do usuário e as perguntas de estudo (`docs/estudo/t1/`).

- **Construir:** baseline lexical (camada 2, ideia do `story-v1` do market); embeddings Gemini no pgvector com
  índice HNSW (camada 3); agrupamento incremental com janela; versão híbrida (lexical + semântica).
  Golden set de ~150 pares "mesma história?" com pares PT × EN e pares parecidos que são histórias diferentes.
  Ferramenta de revisão de pares por faixa de similaridade (como o `--review` do market).
- **Estudar:** embeddings, similaridade de cosseno, HNSW × IVFFlat, near-duplicate detection (MinHash/SimHash),
  clustering incremental, métricas de cluster (B-cubed), escolha de limiar por curva precisão × recall.
- **Pronto quando:** lexical × semântico × híbrido comparados no golden set (F1 de pares, B-cubed, custo por artigo),
  limiar escolhido no desenvolvimento e confirmado no holdout.
- **req:** embeddings, vetorização, bancos vetoriais, avaliação.
- **Docs:** `docs/dedup/camadas.md`, `docs/dedup/golden_pares.md` (novo).

## T2: Agente de acompanhamento (nível 3)

- **Construir:**
  1. Pedido livre → `TopicSpec` Pydantic (entidades, termos por edição, exclusões, o que interessa) com confirmação humana.
  2. Triagem por história (modelo barato): relevância ao tópico + categoria `categories-v2` (oficial, rumor,
     bastidores, patch_notes, andamento, polemica, misc), em `docs/agente/categorias.md`. Misc sai do resumo com contagem.
  3. Novidade contra a timeline do tópico: `new | update | repeat` e os fatos novos (camada 4). Regras e golden
     em `docs/agente/novidade.md` (golden pronto em 2026-12-27; métrica principal: taxa de notícia escondida).
  4. Resumo `StoryUpdate{headline, summary, new_facts[], sources[], novelty, importance, confidence}`.
  5. Grounding: todo fato novo aponta um trecho de artigo; conferência em código.
  6. Guardrails: texto web é dado, nunca instrução (delimitação, validação de saída, tools sem efeito).
  7. **Reflection** (autocrítica dentro da execução): um crítico revisa o `StoryUpdate` antes da entrega (fato sem
     trecho de fonte, `update` que repete fato já entregue, rumor dado como confirmado) e o redator corrige, no
     máximo N rodadas. O crítico usa sinais externos primeiro (a conferência de grounding em código), não só a
     opinião do próprio LLM. Ver `docs/agente/reflexao.md`.
  8. Tracing no LangSmith.
  9. **Execução assíncrona por história:** as histórias do dia rodam em paralelo (`Send` do LangGraph, nós
     `async` com `ainvoke`), com teto de concorrência (semáforo) e limitador de taxa do provedor (`docs/arquitetura/assincrono.md`).
- **Estudar:** structured output, extração × resumo, novelty detection, prompt injection indireta, LLM-as-judge,
  Self-Refine e os limites da autocorreção sem sinal externo; `asyncio` (concorrência × paralelismo), map-reduce com `Send`.
- **Pronto quando:** acurácia de novidade e taxa de grounding medidas no golden set; F1 macro de categoria e
  precisão do misc acima do baseline `regras` (misc errado esconde notícia boa); bateria de injection sem efeito;
  **com × sem reflection** comparados (grounding, acurácia de novidade, custo e latência) para decidir se fica ligado;
  latência do lote de um dia medida sequencial × assíncrona, sem 429.
- **req:** prompt engineering, structured output, function calling, LangGraph, guardrails, observabilidade.

## T3: Web/API (nível 3)

- **Construir:** FastAPI com `POST /topics` (pedido → `TopicSpec` para confirmar), `GET /topics/{id}/timeline`,
  `GET /digest`, `POST /feedback` (útil / repetido / irrelevante / categoria errada); páginas simples (lista de tópicos, timeline,
  digest); autenticação por chave. Feedback "repetido" e "irrelevante" vira caso nos golden sets do T1/T2.
  Endpoints `async` com pool `psycopg` assíncrono; operação longa (coletar um tópico novo) responde `202` com id de
  tarefa e status consultável, em vez de segurar a requisição.
- **Estudar:** design de API para IA (síncrono × job assíncrono, streaming), Pydantic na borda, versionamento de API.
- **Pronto quando:** criar um tópico, confirmar o `TopicSpec`, ver a timeline e dar feedback pela web, tudo rastreado.
- **req:** FastAPI, APIs REST, design de serviços para consumo de IA.

## T4: Operação contínua (nível 4)

- **Construir:** coletores assíncronos: `AsyncPoliteClient` (`httpx.AsyncClient`) e limitador `async` em `src/core/`;
  páginas de sites diferentes baixadas ao mesmo tempo, mantendo o intervalo por site e o robots.txt (Google segue
  sequencial: a fonte limita a taxa). Agendador por tópico; fila + workers (coleta → agrupamento → agente → entrega); idempotência por
  execução; rate limit por fonte; retry com backoff e DLQ; checkpointer do LangGraph para retomar após queda;
  **digest por e-mail** (frequência por tópico; misc oculto com contagem); alerta imediato só para `importance` alta, com aprovação humana
  (`interrupt`) no começo.
- **Estudar:** mensageria, at-least-once, backpressure, interrupts e checkpointer, HITL; I/O assíncrono com limite
  de taxa, semáforos, pools de conexão assíncronos.
- **Pronto quando:** 2 semanas rodando sozinho com e-mail diário; taxa de "repetido" medida e abaixo de um alvo
  definido antes; uma queda simulada retomada sem duplicar entrega; páginas por minuto medidas antes × depois
  dos coletores assíncronos (hoje ~27/min).
- **req:** mensageria, assíncrono, distribuído, HITL, recuperação de falhas.

## T5: Memória, Reflexion e perguntas sobre o tópico (nível 4)

- **Construir:**
  1. Estado consolidado do tópico ("onde estamos": elenco atual, datas, pendências), atualizado a cada entrega.
  2. Memória do usuário aprendida do feedback (fontes preferidas, nível de detalhe).
  3. **Reflexion** (aprendizado entre execuções): cada falha com sinal (feedback "repetido"/"irrelevante" do T3–T4,
     caso reprovado no golden set) gera uma reflexão verbal curta ("entreguei como nova a estreia já anunciada;
     a matéria em inglês era a mesma história"), guardada na memória episódica do tópico e recuperada nas
     decisões seguintes de novidade e relevância. Uma lição só entra se melhorar o holdout; tem validade,
     limite de quantidade por tópico e auditoria (de onde veio, quando, que efeito teve).
  4. Perguntas livres ("o que mudou no elenco desde março?") com hybrid search (pgvector + `tsvector`, RRF),
     filtro por data e reranker.
- **Estudar:** memória curta × longa × episódica, consolidação de memória, Reflexion, overfitting de prompt por
  lições, hybrid search, reranking, contextual retrieval.
- **Pronto quando:** golden set de perguntas com recall@k, MRR e fidelidade medidos; taxa de "repetido" antes ×
  depois das lições, com lições aceitas e rejeitadas registradas com a evidência.
- **req:** RAG, hybrid search, reranking, recuperação contextual, memória, avaliação contínua.

## T6: Pesquisa ativa e verificação (nível 4–5, multi-agente)

- **Construir:** supervisor com workers **pesquisador** (web search dirigida para lacunas do estado do tópico),
  **verificador** (rumor × confirmado × oficial, cruzando fontes independentes) e **redator**; grafo de entidades
  (pessoas, obras, eventos, relações) a partir das histórias; GraphRAG opcional ("quem brigou com quem?").
- **Estudar:** supervisor/worker, fan-out (`Send`), verificação de fatos, knowledge graph, GraphRAG.
- **Pronto quando:** agente único × multi comparados (qualidade, custo, latência) em lacunas e rumores conhecidos.
- **req:** multi-agente, GraphRAG, knowledge graph.

## T7: Interoperabilidade (nível 4)

- **Construir:** servidor MCP com `topics`, `timeline` e `search`, usado pelo agente e pelo Claude Code;
  A2A com o `market_events_agent` (tópico sobre empresa delega para ele); `src/core/` como pacote compartilhado.
- **Estudar:** spec do MCP, transportes stdio e HTTP, A2A, descrição de tool como prompt.
- **Pronto quando:** dois clientes no mesmo servidor MCP e uma chamada A2A de ponta a ponta.
- **req:** MCP, A2A, componentes reutilizáveis.

## T8: Produção (nível 5)

- **Construir:** Docker da API e dos workers; CI com testes + eval gate; model routing (barato na triagem, forte no
  resumo) e fallback; relatório de custo por tópico (FinOps); OAuth na API; red teaming (injection em artigo,
  pedido de tópico malicioso); opcional Kubernetes e Terraform.
- **Pronto quando:** CI verde com eval gate, relatório de custo e suite de red teaming passando.
- **req:** Docker, CI/CD, IaC, model routing/fallback, FinOps, OAuth, red teaming.

## Fora de escopo

- Redes sociais com API paga ou restrita; republicar texto completo de artigo (ver `docs/visao/objetivo.md`).
