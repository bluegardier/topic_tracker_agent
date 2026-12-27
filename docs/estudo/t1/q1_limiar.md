# T1 · Q1: escolher o limiar

**Pergunta:** o agrupamento `hybrid-v1` junta duas notícias quando a nota (0,75 × letras + 0,25 × embedding) passa de
0,30. No holdout ele pega todas as repetições (recall 1,00), mas só metade do que junta é a mesma história
(precisão 0,50). Para o usuário, juntar errado = **esconder uma notícia nova**; separar errado = **receber uma
repetida**. Qual dos dois erros é pior neste produto, o que você mudaria no limiar por causa disso, e como escolheria
o novo valor **sem olhar o holdout**?

**Status:** encerrada (1/3; o usuário pediu a resposta)

## Tentativas

1. (2026-12-27) "O pior erro é esconder uma notícia. Não sei o que seria esse ponto de corte."
   Comentário: a primeira parte está certa. Faltavam o que mudar no limiar e como escolher o valor.

## Resposta detalhada

**Limiar (ponto de corte)** é a nota mínima de parecença para o sistema dizer "é a mesma história". Cada par de
notícias ganha uma nota de 0 a 1 (letras parecidas + sentido parecido pelo embedding). No `centroid-v2` o corte é 0,63:

- "Larian anuncia gameplay de Divinity na PAX East" × "Divinity terá primeira apresentação de gameplay em abril":
  nota alta, passa de 0,63, vira uma história só. Correto.
- "The Traitors UK: temporada 5 estreia dia 1º" × "The Traitors US: trailer da temporada 5": nota alta também,
  passa do corte, vira uma história só. **Errado**: a notícia americana fica escondida dentro da britânica.

**1. Qual erro é pior:** esconder (juntar errado). Uma repetida custa 5 segundos de leitura; uma escondida é a notícia
que você queria e nunca viu. Em linguagem de métrica: importa mais a **precisão** do "é a mesma" do que o recall.

**2. O que mudar no limiar:** **subir**. Corte mais alto = o sistema só junta quando tem muita certeza = menos
notícias escondidas, mais repetidas. É uma troca, não um ganho de graça.

**3. Como escolher sem olhar o holdout:** só no bloco dev, trocando o critério de escolha:

- Hoje o corretor escolhe o corte que maximiza o **F1**, que pesa os dois erros igual.
- Com a sua preferência, usar o **F0,5**, que pesa a precisão o dobro do recall. Outra opção é fixar uma meta
  ("no máximo 1 em 10 juntados é erro", precisão ≥ 0,90) e pegar o menor corte que cumpre a meta.
- Depois de escolher no dev, medir o holdout **uma vez**. Se olhar o holdout para escolher, a nota dele vira
  propaganda: mede o quanto você ajustou para aquela prova, não o quanto o método acerta notícia nova.

Números do dev (Divinity, B-cubed) do `centroid-v2`:

| Corte | Precisão | Recall | F1 | F0,5 |
|---|---|---|---|---|
| 0,61 | 0,76 | 0,96 | 0,85 | 0,79 |
| **0,63** (F1 escolhe) | 0,80 | 0,98 | 0,88 | 0,83 |
| **0,65** (F0,5 escolhe) | 0,83 | 0,93 | 0,88 | 0,85 |
| 0,67 | 0,83 | 0,78 | 0,80 | 0,82 |
| 0,69 | 0,83 | 0,37 | 0,51 | 0,66 |
| 0,71 | 0,87 | 0,35 | 0,50 | 0,67 |

**O achado importante:** subir o corte quase não aumenta a precisão (0,80 → 0,87) e derruba o recall (0,98 → 0,35).
Os erros que escondem notícia (UK × US, matéria-resumo × trailer) têm nota tão alta quanto os acertos: nenhum corte
separa. Por isso a defesa contra "esconder" não pode ser só o limiar. Ela vem do T2: a camada 4 (LLM) olha a
notícia que caiu numa história e decide `new` / `update` / `repeat`. Se for `new` ou `update`, você recebe mesmo
estando agrupada. O agrupamento vira "candidatos a repetida", e o LLM dá a palavra final.

### Versão antiga × correta

- **Antiga:** limiar escolhido por F1 no dev (0,63), tratando os dois erros como iguais.
- **Correta:** limiar escolhido por F0,5 (ou meta de precisão) no dev (0,65), e a camada 4 do T2 resgata notícia
  nova que caiu dentro de uma história.
- **O que melhora:** o critério de escolha passa a refletir o custo real do produto; e fica claro que o limiar
  sozinho tem teto, o que justifica o LLM no T2.
