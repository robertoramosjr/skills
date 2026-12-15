"""SSH sem agente e leitura de fila (SLURM/PBS) nos 5 clusters do orquestrador."""
import os
import re
import subprocess

CLUSTERS = {
    "harpia": {"ssh": "rramos@harpia.fc.unesp.br", "sched": "slurm", "user": "rramos",
               "py": "/usr/bin/python3"},
    "access": {"ssh": "rramos@access2.grid.unesp.br", "sched": "slurm", "user": "rramos",
               "py": "/opt/gridunesp/dist/miniconda/24.4.0/libmamba/bin/python3"},
    "picasso": {"ssh": "resh001242@picasso.scbi.uma.es", "sched": "slurm", "user": "resh001242",
                "py": "/usr/bin/python3", "squeue": False},
    "coaraci": {"ssh": "roarj@coaraci.ifi.unicamp.br", "sched": "slurm", "user": "roarj",
                "salto": "roarj@gate.ifi.unicamp.br",
                "py": "/opt/spack/opt/spack/linux-oracle8-zen2/gcc-12.2.0/miniconda3-24.7.1/bin/python3"},
    "bohr": {"ssh": "roarj@bohr.ifi.unicamp.br", "sched": "pbs", "user": "roarj",
             "salto": "roarj@gate.ifi.unicamp.br",
             "py": "/home/des01/zacarias/roarj/miniforge3/bin/python3"},
}

# Chave: id_orq na access (dedicada, sem senha); no PC a id_ed25519 (sem senha). Nada depende
# do ~/.ssh/config de nenhuma máquina: destino user@host explícito e salto pelo gate via ProxyCommand.
KEY = os.path.expanduser("~/.ssh/id_orq")
if not os.path.exists(KEY):
    KEY = os.path.expanduser("~/.ssh/id_ed25519")
BASE = ["-i", KEY, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new"]
SSH_OPTS = BASE + ["-o", "ConnectTimeout=15", "-o", "ControlMaster=auto",
                   "-o", "ControlPath=" + os.path.expanduser("~/.ssh/sockets/%r@%h:%p"),
                   "-o", "ControlPersist=10m", "-o", "LogLevel=ERROR"]


def _opts(cluster):
    salto = CLUSTERS[cluster].get("salto")
    if not salto:
        return list(SSH_OPTS)
    proxy = "ssh %s -W %%h:%%p %s" % (" ".join(BASE), salto)
    return SSH_OPTS + ["-o", "ProxyCommand=" + proxy]


def ssh_argv(cluster):
    return ["ssh"] + _opts(cluster) + [CLUSTERS[cluster]["ssh"]]


def ssh_cmd(cluster):
    """String para `rsync -e` / `scp`-like (aspas no ProxyCommand)."""
    partes = []
    for x in _opts(cluster):
        partes.append("'%s'" % x if " " in x else x)
    return "ssh " + " ".join(partes)

SLURM = {"PENDING": "fila", "REQUEUED": "fila", "CONFIGURING": "fila",
         "REQUEUE_HOLD": "fila", "REQUEUE_FED": "fila", "RESV_DEL_HOLD": "fila",
         "STOPPED": "rodando", "RESIZING": "rodando", "SIGNALING": "rodando",
         "STAGE_OUT": "rodando", "PREEMPTED": "desconhecido",
         "RUNNING": "rodando", "COMPLETING": "rodando", "SUSPENDED": "rodando",
         "COMPLETED": "fim", "CANCELLED": "cancelado"}
PBS = {"Q": "fila", "H": "fila", "W": "fila", "T": "fila",
       "R": "rodando", "E": "rodando", "B": "rodando"}


class Inacessivel(Exception):
    pass


class SchedIndisponivel(Inacessivel):
    """SSH ok, mas o escalonador falhou (slurmdbd/pbs_server fora): NUNCA vira 'desconhecido'."""


def run(cluster, cmd, timeout=60, runner=subprocess.run, entrada=None):
    """Executa cmd no cluster; devolve (rc, stdout+stderr). SSH 255/timeout → Inacessivel."""
    argv = ssh_argv(cluster) + [cmd]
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
    """Só 'consulta ok e o job não aparece' vira desconhecido; falha do escalonador levanta."""
    if not jobids:
        return {}
    cfg = CLUSTERS[cluster]
    ids = ",".join(jobids)
    if cfg["sched"] == "pbs":
        rc, ativo = run(cluster, "qstat -f %s 2>&1" % " ".join(jobids), runner=runner)
        if rc != 0 and "Unknown Job" not in ativo and "Job Id:" not in ativo:
            raise SchedIndisponivel("%s: qstat -f rc=%d %s" % (cluster, rc, ativo[-120:]))
        d = parse_qstat(ativo)
        faltam = [j for j in jobids if j not in d]
        if faltam:
            rc, hist = run(cluster, "qstat -x -f %s 2>&1" % " ".join(faltam), runner=runner)
            if rc != 0 and "Unknown Job" not in hist and "Job Id:" not in hist:
                raise SchedIndisponivel("%s: qstat -x rc=%d %s" % (cluster, rc, hist[-120:]))
            d.update(parse_qstat(hist))
    else:
        rc, txt = run(cluster, "sacct -n -P -X -j %s -o JobID,State,ExitCode" % ids,
                      runner=runner)
        if rc != 0:
            raise SchedIndisponivel("%s: sacct rc=%d %s" % (cluster, rc, txt[-120:]))
        d = parse_sacct(txt)
        faltam = [j for j in jobids if _agregar(j, d) == "desconhecido"]
        if faltam and cfg.get("squeue", True):
            rc, txt = run(cluster, 'squeue -h -j %s -o "%%i|%%T"' % ",".join(faltam),
                          runner=runner)
            if rc == 0:
                d.update(parse_squeue(txt))
    return {j: _agregar(j, d) for j in jobids}
