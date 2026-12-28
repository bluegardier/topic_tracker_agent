# Resumo (T2, passo 4)

O resumo transforma os fatos novos da novidade na notícia que o leitor recebe: manchete, uma a três frases e
importância. Prompt em `src/tracker/prompts.py` (`SUMMARY_PROMPT`), formato `Summary` em `src/tracker/schemas.py`.

## Decisões

- **O LLM não lê as matérias neste passo**, só os fatos já conferidos. Assim ele não tem de onde tirar fato novo:
  tudo o que escreve precisa estar nos fatos.
- **A confiança é calculada pelo código**, não pedida ao LLM (número de 0 a 1 inventado por LLM é mal calibrado):
  `tracker.grounding.fact_confidence`. Por fato: confirmado de fonte oficial 1,0; confirmado 0,8; rumor 0,4; cada
  erro da conferência de fontes tira 0,2. Ex.: PAX East com 3 fatos confirmados, um da Steam: 0,87.
- **Rumor se sinaliza na própria frase** ("segundo um insider, ..."), nunca numa frase solta de status.

## Verificador (sem gabarito)

`uv run python -m tracker.golden.summary_check --split dev` roda o resumo em cima das saídas reais da novidade
(prompt congelado, do cache) e confere em código: número que não está nos fatos, rumor sem sinal, tamanho, idioma,
falta de acento e opinião. Imprime todos os resumos para leitura.

## Medição (2026-12-28, Gemini 3.5 Flash-Lite)

| Versão | Dev (12 resumos) | O que mudou |
|---|---|---|
| v1 `bc70b0303233` | 2 com problema | contexto inventado ("anunciado em 2025", `div_23`); frases de status ("A informação foi confirmada."); sem acentos (`syn_01`) |
| v2 `09b7bb278142` | 1 com problema | regras: não acrescentar contexto, não escrever frase de status, português com acento. Sobrou enchimento ("A informação detalha a produção.") |
| **v3 `73e2f34250c6`** | **0** | "de uma a três frases; com um fato só, uma frase basta". **Congelado.** |

- O verificador tinha um alarme falso ("ainda não foi confirmada" não contava como sinal de rumor): corrigido antes
  de comparar as versões.
- **Holdout** (rodado uma vez, v3): 4 de 4 sem problema.
- **Ressalvas:** a falta de acento oscila entre rodadas (sumiu na v3, pode voltar): o verificador pega e o crítico
  (passo 6) pode mandar refazer. **Importância inflada**: alta em 6 de 12 no dev e 4 de 4 no holdout (ex.: progressão
  cruzada no Switch 2 como alta). Sem gabarito de importância ainda; ela vai decidir o alerta imediato do T4.
