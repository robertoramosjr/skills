#!/usr/bin/env python3
"""notificar.py — avisos ao usuário.

Canal 1: push do app Claude. `claude -p` NÃO envia push ("Remote Control inactive", testado
2026-12-15); por isso o texto vai para push.queue e a sessão residente orq-rc (Remote Control)
é acordada por tmux send-keys (DRENAR), drena a fila e chama PushNotification (sem /loop). Canal 2 (urgente, ou orq-rc parado): e-mail via `mail` da
access (sem credencial no PC).

  notificar.py enviar "texto" [--urgente]
  notificar.py cutucar         (acorda a sessão orq-rc: DRENAR)
  notificar.py drenar          (imprime e esvazia a fila; usado pela sessão orq-rc)
  notificar.py enfileirar "t"  (só fila; a sessão orq-rc devolve push não enviado)
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import clusters  # noqa: E402

EMAIL = "robeerto.aguiar.ramos@gmail.com"
MAX = 300
FILA = os.path.join(os.environ.get("ORQ_STATE", os.path.expanduser("~/.local/state/orquestrador")),
                    "push.queue")


def _curto(texto):
    t = " ".join(texto.split())
    return t if len(t) <= MAX else t[:MAX - 1] + "…"


def _rc_vivo(runner):
    """Sessão residente com Remote Control (tmux -L orq, sessão 'orq-rc', igual no PC e na access)."""
    r = runner(["tmux", "-L", "orq", "has-session", "-t", "orq-rc"], capture_output=True, text=True)
    return r.returncode == 0


def cutucar(runner=subprocess.run):
    """Acorda a sessão orq-rc (evento): sem /loop, ela só gasta token quando recebe DRENAR."""
    try:
        runner(["tmux", "-L", "orq", "send-keys", "-t", "orq-rc", "-l", "DRENAR"],
               capture_output=True, text=True)
        runner(["tmux", "-L", "orq", "send-keys", "-t", "orq-rc", "Enter"],
               capture_output=True, text=True)
    except OSError:
        pass


def notificar(texto, urgente=False, runner=subprocess.run, fila=FILA):
    t = _curto(texto)
    canais = []
    try:
        os.makedirs(os.path.dirname(fila), exist_ok=True)
        with open(fila, "a") as fh:
            fh.write(t + "\n")
        canais.append("push")
    except (OSError, ValueError):
        pass
    if os.environ.get("ORQ_DRY") == "1":   # teste: sem efeito externo
        return "+".join(canais) if canais else "falhou"
    vivo = _rc_vivo(runner)
    if vivo and canais:
        cutucar(runner)
    if urgente or not vivo or not canais:
        assunto = "[orq] " + t[:60]
        try:
            rc, _ = clusters.run("access", "mail -s %s %s" % (_aspas(assunto), EMAIL),
                                 runner=runner, entrada=t + "\n")
            if rc == 0:
                canais.append("email")
        except clusters.Inacessivel:
            pass
    return "+".join(canais) if canais else "falhou"


def enfileirar(texto, fila=FILA):
    """Só a fila (sem e-mail): a sessão orq-rc devolve o push que não saiu."""
    os.makedirs(os.path.dirname(fila), exist_ok=True)
    with open(fila, "a") as fh:
        fh.write(_curto(texto) + "\n")


def _aspas(s):
    return "'" + s.replace("'", "'\\''") + "'"


def drenar(fila=FILA):
    if not os.path.exists(fila):
        return 0
    tmp = fila + ".drenando"
    os.replace(fila, tmp)
    with open(tmp) as fh:
        sys.stdout.write(fh.read())
    os.unlink(tmp)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    e = sub.add_parser("enviar")
    e.add_argument("texto")
    e.add_argument("--urgente", action="store_true")
    q = sub.add_parser("enfileirar")
    q.add_argument("texto")
    sub.add_parser("drenar")
    sub.add_parser("cutucar")
    a = ap.parse_args(argv)
    if a.cmd == "enviar":
        print(notificar(a.texto, a.urgente))
        return 0
    if a.cmd == "enfileirar":
        enfileirar(a.texto)
        return 0
    if a.cmd == "drenar":
        return drenar()
    if a.cmd == "cutucar":
        cutucar()
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
