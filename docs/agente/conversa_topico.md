# Grafo de conversa: do pedido livre à ficha do tópico (T2, passo 1)

O terceiro grafo do projeto. Os outros dois (dia e história, em `src/tracker/graph.py`) rodam sozinhos todo dia; este
conversa com o usuário, uma vez por tópico, e termina com a ficha (`TopicSpec`) gravada no banco.

## A ideia, com uma analogia

É o atendente de uma assinatura de clipping. Você diz "quero acompanhar o novo Divinity". Ele não sai anotando: faz
as perguntas que faltam ("o Original Sin 2 entra?"), lê a ficha em voz alta e só fecha o pedido quando você diz "é
isso". Se a conversa não chega a lugar nenhum, ele encerra sem cadastrar nada.

## Duas garantias diferentes (e quem cuida de cada uma)

| Garantia | Pergunta | Quem garante |
|---|---|---|
| **Formato** | os campos existem e têm o tipo certo? | Pydantic, sozinho |
| **Completude** | a ficha tem o mínimo para funcionar? | validadores no Pydantic + uma função de "o que falta" em código |
| **Aprovação** | é isso que o usuário quer? | só o usuário, numa resposta explícita (`interrupt`) |

**O Pydantic resolve o formato, mas não a completude.** `TopicSpec(slug="divinity", name="Divinity", entities=[],
exclusions=[], interests=[])` é válido para ele: listas vazias são listas. Por isso a ficha precisa de regras a mais:

- no próprio modelo (`Field`): `slug` com o padrão do banco (`^[a-z0-9_]+$`, mesmo CHECK de `core.topic`),
  `name` não vazio, `entities` com pelo menos 1 item (`min_length=1`);
- numa função em código, `missing(spec) -> list[str]`, o que falta para coletar: termos de busca em pt e en
  (ver "Lacuna no TopicSpec" abaixo), slug que já existe no banco, exclusões vazias quando o tópico tem um vizinho
  óbvio (aí não é erro, é pergunta: "o Original Sin 2 entra?").

E nenhuma regra substitui a aprovação: uma ficha completa ainda pode ser a ficha errada. **Só grava com "sim"
explícito.** O LLM nunca decide sozinho que o usuário aprovou.

## O desenho (no máximo 6 voltas)

Uma volta = o sistema fala e o usuário responde.

```
START
  │
entender (LLM: TopicSpec rascunho)      lê o pedido e as respostas até aqui
  │
conferir (código: missing)
  │── falta algo ──> perguntar (interrupt: "o Original Sin 2 entra?") ──┐
  │ completa                                                             │
  ▼                                                                      │
propor (interrupt: mostra a ficha e pergunta "confirma?")                │
  │                                                                      │
interpretar resposta (LLM: aprovar | corrigir | cancelar)                │
  │── corrigir ──────────────────────────────────────────────────────────┤ volta para entender
  │── cancelar ──> END (nada gravado)                                     │
  │ aprovar                                                              │
  ▼                                                     turns = 6 ───────┴──> desistir ──> END (nada gravado)
gravar (código: core.topic + buscas + ficha)
  │
 END
```

- **Estado:** `messages` (histórico, com o reducer `add_messages`), `draft: TopicSpec | None`, `missing: list[str]`,
  `turns: int`, `status`.
- **Limite de 6 voltas:** cada `interrupt` soma 1. Na 6ª sem aprovação, o grafo encerra e diz o que faltou ("não
  cheguei a uma ficha: faltou decidir se o Original Sin 2 entra"). Nada é gravado.
- **`interrupt` precisa de checkpointer:** o grafo pausa, guarda onde estava e continua quando a resposta chega
  (`Command(resume=resposta)`). Para a CLI, `MemorySaver` basta; para a API do T3, um checkpointer no Postgres.
- **Interpretar a resposta é outro LLM pequeno** (saída estruturada `{acao, correcoes}`), porque "pode tirar o BG3
  e manda" é aprovação com correção. Na dúvida entre aprovar e corrigir, é corrigir: mostra a ficha de novo.

## Exemplo de ponta a ponta

1. Usuário: "quero acompanhar o novo Divinity". `entender` faz o rascunho; `conferir` vê que não há exclusões e que
   existe um vizinho óbvio. `perguntar`: "O Divinity: Original Sin 2 entra?" (volta 1)
2. Usuário: "não, só o novo". `entender` põe a exclusão; `conferir` passa. `propor` mostra a ficha. (volta 2)
3. Usuário: "sim". `interpretar` diz aprovar; `gravar` cria o tópico. Fim com 2 voltas.

## Lacuna no TopicSpec (decidir antes de escrever o grafo)

A coleta (T0) precisa dos **termos de busca por edição** (`core.topic_query`: `pt = "Divinity Larian"`,
`en = "Divinity Larian"`), e o `TopicSpec` atual não tem esse campo. O roadmap previa "termos por edição". Sem ele, o
grafo produz uma ficha que o sistema não consegue coletar. Proposta: `queries: dict[str, list[str]]` (idioma →
termos), proposto pelo LLM e mostrado na ficha para aprovação. Os campos `entities` e `interests` também não têm onde
ficar no banco: hoje o `core.topic` guarda nome, pedido e `exclude_terms`, e a ficha completa só existe em
`evals/t2/topic_specs.toml`. Falta uma coluna (`core.topic.spec jsonb`) na camada de dados.

## Como saber que está bom

Um punhado de conversas escritas à mão (pedido + respostas do usuário + ficha esperada), rodadas com as respostas
injetadas no lugar do usuário:
- o Divinity precisa excluir o Original Sin 2;
- um pedido vago ("quero saber de jogos") precisa virar pergunta, não ficha;
- "cancela" no meio não grava nada;
- 6 respostas evasivas encerram sem gravar.
