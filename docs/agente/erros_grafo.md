# Tratamento de erros nos grafos (plano)

O que já existe e o que falta para que uma falha não esconda notícia, não duplique entrega e não passe em silêncio.

## O que já existe (2026-12-28)

- **LLM:** `max_retries=3` e `timeout=60` no `ChatGoogleGenerativeAI` (nova tentativa automática em falha de rede).
- **Uma história falha, o dia segue:** `process_story` pega qualquer exceção; a história vai para `hidden = "erro"`
  e a mensagem para `DayState.errors`, que aparece no resumo do dia.
- **Gravação idempotente:** rodar o mesmo dia de novo substitui a entrega (`agent.delivery`), não duplica.

## O problema do que existe

Hoje todo erro vira "erro" do mesmo jeito. Mas há tipos diferentes, e cada um pede uma reação diferente. Uma
analogia: um entregador que volta com o pacote deveria dizer se o portão estava fechado (tente mais tarde), se o
endereço não existe (não adianta voltar) ou se o pacote veio quebrado (refaça o pacote).

| Tipo | Exemplo | Reação certa |
|---|---|---|
| **Passageiro** | 429 (cota), timeout, 503 | esperar e tentar de novo, com espera crescente; `RetryPolicy` do LangGraph por nó |
| **Resposta malformada** | o LLM devolve JSON fora do formato (`ValidationError`) | tentar uma vez de novo mostrando o erro ao LLM; se falhar, caminho seguro do nó |
| **Dado ruim** | história sem artigos, texto vazio | não chamar o LLM; ocultar com motivo próprio |
| **Permanente** | chave inválida, prompt com lacuna errada (`KeyError`) | parar o dia inteiro: tentar de novo não resolve e esconderia tudo |
| **Banco** | conexão caiu no `save_day` | nada gravado (a transação desfaz); rodar o dia de novo |

## O que falta construir

1. `RetryPolicy` nos nós de LLM (passageiros), com espera crescente e limite.
2. **Caminho seguro por nó** quando a resposta vem malformada: triagem malformada vira "do tópico, categoria
   oficial" (mostrar é o lado seguro); novidade malformada vira "update sem fatos"... e aí "reprovado"? Decidir:
   esconder por falha técnica é o pior erro, então talvez entregar as manchetes cruas com aviso.
3. **Registro das falhas** numa tabela (`agent.run_error`: dia, história, nó, tipo, mensagem) para reprocessar só o
   que falhou, em vez de rodar o dia todo de novo.
4. **Erro permanente para o dia** (não vira "erro" por história).
5. Testes com LLMs falsos que levantam cada tipo de erro (o padrão de `tests/test_graph.py`).

Quem faz: pela divisão do projeto, o tratamento de erros do fluxo é do usuário (`CLAUDE.md`). Encaixe no roadmap:
fim do T2 (itens 1, 2 e 5) e T4 (itens 3 e 4, junto com fila, retry e DLQ).
