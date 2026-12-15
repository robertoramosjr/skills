#!/bin/bash
# instalar.sh — idempotente. PC: timers systemd de usuário. access: crontab.
# Pré: código em ~/skills (main), ~/.config/orquestrador/env (600) com CLAUDE_CODE_OAUTH_TOKEN
# e HC_PING_URL. Horários BRT; quem age decide `orq lider`.
set -eu
D=$(dirname "$(readlink -f "$0")")
HUB=${ORQ_HUB:-$(case "$(hostname)" in access*) echo access;; *) echo pc;; esac)}
mkdir -p -m 700 "$HOME/.ssh/sockets" "$HOME/.config/orquestrador"
mkdir -p "$HOME/.local/state/orquestrador" "$HOME/.local/bin"
ln -sfn "$D/orq.py" "$HOME/.local/bin/orq"
chmod +x "$D"/*.py "$D"/*.sh
[ -f "$HOME/.config/orquestrador/env" ] && chmod 600 "$HOME/.config/orquestrador/env" \
  || echo "AVISO: falta ~/.config/orquestrador/env (token + HC_PING_URL)"

if [ "$HUB" = access ]; then
  marca="# orquestrador"
  { crontab -l 2>/dev/null | grep -v "$marca" || true   # sem crontab prévio: grep sai 1 e o set -e abortava
    echo "*/20 * * * * bash $D/cron.sh monitor >> \$HOME/.local/state/orquestrador/cron.log 2>&1 $marca"
    echo "0 8,13,18 * * * bash $D/cron.sh ronda >> \$HOME/.local/state/orquestrador/cron.log 2>&1 $marca"
    echo "0 10 * * * bash $D/cron.sh relatorio >> \$HOME/.local/state/orquestrador/cron.log 2>&1 $marca"
  } | crontab -
  crontab -l | grep "$marca" || { echo "ERRO: crontab não gravou"; exit 1; }
else
  U="$HOME/.config/systemd/user"; mkdir -p "$U"
  for f in "$D"/systemd/*; do ln -sfn "$f" "$U/$(basename "$f")"; done
  systemctl --user daemon-reload
  systemctl --user enable --now orq-monitor.timer orq-ronda.timer orq-relatorio.timer
  systemctl --user disable --now orq-rc.service 2>/dev/null || true   # relé aposentado (reserva manual: cron.sh rc)
  loginctl enable-linger "$USER" 2>/dev/null || echo "AVISO: enable-linger falhou (timers só com sessão aberta)"
  systemctl --user list-timers 'orq-*' --no-pager
fi
echo "hub=$HUB instalado"
