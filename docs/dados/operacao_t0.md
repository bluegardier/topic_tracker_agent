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
uv run python -m tracker.cli topic-add gta6 "GTA 6" --term '"GTA 6"' --term '"Grand Theft Auto VI"' \
    --exclude mod --lang pt --lang en --request "acompanhar GTA 6: lançamento, DLCs, polêmicas"
uv run python -m tracker.cli topic-list
```

Termo entre aspas = frase exata nas duas fontes. Rodar `topic-add` de novo com o mesmo slug atualiza o tópico.

## Coleta completa (uma linha)

```bash
uv run python -m tracker.cli run gta6 --since 2026-12-01 --until 2026-12-26
```

Ordem: coleta → transform → resolve (links do Google) → transform → pages (HTML) → transform → relatório.
Tudo é retomável: janelas fechadas já coletadas são puladas, links e páginas já tentados não são repetidos.
Padrão: só Google News, resolve até 100 links (`--resolve-limit`) e baixa até 500 páginas (`--pages-limit`).
O artigo existe mesmo sem link resolvido (identidade pelo `gn_id`); só fica sem texto.

## Etapas separadas (backfill longo)

Google News: 4 semanas × 2 termos × 2 idiomas = 224 buscas ≈ 6 min. GDELT (opcional) é muito mais lento
(~1,5 min por busca no teste), então rode num terminal separado só se quiser:

```bash
uv run python -m tracker.cli collect gta6 --since 2026-11-28 --until 2026-12-26 --source google_news
uv run python -m tracker.cli collect gta6 --since 2026-11-28 --until 2026-12-26 --source gdelt
uv run python -m tracker.cli transform
uv run python -m tracker.cli resolve --topic gta6 --limit 500   # ~2,5 s por link: 500 ≈ 20 min
uv run python -m tracker.cli transform
uv run python -m tracker.cli pages --topic gta6 --limit 2000
uv run python -m tracker.cli transform
uv run python -m tracker.cli report gta6              # grava em saida/t0_cobertura_<slug>_<data>.txt
```

## Problemas conhecidos

- GDELT devolve 429 mesmo respeitando o intervalo (tráfego de outros na mesma rede): o cliente faz backoff;
  a janela que falhar fica com `error` em `raw.fetch` e é tentada de novo na próxima coleta.
- Resolução do Google News usa endpoint interno: se começar a falhar em massa, ver `raw.gnews_link.error`.
- Busca do Google com 100 itens = cortada; o relatório conta quantas. Solução futura: termos mais específicos.
