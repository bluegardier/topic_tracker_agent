# Front do T3 (`web/`)

React 18 + Vite 6 + TypeScript + `react-router-dom`, com fetch puro. A versão é a 6 porque o Vite 7 exige Node 20,
e aqui roda Node 18.

## Rodar

- **Uso diário:** `cd web && npm ci && npm run build` gera `web/dist`. A própria API serve o front em
  `http://127.0.0.1:8000`, num processo só. Rota do React (ex.: `/topicos/divinity`) devolve o `index.html`; rota
  desconhecida em `/api/` dá `404` em JSON.
- **Desenvolvimento:** API em um terminal (`uv run python -m tracker.api`) e `cd web && npm run dev` em outro
  (`http://127.0.0.1:5173`). O proxy do Vite manda `/api` para a API, sem CORS.
- `npm run build` roda `tsc --noEmit` antes: erro de tipo quebra o build.

## Páginas

| Rota | Página |
|---|---|
| `/chave` | Informa a `TRACKER_API_KEY` (fica no `localStorage`); sem chave, tudo leva para cá |
| `/` | Resumo do dia: seletor de data, notícias por tópico, "N ocultas (motivos)", avisos e erros |
| `/topicos` | Lista; parar/voltar a rastrear; apagar abre uma caixa que pede o slug digitado |
| `/novo` | Conversa: pedido, perguntas, ficha com aprovar/cancelar/corrigir, voltas usadas, progresso da coleta |
| `/topicos/:slug` | Linha do tempo por dia, com selos, fatos com trecho, fontes com link e feedback |
| `/tarefas` | Últimas tarefas (atualiza a cada 5 s) |

Cliente da API: `web/src/api.ts`, com os tipos espelhando `src/tracker/api/models.py`. Campo novo na API pede
mudança nos dois lugares.

Link de fonte abre com `rel="noreferrer noopener"`. O texto de notícia é renderizado pelo React como texto, nunca
como HTML (conteúdo externo não é confiável).
