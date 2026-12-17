#!/bin/bash
# Testa run_watched: rc, stdin, travamento e ausência de órfãos. Uso: test_job_watchdog.sh [arquivo_watchdog]
WD=$(readlink -f "${1:-$(dirname "$0")/../job_watchdog.sh}")
T=$(mktemp -d); cd "$T" || exit 1; n=0; bad=0
ok() { n=$((n+1)); if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: esperado '$3', achado '$2'"; bad=$((bad+1)); fi; }
vivo() { local p; for p in $(cat "$@" 2>/dev/null); do kill -0 "$p" 2>/dev/null && { echo vivo; return; }; done; echo morto; }
limpa() { kill -KILL $(cat "$@" 2>/dev/null) 2>/dev/null; }
cat > prog.sh <<'P'
#!/bin/bash
sleep 120 & echo $! > neto.pid
echo $$ > filho.pid
wait
P
chmod +x prog.sh
export WATCHDOG_POLL_SEC=1
ok "rc preservado" "$(bash -c "source $WD; run_watched bash -c 'exit 7'; echo \$?")" 7
ok "stdin" "$(bash -c "source $WD; echo oi | run_watched cat")" oi
ok "comando inexistente" "$(bash -c "source $WD; run_watched nao_existe_x 2>/dev/null; echo \$?")" 127
ok "set -eu" "$(bash -c "set -eu; source $WD; run_watched sleep 2; echo fim")" fim
ok "argumentos com espaço" "$(bash -c "source $WD; run_watched printf '%s|' 'a b' c")" "a b|c|"
mkdir st; ok "travamento rc 124" "$(cd st; WATCHDOG_IDLE_SEC=2 WATCHDOG_GRACE_SEC=0 bash -c "source $WD; run_watched ../prog.sh; echo \$?" 2>/dev/null)" 124
ok "travamento mata filho e neto" "$(vivo st/*.pid)" morto; limpa st/*.pid
# poll longo: o trap tem de agir na hora, não no fim do poll
for s in TERM HUP KILL; do
  mkdir $s; ( cd $s; WATCHDOG_POLL_SEC=60 exec bash -c "source $WD; run_watched ../prog.sh; echo depois > depois" ) >/dev/null 2>&1 & p=$!
  sleep 2; kill -$s $p; wait $p 2>/dev/null; sleep 1
  ok "SIG$s no shell: filho morto" "$(vivo $s/filho.pid)" morto
  [ $s = KILL ] || { ok "SIG$s: neto morto" "$(vivo $s/neto.pid)" morto; ok "SIG$s: script não segue" "$(ls $s/depois 2>/dev/null)" ""; }
  limpa $s/*.pid
done
mkdir tr; ( cd tr; exec bash -c "source $WD; trap 'echo chamou > t; exit 9' TERM; run_watched ../prog.sh" ) 2>/dev/null & p=$!
sleep 2; kill -TERM $p; wait $p; ok "trap do chamador roda" "$?$(cat tr/t 2>/dev/null)" 9chamou; limpa tr/*.pid
ok "trap do chamador restaurado" "$(bash -c "source $WD; trap 'echo x' TERM; run_watched true; trap -p TERM")" "trap -- 'echo x' SIGTERM"
ok "subshell não herda trap do pai" "$(bash -c "source $WD; trap 'echo x' TERM; ( run_watched true; trap -p TERM )")" ""
# mesma sessão (o que o PBS usa para achar os processos)
bash -c "source $WD; run_watched bash -c 'ps -o sid= -p \$\$ > s1'; ps -o sid= -p \$\$ > s0"
ok "mesma sessão do job" "$(tr -d ' ' < s1)" "$(tr -d ' ' < s0)"
cd /; rm -rf "$T"; echo "$((n-bad))/$n ok"; [ $bad = 0 ]
