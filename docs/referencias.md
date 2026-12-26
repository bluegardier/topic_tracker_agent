# Referências

## Fontes de dados

- Google News RSS (busca): `https://news.google.com/rss/search?q=<termo>&hl=pt-BR&gl=BR&ceid=BR:pt-419`
- GDELT DOC 2.0 API: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
- trafilatura (extração de texto): https://trafilatura.readthedocs.io

## Dedup e agrupamento

- pgvector (HNSW, IVFFlat, operadores de distância): https://github.com/pgvector/pgvector
- Broder, "On the resemblance and containment of documents" (MinHash), 1997.
- Charikar, "Similarity estimation techniques from rounding algorithms" (SimHash), 2002.
- Topic Detection and Tracking (TDT): linha de pesquisa clássica de "first story detection" e agrupamento de notícias.
- Amigó et al., "A comparison of extrinsic clustering evaluation metrics" (B-cubed), 2009.

## Agente e RAG

- Madaan et al., "Self-Refine" (2023); Shinn et al., "Reflexion" (2023); Huang et al., "LLMs Cannot Self-Correct
  Reasoning Yet" (ICLR 2024). Resumo em `docs/agente/reflexao.md`.
- LangGraph (checkpointer, interrupts, `Send`): https://langchain-ai.github.io/langgraph/
- Anthropic, "Contextual Retrieval" (2024): recuperação contextual e hybrid search com BM25.
- Microsoft GraphRAG: https://github.com/microsoft/graphrag

## Projetos irmãos

- `../market_events_agent/src/market/dedup.py`: `story-v1`, baseline lexical da camada 2.
- `../lol_agent/BOAS_PRATICAS_GOLDEN_SET.md`: origem do checklist deste projeto.
