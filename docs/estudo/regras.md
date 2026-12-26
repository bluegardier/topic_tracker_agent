# Regras do estudo por perguntas

O Claude faz perguntas para estimular o raciocínio sobre decisões de agente (grafo, prompt, saída estruturada, fluxo de erros).
Cada pergunta vira um arquivo em `docs/estudo/<estágio>/` (ex.: `docs/estudo/t2/q1_novidade.md`).

## Regra das 3 tentativas

- Cada pergunta aceita **no máximo 3 respostas** do usuário. Sem isso o assunto vira loop e o tempo não vira conhecimento.
- Tentativa 1 e 2: o Claude comenta, corrige o que estiver longe e dá uma pista mais forte, sem entregar a solução.
- Depois da **3ª tentativa** (ou se o usuário pedir antes): resposta detalhada, e a pergunta é encerrada.
- Pedir estudo antes de responder não gasta tentativa.

## Formato de cada arquivo de pergunta

1. Pergunta original.
2. Status: `aberta (n/3)` ou `encerrada`.
3. Tentativas: resumo da resposta do usuário e do comentário do Claude.
4. Resposta detalhada (só quando encerrada).
5. Se a resposta mexe em código, prompt ou configuração: **versão antiga**, **versão correta** e **o que melhorou**.

## Divisão de trabalho

O Claude escreve funções de dados e tools. O usuário escreve grafo, prompt, tratamento de erros do fluxo
e demais decisões de agente. O Claude não edita o arquivo do grafo (`src/tracker/graph.py`, a partir do T2) sem pedido.
