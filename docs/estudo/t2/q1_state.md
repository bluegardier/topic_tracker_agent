# T2 · Q1: o que vai no State

**Pergunta:** monte a tabela `passo | lê | escreve` (triagem, novidade, resumo, conferência, crítico). O que fica no
state de uma história e no state do dia (`Send`)? Como os resultados paralelos se juntam? O `TopicSpec` nasce em
toda execução ou uma vez só?

**Status:** aberta (1/3)

## Tentativas

1. (2026-12-28) Triagem lê `messages`, `intent`, `topic` (Divinity, Apex ou Traitors), `headline`, `summary`,
   `relevant`, `category`. Os três primeiros seriam o `TopicSpec`; o resto, uma classe nova.
   Comentário: acertou ao separar "o que é do tópico" de "o que é resultado da história", e `relevant` + `category`
   numa classe própria. Mas misturou dois fluxos (a conversa que cria o tópico × a execução diária) e as colunas
   "lê" e "escreve". `topic` não se classifica entre três: cada execução já é de um tópico. `headline` e `summary`
   são do resumo. Pista: refazer só a linha da triagem olhando o JSON de entrada em `docs/roadmap/t2_entregavel.md`.

## Resposta detalhada
