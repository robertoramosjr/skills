"""SSH sem agente e leitura de fila (SLURM/PBS) nos 5 clusters do orquestrador."""
import os
import re
import subprocess

CLUSTERS = {
    "harpia": {"ssh": "harpia", "sched": "slurm", "user": "rramos",
               "py": "/usr/bin/python3"},
    "access": {"ssh": "access2.grid.unesp.br", "sched": "slurm", "user": "rramos",
               "py": "/opt/gridunesp/dist/miniconda/24.4.0/libmamba/bin/python3"},
    "picasso": {"ssh": "picasso", "sched": "slurm", "user": "resh001242",
                "py": "/usr/bin/python3", "squeue": False},
    "coaraci": {"ssh": "coaraci", "sched": "slurm", "user": "roarj",
                "py": "/opt/spack/opt/spack/linux-oracle8-zen2/gcc-12.2.0/miniconda3-24.7.1/bin/python3"},
    "bohr": {"ssh": "bohr", "sched": "pbs", "user": "roarj",
             "py": "/home/des01/zacarias/roarj/miniforge3/bin/python3"},
}

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
            "-o", "ControlMaster=auto",
            "-o", "ControlPath=" + os.path.expanduser("~/.ssh/sockets/%r@%h:%p"),
            "-o", "ControlPersist=10m", "-o", "LogLevel=ERROR"]

SLURM = {"PENDING": "fila", "REQUEUED": "fila", "CONFIGURING": "fila",
         "RUNNING": "rodando", "COMPLETING": "rodando", "SUSPENDED": "rodando",
         "COMPLETED": "fim", "CANCELLED": "cancelado"}
PBS = {"Q": "fila", "H": "fila", "W": "fila", "T": "fila",
       "R": "rodando", "E": "rodando", "B": "rodando"}


class Inacessivel(Exception):
    pass


def run(cluster, cmd, timeout=60, runner=subprocess.run, entrada=None):
    """Executa cmd no cluster; devolve (rc, stdout+stderr). SSH 255/timeout → Inacessivel."""
    argv = ["ssh"] + SSH_OPTS + [CLUSTERS[cluster]["ssh"], cmd]
    try:
        r = runner(argv, input=entrada, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Inacessivel(cluster)
    if r.returncode == 255:
        raise Inacessivel(cluster)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _slurm(estado):
    estado = estado.split()[0] if estado.strip() else ""
    return SLURM.get(estado, "falha")


def parse_squeue(txt):
    d = {}
    for ln in txt.splitlines():
        partes = ln.strip().split("|")
        if len(partes) >= 2 and partes[0]:
            d[partes[0]] = _slurm(partes[1])
    return d


def parse_sacct(txt):
    d = {}
    for ln in txt.splitlines():
        partes = ln.strip().split("|")
        if len(partes) >= 2 and partes[0] and "." not in partes[0]:
            d[partes[0]] = _slurm(partes[1])
    return d


def parse_qstat(txt):
    d, atual = {}, None
    for ln in txt.splitlines():
        m = re.match(r"^Job Id:\s*(\S+)", ln)
        if m:
            atual = m.group(1).split(".")[0]
            continue
        if atual is None:
            continue
        m = re.match(r"^\s*job_state\s*=\s*(\S+)", ln)
        if m:
            st = m.group(1)
            d[atual] = PBS.get(st, "fim" if st in ("F", "X") else "falha")
        m = re.match(r"^\s*Exit_status\s*=\s*(-?\d+)", ln)
        if m and d.get(atual) == "fim" and int(m.group(1)) != 0:
            d[atual] = "falha"
    return d


def _agregar(jobid, d):
    """Estado do jobid; base de array agrega as tarefas <jobid>_N."""
    if jobid in d:
        return d[jobid]
    tarefas = [v for k, v in d.items() if k.startswith(jobid + "_")]
    if not tarefas:
        return "desconhecido"
    for st in ("rodando", "fila"):
        if st in tarefas:
            return st
    return "fim" if all(t == "fim" for t in tarefas) else "falha"


def estados(cluster, jobids, runner=subprocess.run):
    if not jobids:
        return {}
    cfg = CLUSTERS[cluster]
    ids = ",".join(jobids)
    if cfg["sched"] == "pbs":
        _, ativo = run(cluster, "qstat -f %s 2>/dev/null" % " ".join(jobids), runner=runner)
        d = parse_qstat(ativo)
        faltam = [j for j in jobids if j not in d]
        if faltam:
            _, hist = run(cluster, "qstat -x -f %s 2>/dev/null" % " ".join(faltam), runner=runner)
            d.update(parse_qstat(hist))
    else:
        _, txt = run(cluster, "sacct -n -P -X -j %s -o JobID,State,ExitCode 2>/dev/null" % ids,
                     runner=runner)
        d = parse_sacct(txt)
        faltam = [j for j in jobids if _agregar(j, d) == "desconhecido"]
        if faltam and cfg.get("squeue", True):
            _, txt = run(cluster, 'squeue -h -j %s -o "%%i|%%T" 2>/dev/null' % ",".join(faltam),
                         runner=runner)
            d.update(parse_squeue(txt))
    return {j: _agregar(j, d) for j in jobids}
