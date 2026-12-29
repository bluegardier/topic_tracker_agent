# Reflection e Reflexion

Dois padrões com nomes parecidos e objetivos diferentes. Os dois entram no roadmap (decisão de 2026-12-26).

| | Reflection (T2) | Reflexion (T5) |
|---|---|---|
| Quando age | dentro de uma execução, antes de entregar | entre execuções, depois de uma falha |
| Sinal | crítica da própria saída (+ conferência em código) | feedback do usuário, caso reprovado no eval |
| O que guarda | nada: corrige a saída e descarta a crítica | uma reflexão verbal na memória episódica do tópico |
| Custo | 1–N chamadas extras por história | 1 chamada por falha + contexto maior depois |
| Risco | crítico concordar com o erro (mesmo modelo, sem sinal novo) | lição errada ou específica demais virar regra (overfitting) |
| Referência | Madaan et al., Self-Refine (2023) | Shinn et al., Reflexion (2023) |

## Reflection no T2: exemplo

Redator gera o `StoryUpdate` de "The Traitors Brasil": `novelty = update`, fato novo "estreia em março".
Crítico confere: (1) em código, se o trecho citado contém "março" (grounding); (2) contra a timeline, se a data já
tinha sido entregue; (3) se a fonte é rumor ("cotada para apresentar") dado como confirmado. Achou problema:
devolve a crítica, o redator corrige. Para depois de N rodadas ou quando o crítico aprova.

Ponto de estudo: autocorreção só com o próprio LLM, sem sinal externo, costuma não melhorar ou até piorar
(Huang et al., 2024). Por isso o crítico começa pelos sinais verificáveis, e o eval com × sem decide se fica.

## Medição com × sem crítico (2026-12-29, Divinity 30/11 a 24/12)

`uv run python -m tracker.golden.day_bench critic`. Uma rodada só, sem gravar. O texto "sem crítico" é o rascunho
que chegou ao crítico pela primeira vez, já aprovado pelas regras em código; assim o par não tem ruído de amostragem.

- 57 histórias, 12 entregues, todas revistas. Custo do crítico: +20% de chamadas de LLM (18 em 92) e 14 s de 104 s.
- 5 reprovações em 3 histórias, lidas uma a uma:
  - **reais (4):** manchete com "novas ferramentas" que não está nos fatos; importância `alta` numa entrevista (a
    regra diz `media`); manchete exagerada ("maior personalização de lagartos" para "mais espaço para
    experimentar"); "expectativa de que supere BG3" para o que era a opinião de Swen Vincke;
  - **falso alarme (1):** "cautela com a relevância", vaga, sem problema concreto.
- Nenhuma das 4 reais seria pega pelas regras em código (são de sentido, não de forma).
- Efeito colateral: 2 histórias terminaram no resumo seguro, com manchete cortada ("...") e menos fluida que o
  rascunho reprovado.

**Decisão (regra registrada antes de rodar: fica se pegar problema real que o código não pega, até +30% de
chamadas): o crítico fica ligado.** Dívida: o resumo seguro deveria montar uma manchete curta sem cortar no meio, e a
segunda reprovação vaga (sem citar fato ou trecho) poderia ser ignorada.

## Reflexion no T5: exemplo

Você marca "repetido" numa notícia de Divinity em chinês (神諭) que era a mesma história já entregue em inglês.
O agente gera a reflexão: "nomes diferentes do jogo em zh (神諭, 神界) são o mesmo título; comparar por evento,
não pelo nome". Ela fica na memória do tópico `divinity` e entra no contexto da próxima decisão de novidade.

Regras para não virar decoreba:
- lição só é aceita se melhorar o holdout do golden set (mesma regra do `BOAS_PRATICAS_GOLDEN_SET.md`);
- validade e limite por tópico; lição que não é usada ou piora o resultado sai;
- toda lição tem origem (feedback ou caso), data e efeito medido.

## Referências

- Madaan et al., "Self-Refine: Iterative Refinement with Self-Feedback", 2023.
- Shinn et al., "Reflexion: Language Agents with Verbal Reinforcement Learning", 2023.
- Huang et al., "Large Language Models Cannot Self-Correct Reasoning Yet", ICLR 2024.
