#!/bin/bash
# cron.sh <monitor|ronda|relatorio|evento|rc> — ponto de entrada do orquestrador nos DOIS hubs
# (PC: systemd; access: crontab). Quem age de fato decide `orq lider` (concessão na access).
set -u
D=$(dirname "$(readlink -f "$0")")
[ -f "$HOME/.config/orquestrador/env" ] && { set -a; . "$HOME/.config/orquestrador/env"; set +a; }
E=${ORQ_STATE:-$HOME/.local/state/orquestrador}
mkdir -p "$E" "$HOME/.ssh/sockets"
HUB=${ORQ_HUB:-$(case "$(hostname)" in access*) echo access;; *) echo pc;; esac)}
export ORQ_HUB=$HUB
# access: /usr/bin/python3 é 3.6 → orq/monitor precisam do 3.12 do miniconda do grid
PYACC=/opt/gridunesp/dist/miniconda/24.4.0/libmamba/bin
if [ "$HUB" = access ] && [ -z "${ORQ_PATH_EXTRA:-}" ] && [ -x "$PYACC/python3" ]; then ORQ_PATH_EXTRA=$PYACC; fi
export ORQ_PATH_EXTRA=${ORQ_PATH_EXTRA:-}
export PATH=$D/bin:${ORQ_PATH_EXTRA:+$ORQ_PATH_EXTRA:}$HOME/.local/bin:$HOME/miniforge3/bin:/usr/local/bin:/usr/bin:/bin

rc_sessao() {   # sessão residente com Remote Control: drena push.queue → push no app
  # (sem CLAUDE_CODE_OAUTH_TOKEN: Remote Control exige o login claude.ai, não o setup-token)
  if [ "$HUB" = pc ] && [ "${2:-}" != direto ]; then   # PC: unidade própria (tmux fora do cgroup do monitor)
    if [ "${1:-}" = reiniciar ]; then systemctl --user restart orq-rc.service
    else systemctl --user is-active -q orq-rc.service || systemctl --user start orq-rc.service; fi
    return
  fi
  [ "${1:-}" = reiniciar ] && tmux -L orq kill-session -t orq-rc 2>/dev/null
  tmux -L orq has-session -t orq-rc 2>/dev/null && return 0
  # sem /loop: a sessão fica ociosa (custo zero) e só age ao receber "DRENAR" (notificar.py cutucar)
  local p="Você é um relé de push. Ao iniciar e SEMPRE que receber a mensagem DRENAR: rode \`python3 $D/notificar.py drenar\`. Para CADA linha impressa, envie PushNotification com o texto da linha (sem mudar); se o push NÃO for enviado, rode \`python3 $D/notificar.py enfileirar \"<linha>\"\`. Sem linhas: responda só ok. Fora disso, só converse se o usuário escrever pelo app."
  local cl; cl=$(command -v claude) || { echo "claude fora do PATH" >&2; return 1; }
  (cd "$HOME/cofre" && tmux -L orq new-session -d -s orq-rc -x 200 -y 50 \
    "env -u CLAUDE_CODE_OAUTH_TOKEN $cl --remote-control orquestrador-$HUB --model haiku --allowedTools 'Bash(python3 $D/notificar.py drenar),Bash(python3 $D/notificar.py enfileirar *),PushNotification' -- '$p'")
}

case "${1:-}" in
  monitor)
    rc_sessao
    # reinício a cada 12 h (zera o contexto da sessão) + fallback: fila parada >10 min → cutuca de novo
    if [ -z "$(find "$E" -maxdepth 1 -name rc.reinicio -mmin -720 2>/dev/null)" ]; then
      rc_sessao reiniciar; touch "$E/rc.reinicio"
    elif [ -n "$(find "$E" -maxdepth 1 -name push.queue -size +0 -mmin +10 2>/dev/null)" ]; then
      python3 "$D/notificar.py" cutucar
    fi
    python3 "$D/notificar.py" varrer >/dev/null 2>&1
    exec python3 "$D/monitor.py" ;;
  ronda|relatorio|evento) exec bash "$D/run_claude.sh" "$1" ;;
  rc) rc_sessao "${2:-}" ;;
  rc-direto) rc_sessao "" direto ;;   # ExecStart do orq-rc.service
  *) echo "uso: cron.sh monitor|ronda|relatorio|evento|rc [reiniciar]" >&2; exit 2 ;;
esac
