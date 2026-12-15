#!/bin/bash
# run_claude.sh <ronda|evento|relatorio> — Claude headless do orquestrador (chamado pelo systemd).
# Um Claude por vez (lock.claude; o monitor tem lock próprio e nunca espera). ORQ_DRY=1: orq só imprime.
set -u
modo=${1:?uso: run_claude.sh ronda|evento|relatorio}
D=$(dirname "$(readlink -f "$0")")
E=${ORQ_STATE:-$HOME/.local/state/orquestrador}
mkdir -p "$E/logs"
export PATH=$D/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
COFRE=${ORQ_COFRE:-$HOME/cofre}
[ -f "$HOME/.config/orquestrador/env" ] && { set -a; . "$HOME/.config/orquestrador/env"; set +a; }
avisa() { python3 "$D/notificar.py" enviar "$1" --urgente >/dev/null 2>&1; }

exec 9>"$E/lock.claude"
flock -w 1800 9 || { avisa "orq $modo: lock.claude ocupado há 30 min; rodada pulada"; exit 1; }

orq lider --minutos 50 >/dev/null || exit 0   # hub duplo: só o líder roda (concessão cobre 40 min de claude)

if [ "$modo" = evento ] && [ -z "$(orq eventos --pendentes)" ]; then
  exit 0   # outro run já consumiu os eventos
fi

for r in "$COFRE" "$HOME/skills"; do
  if ! out=$(git -C "$r" pull --rebase --autostash -q 2>&1); then
    git -C "$r" rebase --abort >/dev/null 2>&1
    avisa "orq $modo: conflito git em $r — resolver à mão (${out:0:120})"
    exit 1
  fi
done

ts=$(date +%Y%m%d-%H%M%S)
log="$E/logs/$ts-$modo.json"
extra=""; [ "$modo" = ronda ] && extra="$D/prompts/evento.md"
prompt="$(cat "$D/prompts/comum.md" "$D/prompts/$modo.md" $extra | sed -e "s#~/cofre#$COFRE#g" -e "s#~/skills/global/orquestrador#$D#g")
Agora: $(date '+%Y-%m-%d %H:%M %Z'). Modo: $modo. ORQ_DRY=${ORQ_DRY:-0}."

cd "$COFRE" || exit 1
timeout 40m claude -p "$prompt" --model sonnet --output-format json \
  --allowedTools "Bash(orq *)" "Bash(python3 $D/notificar.py *)" \
  "Bash(python3 $COFRE/tools/*)" "Bash(bash $COFRE/tools/budget.sh)" \
  "Bash(git -C $COFRE *)" "Bash(git -C $HOME/skills *)" \
  "Read" "Edit" "Write" "Grep" "Glob" "Skill" >"$log" 2>&1
rc=$?

erro=$(python3 - "$log" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    print("" if not d.get("is_error") else str(d.get("result", "is_error"))[:150])
except Exception as e:
    print("log ilegível: %s" % open(sys.argv[1]).read()[-150:].replace("\n", " "))
PY
)
if [ $rc -ne 0 ] || [ -n "$erro" ]; then
  avisa "orq $modo falhou (rc=$rc): ${erro:-ver $log}"
  exit 1
fi
touch "$E/logs/$ts-$modo.ok"
find "$E/logs" -type f -mtime +30 -delete
exit 0
