#!/usr/bin/env python3
"""remote_check.py — saúde de job e critério de fim, rodado NO cluster (Python >= 3.6, stdlib).

  remote_check.py saude --codigo vasp|turbomole|cp2k|crystal --dir D [--saida F] [--idle 2700]
                        [--nos n1,n2 --usuario U --cpu-min 3600]
      → JSON {"nivel": "ok"|"suspeito"|"ruim", "motivos": [...], "metricas": {...}}
  remote_check.py criterio --dir D --json '[{"arquivo": "OUTCAR", "contem": "..."}]'
      → JSON {"ok": bool, "faltando": [...]}
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import scf_monitor
except ImportError:  # skills sem o monitor: só os outros critérios
    scf_monitor = None

FATAL = {
    "vasp": ["ZBRENT: fatal", "EDDDAV", "VERY BAD NEWS", "BRMIX: very serious",
             "Error EDDDAV", "internal error"],
    "turbomole": ["ended abnormally"],
    "cp2k": ["ABORT"],
    "crystal": ["TOO MANY CYCLES", "ERROR ****"],
}
SUSPEITO = {"cp2k": ["SCF run NOT converged"]}
ARQS_PADRAO = {"turbomole": ["job.last"]}


def _tail(path, n=2000000):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            tam = fh.tell()
            fh.seek(max(0, tam - n))
            return fh.read().decode("utf-8", "replace")
    except (IOError, OSError):
        return ""


def _mais_recente(d, prof=3, teto=20000):
    """mtime mais recente em d e subpastas (até `prof` níveis; STRESS do VASP escreve em k*/)."""
    t, vistos, pilha = 0.0, 0, [(d, 0)]
    while pilha and vistos < teto:
        atual, nivel = pilha.pop()
        try:
            it = list(os.scandir(atual))
        except OSError:
            continue
        for e in it:
            vistos += 1
            try:
                if e.is_file():
                    t = max(t, e.stat().st_mtime)
                elif e.is_dir(follow_symlinks=False) and nivel < prof:
                    pilha.append((e.path, nivel + 1))
            except OSError:
                pass
    return t


def _energias(oszicar):
    return [float(m.group(1)) for m in re.finditer(r"F=\s*(\S+)", _tail(oszicar))
            if re.match(r"^-?[\d.]+E?[-+]?\d*$", m.group(1), re.I)]


def saude(codigo, d, saida=None, idle=2700, agora=None, cpu=None, cpu_min=None):
    motivos_ruim, motivos_susp, met = [], [], {}
    agora = time.time() if agora is None else agora
    if not os.path.isdir(d):
        return {"nivel": "erro", "motivos": ["DIR_INEXISTENTE: %s" % d], "metricas": {}}
    recente = _mais_recente(d)
    met["idle_s"] = int(agora - recente) if recente else None
    if recente and agora - recente > idle:
        motivos_ruim.append("PARADO: nada escrito há %d s" % (agora - recente))

    arquivos = list(ARQS_PADRAO.get(codigo, []))
    if saida:
        arquivos.append(saida)
    for a in arquivos:
        txt = _tail(os.path.join(d, a))
        for s in FATAL.get(codigo, []):
            if s in txt:
                motivos_ruim.append("FATAL %s: %r" % (a, s))
        for s in SUSPEITO.get(codigo, []):
            if s in txt:
                motivos_susp.append("%s: %r" % (a, s))

    osz = os.path.join(d, "OSZICAR")
    if codigo == "vasp" and os.path.exists(osz):
        if scf_monitor is not None:
            cs = scf_monitor.cycles(osz)
            if cs and not cs[-1][1]:
                met["passos_ciclo"] = len(cs[-1][0])
                t = scf_monitor.first_trigger(cs[-1][0])
                if t:
                    motivos_ruim.append("SCF %s no passo %d" % (t[1], t[0]))
        es = _energias(osz)
        met["passos_ionicos"] = len(es)
        ult = es[-6:]
        if len(ult) == 6 and all(ult[i + 1] > ult[i] for i in range(5)):
            motivos_susp.append("energia subindo em 5 passos iônicos seguidos")

    if cpu is not None and cpu_min is not None:
        met["cpu_pct"] = cpu
        if cpu < cpu_min:
            motivos_ruim.append("COARACI_SUBUSO: %%CPU %.0f < %.0f" % (cpu, cpu_min))

    nivel = "ruim" if motivos_ruim else ("suspeito" if motivos_susp else "ok")
    return {"nivel": nivel, "motivos": motivos_ruim + motivos_susp, "metricas": met}


def _tem(path, s, bloco=1 << 20):
    """s aparece em algum ponto do arquivo (lido inteiro, em blocos com sobreposição)."""
    b = s.encode("utf-8")
    resto = b""
    try:
        with open(path, "rb") as fh:
            while True:
                pedaco = fh.read(bloco)
                if not pedaco:
                    return False
                if b in resto + pedaco:
                    return True
                resto = (resto + pedaco)[-(len(b) - 1):] if len(b) > 1 else b""
    except (IOError, OSError):
        return False


def criterio(d, lista, bloco=1 << 20):
    if not lista:
        return {"ok": False, "faltando": ["sem criterio_ok: decidir com o usuário"]}
    faltando = []
    for c in lista:
        caminhos = sorted(glob.glob(os.path.join(d, c["arquivo"])))
        if not caminhos:
            faltando.append("%s ausente" % c["arquivo"])
            continue
        for p in caminhos:
            nome = os.path.relpath(p, d)
            if "contem" in c and not _tem(p, c["contem"], bloco):
                faltando.append("%s sem %r" % (nome, c["contem"]))
            if "nao_contem" in c and _tem(p, c["nao_contem"], bloco):
                faltando.append("%s contém %r" % (nome, c["nao_contem"]))
    return {"ok": not faltando, "faltando": faltando}


def soma_cpu_top(txt):
    """Soma %CPU da ÚLTIMA iteração de `top -b -n2` (a 1ª é média desde o boot)."""
    blocos = re.split(r"(?m)^top - ", txt)
    ultimo = blocos[-1].splitlines()
    col, total = None, 0.0
    for ln in ultimo:
        campos = ln.split()
        if "%CPU" in campos:
            col = campos.index("%CPU")
            continue
        if col is not None and len(campos) > col:
            try:
                total += float(campos[col].replace(",", "."))
            except ValueError:
                pass
    return total


def _cpu_nos(nos, usuario):
    total = 0.0
    for n in nos.split(","):
        try:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", n, "top -b -n2 -d 3 -u %s" % usuario],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               universal_newlines=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            return None                      # CPU não medida: sem acusar subuso
        total += soma_cpu_top(r.stdout)
    return total


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("saude")
    s.add_argument("--codigo", required=True, choices=sorted(FATAL))
    s.add_argument("--dir", required=True)
    s.add_argument("--saida")
    s.add_argument("--idle", type=int, default=2700)
    s.add_argument("--nos")
    s.add_argument("--usuario")
    s.add_argument("--cpu-min", type=float)
    c = sub.add_parser("criterio")
    c.add_argument("--dir", required=True)
    c.add_argument("--json", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "saude":
        d = os.path.expanduser(a.dir)
        cpu = _cpu_nos(a.nos, a.usuario) if a.nos and a.usuario else None
        print(json.dumps(saude(a.codigo, d, a.saida, a.idle, cpu=cpu, cpu_min=a.cpu_min),
                         ensure_ascii=False))
    elif a.cmd == "criterio":
        print(json.dumps(criterio(os.path.expanduser(a.dir), json.loads(a.json)),
                         ensure_ascii=False))
    else:
        ap.print_help()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
