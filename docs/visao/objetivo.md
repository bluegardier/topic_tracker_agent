# Objetivo

## Problema

Há vários assuntos que quero acompanhar (um reality anunciado, um jogo, uma série, uma eleição) e nenhum lugar
central para isso. As notícias chegam espalhadas, a mesma história sai em dez veículos em horários e idiomas
diferentes, e o que importa (o fato novo) se perde no meio das repetições.

## O que o agente faz

1. Recebe um pedido em texto livre: "quero acompanhar o reality X: elenco, data de estreia, polêmicas".
2. Transforma o pedido num tópico estruturado (`TopicSpec`) e pede confirmação.
3. Varre as fontes periodicamente.
4. Agrupa artigos que contam a mesma história (`docs/dedup/camadas.md`).
5. Decide, para cada história, se é **nova**, **atualização** (mesma história com fato novo) ou **repetição**.
6. Entrega só o que é novo ou atualização, resumido e com links das fontes: primeiro numa web/API própria,
   depois por e-mail.

## Casos de uso que guiam os estágios

| Exemplo | O que exercita |
|---|---|
| Reality anunciado: produção, data, elenco, brigas | timeline longa, rumor × confirmado, fato novo dentro da mesma história |
| Lançamento de jogo: trailers, adiamento, review | muitas fontes repetindo o mesmo anúncio (dedup pesado), PT × EN |
| Política: votação de um projeto de lei | conteúdo sensível, várias versões do mesmo fato, viés de fonte |
| "O que mudou no elenco desde março?" | pergunta sobre o histórico do tópico (RAG) |

## Escopo

- Notícias públicas (RSS, Google News, GDELT; web search dirigida no T6).
- Português e inglês.
- Um usuário (eu); multiusuário com OAuth só no T8.

## Fora de escopo

- Redes sociais com API paga ou restrita (X/Twitter, Instagram). Reddit pode entrar como fonte opcional.
- Republicar texto completo de artigo: a entrega mostra resumo próprio + link (`docs/dados/fontes.md`).
- Opinião do agente sobre o assunto: ele resume e diz o grau de confirmação, não toma partido.
