#!/bin/bash
# job_watchdog.sh — watchdog de TRAVAMENTO, padrão em todo job (regra do usuário, 2026-11-12).
# Motivo: jobs 1931613/1931621 (Ag2CrO4, coaraci) ficaram 55 h e 31 h com o VASP parado
# (mpirun vivo, saida.out sem crescer) até o TIMEOUT de 3 d: ~7 mil núcleo-h perdidos.
#
# Uso (no job.sh, depois do bloco de ambiente):
#   source ~/skills/global/job_watchdog.sh
#   run_watched mpirun -np 48 vasp_std > saida_$j.out 2>&1
#   rc=$?          # 124 = travou e foi morto (marcador STALLED criado no diretório)
#
# Critério: o comando é rodado em grupo de processos próprio; a cada poll olha o mtime mais recente
# entre os arquivos do diretório atual (inclui o stdout redirecionado). Sem mudança por
# WATCHDOG_IDLE_SEC → SIGTERM no grupo, 20 s depois SIGKILL, grava STALLED + linha em WATCHDOG_LOG.
# Variáveis (opcionais):
#   WATCHDOG_IDLE_SEC  limite de inatividade, padrão 2700 (45 min). Subir (ex. 7200) só quando um
#                      passo legítimo escreve menos que isso (SCF de >250 átomos, LOBSTER, aoforce).
#   WATCHDOG_GRACE_SEC carência inicial antes de contar (setup/leitura de WAVECAR), padrão 900.
#   WATCHDOG_POLL_SEC  intervalo, padrão min(60, IDLE/4).
#   WATCHDOG_DEPTH     profundidade do mtime observado em $WATCHDOG_DIR, padrão 1 (só o diretório).
#                      Subir (ex. 2) para programas que escrevem em subpastas (scan TM: stre_X/).
#                      Corrige falso STALLED (1483 luminol, 2026-12-17).
#   WATCHDOG_LOG       arquivo de log (padrão ./watchdog.log).
#   WATCHDOG_DIR       diretório observado (padrão $PWD no momento da chamada).
# Não cobre deadlock em que o programa continua escrevendo; só inatividade de saída.
# Stdin é preservado: `run_watched crystalOMP < INPUT` funciona (corrigido 2026-11-17; antes chegava /dev/null).
# ÓRFÃOS (corrigido 2026-12-17): antes o comando rodava com `setsid`, fora da sessão do job; no PBS o kill de
# walltime/qdel matava só o shell e o programa seguia vivo, escrevendo na pasta do job seguinte (bohr 367615 → 367638,
# 367329/367335). Três defesas agora:
#   1. grupo próprio, mas na MESMA sessão (setpgrp via perl; sem perl cai no setsid + defesa 2): o PBS alcança o programa;
#   2. trap de TERM/INT/HUP: mata o grupo (TERM, WATCHDOG_KILL_SEC=5 s, KILL; o PBS dá ~10 s) e repassa o sinal ao
#      trap de quem chamou;
#   3. PR_SET_PDEATHSIG (x86_64): se o shell levar SIGKILL direto, o kernel manda SIGTERM ao programa.
# Não usar `setsid`/`nohup` no job.sh. Teste: global/tests/test_job_watchdog.sh

# mata o grupo $1 (TERM, até $2 s, KILL). Só por grupo se $1 for líder: senão atingiria o próprio job.
_rw_kill() {
  local p=$1 n=$2 alvo=$1 g
  g=$(ps -o pgid= -p "$p" 2>/dev/null | tr -d ' ')
  if [ -z "$g" ] || [ "$g" = "$p" ]; then alvo="-$p"; fi
  kill -TERM -- "$alvo" 2>/dev/null || return 0
  while [ "$n" -gt 0 ] && kill -0 -- "$alvo" 2>/dev/null; do sleep 1; n=$((n-1)); done
  kill -KILL -- "$alvo" 2>/dev/null || true
}

run_watched() {
  local idle=${WATCHDOG_IDLE_SEC:-2700} grace=${WATCHDOG_GRACE_SEC:-900}
  local poll=${WATCHDOG_POLL_SEC:-$(( idle/4 < 60 ? (idle/4 > 0 ? idle/4 : 1) : 60 ))}
  local dir=${WATCHDOG_DIR:-$PWD} log=${WATCHDOG_LOG:-$PWD/watchdog.log} depth=${WATCHDOG_DEPTH:-1}
  local pid last now t0 rc old spid _rw_sig='' lanca
  t0=$(date +%s)
  lanca=(setsid)
  if perl -e 1 2>/dev/null; then
    lanca=(perl -e 'setpgrp(0,0); eval { syscall(157,1,15) } if $ARGV[0] eq "x86_64"; shift; exec { $ARGV[0] } @ARGV; print STDERR "run_watched: $ARGV[0]: $!\n"; exit 127' "$(uname -m)")
  fi
  trap - URG                      # num subshell, descarta a lista herdada (inativa) antes de salvar os traps
  old=$(trap -p TERM INT HUP)
  trap '_rw_sig=TERM' TERM; trap '_rw_sig=INT' INT; trap '_rw_sig=HUP' HUP
  # "<&0": an explicit redirection keeps the caller's stdin. Without it, bash (no job control) gives a
  # background command /dev/null as stdin and `run_watched prog < INPUT` reads nothing
  # (CRYSTAL: "END OF DATA IN INPUT DECK", 2026-11-17).
  "${lanca[@]}" "$@" <&0 &
  pid=$!
  while [ -z "$_rw_sig" ] && kill -0 "$pid" 2>/dev/null; do
    # sleep em background + wait: o trap roda na hora (com sleep em primeiro plano só depois do poll)
    sleep "$poll" </dev/null >/dev/null 2>&1 &
    spid=$!
    wait "$spid" 2>/dev/null || true
    if [ -n "$_rw_sig" ]; then kill "$spid" 2>/dev/null || true; break; fi
    kill -0 "$pid" 2>/dev/null || break
    now=$(date +%s)
    (( now - t0 < grace )) && continue
    last=$(find "$dir" -maxdepth "$depth" -type f ! -name STALLED -printf '%T@\n' 2>/dev/null | sort -n | tail -1)
    last=${last%.*}; last=${last:-$t0}
    if (( now - last > idle )); then
      echo "$(date '+%F %T') STALLED: sem escrita em $dir há $(( (now-last)/60 )) min (limite $((idle/60)) min); matando grupo $pid de: $*" >> "$log"
      touch "$dir/STALLED"
      _rw_kill "$pid" 20
      wait "$pid" 2>/dev/null || true
      trap - TERM INT HUP; eval "$old"
      return 124
    fi
  done
  rc=0
  [ -n "$_rw_sig" ] || wait "$pid" || rc=$?
  if [ -n "$_rw_sig" ]; then      # sinal no laço ou durante o wait final
    echo "$(date '+%F %T') SIG$_rw_sig no job (walltime/cancelamento): matando grupo $pid de: $*" >> "$log"
    _rw_kill "$pid" "${WATCHDOG_KILL_SEC:-5}"
    wait "$pid" 2>/dev/null || true
    trap - TERM INT HUP; eval "$old"
    kill -s "$_rw_sig" "$BASHPID" # repassa ao trap de quem chamou (ou encerra o shell)
    return 143
  fi
  trap - TERM INT HUP; eval "$old"
  return $rc
}
