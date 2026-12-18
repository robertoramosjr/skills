#!/bin/bash
# run_claude.sh <ronda|evento|relatorio|montagem> — Claude headless do orquestrador (systemd/cron).
# Fase 1 (verificar, relatório): Haiku, sem poder mexer em job. Fase 2 (montagem de inputs,
# correção, submit/cancel): Sonnet com advisor Opus, só se a fase 1 deixou `orq montar`.
# Um Claude por vez (lock.claude; o monitor tem lock próprio e nunca espera). ORQ_DRY=1: orq só imprime.
set -u
modo=${1:?uso: run_claude.sh ronda|evento|relatorio|montagem}
D=$(dirname "$(readlink -f "$0")")
E=${ORQ_STATE:-$HOME/.local/state/orquestrador}
mkdir -p "$E/logs"
export PATH=$D/bin:${ORQ_PATH_EXTRA:+$ORQ_PATH_EXTRA:}$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
COFRE=${ORQ_COFRE:-$HOME/cofre}
[ -f "$HOME/.config/orquestrador/env" ] && { set -a; . "$HOME/.config/orquestrador/env"; set +a; }
avisa() { python3 "$D/notificar.py" enviar "$1" ${2---urgente} >/dev/null 2>&1; }   # 2º arg "" = não urgente
emcurso() { local g="$1/.git"; [ -e "$g/rebase-merge" ] || [ -e "$g/rebase-apply" ] || [ -e "$g/MERGE_HEAD" ]; }

exec 9>"$E/lock.claude"
flock -w 1800 9 || { avisa "orq $modo: lock.claude ocupado há 30 min; rodada pulada" "--tipo rotina"; exit 0; }

orq lider --minutos 75 >/dev/null || exit 0   # hub duplo: só o líder roda (cobre Haiku 25 min + Sonnet 40 min)

# pull: nunca mexe em rebase/merge que não seja deste script
if emcurso "$COFRE"; then avisa "orq $modo: rebase/merge em curso em $COFRE — resolver à mão"; exit 1; fi
# lock.git: o mesmo do monitor e do sincronizar_cofre; pulls concorrentes no mesmo clone
# disputam o FETCH_HEAD → "fatal: Cannot rebase onto multiple branches."
if ! out=$(flock -w 150 "$E/lock.git" git -C "$COFRE" pull --rebase --autostash -q 2>&1); then
  emcurso "$COFRE" && git -C "$COFRE" rebase --abort >/dev/null 2>&1   # só o que ESTE pull abriu
  avisa "orq $modo: conflito git em $COFRE — resolver à mão (${out:0:120})"
  exit 1
fi
# depois do pull: filas do cofre atualizado (M11b)
if [ "$modo" = evento ] && [ -z "$(orq eventos --pendentes)" ] && [ -z "$(orq montar --pendentes)" ]; then
  exit 0   # outro run/hub já tratou
fi
S=$HOME/skills
if [ "$(git -C "$S" rev-parse --abbrev-ref HEAD 2>/dev/null)" = main ] && ! emcurso "$S" \
   && [ -z "$(git -C "$S" status --porcelain 2>/dev/null)" ]; then
  flock -w 150 "$E/lock.git" git -C "$S" pull --rebase -q >/dev/null 2>&1 || { emcurso "$S" && git -C "$S" rebase --abort >/dev/null 2>&1; }
fi   # skills fora da main/sujo: não puxa (é trabalho do usuário)
cd "$COFRE" || exit 1

# C2: sem settings do usuário (allow amplo/hooks); ferramentas com escopo; o resto, negado.
# Escrita: regra Edit(//abs/**) cobre Write; Write(...) no allow NÃO funciona (testado 2026-12-15).
BASE_ALLOW=("Bash(orq *)" "Bash(python3 $D/notificar.py *)"
  "Bash(python3 $COFRE/tools/cofre.py *)" "Bash(bash $COFRE/tools/budget.sh*)"
  "Bash(git -C $COFRE status*)" "Bash(git -C $COFRE diff*)" "Bash(git -C $COFRE log*)"
  "Read" "Grep" "Glob" "Edit(/$COFRE/**)")
BASE_DENY=("Bash(ssh *)" "Bash(scp *)" "Bash(rsync *)" "Bash(python3 -c *)"
  "Bash(sbatch *)" "Bash(scancel *)" "Bash(qsub *)" "Bash(qdel *)" "Bash(pip *)" "Bash(curl *)"
  "Bash(git -C * reset*)" "Bash(git -C * clean*)" "Bash(git -C * push --force*)"
  "Bash(git -C * push -f*)" "Bash(git -c *)" "Edit(/$S/global/**)" "Edit(/$COFRE/tools/**)")

# fase <nome> <modelo> <minutos> <arquivos de prompt...>; usa ALLOW/DENY/EXTRA do chamador
fase() {
  local nome=$1 modelo=$2 minutos=$3; shift 3
  local ts log prompt rc erro
  ts=$(date +%Y%m%d-%H%M%S); log="$E/logs/$ts-$nome.json"
  prompt="$(cat "$D/prompts/comum.md" "$@" | sed -e "s#~/cofre#$COFRE#g" -e "s#~/skills/global/orquestrador#$D#g")
Agora: $(date '+%Y-%m-%d %H:%M %Z'). Modo: $nome. Modelo: $modelo. ORQ_DRY=${ORQ_DRY:-0}."
  timeout "${minutos}m" claude -p "$prompt" --model "$modelo" --output-format json \
    --setting-sources project,local "${EXTRA[@]}" \
    --allowedTools "${ALLOW[@]}" --disallowedTools "${DENY[@]}" >"$log" 2>&1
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
    avisa "orq $nome ($modelo) falhou (rc=$rc): ${erro:-ver $log}"
    return 1
  fi
  touch "$E/logs/$ts-$nome.ok"
}

st=0
# Fase 1 — Haiku: verificar/relatar; mexer em job (submit/cancel/put/mover/novo) é da fase 2.
if [ "$modo" != montagem ]; then
  ALLOW=("${BASE_ALLOW[@]}")
  DENY=("${BASE_DENY[@]}" "Bash(orq submit*)" "Bash(orq cancel*)" "Bash(orq put*)"
        "Bash(orq mover*)" "Bash(orq novo*)" "Edit(/$S/**)")
  EXTRA=()
  extra=""; [ "$modo" = ronda ] && extra="$D/prompts/evento.md"
  fase "$modo" haiku 25 "$D/prompts/verificar.md" "$D/prompts/$modo.md" $extra || st=1
fi
# Fase 2 — Sonnet + advisor Opus: só se há montagem pendente (também sobra de rodada anterior).
if [ -n "$(orq montar --pendentes)" ]; then
  ALLOW=("${BASE_ALLOW[@]}" "Skill" "Edit(/$S/*/references/**)"
         "Bash(git -C $S status*)" "Bash(git -C $S diff*)" "Bash(git -C $S log*)"
         "Bash(git -C $S add *)" "Bash(git -C $S commit *)" "Bash(git -C $S push)" "Bash(git -C $S push -q)")
  DENY=("${BASE_DENY[@]}")
  EXTRA=(--settings '{"advisorModel": "opus"}')
  fase montagem sonnet 40 "$D/prompts/montagem.md" || st=1
fi
find "$E/logs" -type f -mtime +30 -delete
exit $st
