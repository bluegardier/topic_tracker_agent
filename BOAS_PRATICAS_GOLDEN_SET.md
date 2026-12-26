# Boas práticas de golden set — critério de validação das entregas

Golden set = gabarito versionado: entradas fixas, cada uma com a resposta correta definida por um humano.
O agente roda sobre ele a cada mudança de prompt, modelo ou tool, e a nota mostra se melhorou ou piorou.
Adaptado de `../lol_agent/BOAS_PRATICAS_GOLDEN_SET.md`.

**Toda entrega de estágio (T*) é validada contra este checklist**, além do "Pronto quando" de
`docs/roadmap/estagios.md`. Um item não atendido bloqueia a entrega, ou fica registrado como dívida com justificativa.

## As 4 regras

### 1. Bug vira caso
Todo erro real do agente encontrado no estágio entra no gabarito antes da correção ser considerada pronta.
- **Valida:** cada bug corrigido no estágio tem um caso correspondente (o `id` do caso é citado no commit da correção).
- **Exemplo:** você recebeu duas vezes "data de estreia anunciada" (G1 e Omelete) → o par vira caso "mesma história".

### 2. Uma resposta correta só
Caso ambíguo não mede nada. As convenções ficam explícitas no cabeçalho do arquivo do golden set.
- **Valida:** dois humanos rotulariam o caso igual; "mesma história", "fato novo" e "relevante ao tópico" estão definidos.
- **Exemplo:** "trailer novo" e "trailer novo com data" são a mesma história? Depende da regra escrita: a data é fato novo
  (`update`), o trailer repetido não é (`repeat`).

### 3. Não otimizar olhando o gabarito
Ajustar limiar ou prompt até acertar os casos vira decoreba (overfitting), e a nota deixa de prever o uso real.
- **Valida:** ~20% dos casos (`holdout = true`) só rodam no fim do estágio, com nota separada. Caso de holdout estudado
  para corrigir passa para desenvolvimento, e outro caso novo entra no holdout.
- **Exemplo:** limiar de similaridade escolhido nos pares de desenvolvimento; F1 no holdout é a nota que vale.

### 4. Comparar na hora, não números congelados
A coleta cresce todo dia. O gabarito guarda ids de artigos e rótulos humanos, nunca contagens que mudam.
- **Valida:** nenhum caso guarda resultado derivado de dados que mudam (ex.: "o tópico tem 42 histórias").
- **Exemplo:** guardar o par `(article_a, article_b, same_story=true)` não quebra; guardar "cluster 17 tem 5 artigos" quebra.

## Itens complementares do checklist

- **Nota por recorte:** por `tags` (idioma, tipo de tópico, fonte) e por dificuldade, com custo e latência (LangSmith).
- **Baseline antes da mudança:** toda alteração de método, prompt ou modelo tem nota antes e depois no mesmo set.
- **Cobertura:** cada camada de dedup e cada caso de uso do estágio tem pelo menos um caso; há casos negativos
  (notícia irrelevante, artigo com instrução embutida, pares parecidos que são histórias diferentes).
- **Gabarito revisado:** mudança no gabarito vai num commit separado, com o motivo.
- **Tamanho mínimo:** a meta do estágio está atingida, contando o holdout.

## Golden set esperado por estágio

| Estágio | Gabarito | Métrica |
|---|---|---|
| T0 | consultas de cobertura (artigos/dia, fontes, idiomas) por tópico | executa e bate com contagem manual de 1 dia |
| T1 | ~150 pares "mesma história?" (inclui PT×EN e pares difíceis) | precisão/recall/F1 de pares; B-cubed dos clusters |
| T2 | histórias rotuladas: relevante?, categoria (`evals/t2/categorias.toml`), `new/update/repeat`, fatos novos | F1 macro de categoria e precisão do misc; acurácia de novidade; grounding dos fatos; bateria de injection; com × sem reflection |
| T3 | feedback "repetido"/"irrelevante" vindo da web | casos novos entram no T1/T2 |
| T4 | cenários de operação (fonte fora, execução repetida, falha no meio) | idempotência, zero duplicata, retomada |
| T5 | perguntas sobre o tópico com trechos esperados; falhas reais para Reflexion | recall@k, MRR, fidelidade; holdout antes × depois de cada lição |
| T6 | lacunas de tópico e rumores conhecidos | rumor × confirmado correto; agente único × multi (qualidade, custo) |
| T7 | os mesmos casos chamados via MCP | trajetória e efeito da descrição das tools |
| T8 | todos os anteriores + red teaming | eval gate no CI; taxa de bloqueio de ataques |
