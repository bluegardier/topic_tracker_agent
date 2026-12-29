#!/usr/bin/env bash
# Instala (ou atualiza) o timer da rodada diária na sessão do usuário. Desfazer:
#   systemctl --user disable --now tracker-daily.timer && rm ~/.config/systemd/user/tracker-daily.{service,timer}
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/.config/systemd/user
cp "$here/tracker-daily.service" "$here/tracker-daily.timer" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now tracker-daily.timer
systemctl --user list-timers tracker-daily.timer
