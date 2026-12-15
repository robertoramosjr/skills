#!/usr/bin/env python3
"""lider.py — concessão (lease) que decide qual hub age: PC (seg–sex 08:30–17:00) ou access.

A concessão mora NA ACCESS (`<estado>/lease.json`, protegida por `lease.lock`), única máquina que
os dois hubs alcançam. O PC chama este script por SSH; a access chama localmente.

  lider.py reivindicar --hub pc|access [--minutos 40] [--agora TS] [--estado DIR]  → "sim"(0)|"nao"(1)
  lider.py liberar --hub pc [--agora TS] [--estado DIR]
"""
import argparse
import datetime
import fcntl
import json
import os
import sys
import time

ESTADO = os.environ.get("ORQ_STATE", os.path.expanduser("~/.local/state/orquestrador"))
INICIO, FIM = (8, 30), (17, 0)


def janela_pc(agora):
    dt = datetime.datetime.fromtimestamp(agora)
    return dt.weekday() < 5 and INICIO <= (dt.hour, dt.minute) < FIM


def decidir(hub, agora, lease, outro_ocupado):
    expirado = not lease or lease.get("ate", 0) <= agora
    if hub == "pc":
        if not janela_pc(agora):
            return False
        if not lease or lease.get("hub") == "pc":
            return True
        return not outro_ocupado          # concessão da access (válida ou vencida): só se ela estiver parada
    return expirado or lease.get("hub") == "access"


def ocupado(estado, nomes=("lock.claude", "lock.monitor")):
    for n in nomes:
        p = os.path.join(estado, n)
        if not os.path.exists(p):
            continue
        with open(p, "a") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
            except OSError:
                return True
    return False


def _com_lease(estado, fn):
    os.makedirs(estado, exist_ok=True)
    with open(os.path.join(estado, "lease.lock"), "w") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        p = os.path.join(estado, "lease.json")
        try:
            with open(p) as fh:
                lease = json.load(fh)
        except (IOError, OSError, ValueError):
            lease = None
        res, novo = fn(lease)
        if novo is not None:
            with open(p + ".tmp", "w") as fh:
                json.dump(novo, fh)
            os.replace(p + ".tmp", p)
        return res


def reivindicar(hub, agora, minutos=40, estado=ESTADO):
    def fn(lease):
        outro = hub == "pc" and ocupado(estado)
        if not decidir(hub, agora, lease, outro):
            return False, None
        ate = agora + minutos * 60
        if lease and lease.get("hub") == hub:
            ate = max(ate, lease.get("ate", 0))
        return True, {"hub": hub, "ate": ate, "renovado": agora}
    return _com_lease(estado, fn)


def liberar(hub, agora, estado=ESTADO):
    def fn(lease):
        if lease and lease.get("hub") == hub:
            return True, dict(lease, ate=agora)
        return False, None
    return _com_lease(estado, fn)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("acao", choices=["reivindicar", "liberar"])
    ap.add_argument("--hub", required=True, choices=["pc", "access"])
    ap.add_argument("--minutos", type=int, default=40)
    ap.add_argument("--agora", type=float)
    ap.add_argument("--estado", default=ESTADO)
    a = ap.parse_args(argv)
    agora = a.agora if a.agora is not None else time.time()
    if a.acao == "liberar":
        liberar(a.hub, agora, a.estado)
        print("liberado")
        return 0
    ok = reivindicar(a.hub, agora, a.minutos, a.estado)
    print("sim" if ok else "nao")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
