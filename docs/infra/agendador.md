# Agendador da rodada diária (T4)

Todo dia às 7h (hora local), um timer do systemd de usuário roda `tracker.scheduler` para todos os tópicos ativos.

## O que a rodada faz

1. Devolve à fila as tarefas `daily_topic` órfãs, deixadas por uma queda.
2. Enfileira uma `daily_topic` por tópico ativo e data, com chave única. Rodar de novo no mesmo dia não duplica.
3. Roda a fila até esvaziar, esperando as novas tentativas, com prazo de 3 h.

Cada tarefa (`pipeline.daily_topic`) segue estes passos:
- **Dias pendentes:** do dia seguinte ao último `day_run` até **ontem**, no máximo 7 (`MAX_CATCHUP_DAYS`). Os dias
  são UTC: às 7h de Brasília já são 10h UTC e o "ontem" está fechado.
  - Exemplo: máquina desligada de 1 a 5 de janeiro; no dia 6 a rodada cobre de 1 a 5, até o limite de 7 dias.
- **Coleta:** a janela toda, uma vez (coleta, links, páginas, embeddings, histórias).
- **Grafo:** um dia por vez, **em ordem**, porque a linha do tempo de um dia depende das entregas do anterior.

O resultado aparece na página, em "Resumo do dia" (abre no último dia fechado) e "Tarefas". O e-mail fica para
depois.

## Instalar, ver, parar

```bash
./deploy/systemd/install.sh                          # instala ou atualiza o timer (07:00, Persistent=true)
systemctl --user list-timers tracker-daily.timer     # próximo disparo
systemctl --user start --no-block tracker-daily.service   # rodar agora
journalctl --user -u tracker-daily.service -f        # acompanhar (ou logs/daily_<data>.log)
systemctl --user disable --now tracker-daily.timer   # parar de agendar
uv run python -m tracker.scheduler --topic apex      # à mão, sem systemd
```

- `Persistent=true`: se a máquina estava desligada às 7h, a rodada sai assim que a sessão do usuário subir.
- **Timer de usuário só roda com a sessão aberta.** Para rodar sem login, alguém com acesso à máquina precisa rodar
  `loginctl enable-linger $USER`. É decisão do usuário; não foi feito.
- O serviço sai com código 1 se alguma tarefa terminou em `failed`/`dead` ou ficou pendente. `systemctl --user
  status tracker-daily` mostra "failed".

## Números da primeira rodada (2026-12-29)

- 3 tópicos e 20 dias rodados (Divinity a partir de 23/12, por causa das entregas anteriores), 0 erros.
- ~15 min no total, dos quais ~11 min resolvendo links do Google, com 429 e espera.
- Grafo: 4 a 10 s por dia.
