#!/bin/bash
# run_claude.sh <ronda|evento|relatorio> — Claude headless do orquestrador (chamado pelo systemd).
# Um Claude por vez (lock.claude; o monitor tem lock próprio e nunca espera). ORQ_DRY=1: orq só imprime.
set -u
modo=${1:?uso: run_claude.sh ronda|evento|relatorio}
D=$(dirname "$(readlink -f "$0")")
E=${ORQ_STATE:-$HOME/.local/state/orquestrador}
mkdir -p "$E/logs"
export PATH=$D/bin:${ORQ_PATH_EXTRA:+$ORQ_PATH_EXTRA:}$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
COFRE=${ORQ_COFRE:-$HOME/cofre}
[ -f "$HOME/.config/orquestrador/env" ] && { set -a; . "$HOME/.config/orquestrador/env"; set +a; }
avisa() { python3 "$D/notificar.py" enviar "$1" ${2:---urgente} >/dev/null 2>&1; }   # 2º arg "" = não urgente
emcurso() { local g="$1/.git"; [ -e "$g/rebase-merge" ] || [ -e "$g/rebase-apply" ] || [ -e "$g/MERGE_HEAD" ]; }

exec 9>"$E/lock.claude"
flock -w 1800 9 || { avisa "orq $modo: lock.claude ocupado há 30 min; rodada pulada" ""; exit 0; }

orq lider --minutos 50 >/dev/null || exit 0   # hub duplo: só o líder roda (concessão cobre 40 min de claude)

# pull: nunca mexe em rebase/merge que não seja deste script
if emcurso "$COFRE"; then avisa "orq $modo: rebase/merge em curso em $COFRE — resolver à mão"; exit 1; fi
if ! out=$(git -C "$COFRE" pull --rebase --autostash -q 2>&1); then
  emcurso "$COFRE" && git -C "$COFRE" rebase --abort >/dev/null 2>&1   # só o que ESTE pull abriu
  avisa "orq $modo: conflito git em $COFRE — resolver à mão (${out:0:120})"
  exit 1
fi
# depois do pull: a fila de eventos é a do cofre atualizado (M11b)
if [ "$modo" = evento ] && [ -z "$(orq eventos --pendentes)" ]; then
  exit 0   # outro run/hub já consumiu os eventos
fi
S=$HOME/skills
if [ "$(git -C "$S" rev-parse --abbrev-ref HEAD 2>/dev/null)" = main ] && ! emcurso "$S" \
   && [ -z "$(git -C "$S" status --porcelain 2>/dev/null)" ]; then
  git -C "$S" pull --rebase -q >/dev/null 2>&1 || { emcurso "$S" && git -C "$S" rebase --abort >/dev/null 2>&1; }
fi   # skills fora da main/sujo: não puxa (é trabalho do usuário)

ts=$(date +%Y%m%d-%H%M%S)
log="$E/logs/$ts-$modo.json"
extra=""; [ "$modo" = ronda ] && extra="$D/prompts/evento.md"
prompt="$(cat "$D/prompts/comum.md" "$D/prompts/$modo.md" $extra | sed -e "s#~/cofre#$COFRE#g" -e "s#~/skills/global/orquestrador#$D#g")
Agora: $(date '+%Y-%m-%d %H:%M %Z'). Modo: $modo. ORQ_DRY=${ORQ_DRY:-0}."

cd "$COFRE" || exit 1
# C2: sem settings do usuário (allow amplo/hooks); ferramentas com escopo; o resto, negado.
# Escrita: regra Edit(//abs/**) cobre Write; Write(...) no allow NÃO funciona (testado 2026-12-15).
timeout 40m claude -p "$prompt" --model sonnet --output-format json \
  --setting-sources project,local \
  --allowedTools "Bash(orq *)" "Bash(python3 $D/notificar.py *)" \
  "Bash(python3 $COFRE/tools/cofre.py *)" "Bash(bash $COFRE/tools/budget.sh*)" \
  "Bash(git -C $COFRE status*)" "Bash(git -C $COFRE diff*)" "Bash(git -C $COFRE log*)" \
  "Bash(git -C $S status*)" "Bash(git -C $S diff*)" "Bash(git -C $S log*)" \
  "Bash(git -C $S add *)" "Bash(git -C $S commit *)" "Bash(git -C $S push)" "Bash(git -C $S push -q)" \
  "Read" "Grep" "Glob" "Skill" \
  "Edit(/$COFRE/**)" "Edit(/$S/*/references/**)" \
  --disallowedTools "Bash(ssh *)" "Bash(scp *)" "Bash(rsync *)" "Bash(python3 -c *)" \
  "Bash(sbatch *)" "Bash(scancel *)" "Bash(qsub *)" "Bash(qdel *)" "Bash(pip *)" "Bash(curl *)" \
  "Bash(git -C * reset*)" "Bash(git -C * clean*)" "Bash(git -C * push --force*)" \
  "Bash(git -C * push -f*)" "Bash(git -c *)" \
  "Edit(/$S/global/**)" "Edit(/$COFRE/tools/**)" \
  >"$log" 2>&1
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
