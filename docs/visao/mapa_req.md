# Mapa req.txt → componente

Fonte: `../projects/agentic_ai/req.txt`. Estágios T* = este projeto. L* = `../lol_agent`, N* = `../market_events_agent`.

| Item do req | Onde aqui | Estágio | Também em |
|---|---|---|---|
| Prompt engineering, structured output | `TopicSpec`, `StoryUpdate` | T2 | L1, N1 |
| Classificação com LLM (taxonomia versionada) | triagem: relevância + categoria `categories-v2` | T2 | — |
| LangGraph, estado, checkpointing | grafo do agente; checkpointer na operação contínua | T2, T4 | L1, L5 |
| **Embeddings, vetorização, banco vetorial** | dedup semântico no pgvector (HNSW) | T1 | L6 |
| RAG, hybrid search, reranking, recuperação contextual | perguntas sobre o histórico do tópico | T5 | L6 |
| GraphRAG / knowledge graph | grafo de entidades do tópico | T6 | L6 (opcional) |
| Multi-agente supervisor/worker | pesquisador, verificador, redator | T6 | L4, N3 |
| **Memória longa e consolidada** | estado do tópico + memória do usuário via feedback | T5 | L8, N5 |
| **Reflection / Reflexion** | autocrítica antes da entrega; lições por feedback com gate no holdout | T2, T5 | N5 (reflexão) |
| Human-in-the-Loop | confirmação do `TopicSpec`; aprovação de alerta | T2, T4 | L5, N5 |
| **FastAPI, APIs REST para IA** | API e web desde o T3 (primeiro produto com usuário) | T3 | L8 |
| Mensageria, assíncrono, distribuído | `asyncio` no agente (histórias em paralelo) e na API; coletores assíncronos; fila + workers + agendador | T2, T3, T4 | L5, N5 |
| Observabilidade (LangSmith) | tracing desde o T2 | T2 | L1, N1 |
| Avaliação de agentes | pares de dedup, novidade, grounding, feedback real | T1–T5 | todos |
| Segurança: prompt injection, menor privilégio | texto web como dado; roles separados | T2, T8 | L8, N1 |
| MCP, A2A | servidor MCP; A2A com market | T7 | L3, X |
| Docker, CI/CD, IaC | CI com eval gate; Terraform/K8s opcional | T8 | L8 |
| Model routing/fallback, FinOps | custo por tópico | T8 | L8 |
| OAuth 2.0 | API multiusuário | T8 | L3 |
| Red teaming | injection em artigo, tópico malicioso | T8 | L8 |

Em negrito: o que este projeto cobre melhor que os irmãos. O principal diferencial é ser um **produto contínuo
com usuário real** (feedback, operação diária), não só um experimento.

Lacunas que continuam: Azure/Bedrock, LlamaIndex/Semantic Kernel/AutoGen, Databricks, vLLM/open-weight.
