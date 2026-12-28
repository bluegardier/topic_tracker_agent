# Fontes de notícia

Validar cada fonte no T0 **antes** de qualquer agente: cobertura, timestamp confiável, idioma e termos de uso.
Números medidos entram aqui depois do backfill.

| Fonte | Como | Prós | Contras |
|---|---|---|---|
| Google News RSS | `news.google.com/rss/search?q=<termo>&hl=pt-BR&gl=BR&ceid=BR:pt-419`; uma edição por idioma/região (`tracker.sources.google_news.EDITIONS`) | grátis, sem chave, muito veículo, várias línguas | link é redirect do Google (resolver para a URL final); ~100 itens por busca; sem histórico longo |
| GDELT DOC 2.0 API (opcional) | `api.gdeltproject.org/api/v2/doc/doc?query=...&mode=artlist&format=json` | grátis, multilíngue, atualiza a cada 15 min, ~3 meses para trás | só metadados (sem texto); ruído alto; limite de requisições não documentado: usar rate limit conservador |
| Steam (oficial, desde 2026-12-28) | `api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=<appid>&feeds=steam_community_announcements&maxlength=0`; ligada por tópico em `core.topic_source` (`topic-source-add apex --steam 1172470`) | grátis, sem chave; avisos da própria produtora; **texto completo** no JSON (BBCode, limpo em `tracker.sources.steam`); pega patch que a imprensa não cobre (Apex: 4 patches em dezembro, o Google achou 1) | só jogos na Steam; sem idioma (assumido en); sem data de início (traz os 100 mais recentes até `enddate`); `feeds` é obrigatório, senão vêm sites de terceiros |
| RSS de sites | feed direto de veículos do nicho (portais de games, TV, política) | estável, texto ou resumo no feed | precisa curadoria por tópico |
| Web search (T6) | Tavily, Brave ou Google Programmable Search | busca dirigida para lacunas ("data de estreia?") | paga ou com cota; resultado muda com o tempo |

## Texto completo

- Extração do HTML com uma biblioteca de extração de conteúdo (candidata: trafilatura), respeitando `robots.txt`.
- Texto completo fica **só no banco local**, para dedup e resumo. A entrega mostra resumo próprio + link para a fonte.
- Paywall e falha de extração: o artigo segue com manchete + resumo do feed e um campo dizendo o que faltou.

## Datas

- `published_at` vem da fonte e pode estar errada ou ausente; `fetched_at` é sempre nosso.
- Google News e GDELT às vezes trazem a data da indexação, não a da publicação: medir a diferença no T0.

## Números medidos (teste de 2026-12-26: "GTA 6" e "Grand Theft Auto VI", pt e en, 24–25/12)

| Medida | Valor | Consequência |
|---|---|---|
| Google News: artigos distintos em 2 dias | 473 (557 aparições; 1,18 por artigo) | volume alto para tópico popular |
| Google News: buscas cortadas em 100 itens | 2 de 8 ("GTA 6" en, nos 2 dias) | termo amplo perde artigos; usar termos mais específicos |
| Google News: janela `after:`/`before:` | traz itens do dia seguinte também | janelas se sobrepõem; o dedup resolve |
| `gn_id` × (domínio, manchete) | 473 = 473 | `gn_id` serve de identidade antes da resolução |
| GDELT: artigos em 2 dias | 2 (8 buscas, 1 com erro) | **fora do padrão**; `--source gdelt` se quiser |
| GDELT: tempo por busca | ~1,5 min (429 constante, desconexões) | inviável para backfill de vários tópicos |
| Resolução do link do Google | 70 de 70 ok; 2,3–4 s por link; 429 ao acelerar | **opcional e com limite**; só onde precisa de texto |
| Texto extraído (páginas baixadas) | 53 de 70 ok (76%), ~2.700 caracteres | bom o bastante para o T1/T2 |
| Bloqueio por robots.txt | 11 de 70 (16%) | respeitado; o artigo fica só com a manchete |
| Data do Google × data da página | mesmo dia em 40 de 57; ±1 em 7; >1 dia em 10 | republicações e metadado errado: `published_at` é aproximado |

## Edições e termos por idioma (teste de 2026-12-26, últimos 30 dias)

| Busca | Itens | Observação |
|---|---|---|
| `"The Traitors"` pt / en / en-gb | 45 / 100 / 100 | en-gb traz a versão britânica (BBC, Radio Times), diferente da en (EUA) |
| `Divinity Larian` pt / en / ja / zh-tw (ja e zh não usados desde 2026-12-26) | 50 / 100 / 19 / 12 | em zh o jogo aparece como 神諭 e como 神界: termos extras |
| `Divinity Larian` zh-cn (China) | 2 | edição da China quase vazia: não usada |
| `"Apex Legends"` × `エーペックスレジェンズ` (ja) | 61 / 44 | os dois nomes aparecem nas manchetes |
| `"Apex Legends"` × `"Apex英雄"` (zh-tw) | 7 / 41 | em chinês o nome local domina |

Consequência para o T1: a mesma história sai com nomes diferentes por idioma (神諭 × Divinity), então dedup
lexical não junta; é o caso que justifica embeddings multilíngues.

## Em aberto

- Reddit (API com cota) como fonte opcional de rumor.
