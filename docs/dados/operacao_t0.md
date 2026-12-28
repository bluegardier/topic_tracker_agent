# Operação do T0: subir, migrar, coletar, relatar

## Subir e migrar

```bash
cp .env.example .env          # preencher as senhas (o .env local já foi gerado com senhas aleatórias)
docker compose up -d          # Postgres 17 + pgvector na 127.0.0.1:5434
uv run python -m core.db.migrate
uv run pytest -q              # testes de banco pulam se o Postgres não responder
```

## Tópico

```bash
uv run python -m tracker.cli topic-add apex "Apex Legends" --term '"Apex Legends"' \
    --edition pt --edition en \
    --request "acompanhar Apex Legends: temporadas, eventos, balanceamento, esports, polêmicas"
uv run python -m tracker.cli topic-list
uv run python -m tracker.cli topic-delete apex     # apaga o tópico e os dados que só ele trouxe
uv run python -m tracker.cli editions-delete --edition ja --edition zh-tw  # apaga o que veio dessas edições
```

- `--term`: buscado em todas as `--edition` (padrão pt e en). `--edition-term`: só naquela edição.
- **Decisão de 2026-12-26: só pt e en** (en-gb também é inglês). As outras edições continuam no código.
  Os dados ja/zh já coletados foram apagados com `editions-delete` (456 artigos).
- Edições: pt (Brasil), en (EUA), en-gb, es, fr, de, it, nl, ja, ko, zh-tw. Chinês = Taiwan (a edição da China
  quase não traz resultado).
- Termo entre aspas = frase exata. Rodar `topic-add` de novo com o mesmo slug substitui as buscas.

## Coleta completa (uma linha)

```bash
uv run python -m tracker.cli run apex --since 2026-11-28 --until 2026-12-26
```

Ordem: coleta → transform → resolve (links do Google) → transform → pages (HTML) → transform → relatório.
Tudo é retomável: janelas fechadas já coletadas são puladas, links e páginas já tentados não são repetidos.
Padrão: só Google News, resolve até 100 links (`--resolve-limit`) e baixa até 500 páginas (`--pages-limit`).
O artigo existe mesmo sem link resolvido (identidade pelo `gn_id`); só fica sem texto.

## Etapas separadas (backfill longo)

Google News: 1 busca por (edição, termo, dia). Apex = 6 buscas × 29 dias = 174 buscas ≈ 5 min. GDELT (opcional) é muito mais lento
(~1,5 min por busca no teste), então rode num terminal separado só se quiser:

```bash
uv run python -m tracker.cli collect apex --since 2026-11-28 --until 2026-12-26 --source google_news
uv run python -m tracker.cli collect apex --since 2026-11-28 --until 2026-12-26 --source gdelt
uv run python -m tracker.cli transform
uv run python -m tracker.cli resolve --topic apex --limit 500   # ~2,5 s por link: 500 ≈ 20 min
uv run python -m tracker.cli transform
uv run python -m tracker.cli pages --topic apex --limit 2000
uv run python -m tracker.cli transform
uv run python -m tracker.cli report apex              # grava em saida/t0_cobertura_<slug>_<data>.txt
```

## Problemas conhecidos

- GDELT devolve 429 mesmo respeitando o intervalo (tráfego de outros na mesma rede): o cliente faz backoff;
  a janela que falhar fica com `error` em `raw.fetch` e é tentada de novo na próxima coleta.
- Resolução do Google News usa endpoint interno: se começar a falhar em massa, ver `raw.gnews_link.error`.
- Busca do Google com 100 itens = cortada; o relatório conta quantas. Solução futura: termos mais específicos.

## Embeddings (T1)

```bash
uv run python -m tracker.cli embed --check            # testa o modelo (precisa GOOGLE_API_KEY no .env)
uv run python -m tracker.cli embed [--topic apex]     # só o que falta ou mudou (input_hash)
uv run python -m tracker.cli topic-source-add apex --steam 1172470   # fonte oficial (avisos da Steam)
uv run python -m tracker.cli collect apex --since 2026-12-28 --source steam   # já vem no padrão do collect/run
uv run python -m tracker.cli embed --kind title_text   # manchete + texto (só artigos com texto)
uv run python -m tracker.cli stories [--topic apex]    # agrupa em histórias (centroid-v2), incremental
uv run python -m tracker.cli stories-report apex       # tamanho e maiores histórias (saida/)
uv run python -m tracker.golden.score --method hybrid --input title_text
uv run python -m tracker.golden.score --stories centroid-v2
uv run python -m tracker.golden.review make            # pares perto do limiar para revisar
```

O `run` já faz embed (manchete e texto) e stories no fim; `--no-embed` pula as duas etapas.
