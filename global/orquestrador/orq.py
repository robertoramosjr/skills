#!/usr/bin/env python3
"""orq — única porta do orquestrador para os clusters (submit/cancel com regras; leitura limitada).

  orq submit <cluster> <dir> <script> --projeto P --codigo C --etapa E [--vigiar V] [--depende ID]
  orq cancel <cluster> <jobid> --motivo "..."
  orq ler <cluster> <caminho> [--tail N | --grep PADRAO]
  orq put <cluster> <arquivo_local> <destino em ~/work_*>
  orq sh <cluster> "<cmd>"            (recusa scancel/qdel/sbatch/qsub/rm -r/mv em dir com job)
  orq criterio <cluster> <dir> --json '<criterio_ok>'   (exit 0 ok · 3 não ok)
  orq mover <projeto> <de> <para> --dir work_<codigo>/<material>
  orq novo <codigo> <material> <cluster> [--vigiar V]
  orq lider [--minutos N]   (exit 0 = este hub age agora; hub duplo PC/access)
  orq eventos [--pendentes] [--consumir ID ...]
  orq status [--render]
  orq doctor
Exit: 0 ok · 1 erro · 2 recusado por regra. ORQ_DRY=1: submit/cancel só imprimem.
"""
import argparse
import datetime
import glob
import json
import os
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import clusters  # noqa: E402
import lider  # noqa: E402
import registro  # noqa: E402

EMAIL = "robeerto.aguiar.ramos@gmail.com"
REMOTO = os.environ.get("ORQ_REMOTO", "~/skills/global/orquestrador")
PROIBIDO_SH = re.compile(r"\b(scancel|qdel|sbatch|qsub)\b|\brm\s+-[a-zA-Z]*[rR]")


def cfg_padrao():
    return {"jobs": registro.JOBS, "cofre": registro.COFRE,
            "estado": os.environ.get("ORQ_STATE",
                                     os.path.expanduser("~/.local/state/orquestrador")),
            "dry": os.environ.get("ORQ_DRY") == "1", "git": os.environ.get("ORQ_GIT", "1") == "1",
            "hub": os.environ.get("ORQ_HUB") or
            ("access" if socket.gethostname().startswith("access") else "pc")}


def _agora():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def _acoes_path(cfg):
    """Log de ações no cofre (compartilhado pelos dois hubs), um arquivo por mês."""
    return os.path.join(cfg["cofre"], "04_Archive", "orq",
                        datetime.date.today().strftime("acoes-%Y-%m.log"))


def _log(cfg, texto):
    p = _acoes_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a") as fh:
        fh.write("%s [%s] %s\n" % (_agora(), cfg.get("hub", "?"), texto))


def ler_acoes(cfg):
    p = _acoes_path(cfg)
    return open(p).read() if os.path.exists(p) else ""


def sincronizar_cofre(cfg, msg, runner=subprocess.run):
    """Commit+push de registro, planos e ações: o outro hub assume sem estado velho."""
    if not cfg.get("git"):
        return True
    g = ["git", "-C", cfg["cofre"]]
    kw = {"capture_output": True, "text": True, "timeout": 120}
    try:
        runner(g + ["pull", "--rebase", "--autostash", "-q"], **kw)
        runner(g + ["add", "-A", "--", "00_State/jobs.json", "00_State/orq_eventos.jsonl",
                       "02_Memory", "04_Archive/orq"], **kw)
        if runner(g + ["diff", "--cached", "--quiet"], **kw).returncode == 0:
            return True
        runner(g + ["commit", "-q", "-m", msg], **kw)
        return runner(g + ["push", "-q"], **kw).returncode == 0
    except subprocess.TimeoutExpired:
        print("AVISO: git do cofre não respondeu; sincronizar na próxima")
        return False


def _workdirs_ativos(cluster, runner):
    """{workdir real: jobid} dos jobs ativos do usuário no cluster."""
    if clusters.CLUSTERS[cluster]["sched"] == "pbs":
        _, txt = _rodar(cluster, "qstat -f $(qstat -u %s | awk '/^[0-9]/{print $1}') 2>/dev/null"
                        " # PBS_O_WORKDIR" % clusters.CLUSTERS[cluster]["user"], runner)
        txt = txt.replace("\n\t", "")
        d, atual = {}, None
        for ln in txt.splitlines():
            m = re.match(r"^Job Id:\s*(\S+)", ln)
            if m:
                atual = m.group(1).split(".")[0]
            m = re.search(r"PBS_O_WORKDIR=([^,\s]+)", ln)
            if m and atual:
                d[m.group(1)] = atual
        return d
    _, txt = _rodar(cluster, "sacct -n -P -X -u $USER -s PD,R,RQ,S -S now-30days "
                    "-o JobID,WorkDir 2>/dev/null", runner)
    d = {}
    for ln in txt.splitlines():
        partes = ln.strip().split("|")
        if len(partes) == 2 and partes[1]:
            d[partes[1].rstrip("/")] = partes[0]
    return d


def _rodar(cluster, cmd, runner, entrada=None, timeout=60):
    return clusters.run(cluster, cmd, timeout=timeout, runner=runner, entrada=entrada)


# ---------------------------------------------------------------- submit / cancel
def _pos_check(cluster, jobid, runner):
    """Confere no escalonador o que o gate conferiu no script. Devolve lista de falhas."""
    if clusters.CLUSTERS[cluster]["sched"] == "pbs":
        _, out = _rodar(cluster, "qstat -f %s" % jobid, runner)
        m = re.search(r"Mail_Points\s*=\s*(\S+)", out)
        f = [] if m and set(m.group(1)) == set("abe") else ["POS: Mail_Points != abe"]
        if EMAIL not in out:
            f.append("POS: Mail_Users sem %s" % EMAIL)
        return f
    _, out = _rodar(cluster, "scontrol show job %s" % jobid, runner)
    f = []
    tipos = re.search(r"MailType=(\S+)", out)
    if not tipos or not {"BEGIN", "END", "FAIL"} <= set(tipos.group(1).split(",")):
        f.append("POS: MailType não é ALL")
    if EMAIL not in out:
        f.append("POS: MailUser sem %s" % EMAIL)
    if cluster == "coaraci":
        part = re.search(r"Partition=(\S+)", out)
        esperado = 16 if part and part.group(1) == "gpu-x" else 48
        n = re.search(r"NumCPUs=(\d+)", out)
        if not n or int(n.group(1)) != esperado:
            f.append("POS: NumCPUs=%s, esperado %d" % (n.group(1) if n else "?", esperado))
    return f


def cmd_submit(a, cfg, runner):
    c = a.cluster
    cc = clusters.CLUSTERS[c]
    _rodar(c, "git -C ~/skills pull -q 2>&1 | tail -1", runner)
    plano = _plano_ou_none(a.codigo, a.projeto, cfg)
    legado = " --legado" if plano and plano.get("pasta_legada") else ""
    script = "%s/%s" % (a.dir.rstrip("/"), a.script)
    rc, out = _rodar(c, "%s %s/gate.py --cluster %s --script %s --dir %s%s" % (
        cc["py"], REMOTO, c, script, a.dir, legado), runner)
    if rc != 0:
        print("GATE REPROVOU:\n" + out.strip())
        return 2
    _, real = _rodar(c, "cd %s && pwd -P" % a.dir, runner)
    real = real.strip().splitlines()[-1].rstrip("/") if real.strip() else ""
    if real:
        ativo = _workdirs_ativos(c, runner).get(real)
        if ativo:
            print("RECUSADO: job ativo %s já usa %s (submissão duplicada?)" % (ativo, real))
            return 2
    if cc["sched"] == "pbs":
        dep = " -W depend=afterany:%s" % a.depende if a.depende else ""
        cmd = "cd %s && qsub%s %s" % (a.dir, dep, a.script)
    else:
        dep = " --dependency=afterany:%s" % a.depende if a.depende else ""
        cmd = "cd %s && sbatch%s %s" % (a.dir, dep, a.script)
    if cfg["dry"]:
        print("DRY %s: %s" % (c, cmd))
        return 0
    rc, out = _rodar(c, cmd, runner)
    m = re.search(r"Submitted batch job (\d+)", out) or re.search(r"^(\d+)\.\S+", out, re.M)
    if rc != 0 or not m:
        print("ERRO submit: %s" % out.strip())
        return 1
    jobid = m.group(1)
    falhas = _pos_check(c, jobid, runner)
    if falhas:
        _rodar(c, ("qdel %s" if cc["sched"] == "pbs" else "scancel %s") % jobid, runner)
        _log(cfg, "POS-CHECK cancelou %s:%s — %s" % (c, jobid, "; ".join(falhas)))
        print("POS-CHECK REPROVOU %s (cancelado):\n%s" % (jobid, "\n".join(falhas)))
        return 2
    jobs = registro.carregar_jobs(cfg["jobs"])
    agora = _agora()
    jobs.append({"jobid": jobid, "cluster": c, "projeto": a.projeto, "codigo": a.codigo,
                 "etapa": a.etapa, "dir": a.dir, "saida": a.saida or "", "vigiar": a.vigiar,
                 "estado": "fila", "submetido": agora, "atualizado": agora})
    registro.salvar_jobs(jobs, cfg["jobs"])
    if plano:
        ids = [e["id"] for e in plano["etapas"]]
        if a.etapa in ids:
            plano["etapa_atual"] = a.etapa
            registro.salvar_plano(plano, raiz=cfg["cofre"])
    _log(cfg, "SUBMIT %s:%s %s/%s %s" % (c, jobid, a.projeto, a.etapa, a.dir))
    sincronizar_cofre(cfg, "orq submit %s:%s %s/%s" % (c, jobid, a.projeto, a.etapa), runner)
    print(jobid)
    return 0


def cmd_cancel(a, cfg, runner):
    jobs = registro.carregar_jobs(cfg["jobs"])
    alvo = [j for j in jobs if j["jobid"] == a.jobid and j["cluster"] == a.cluster]
    if not alvo:
        print("RECUSADO: %s:%s não está no registro" % (a.cluster, a.jobid))
        return 2
    if not alvo[0].get("vigiar"):
        print("RECUSADO: %s:%s não é vigiado (vigiar=null)" % (a.cluster, a.jobid))
        return 2
    sched = clusters.CLUSTERS[a.cluster]["sched"]
    cmd = ("qdel %s" if sched == "pbs" else "scancel %s") % a.jobid
    if cfg["dry"]:
        print("DRY %s: %s" % (a.cluster, cmd))
        return 0
    rc, out = _rodar(a.cluster, cmd, runner)
    if rc != 0:
        print("ERRO cancel: %s" % out.strip())
        return 1
    alvo[0]["estado"] = "cancelado"
    alvo[0]["atualizado"] = _agora()
    registro.salvar_jobs(jobs, cfg["jobs"])
    _log(cfg, "CANCEL %s:%s — %s" % (a.cluster, a.jobid, a.motivo))
    sincronizar_cofre(cfg, "orq cancel %s:%s" % (a.cluster, a.jobid), runner)
    print("cancelado %s:%s" % (a.cluster, a.jobid))
    return 0


# ---------------------------------------------------------------- acesso limitado
def cmd_ler(a, cfg, runner):
    p = shlex.quote(a.caminho) if not a.caminho.startswith("~/") else \
        "~/" + shlex.quote(a.caminho[2:])
    if a.grep:
        cmd = "grep -n -- %s %s | tail -n 200" % (shlex.quote(a.grep), p)
    else:
        cmd = "tail -n %d %s" % (a.tail, p)
    rc, out = _rodar(a.cluster, cmd, runner)
    sys.stdout.write(out)
    return 0 if rc in (0, 1) else 1


def _dentro_de_work(dest):
    return bool(re.match(r"^(~/|/\S*/)?work_[a-z0-9]+/", dest)) and ".." not in dest


def cmd_put(a, cfg, runner):
    if not _dentro_de_work(a.destino):
        print("RECUSADO: put só em ~/work_*/ (%s)" % a.destino)
        return 2
    host = clusters.CLUSTERS[a.cluster]["ssh"]
    destino = a.destino.replace("~/", "", 1)
    r = runner(["scp", "-q"] + clusters._opts(a.cluster) + [a.local, "%s:%s" % (host, destino)],
               capture_output=True, text=True, timeout=120)
    _log(cfg, "PUT %s:%s" % (a.cluster, a.destino))
    return 0 if r.returncode == 0 else 1


def cmd_sh(a, cfg, runner):
    if PROIBIDO_SH.search(a.comando):
        print("RECUSADO: use orq submit/cancel; 'rm -r' proibido")
        return 2
    if re.search(r"\bmv\b", a.comando):
        ativos = [j["dir"] for j in registro.carregar_jobs(cfg["jobs"])
                  if j["cluster"] == a.cluster and j["estado"] in ("fila", "rodando")]
        if any(d.rstrip("/") in a.comando for d in ativos):
            print("RECUSADO: mv em diretório com job ativo")
            return 2
    _log(cfg, "SH %s: %s" % (a.cluster, a.comando))
    rc, out = _rodar(a.cluster, a.comando, runner, timeout=a.timeout)
    sys.stdout.write(out)
    return rc


def cmd_criterio(a, cfg, runner):
    cc = clusters.CLUSTERS[a.cluster]
    rc, out = _rodar(a.cluster, "%s %s/remote_check.py criterio --dir %s --json %s" % (
        cc["py"], REMOTO, a.dir, shlex.quote(a.json)), runner, timeout=180)
    sys.stdout.write(out)
    try:
        return 0 if json.loads(out.strip().splitlines()[-1])["ok"] else 3
    except (ValueError, IndexError, KeyError):
        return 1


# ---------------------------------------------------------------- mobilidade / projeto novo
def _plano_ou_none(codigo, material, cfg):
    try:
        return registro.carregar_plano(codigo, material, raiz=cfg["cofre"])
    except (IOError, OSError, ValueError):
        return None


def _contagem(cluster, d, runner):
    _, out = _rodar(cluster, "cd ~/%s && echo $(find . -type f | wc -l) $(du -sb . | cut -f1)"
                    % d, runner, timeout=300)
    return out.strip().split("\n")[-1]


def cmd_mover(a, cfg, runner):
    ativos = [j for j in registro.carregar_jobs(cfg["jobs"])
              if j["projeto"] == a.projeto and j["cluster"] == a.de
              and j["estado"] in ("fila", "rodando")]
    if ativos:
        print("RECUSADO: %s tem job ativo em %s (%s)" % (a.projeto, a.de,
                                                         ", ".join(j["jobid"] for j in ativos)))
        return 2
    d = a.dir.strip("/")
    relay = os.path.join(cfg["estado"], "relay", d)
    os.makedirs(relay, exist_ok=True)
    de, para = clusters.CLUSTERS[a.de]["ssh"], clusters.CLUSTERS[a.para]["ssh"]
    antes = _contagem(a.de, d, runner)
    for origem, destino in (("%s:%s/" % (de, d), relay + "/"),
                            (relay + "/", "%s:%s/" % (para, d))):
        if destino.startswith(para):
            _rodar(a.para, "mkdir -p ~/%s" % d, runner)
        lado = a.para if destino.startswith(para) else a.de
        r = runner(["rsync", "-a", "--partial", "-e", clusters.ssh_cmd(lado), origem, destino],
                   capture_output=True, text=True, timeout=6 * 3600)
        if r.returncode != 0:
            print("ERRO rsync %s → %s: %s" % (origem, destino, r.stderr))
            return 1
    depois = _contagem(a.para, d, runner)
    if antes != depois:
        print("ERRO: contagem diverge (arquivos bytes) %s: %s × %s: %s"
              % (a.de, antes, a.para, depois))
        return 1
    m = re.match(r"work_([a-z0-9]+)/([^/]+)", d)
    plano = _plano_ou_none(m.group(1), m.group(2), cfg) if m else None
    if plano:
        plano["cluster"] = a.para
        registro.salvar_plano(plano, raiz=cfg["cofre"])
    _log(cfg, "MOVER %s %s→%s %s (%s)" % (a.projeto, a.de, a.para, d, depois))
    print("movido %s → %s (%s)" % (a.de, a.para, depois))
    return 0


def _etapa(i, desc, d, crit, prox, decisao, levanta):
    return {"id": i, "descricao": desc, "dir": d, "criterio_ok": crit, "proxima": prox,
            "decisao_usuario": decisao, "o_que_levanta": levanta}


def _modelo(codigo, material):
    w = "~/work_%s/%s/" % (codigo, material)
    if codigo == "vasp":
        ok = [{"arquivo": "OUTCAR", "contem": "reached required accuracy"}]
        return [
            _etapa("stress-k", "convergência k, ISIF=3, 2×ENMAX", w + "paw_pbe_2xENMAX_stress",
                   [{"arquivo": "*/OUTCAR", "contem": "reached required accuracy"}],
                   "escolha-malha", False, "malha k convergida e célula"),
            _etapa("escolha-malha", "usuário escolhe a malha", w, [], "etot", True, "-"),
            _etapa("etot", "ISIF=2, 1.125×ENMAX", w + "paw_pbe_1.125xENMAX_etot", ok, "dos",
                   False, "energia total"),
            _etapa("dos", "DOS/propriedades", w + "paw_pbe_1.125xENMAX_dos",
                   [{"arquivo": "OUTCAR", "contem": "General timing"}], None, False, "DOS/PDOS")]
    if codigo == "crystal":
        fim = {"arquivo": "*.out", "contem": "EEEEEEEEEE TERMINATION"}
        return [
            _etapa("stress-k", "FULLOPTG por malha k", w + "stress_pob-TZVP-rev2_pbe",
                   [{"arquivo": "*/*.out", "contem": "OPT END - CONVERGED"}], "escolha-malha",
                   False, "malha k e célula"),
            _etapa("escolha-malha", "usuário escolhe a malha", w, [], "etot", True, "-"),
            _etapa("etot", "ATOMONLY na célula final", w + "etot_pob-TZVP-rev2_pbe",
                   [fim, {"arquivo": "*.out", "contem": "SCF ENDED - CONVERGENCE"}], "dos",
                   False, "energia total"),
            _etapa("dos", "DOS/bandas via properties", w + "dos_pob-TZVP-rev2_pbe", [fim], None,
                   False, "DOS e bandas")]
    return [_etapa("etapa-1", "definir na sessão interativa", w, [], None, True, "-")]


def cmd_novo(a, cfg, runner):
    if _plano_ou_none(a.codigo, a.material, cfg):
        print("RECUSADO: plano de %s/%s já existe" % (a.codigo, a.material))
        return 2
    etapas = _modelo(a.codigo, a.material)
    plano = {"projeto": a.material, "codigo": a.codigo, "cluster": a.cluster,
             "vigiar": a.vigiar, "etapa_atual": etapas[0]["id"], "etapas": etapas}
    registro.salvar_plano(plano, raiz=cfg["cofre"])
    print("plano criado: 02_Memory/%s/_plano/%s.json" % (a.codigo, a.material))
    return 0


# ---------------------------------------------------------------- liderança (hub duplo)
def cmd_lider(a, cfg, runner):
    """exit 0 = este hub age agora; 1 = não. PC pergunta à access (dona da concessão)."""
    agora = a.agora if a.agora is not None else time.time()
    if cfg["hub"] == "access":
        return 0 if lider.reivindicar("access", agora, a.minutos, cfg["estado"]) else 1
    py = clusters.CLUSTERS["access"]["py"]
    if not lider.janela_pc(agora):
        if not lider.ocupado(cfg["estado"], ("lock.claude",)):
            try:
                _rodar("access", "%s %s/lider.py liberar --hub pc --agora %s" % (py, REMOTO, agora),
                       runner)
            except clusters.Inacessivel:
                pass
        return 1
    try:
        rc, out = _rodar("access", "%s %s/lider.py reivindicar --hub pc --minutos %d --agora %s"
                         % (py, REMOTO, a.minutos, agora), runner)
    except clusters.Inacessivel:
        print("access inacessível: PC assume na janela")
        return 0
    return 0 if rc == 0 and out.strip().endswith("sim") else 1


# ---------------------------------------------------------------- eventos / status / doctor
def eventos_path(cfg):
    """Fila de eventos PENDENTES no cofre (compartilhada pelos hubs; consumir remove a linha)."""
    return os.path.join(cfg["cofre"], "00_State", "orq_eventos.jsonl")


def cmd_eventos(a, cfg, runner):
    ev = eventos_path(cfg)
    linhas = []
    if os.path.exists(ev):
        with open(ev) as fh:
            linhas = [l for l in fh if l.strip()]
    if a.consumir:
        fora = set(a.consumir)
        resto = [l for l in linhas if json.loads(l)["id"] not in fora]
        with open(ev + ".tmp", "w") as fh:
            fh.writelines(resto)
        os.replace(ev + ".tmp", ev)
        sincronizar_cofre(cfg, "orq eventos: %d consumido(s)" % (len(linhas) - len(resto)),
                          runner)
        return 0
    sys.stdout.writelines(linhas)
    return 0


def cmd_status(a, cfg, runner):
    jobs = registro.carregar_jobs(cfg["jobs"])
    if a.render:
        registro.atualizar_running_md(jobs, os.path.join(cfg["cofre"], "00_State",
                                                         "running_jobs.md"))
    for c in sorted({j["cluster"] for j in jobs}):
        print("== %s" % c)
        for j in jobs:
            if j["cluster"] == c:
                print("  %-10s %-12s %-20s %-14s %s" % (j["jobid"], j["estado"], j["projeto"],
                                                       j["etapa"], "👁" if j["vigiar"] else ""))
    return 0


def cmd_doctor(a, cfg, runner):
    probs = []
    for c, cc in sorted(clusters.CLUSTERS.items()):
        try:
            rc, _ = _rodar(c, "%s -c 'print(1)'" % cc["py"], runner)
            if rc != 0:
                probs.append("%s: python %s não roda" % (c, cc["py"]))
        except clusters.Inacessivel:
            probs.append("%s: SSH inacessível" % c)
    if not shutil.which("claude"):
        probs.append("claude fora do PATH")
    env = os.path.expanduser("~/.config/orquestrador/env")
    if not os.path.exists(env) or stat.S_IMODE(os.stat(env).st_mode) != 0o600:
        probs.append("~/.config/orquestrador/env ausente ou sem modo 600")
    if cfg.get("hub") == "access":
        r = runner(["crontab", "-l"], capture_output=True, text=True)
        if r.stdout.count("orquestrador") < 3:
            probs.append("crontab da access sem as 3 entradas do orquestrador")
    else:
        for t in ("orq-monitor.timer", "orq-ronda.timer", "orq-relatorio.timer"):
            r = runner(["systemctl", "--user", "is-active", t], capture_output=True, text=True)
            if r.stdout.strip() != "active":
                probs.append("%s não ativo" % t)
    tick = os.path.join(cfg["estado"], "ultimo_tick.json")
    if not os.path.exists(tick) or time.time() - os.path.getmtime(tick) > 40 * 60:
        probs.append("monitor sem tick há > 40 min")
    logs = sorted(glob.glob(os.path.join(cfg["estado"], "logs", "*-ronda.ok")))
    if not logs or time.time() - os.path.getmtime(logs[-1]) > 12 * 3600:
        probs.append("nenhuma ronda bem-sucedida há > 12 h")
    if os.path.exists(os.path.join(cfg["estado"], "push_modo_B")):
        r = runner(["systemctl", "--user", "is-active", "orq-rc.service"],
                   capture_output=True, text=True)
        if r.stdout.strip() != "active":
            probs.append("sessão Remote Control (orq-rc.service) parada")
    for p in probs:
        print("FALHA " + p)
    if not probs:
        print("OK: 5 clusters, claude, env, timers, monitor e ronda")
    return 1 if probs else 0


def parser():
    ap = argparse.ArgumentParser(prog="orq")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("submit")
    for x in ("cluster", "dir", "script"):
        s.add_argument(x)
    s.add_argument("--projeto", required=True)
    s.add_argument("--codigo", required=True)
    s.add_argument("--etapa", required=True)
    s.add_argument("--vigiar", choices=["metodo_novo", "material_novo"])
    s.add_argument("--depende")
    s.add_argument("--saida")
    s = sub.add_parser("cancel")
    s.add_argument("cluster")
    s.add_argument("jobid")
    s.add_argument("--motivo", required=True)
    s = sub.add_parser("ler")
    s.add_argument("cluster")
    s.add_argument("caminho")
    s.add_argument("--tail", type=int, default=200)
    s.add_argument("--grep")
    s = sub.add_parser("put")
    s.add_argument("cluster")
    s.add_argument("local")
    s.add_argument("destino")
    s = sub.add_parser("sh")
    s.add_argument("cluster")
    s.add_argument("comando")
    s.add_argument("--timeout", type=int, default=120)
    s = sub.add_parser("criterio")
    s.add_argument("cluster")
    s.add_argument("dir")
    s.add_argument("--json", required=True)
    s = sub.add_parser("mover")
    for x in ("projeto", "de", "para"):
        s.add_argument(x)
    s.add_argument("--dir", required=True)
    s = sub.add_parser("novo")
    for x in ("codigo", "material", "cluster"):
        s.add_argument(x)
    s.add_argument("--vigiar", choices=["metodo_novo", "material_novo"])
    s = sub.add_parser("lider")
    s.add_argument("--minutos", type=int, default=40)
    s.add_argument("--agora", type=float)
    s = sub.add_parser("eventos")
    s.add_argument("--pendentes", action="store_true")
    s.add_argument("--consumir", nargs="+")
    s = sub.add_parser("status")
    s.add_argument("--render", action="store_true")
    sub.add_parser("doctor")
    return ap


CMDS = {"submit": cmd_submit, "cancel": cmd_cancel, "ler": cmd_ler, "put": cmd_put,
        "sh": cmd_sh, "criterio": cmd_criterio, "mover": cmd_mover, "novo": cmd_novo, "lider": cmd_lider, "eventos": cmd_eventos,
        "status": cmd_status, "doctor": cmd_doctor}


def main(argv=None, runner=subprocess.run, cfg=None):
    a = parser().parse_args(argv)
    if not a.cmd:
        parser().print_help()
        return 1
    cfg = cfg or cfg_padrao()
    for k in ("cluster", "de", "para"):
        if getattr(a, k, None) and getattr(a, k) not in clusters.CLUSTERS:
            print("cluster desconhecido: %s" % getattr(a, k))
            return 1
    try:
        return CMDS[a.cmd](a, cfg, runner)
    except clusters.Inacessivel as e:
        print("INACESSIVEL: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
