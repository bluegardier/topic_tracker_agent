"""Relatório de cobertura de um tópico: o "Pronto quando" do T0 (docs/roadmap/estagios.md).

Mostra artigos por dia, fonte e idioma; buscas cortadas no limite da fonte; links não resolvidos; texto extraído;
diferença entre as datas informadas; quanto a camada 1 (URL canônica) já juntou.
"""

import psycopg

from tracker.topics import Topic


def _table(headers: list[str], rows: list[tuple]) -> str:
    cells = [headers] + [["" if v is None else str(v) for v in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths)) for r in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def coverage_report(conn: psycopg.Connection, topic: Topic) -> str:
    t = {"topic": topic.topic_id}
    out = [f"# Cobertura do tópico {topic.slug} ({topic.name})",
           f"buscas: {', '.join(f'{e}: {t}' for e, t in topic.queries)}", f"exclusões: {topic.exclude_terms}", ""]

    out += ["## Buscas por edição e termo", _table(
        ["fonte", "edição", "termo", "buscas", "erro", "cortadas (limite)", "itens"],
        conn.execute(
            """
            WITH f AS (
                SELECT f.source, f.edition, f.term, f.fetch_id, f.error,
                       (SELECT count(*) FROM core.article_sighting s WHERE s.fetch_id = f.fetch_id) AS n
                FROM raw.fetch f WHERE f.topic_id = %(topic)s
            )
            SELECT source, edition, term, count(*), count(*) FILTER (WHERE error IS NOT NULL),
                   count(*) FILTER (WHERE (source = 'google_news' AND n >= 100) OR (source = 'gdelt' AND n >= 250)),
                   sum(n)
            FROM f GROUP BY source, edition, term ORDER BY source, edition, term
            """, t).fetchall()), ""]

    out += ["## Aparições e camada 1 (identidade do artigo)", _table(
        ["fonte", "aparições", "artigos distintos", "aparições por artigo"],
        conn.execute(
            """
            SELECT source, count(*), count(DISTINCT article_id), round(count(*)::numeric / nullif(count(DISTINCT article_id), 0), 2)
            FROM core.article_sighting WHERE topic_id = %(topic)s GROUP BY source ORDER BY source
            """, t).fetchall()), ""]

    out += ["## Resolução do link do Google News (opcional)", _table(
        ["artigos do Google", "com URL", "sem URL", "tentativas falhas", "% com URL"],
        conn.execute(
            """
            SELECT count(*), count(a.canonical_url), count(*) - count(a.canonical_url),
                   count(*) FILTER (WHERE g.error IS NOT NULL),
                   round(100.0 * count(a.canonical_url) / nullif(count(*), 0), 1)
            FROM core.article a JOIN core.v_article_topic v USING (article_id)
            LEFT JOIN raw.gnews_link g ON g.gn_id = a.gn_id
            WHERE v.topic_id = %(topic)s AND 'google_news' = ANY(v.sources)
            """, t).fetchall()), ""]

    out += ["## Artigos por fonte de origem", _table(
        ["fontes", "artigos"],
        conn.execute(
            """
            SELECT array_to_string(sources, ' + '), count(*) FROM (
                SELECT article_id, array_agg(DISTINCT source ORDER BY source) AS sources
                FROM core.article_sighting WHERE topic_id = %(topic)s AND article_id IS NOT NULL GROUP BY article_id
            ) x GROUP BY 1 ORDER BY 2 DESC
            """, t).fetchall()), ""]

    out += ["## Idioma e texto", _table(
        ["idioma", "artigos", "texto ok", "vazio/curto", "pendente (inclui sem URL)", "bloqueado robots", "erro http/rede", "% ok"],
        conn.execute(
            """
            SELECT coalesce(a.language, '?'), count(*),
                   count(*) FILTER (WHERE text_status = 'ok'), count(*) FILTER (WHERE text_status = 'empty'),
                   count(*) FILTER (WHERE text_status = 'pending'), count(*) FILTER (WHERE text_status = 'blocked_robots'),
                   count(*) FILTER (WHERE text_status IN ('http_error', 'network', 'not_html')),
                   round(100.0 * count(*) FILTER (WHERE text_status = 'ok') / count(*), 1)
            FROM core.article a JOIN core.v_article_topic v USING (article_id)
            WHERE v.topic_id = %(topic)s GROUP BY 1 ORDER BY 2 DESC
            """, t).fetchall()), ""]

    out += ["## Artigos por dia (published_at, UTC) e idioma", _table(
        ["dia", "artigos", "por idioma"],
        conn.execute(
            """
            SELECT dia, sum(n), string_agg(lang || ' ' || n, ', ' ORDER BY n DESC) FROM (
                SELECT a.published_at::date AS dia, coalesce(a.language, '?') AS lang, count(*) AS n
                FROM core.article a JOIN core.v_article_topic v USING (article_id)
                WHERE v.topic_id = %(topic)s GROUP BY 1, 2
            ) x GROUP BY dia ORDER BY dia
            """, t).fetchall()), ""]

    out += ["## Domínios mais frequentes", _table(
        ["domínio", "artigos"],
        conn.execute(
            """
            SELECT a.domain, count(*) FROM core.article a JOIN core.v_article_topic v USING (article_id)
            WHERE v.topic_id = %(topic)s GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 15
            """, t).fetchall()), ""]

    out += ["## Datas: published_at (fonte) - data nos metadados da página", _table(
        ["diferença em dias", "artigos"],
        conn.execute(
            """
            SELECT CASE WHEN d = 0 THEN '0' WHEN abs(d) = 1 THEN '±1' WHEN d > 1 THEN '> +1 (fonte depois)'
                        ELSE '< -1 (fonte antes)' END, count(*)
            FROM (SELECT a.published_at::date - a.page_published_at AS d
                  FROM core.article a JOIN core.v_article_topic v USING (article_id)
                  WHERE v.topic_id = %(topic)s AND a.page_published_at IS NOT NULL AND a.published_at IS NOT NULL) x
            GROUP BY 1 ORDER BY 1
            """, t).fetchall()), ""]

    out += ["## Datas: GDELT seendate - Google News pubDate (artigos nas duas fontes)", _table(
        ["artigos", "mediana (h)", "p10 (h)", "p90 (h)"],
        conn.execute(
            """
            WITH d AS (
                SELECT article_id,
                       extract(epoch FROM min(reported_published_at) FILTER (WHERE source = 'gdelt')
                                       - min(reported_published_at) FILTER (WHERE source = 'google_news')) / 3600 AS h
                FROM core.article_sighting WHERE topic_id = %(topic)s AND article_id IS NOT NULL
                GROUP BY article_id HAVING count(DISTINCT source) = 2
            )
            SELECT count(*), round(percentile_cont(0.5) WITHIN GROUP (ORDER BY h)::numeric, 1),
                   round(percentile_cont(0.1) WITHIN GROUP (ORDER BY h)::numeric, 1),
                   round(percentile_cont(0.9) WITHIN GROUP (ORDER BY h)::numeric, 1)
            FROM d
            """, t).fetchall()), ""]
    return "\n".join(out)
