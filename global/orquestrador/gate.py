#!/usr/bin/env python3
"""gate.py — confere as regras duras ANTES de sbatch/qsub (roda no cluster; Python >= 3.6).

  gate.py --cluster C --script job.sh [--dir D] [--legado]
  exit 0 = passou; exit 1 = uma falha por linha no stdout ("REGRA: detalhe").
Regras: ~/.claude/CLAUDE.md (COARACI, E-MAIL, WATCHDOG), ~/cofre/CLAUDE.md (TURBOMOLE, PASTAS).
"""
import argparse
import os
import re
import sys

EMAIL = "robeerto.aguiar.ramos@gmail.com"
PBS_CLUSTERS = ("bohr",)


def _opcoes_slurm(texto):
    """Dict opção → valor a partir das linhas #SBATCH (aceita --a=b, --a b, -X b, várias por linha)."""
    ops = {}
    for ln in texto.splitlines():
        if not ln.startswith("#SBATCH"):
            continue
        toks = ln[len("#SBATCH"):].split("#")[0].split()
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.startswith("--"):
                if "=" in t:
                    k, v = t[2:].split("=", 1)
                elif i + 1 < len(toks) and not toks[i + 1].startswith("-"):
                    k, v = t[2:], toks[i + 1]
                    i += 1
                else:
                    k, v = t[2:], ""
            elif t.startswith("-") and len(t) >= 2:
                k = t[1:2]
                v = t[2:]
                if not v and i + 1 < len(toks) and not toks[i + 1].startswith("-"):
                    v = toks[i + 1]
                    i += 1
            else:
                i += 1
                continue
            ops[k] = v
            i += 1
    curto = {"N": "nodes", "n": "ntasks", "c": "cpus-per-task", "p": "partition"}
    return {curto.get(k, k): v for k, v in ops.items()}


def _int(v, padrao=1):
    m = re.match(r"\s*(\d+)", v or "")
    return int(m.group(1)) if m else padrao


def _mail(cluster, texto, ops):
    if cluster in PBS_CLUSTERS:
        f = []
        if not re.search(r"(?m)^#PBS\s+-M\s+.*" + re.escape(EMAIL), texto):
            f.append("MAIL: falta '#PBS -M %s'" % EMAIL)
        m = re.search(r"(?m)^#PBS\s+-m\s+(\S+)", texto)
        if not m or set(m.group(1)) != set("abe"):
            f.append("MAIL: falta '#PBS -m abe'")
        return f
    f = []
    if EMAIL not in ops.get("mail-user", ""):
        f.append("MAIL: --mail-user=%s ausente" % EMAIL)
    if ops.get("mail-type", "").upper() != "ALL":
        f.append("MAIL: --mail-type=ALL obrigatório (achado %r)" % ops.get("mail-type"))
    return f


def _coaraci(ops):
    f = []
    part = ops.get("partition", "")
    if part == "gpu-x":
        if "exclusive" in ops:
            f.append("COARACI: gpu-x é compartilhada, sem --exclusive")
        if ops.get("gres") != "gpu:1":
            f.append("COARACI: gpu-x exige --gres=gpu:1")
        if _int(ops.get("cpus-per-task")) != 16:
            f.append("COARACI: gpu-x exige --cpus-per-task=16")
        if ops.get("mem", "").upper() != "32G":
            f.append("COARACI: gpu-x exige --mem=32G")
        return f
    if part != "par48-x":
        f.append("COARACI: partição deve ser par48-x (ou gpu-x), achado %r" % part)
    if _int(ops.get("nodes"), 0) != 1:
        f.append("COARACI: -N 1 obrigatório")
    if "exclusive" not in ops:
        f.append("COARACI: --exclusive obrigatório")
    if ops.get("mem") != "0":
        f.append("COARACI: --mem=0 obrigatório")
    tarefas = _int(ops.get("ntasks"), 0) or _int(ops.get("ntasks-per-node"), 1)
    nucleos = tarefas * _int(ops.get("cpus-per-task"), 1)
    if nucleos != 48:
        f.append("COARACI: nó inteiro = 48 núcleos (ntasks×cpus-per-task = %d)" % nucleos)
    return f


def _turbomole(texto, arquivos):
    f = []
    control = arquivos.get("control")
    if control is not None:
        m = re.search(r"\$scfiterlimit\s+(\d+)", control)
        if not m or int(m.group(1)) < 1500:
            f.append("TURBOMOLE: control precisa de $scfiterlimit 1500")
    # linhas que só matam/procuram processo (pkill/pgrep/kill) não rodam jobex
    for m in re.finditer(r"(?m)^(?![^#\n]*\b(?:pkill|pgrep|kill)\b)[^#\n]*\bjobex\b([^\n]*)", texto):
        c = re.search(r"-c\s+(\d+)", m.group(1))
        if not c or int(c.group(1)) < 800:
            f.append("TURBOMOLE: jobex precisa de -c 800")
    return f


VASP_CALC = re.compile(r"^paw_[^_/]+_(2x|1\.125x)ENMAX_[A-Za-z0-9-]+(_OK)?$")
# pastas legadas aceitas (decisão do usuário 2026-12-17): SH nativo do azobenzeno na Bohr
PASTAS_LEGADAS = {("turbomole", "sh_bohr")}
OUTRO_CALC = re.compile(r"^[a-z0-9-]+_[^_/]+_[^_/]+(_OK)?$")


def _pasta(d):
    m = re.search(r"work_([a-z0-9]+)/([^/]+)/([^/]+)", d or "")
    if not m:
        return ["PASTA: fora de work_<codigo>/<material>/<calculo> (%s)" % d]
    codigo, calc = m.group(1), m.group(3)
    if calc.startswith("_") or (codigo, calc) in PASTAS_LEGADAS:
        return []
    padrao = VASP_CALC if codigo == "vasp" else OUTRO_CALC
    if not padrao.match(calc):
        return ["PASTA: %r fora do padrão de %s (02_Memory/meta/nomenclatura-pastas.md)"
                % (calc, codigo)]
    return []


def _orfao(texto):
    """Programa fora da sessão do job sobrevive ao kill de walltime/qdel (bohr 367615, 2026-12-17)."""
    f = []
    if re.search(r"(?m)^[^#\n]*(?<![\w-])(setsid|nohup|disown)(?![\w-])", texto):
        f.append("ORFAO: setsid/nohup/disown no job deixa processo vivo após o kill; usar só run_watched")
    for m in re.finditer(r"(?m)^[^#\n]*(?:\bsource|(?<!\S)\.)\s+(\S*job_watchdog\.sh)", texto):
        if not re.search(r"skills/global/job_watchdog\.sh$", m.group(1).strip("\"'")):
            f.append("ORFAO: cópia local do watchdog (%s); usar ~/skills/global/job_watchdog.sh" % m.group(1))
    if re.search(r"(?m)^\s*(function\s+run_watched\b|run_watched\s*\(\))", texto):
        f.append("ORFAO: run_watched embutido no job; usar ~/skills/global/job_watchdog.sh")
    return f


def checar(cluster, texto, d, arquivos, legado=False):
    ops = _opcoes_slurm(texto)
    falhas = _mail(cluster, texto, ops)
    if not re.search(r"(?m)^[^#\n]*\brun_watched\b", texto):
        falhas.append("WATCHDOG: programa deve rodar via run_watched (job_watchdog.sh)")
    falhas += _orfao(texto)
    if cluster == "coaraci":
        falhas += _coaraci(ops)
    falhas += _turbomole(texto, arquivos)
    if not legado:
        falhas += _pasta(d)
    return falhas


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cluster", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--dir")
    ap.add_argument("--legado", action="store_true")
    a = ap.parse_args(argv)
    script = os.path.expanduser(a.script)
    d = a.dir or os.path.dirname(os.path.abspath(script))
    with open(script) as fh:
        texto = fh.read()
    arquivos = {}
    ctl = os.path.join(os.path.expanduser(d), "control")
    if os.path.exists(ctl):
        with open(ctl) as fh:
            arquivos["control"] = fh.read()
    falhas = checar(a.cluster, texto, d, arquivos, a.legado)
    for f in falhas:
        print(f)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
