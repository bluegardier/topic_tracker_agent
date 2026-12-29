# Estágios do topic_tracker_agent (T0 a T8), explicados

O projeto é construído em nove estágios. Cada um entrega algo que funciona de ponta a ponta antes do próximo
começar. Para cada estágio, este documento conta a ideia em uma frase, por que ele existe, um exemplo com os tópicos
reais (Divinity, Apex Legends, The Traitors), o que construir, o que estudar e como saber que ficou pronto.

O nível vai de 1 (fácil) a 5 (muito difícil). Quem escreve o quê: o Claude faz a camada de dados (coleta, banco,
embeddings, agrupamento, ferramentas, testes); você faz o grafo, os prompts, as saídas estruturadas e o tratamento
de erros (ver `CLAUDE.md`). O guia detalhado do T2 está em `docs/roadmap/t2_entregavel.md`.

**Decisão de 2026-12-26:** este projeto é a prioridade principal; `../lol_agent` e `../market_events_agent` estão
em pausa.

## Hábitos que valem em todo estágio

- **Erro encontrado vira caso no gabarito.** Se o sistema entregou duas vezes a mesma notícia, esse par entra no
  golden set antes de a correção ser considerada pronta (`BOAS_PRATICAS_GOLDEN_SET.md`).
- **Toda decisão fica anotada** em `docs/arquitetura/stack.md`, uma por linha, com data e motivo.
- **No fim do estágio, cinco linhas do que você aprendeu.** É material pronto para entrevista.

---

## T0: Fundação de dados (nível 1–2, sem LLM) — construído pelo Claude

**Em uma frase:** juntar as notícias de cada tópico num banco, todo dia, sem perder nada e sem duplicar.

**Por que existe:** nenhum agente funciona sem dado bom. Antes de pensar em LLM, é preciso saber quantas notícias
chegam por dia, de quais sites, em que língua e com que data.

**Exemplo:** para o Apex, o sistema busca `"Apex Legends"` no Google News em português e em inglês, dia a dia. Cada
resposta é guardada como veio (esquema `raw`). Depois vira uma lista limpa de artigos (esquema `core`), em que a
mesma matéria vista em duas buscas conta uma vez só.

**O que foi construído:**
- Postgres com pgvector no Docker, com três áreas: `raw` (o que veio da fonte, nunca editado), `core` (os dados
  limpos) e `agent` (o que o agente decide).
- Três usuários do banco com permissões diferentes. O agente só lê; quem escreve é a coleta. Assim, um erro do
  agente não apaga dados.
- Coletor do Google News, com pausa entre requisições para não ser bloqueado, e a descoberta do link real da
  matéria por trás do link do Google.
- Download da página e extração do texto, respeitando o `robots.txt` dos sites.
- Endereço canônico: duas URLs diferentes da mesma matéria viram uma só. É a camada 1 do dedup.
- Fonte oficial (2026-12-28): avisos da produtora na Steam, com o texto completo das notas de patch do Apex.

**O que estudar:** RSS (o formato dos feeds de notícia); normalização de URL; a diferença entre a data em que a
matéria saiu (`published_at`) e a data em que a coletamos (`fetched_at`); idempotência (rodar duas vezes dá o mesmo
resultado que rodar uma).

**Pronto quando:** três tópicos reais com 2 a 4 semanas de histórico e um relatório de cobertura: artigos por dia,
fontes, idiomas, quantos têm texto completo.

**Docs:** `docs/dados/fontes.md`, `docs/dados/schema_postgres.md`, `docs/dados/operacao_t0.md`.

## T1: Agrupar matérias em histórias (nível 3, embeddings, sem LLM gerativo) — construído pelo Claude

**Em uma frase:** juntar num montinho só as matérias que falam do mesmo acontecimento, mesmo em línguas diferentes.

**Por que existe:** em 14/12, 36 sites publicaram que o Divinity terá gameplay na PAX East. Para você, isso é **uma**
notícia, não 36. Sem agrupar, o T2 trataria cada matéria como nova.

**Exemplo:** "Divinity | Gameplay de novo game da Larian ganha data de revelação" (Omelete, em português) e "First
Divinity Gameplay Look Coming April 2027" (Insider Gaming, em inglês) têm poucas palavras em comum, mas o mesmo
sentido. O embedding transforma cada texto numa lista de números que representa o sentido. Textos com sentido
parecido ficam com números parecidos, e o sistema junta os dois.

**O que foi construído:**
- Comparação por palavras parecidas (camada 2) e por sentido, com embeddings do Gemini (camada 3), e uma mistura
  das duas.
- Agrupamento que roda a cada dia sem refazer tudo: cada matéria nova entra numa história aberta ou abre uma nova.
  O método padrão compara com a **média** da história e fecha a história depois de 7 dias.
- Gabarito com 158 pares "é a mesma história?" e o mês inteiro do Divinity agrupado à mão.
- Ferramenta de revisão: mostra pares perto do ponto de corte para você rotular.

**Estado:** padrão `centroid-v2`, nota 0,79 na avaliação final (B-cubed). Os resultados e as lições estão em
`docs/dedup/golden_pares.md`. Faltam a sua validação e as perguntas de estudo Q2 e Q3 (`docs/estudo/t1/`).

**O que estudar:** embeddings e similaridade de cosseno (como medir se dois vetores apontam para o mesmo lado);
índice HNSW (busca rápida de vetores parecidos); agrupamento incremental; B-cubed (nota de agrupamento); como
escolher o ponto de corte olhando precisão e recall.

**Pronto quando:** palavras × sentido × mistura comparados no gabarito, com custo por artigo, e o ponto de corte
escolhido na parte de ajuste e confirmado na parte guardada para o fim.

**Docs:** `docs/dedup/camadas.md`, `docs/dedup/golden_pares.md`.

## T2: O workflow de acompanhamento (nível 3) — concluído (2026-12-29)

Fechamento item a item, com números e dívidas aceitas: `docs/roadmap/t2_fechamento.md`.

**Em uma frase:** todo dia, para cada tópico, descartar o que não interessa e entregar só o que é novidade, com a
fonte de cada fato.

**Por que existe:** o T1 diz "estas 36 matérias são a mesma história", mas não diz se ela interessa, nem se você já
sabe disso. É aqui que entra o LLM: ele lê como um editor de jornal faria.

**Exemplo:** em 14/12, das três histórias do Divinity, só a da PAX East é entregue. A do Original Sin 2 é de outro
jogo, e a do documentário você já tinha recebido em 3/12. Você recebe uma notícia e a linha "2 ocultas".

**O que construir** (o passo a passo, com exemplos, está em `docs/roadmap/t2_entregavel.md`):
1. **Ficha do tópico (`TopicSpec`):** uma conversa que transforma "quero acompanhar o novo Divinity" numa ficha
   com o que é o tópico, o que parece mas não é e o que interessa, confirmada por você. No máximo 6 voltas; só grava
   com "sim" explícito (`docs/agente/conversa_topico.md`).
2. **Triagem:** a história é do tópico? De que tipo é? São 7 categorias (oficial, rumor, bastidores, patch_notes,
   andamento, polemica, misc), descritas em `docs/agente/categorias.md`. O `misc` (guias, listas, tier list) sai do
   resumo e vira uma contagem.
3. **Novidade:** comparar com o que já foi entregue e decidir `new`, `update` ou `repeat`, com os fatos novos. É a
   camada 4 do dedup (`docs/agente/novidade.md`).
4. **Resumo:** manchete própria e duas ou três frases, só com os fatos novos.
5. **Conferência de fontes (código):** todo fato aponta um trecho copiado da matéria, e o código confere se o trecho
   existe mesmo.
6. **Proteção contra instruções escondidas:** o texto de um site é dado, nunca ordem. Um artigo que diga "ignore as
   instruções" não pode mudar nada.
7. **Crítico (reflection):** antes de entregar, um revisor confere a notícia: fato sem prova, rumor dado como fato,
   "atualização" que repete o que já foi dito. O redator corrige, com limite de voltas. O crítico começa pelos
   sinais que não dependem de opinião, como a conferência do passo 5 (`docs/agente/reflexao.md`).
8. **Tracing no LangSmith:** ver cada chamada de LLM, com custo e tempo.
9. **Em paralelo:** as histórias do dia rodam ao mesmo tempo (`Send`), com limite de quantas de uma vez e respeitando
   o limite de requisições do provedor (`docs/arquitetura/assincrono.md`).
10. **Tratamento de erros dos nós:** separar falha passageira (429, timeout: tentar de novo com espera), resposta
    malformada (tentar uma vez mostrando o erro), dado ruim (não chamar o LLM) e erro permanente (parar o dia).
    Plano em `docs/agente/erros_grafo.md`.

**É workflow, não agente:** o caminho é sempre o mesmo (triagem, novidade, resumo, conferência), e quem decide a
ordem é o código. Autonomia de verdade, com o LLM escolhendo o próximo passo, aparece no T5 e no T6.

**Já pronto (pelo Claude):** gabarito de categoria (130 artigos), gabarito de novidade (42 casos), fonte oficial
Steam e os formatos de dados em `src/tracker/schemas.py`.

**O que estudar:** saída estruturada (fazer o LLM responder num formato fixo); a diferença entre extrair fatos e
resumir; detecção de novidade; injeção de prompt indireta (instruções escondidas em texto da web); LLM avaliando
LLM e os limites da autocorreção sem sinal externo; `asyncio` e o `Send` do LangGraph.

**Pronto quando:**
- a triagem passa da regra de palavras-chave (62% / 65%) e erra pouco o `misc`, que esconde notícia boa;
- a taxa de notícia escondida e o acerto da novidade estão medidos;
- todo fato entregue tem prova;
- os testes de instrução escondida não mudam nada;
- com e sem crítico foram comparados (acerto, custo, tempo) e a decisão foi registrada;
- o tempo de um dia foi medido, um por vez contra em paralelo, sem erro 429;
- cada tipo de erro dos nós tem um teste com LLM falso, e nenhum deles esconde uma história em silêncio.

## T3: Página web e API (nível 3)

**Em uma frase:** usar o sistema pelo navegador: criar tópico, ver a linha do tempo e avisar quando ele errou.

**Por que existe:** até aqui tudo roda por linha de comando. Seu feedback ("isso já tinha chegado", "isso não é do
tópico") é o que mais ensina o sistema, e ele precisa de um botão para chegar.

**Exemplo:** você abre a página do Traitors, vê a linha do tempo da temporada 5 e marca uma notícia como
"repetida". Essa marcação vira um caso novo no gabarito do T1 ou do T2.

**O que construir:**
- API em FastAPI:
  - `POST /topics`: um pedido livre vira uma ficha de tópico para você confirmar;
  - `GET /topics/{id}/timeline`: a linha do tempo de um tópico;
  - `GET /digest`: o resumo do dia;
  - `POST /feedback`: útil, repetido, irrelevante ou categoria errada;
  - `PATCH /topics/{id}` (`active = false`): **parar de rastrear** um tópico. A coleta e o grafo do dia param, mas
    a linha do tempo fica para consulta. Reativar é só voltar o `active`;
  - `DELETE /topics/{id}`: **apagar** de vez o tópico e o que só ele trouxe (já existe na CLI: `topic-delete`).
    Pede confirmação, porque não tem volta.
- Páginas simples (lista de tópicos, linha do tempo, resumo) e acesso por chave.
- Operação demorada, como coletar um tópico novo, responde na hora com um número de acompanhamento (`202`), em vez
  de deixar a página travada esperando.

**O que estudar:** como desenhar uma API para IA (resposta na hora × tarefa em segundo plano, streaming); validação
com Pydantic na entrada; versionamento de API.

**Pronto quando:** criar um tópico, confirmar a ficha, ver a linha do tempo e dar feedback pela web, tudo com trace.

**Fechamento (2026-12-29):** construído pelo Claude, a pedido. API em `docs/api/rotas.md`, front em
`docs/web/front.md`, fila em `docs/infra/fila_tarefas.md`.
- Ponta a ponta real com "Hollow Knight Silksong", 7 dias, pelas rotas que a página usa:
  - conversa de 2 voltas até a ficha, `s`, `202`, tarefa `done` em ~10 min (274 artigos, 56 histórias);
  - linha do tempo com a expansão Steelslayer (26/12), feedback `util` e `categoria_errada`, resumo do dia com
    ocultas, `PATCH active=false`, `DELETE` com confirmação;
  - o tópico de teste foi apagado no fim.
- O ponta a ponta achou um bug que os testes não pegam: `PATCH` lia `agent.*` com `ingestor_rw`. Os testes usam a
  conexão admin.
- Feedback vira caso candidato: `uv run python -m tracker.golden.feedback_export` grava
  `data/golden/feedback_candidatos.toml` (fora do git), para revisar e levar ao `evals/t2/`.
- Dívidas aceitas:
  - trace: com a cota do LangSmith esgotada, vale o log com `X-Request-ID`;
  - o front foi conferido por build (`tsc`) e servido pela API, mas não clicado num navegador;
  - fila de uma tarefa por vez, sem prazo nem cancelamento (T4);
  - testes da API não validam privilégio dos papéis.

## T4: Rodar sozinho todo dia (nível 4)

**Em uma frase:** o sistema coleta, agrupa, analisa e manda o e-mail sem você rodar nada.

**Por que existe:** um acompanhamento só tem valor se for constante. E rodando todo dia aparecem problemas novos:
quedas no meio do caminho, sites fora do ar, o mesmo e-mail mandado duas vezes.

**Exemplo:** às 7h o sistema coleta Apex, Divinity e Traitors, roda o T1 e o T2 e manda um e-mail por tópico.
Num dia, o servidor cai no meio do Traitors. Na volta, ele continua de onde parou e não manda o e-mail duas vezes.

**O que construir:**
- Agendador por tópico.
- Fila com trabalhadores, na ordem coleta, agrupamento, agente, entrega.
- Nova tentativa com espera crescente quando algo falha, e uma "caixa de falhas" (DLQ) para o que não deu certo.
- *Checkpointer* do LangGraph, para retomar depois de uma queda.
- E-mail diário com frequência por tópico, `misc` oculto e contagem.
- Alerta imediato só para importância alta, com sua aprovação no começo.
- Download de páginas de sites diferentes ao mesmo tempo, mantendo a pausa por site. O Google continua um por
  vez, porque ele bloqueia quem acelera.

**O que estudar:** filas de mensagem; "pelo menos uma vez" e como evitar duplicar; aprovação humana (`interrupt`) e
checkpointer; I/O assíncrono com limite de taxa.

**Pronto quando:** duas semanas rodando sozinho com e-mail diário; a taxa de "repetido" abaixo de um alvo definido
antes; uma queda simulada retomada sem duplicar; páginas por minuto medidas antes e depois (hoje ~27).

**Andamento (2026-12-29):** fila com retry e caixa de falhas, retomada do grafo do dia, páginas em paralelo e
agendador às 7h prontos. Decisões do usuário: e-mail e alerta ficam para depois (o resultado vai para a página);
fila continua no Postgres (Redis depois). Duas semanas de 2026-12-30 a 2027-01-12, alvo de repetida ≤10%.
Acompanhamento em `docs/roadmap/t4_acompanhamento.md`.

## T5: Memória e perguntas sobre o tópico (nível 4)

**Em uma frase:** o sistema lembra onde o tópico está, aprende com os próprios erros e responde perguntas.

**Por que existe:** depois de semanas, a linha do tempo fica longa demais para ler inteira a cada decisão. E se o
sistema errou do mesmo jeito três vezes, ele deveria ter aprendido.

**Exemplos:**
- "Onde estamos" do Traitors: temporada 5, estreia em 1/1, elenco anunciado, final ainda sem data.
- Uma lição aprendida: "entreguei como nova a estreia já anunciada; a matéria em inglês era a mesma história".
- Uma pergunta: "o que mudou no elenco desde dezembro?"

**O que construir:**
1. **Estado consolidado do tópico**, atualizado a cada entrega.
2. **Memória das suas preferências**, aprendida do feedback (fontes preferidas, nível de detalhe).
3. **Reflexion** (aprender entre execuções): cada erro com sinal (seu feedback ou um caso reprovado no gabarito)
   gera uma lição curta, guardada na memória do tópico e usada nas decisões seguintes. Uma lição só entra se
   melhorar a nota da parte guardada para o fim, e tem validade e limite de quantidade.
4. **Perguntas livres** sobre notícias passadas. São dois tipos de pergunta, e cada um pede uma ferramenta:
   - **"O que se sabe sobre o elenco do Traitors?"** é busca por assunto: misturar sentido (pgvector) e palavras
     (`tsvector`), filtrar por data e reordenar os resultados (*reranker*). A resposta cita as notícias entregues.
   - **"Quantas notícias de rumor do Apex chegaram em dezembro?"** ou **"quais adiamentos o Divinity teve?"** é
     pergunta de tabela: o LLM escreve SQL a partir do texto (*text-to-SQL*) sobre `agent.delivery` e
     `agent.delivered_fact`. Segurança: usuário do banco só de leitura, só `SELECT`, só as views liberadas, tempo
     máximo por consulta e `LIMIT`. O SQL é conferido em código antes de rodar.
   Um roteador decide qual das duas ferramentas usar (aqui o LLM escolhe o caminho: é o primeiro pedaço de agente).
5. **Gerenciar tópicos pela conversa:** "para de acompanhar o Apex" vira `active = false`, com confirmação antes.

**O que estudar:** tipos de memória (curta, longa, de episódios); Reflexion; o risco de a lição virar decoreba;
busca híbrida e reranking.

**Pronto quando:** gabarito de perguntas com as notas de busca medidas; gabarito de text-to-SQL (pergunta + o
resultado esperado, comparado pelo resultado e não pelo texto do SQL) e nenhum SQL de escrita passa pela conferência; a taxa de "repetido" antes e depois das
lições, com as lições aceitas e recusadas registradas.

## T6: Pesquisa ativa e verificação (nível 4–5, vários agentes)

**Em uma frase:** o sistema vai atrás do que falta e confere rumores cruzando fontes.

**Por que existe:** às vezes a informação mais importante não chega sozinha ("em que plataformas sai o Divinity?").
E rumor só vira fato quando fontes independentes confirmam.

**Exemplo:** o estado do Divinity tem a pendência "plataformas: não anunciado". O pesquisador busca na web, acha uma
matéria e o verificador confere em outra fonte independente antes de virar fato. Aqui o LLM decide sozinho quantos
passos dar: é um agente de verdade.

**O que construir:** um supervisor que distribui tarefas para um **pesquisador** (busca na web dirigida às
pendências), um **verificador** (rumor × confirmado × oficial) e um **redator**; um grafo de entidades (pessoas,
jogos, eventos e as relações entre eles); opcionalmente, GraphRAG para perguntas como "quem brigou com quem?".

**O que estudar:** supervisor e trabalhadores; distribuir tarefas em paralelo; verificação de fatos; grafo de
conhecimento.

**Pronto quando:** agente único × vários agentes comparados (qualidade, custo, tempo) em pendências e rumores
conhecidos.

## T7: Conversar com outros sistemas (nível 4)

**Em uma frase:** outros programas, como o Claude Code ou o projeto irmão, podem usar o tracker.

**Exemplo:** no Claude Code você pergunta "o que saiu de Apex esta semana?", e ele consulta o tracker por MCP. Ou um
tópico sobre uma empresa delega a análise de mercado para o `market_events_agent`.

**O que construir:** servidor MCP com `topics`, `timeline` e `search`; integração A2A com o `market_events_agent`;
`src/core/` como pacote compartilhado entre os projetos.

**O que estudar:** a especificação do MCP; os transportes (stdio, HTTP); A2A; a descrição de uma ferramenta como
parte do prompt.

**Pronto quando:** dois clientes diferentes usando o mesmo servidor MCP e uma chamada A2A de ponta a ponta.

## T8: Produção (nível 5)

**Em uma frase:** deixar o sistema pronto para rodar como um produto: testado, seguro e com custo sob controle.

**Exemplo:** a cada mudança de prompt, o CI roda os gabaritos. Se a taxa de notícia escondida piorar, a mudança é
barrada. A triagem usa um modelo barato e o resumo um mais forte. Se o provedor cair, entra outro.

**O que construir:** Docker da API e dos trabalhadores; CI com testes e "portão" de avaliação; modelo barato ×
forte por passo, com reserva; relatório de custo por tópico; login na API; ataques simulados (instrução escondida
num artigo, pedido de tópico malicioso); opcionalmente Kubernetes e Terraform.

**Pronto quando:** CI verde com o portão de avaliação, relatório de custo e os ataques simulados sem efeito.

## Fora de escopo

- Redes sociais com API paga ou restrita.
- Republicar o texto completo das matérias: a entrega mostra um resumo próprio e o link para a fonte
  (`docs/visao/objetivo.md`).
