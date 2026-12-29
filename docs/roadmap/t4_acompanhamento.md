# T4: acompanhamento das duas semanas

Período: **2026-12-30 a 2027-01-12**, rodando sozinho às 7h (`docs/infra/agendador.md`). O fechamento do T4 sai
depois disso.

## Critérios registrados antes de rodar (2026-12-29)

| Critério | Alvo | Situação |
|---|---|---|
| Rodar sozinho com resultado diário | 14 dias seguidos, sem rodar nada à mão | começa em 30/12 (e-mail fica para depois; o resultado vai para a página) |
| Taxa de "repetida" | **≤10%** das entregas avaliadas | abaixo, pelo feedback na página |
| Queda simulada retomada sem duplicar | sim | **feito** em 29/12 (SIGKILL no meio de Apex 26/12) |
| Páginas por minuto, antes × depois | medir | **31,5 → 72,2** (mesmo lote real de 60 URLs, 37 sites) |

A taxa de repetida só vale com feedback. **Dar feedback todo dia** na página ("útil", "repetida", "irrelevante") é o
que mede o T4. Entrega sem feedback não entra na conta, e a cobertura aparece ao lado.

Exemplo de leitura: 3 repetidas em 40 avaliadas = 7,5%, dentro do alvo. Mas se só 40 de 120 entregas foram avaliadas
(33%), vale dizer isso junto.

## Medições feitas

- **Páginas/min** (`uv run python -m tracker.golden.pages_bench --n 60`): o mesmo lote baixado com 1 thread e com 6
  (uma por site, 3 s entre páginas do mesmo site), sem nenhum 429.
  - Na rodada real: 46 páginas em 40 s (~69/min).
  - O teto agora é o site com mais páginas no lote.
- **Retomada:** SIGKILL no meio do grafo de Apex 26/12 (16 de 17 histórias triadas).
  - Religado, retomou com **1** chamada ao Gemini.
  - `entregues + ocultas = histórias` em todos os dias, e nenhuma entrega duplicada.

## Observação da primeira rodada: triagem instável

Na rodada real, a história de Apex 3814 de 22/12 ("Nemesis and C.A.R. Nerf: Exact Numbers and Why Respawn Did It",
balanceamento, um dos interesses do tópico) saiu como `fora_do_topico`. Rodando só a triagem de novo, no mesmo dia,
ela foi entregue. O Gemini não é determinístico aqui (o modelo ignora `temperature`), e esconder notícia é o pior
erro.

Conferido à mão:
- as 5 outras "fora do tópico" de Apex 22/12 (CS, Valorant, oferta de PC) estão certas;
- as 24 de Traitors 25/12 (outras séries, política indiana, listas de TV) também.

**Não mexer na triagem sem gabarito.** Medir nas duas semanas:
- feedback de notícia que faltou;
- leitura das ocultas de alguns dias.

Se repetir, uma hipótese é uma 2ª triagem quando a manchete cita uma entidade da ficha e a primeira disse "fora do
tópico". Ela entra no gabarito antes de ir para produção.

## Uma linha por dia

Gerada por `uv run python -m tracker.golden.daily_report --since 2026-12-30 --update`. As linhas de 22 a 28/12 são da
recuperação inicial, de antes do período.

<!-- daily_report:start -->
(ainda sem dias do período)
<!-- daily_report:end -->
