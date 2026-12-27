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
  orq sincronizar "msg" [arquivo ...]  (commit+push do cofre: registro/planos/eventos + os arquivos
                                        nomeados, relativos ao cofre; única via de git p/ o headless)
  orq montar <projeto> <codigo> "tarefa" [--cancelar c:jobid] | --pendentes | --consumir ID...
                                      (verificação → montagem de inputs pelo Sonnet)
  orq fechar <cluster> <jobid> fim|falha|cancelado [--motivo T]  (fecha job `desconhecido`)
  orq decisoes <projeto> [--dias N]   (o que o usuário já decidiu + o que já foi perguntado)
  orq decidir <projeto> "frase do usuário" [--fecha TRECHO ...]   (fecha os itens e grava a decisão)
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
import decisoes  # noqa: E402
import lider  # noqa: E402
import registro  # noqa: E402

EMAIL = "robeerto.aguiar.ramos@gmail.com"
REMOTO = os.environ.get("ORQ_REMOTO", "~/skills/global/orquestrador")
PROIBIDO_SH = re.compile(r"\b(scancel|qdel|sbatch|qsub|qalter|qrls|qhold|qrerun|qmove|srun|salloc)\b|"
                         r"\bscontrol\s+(?!show\b)\w+")   # escalonador só via orq submit/cancel
DIR_OK = re.compile(r"^(~/|/)[A-Za-z0-9_./+-]+$")     # sem espaço/;/$/`: vai para o shell remoto
SCRIPT_OK = re.compile(r"^[A-Za-z0-9_.+-]+$")
JOBID_OK = re.compile(r"^\d+(_\d+)?$")
ATIVOS_SLURM = ("PENDING", "RUNNING", "REQUEUED", "SUSPENDED", "CONFIGURING", "COMPLETING")


# cluster sem chave/agente p/ o GitHub (bohr): cai no HTTPS público
PULL_SKILLS = ("git -C ~/skills pull -q --ff-only 2>/dev/null || "
               "git -C ~/skills pull -q --ff-only https://github.com/robertoramosjr/skills main "
               "2>&1 | tail -1")


class Ocupado(Exception):
    pass


class trava(object):
    """flock com espera (cfg['trava_s'], padrão 60 s) num arquivo do estado do hub."""

    def __init__(self, cfg, nome):
        self.p = os.path.join(cfg["estado"], nome)
        self.espera = cfg.get("trava_s", 60)

    def __enter__(self):
        import fcntl
        os.makedirs(os.path.dirname(self.p), exist_ok=True)
        self.fh = open(self.p, "w")
        fim = time.time() + self.espera
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() >= fim:
                    self.fh.close()
                    raise Ocupado(self.p)
                time.sleep(0.2)

    def __exit__(self, *exc):
        self.fh.close()


def q(caminho):
    """Cita para o shell remoto preservando a expansão de ~/."""
    if caminho.startswith("~/"):
        return "~/" + shlex.quote(caminho[2:])
    return shlex.quote(caminho)


def _rebase_em_curso(repo):
    g = os.path.join(repo, ".git")
    return any(os.path.exists(os.path.join(g, x))
               for x in ("rebase-merge", "rebase-apply", "MERGE_HEAD"))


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


def sincronizar_cofre(cfg, msg, runner=subprocess.run, arquivos=None):
    """Commit+push de registro, eventos, planos e ações (o outro hub assume sem estado velho).
    Serializado por lock.git; nunca mexe em rebase/merge do usuário; pull falho → não commita."""
    if not cfg.get("git"):
        return True
    repo = cfg["cofre"]
    if _rebase_em_curso(repo):
        print("AVISO: rebase/merge em curso em %s (do usuário?); não sincronizei" % repo)
        return False
    g = ["git", "-C", repo]
    kw = {"capture_output": True, "text": True, "timeout": 120}
    try:
        with trava(cfg, "lock.git"):
            r = runner(g + ["pull", "--rebase", "--autostash", "-q"], **kw)
            if r.returncode != 0:
                if _rebase_em_curso(repo):
                    runner(g + ["rebase", "--abort"], **kw)
                print("AVISO: pull do cofre falhou; não commitei (%s)" % (r.stdout or "")[-120:])
                return False
            # só caminhos do orquestrador + os que o chamador nomeou (nunca o cofre inteiro:
            # o usuário pode ter edição em andamento no horário de trabalho)
            alvo = ["-A", "--", "00_State/jobs.json", "00_State/orq_eventos.jsonl",
                    "00_State/running_jobs.md", "00_State/decisoes.md",
                    "00_State/orq_montagem.jsonl",
                    "02_Memory/*/_plano/*", "04_Archive/orq"] + list(arquivos or [])
            for p in alvo[2:]:     # um por vez: pathspec inexistente faz o `git add` inteiro falhar
                runner(g + ["add", "-A", "--", p], **kw)
            if runner(g + ["diff", "--cached", "--quiet"], **kw).returncode == 0:
                return True
            runner(g + ["commit", "-q", "-m", msg], **kw)
            if runner(g + ["push", "-q"], **kw).returncode != 0:
                print("AVISO: push do cofre falhou; vai no próximo sincronizar")
                return False
            return True
    except (subprocess.TimeoutExpired, Ocupado):
        print("AVISO: git do cofre ocupado/lento; sincronizar na próxima")
        return False


def _workdirs_ativos(cluster, runner):
    """{workdir: jobid} dos jobs ATUALMENTE ativos do usuário. Consulta falha → SchedIndisponivel
    (o submit então recusa: sem saber, não submete)."""
    if clusters.CLUSTERS[cluster]["sched"] == "pbs":
        rc, txt = _rodar(cluster, "lst=$(qstat -u %s) || exit 3; ids=$(printf '%%s\\n' \"$lst\" | "
                         "awk '/^[0-9]/{print $1}'); [ -z \"$ids\" ] || qstat -f $ids # PBS_O_WORKDIR"
                         % clusters.CLUSTERS[cluster]["user"], runner)
        if rc != 0 and "Unknown Job" not in txt:
            raise clusters.SchedIndisponivel("%s: qstat rc=%d" % (cluster, rc))
        txt = txt.replace("\n\t", "")
        d, atual = {}, None
        for ln in txt.splitlines():
            m = re.match(r"^Job Id:\s*(\S+)", ln)
            if m:
                atual = m.group(1).split(".")[0]
            m = re.search(r"PBS_O_WORKDIR=([^,\s]+)", ln)
            if m and atual:
                d[m.group(1).rstrip("/")] = atual
        return d
    # sem -s: junto com -S, o filtro de estado devolve vazio (harpia/picasso, 2026-12-15); filtra aqui
    rc, txt = _rodar(cluster, "sacct -n -P -X -u $USER -S now-30days "
                     "-o JobID,State,WorkDir", runner)
    if rc != 0:
        raise clusters.SchedIndisponivel("%s: sacct rc=%d" % (cluster, rc))
    d = {}
    for ln in txt.splitlines():
        partes = ln.strip().split("|")
        if len(partes) == 3 and partes[2] and partes[1].split()[0] in ATIVOS_SLURM:
            d[partes[2].rstrip("/")] = partes[0]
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
    if not DIR_OK.match(a.dir) or not SCRIPT_OK.match(a.script) or \
            (a.depende and not JOBID_OK.match(a.depende)) or \
            (a.saida and not SCRIPT_OK.match(a.saida.replace("/", "_"))):
        print("RECUSADO: dir/script/depende/saida com caractere não permitido")
        return 2
    agora = _agora()
    job = {"jobid": "0", "cluster": c, "projeto": a.projeto, "codigo": a.codigo,
           "etapa": a.etapa, "dir": a.dir, "saida": a.saida or "", "vigiar": a.vigiar,
           "estado": "fila", "submetido": agora, "atualizado": agora}
    erros = registro.validar_job(job)
    if erros:
        print("RECUSADO: %s" % "; ".join(erros))
        return 2
    _rodar(c, PULL_SKILLS, runner)
    plano = _plano_ou_none(a.codigo, a.projeto, cfg)
    legado = " --legado" if plano and plano.get("pasta_legada") else ""
    rc, out = _rodar(c, "%s %s/gate.py --cluster %s --script %s --dir %s%s" % (
        cc["py"], REMOTO, c, q(a.dir.rstrip("/") + "/" + a.script), q(a.dir), legado), runner)
    if rc != 0:
        print("GATE REPROVOU:\n" + out.strip())
        return 2
    _, real = _rodar(c, "cd %s && pwd && pwd -P" % q(a.dir), runner)
    caminhos = {x.strip().rstrip("/") for x in real.splitlines() if x.strip().startswith("/")}
    try:
        ativos = _workdirs_ativos(c, runner)
    except clusters.SchedIndisponivel as e:
        print("ERRO: não consegui listar jobs ativos (%s); não submeto às cegas" % e)
        return 1
    for p in caminhos:
        if p in ativos:
            print("RECUSADO: job ativo %s já usa %s (submissão duplicada?)" % (ativos[p], p))
            return 2
    if cc["sched"] == "pbs":
        dep = " -W depend=afterany:%s" % a.depende if a.depende else ""
        cmd = "cd %s && qsub%s %s" % (q(a.dir), dep, a.script)
    else:
        dep = " --dependency=afterany:%s" % a.depende if a.depende else ""
        cmd = "cd %s && sbatch%s %s" % (q(a.dir), dep, a.script)
    if cfg["dry"]:
        print("DRY %s: %s" % (c, cmd))
        return 0
    rc, out = _rodar(c, cmd, runner)
    m = re.search(r"Submitted batch job (\d+)", out) or re.search(r"^(\d+)\.\S+", out, re.M)
    if rc != 0 or not m:
        print("ERRO submit: %s" % out.strip())
        if cfg.get("enfileirar", True) and "Maximum number of jobs" in out:
            import submissoes   # limite de jobs do grupo: não é falha, entra sozinho quando houver vaga
            r = submissoes.enfileirar(cfg, a, out, runner)
            print("ENFILEIRADO (%s): o monitor submete sozinho quando houver vaga; nada a fazer."
                  % r)
            return 3
        return 1
    jobid = m.group(1)
    job["jobid"] = jobid                     # registra JÁ: nada submetido fica fora do registro
    jobs = registro.carregar_jobs(cfg["jobs"])
    jobs.append(job)
    registro.salvar_jobs(jobs, cfg["jobs"])
    _log(cfg, "SUBMIT %s:%s %s/%s %s" % (c, jobid, a.projeto, a.etapa, a.dir))
    try:
        falhas = _pos_check(c, jobid, runner)
    except clusters.Inacessivel:
        falhas = None
        print("AVISO: pós-check de %s não confirmado (cluster inacessível)" % jobid)
    if falhas:
        _rodar(c, ("qdel %s" if cc["sched"] == "pbs" else "scancel %s") % jobid, runner)
        jobs = registro.carregar_jobs(cfg["jobs"])
        for j in jobs:
            if j["jobid"] == jobid and j["cluster"] == c:
                j["estado"], j["atualizado"] = "cancelado", _agora()
        registro.salvar_jobs(jobs, cfg["jobs"])
        _log(cfg, "POS-CHECK cancelou %s:%s — %s" % (c, jobid, "; ".join(falhas)))
        sincronizar_cofre(cfg, "orq pos-check cancelou %s:%s" % (c, jobid), runner)
        print("POS-CHECK REPROVOU %s (cancelado):\n%s" % (jobid, "\n".join(falhas)))
        return 2
    if plano:
        ids = [e["id"] for e in plano["etapas"]]
        if a.etapa in ids:
            plano["etapa_atual"] = a.etapa
            registro.salvar_plano(plano, raiz=cfg["cofre"])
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


SENSIVEL = re.compile(r"(^|/)(\.ssh|\.config|\.gnupg|\.git|\.claude|\.local/state)(/|$)|"
                      r"(^|/)(env|\.env|.*\.pem|id_[a-z0-9_]+)$")


def cmd_put(a, cfg, runner):
    if not _dentro_de_work(a.destino) or not DIR_OK.match(a.destino):
        print("RECUSADO: put só em ~/work_*/ (%s)" % a.destino)
        return 2
    local = os.path.realpath(os.path.expanduser(a.local))
    if SENSIVEL.search(local):
        print("RECUSADO: arquivo local sensível (%s)" % a.local)
        return 2
    pasta = os.path.dirname(a.destino.rstrip("/"))
    for j in registro.carregar_jobs(cfg["jobs"]):
        if (j["cluster"] == a.cluster and j["estado"] in ("fila", "rodando")
                and (pasta + "/").startswith(j["dir"].rstrip("/") + "/")):
            print("RECUSADO: %s tem job ativo (%s); cancele antes de trocar arquivos"
                  % (j["dir"], j["jobid"]))
            return 2
    host = clusters.CLUSTERS[a.cluster]["ssh"]
    destino = a.destino.replace("~/", "", 1)
    r = runner(["scp", "-q"] + clusters._opts(a.cluster) + [a.local, "%s:%s" % (host, destino)],
               capture_output=True, text=True, timeout=120)
    _log(cfg, "PUT %s:%s" % (a.cluster, a.destino))
    return 0 if r.returncode == 0 else 1


def _rm_recursivo(cmd):
    try:
        toks = shlex.split(cmd.replace(";", " ; ").replace("&&", " && ").replace("|", " | "))
    except ValueError:
        return True
    for i, t in enumerate(toks):
        if os.path.basename(t) == "rm":
            for f in toks[i + 1:]:
                if f in (";", "&&", "|", "||"):
                    break
                if f == "--recursive" or (re.match(r"^-[a-zA-Z]+$", f) and re.search("[rR]", f)):
                    return True
    return False


def cmd_sh(a, cfg, runner):
    if PROIBIDO_SH.search(a.comando) or _rm_recursivo(a.comando):
        print("RECUSADO: use orq submit/cancel; 'rm -r' proibido")
        return 2
    if re.search(r"\bmv\b", a.comando):
        ativos = [j["dir"] for j in registro.carregar_jobs(cfg["jobs"])
                  if j["cluster"] == a.cluster and j["estado"] in ("fila", "rodando")]
        if any(os.path.basename(d.rstrip("/")) in a.comando for d in ativos):
            print("RECUSADO: mv envolvendo diretório com job ativo")
            return 2
    _log(cfg, "SH %s: %s" % (a.cluster, a.comando))
    rc, out = _rodar(a.cluster, a.comando, runner, timeout=a.timeout)
    sys.stdout.write(out)
    return rc


def cmd_criterio(a, cfg, runner):
    cc = clusters.CLUSTERS[a.cluster]
    if not DIR_OK.match(a.dir):
        print("RECUSADO: dir com caractere não permitido")
        return 2
    rc, out = _rodar(a.cluster, "%s %s/remote_check.py criterio --dir %s --json %s" % (
        cc["py"], REMOTO, q(a.dir), shlex.quote(a.json)), runner, timeout=180)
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
    if not re.match(r"^work_[a-z0-9]+/[A-Za-z0-9_.+-]+$", d):
        print("RECUSADO: --dir deve ser work_<codigo>/<material>")
        return 2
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
    sincronizar_cofre(cfg, "orq mover %s %s→%s" % (a.projeto, a.de, a.para), runner)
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
    sincronizar_cofre(cfg, "orq novo %s/%s" % (a.codigo, a.material), runner)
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
    try:
        with trava(cfg, "lock.eventos"):      # mesma trava do append do monitor
            linhas = []
            if os.path.exists(ev):
                with open(ev) as fh:
                    linhas = [l for l in fh if l.strip()]
            if not a.consumir:
                sys.stdout.writelines(linhas)
                return 0
            fora = set(a.consumir)
            resto = [l for l in linhas if json.loads(l)["id"] not in fora]
            with open(ev + ".tmp", "w") as fh:
                fh.writelines(resto)
            os.replace(ev + ".tmp", ev)
    except Ocupado:
        print("ERRO: fila de eventos ocupada; tente de novo")
        return 1
    sincronizar_cofre(cfg, "orq eventos: %d consumido(s)" % (len(linhas) - len(resto)), runner)
    return 0


def montagem_path(cfg):
    return os.path.join(cfg["cofre"], "00_State", "orq_montagem.jsonl")


def cmd_montar(a, cfg, runner):
    """Fila Haiku → Sonnet: verificação (Haiku) pede montagem de inputs/correção (Sonnet+advisor)."""
    p = montagem_path(cfg)
    try:
        with trava(cfg, "lock.eventos"):
            linhas = []
            if os.path.exists(p):
                with open(p) as fh:
                    linhas = [l for l in fh if l.strip()]
            if a.pendentes:
                sys.stdout.writelines(linhas)
                return 0
            if a.consumir:
                fora = set(a.consumir)
                resto = [l for l in linhas if json.loads(l)["id"] not in fora]
                msg = "orq montagem: %d consumida(s)" % (len(linhas) - len(resto))
            else:
                if not (a.projeto and a.codigo and a.tarefa):
                    print("uso: orq montar <projeto> <codigo> \"tarefa\" [--cancelar cluster:jobid]")
                    return 2
                if a.codigo not in registro.CODIGOS or (a.cancelar and not re.match(
                        r"^(%s):\d+(_\d+)?$" % "|".join(clusters.CLUSTERS), a.cancelar)):
                    print("RECUSADO: codigo inválido ou --cancelar fora do formato cluster:jobid")
                    return 2
                t = {"id": "%s-%d" % (time.strftime("%Y%m%d%H%M%S"), len(linhas)), "ts": _agora(),
                     "projeto": a.projeto, "codigo": a.codigo, "tarefa": a.tarefa[:1500],
                     "cancelar": a.cancelar or ""}
                resto = linhas + [json.dumps(t, ensure_ascii=False) + "\n"]
                msg = "orq montagem: +%s/%s" % (a.projeto, a.codigo)
                print(t["id"])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".tmp", "w") as fh:
                fh.writelines(resto)
            os.replace(p + ".tmp", p)
    except Ocupado:
        print("ERRO: fila ocupada; tente de novo")
        return 1
    sincronizar_cofre(cfg, msg, runner)
    return 0


def cmd_sincronizar(a, cfg, runner):
    raiz = os.path.realpath(cfg["cofre"])
    arqs = []
    for x in a.arquivos:
        p = os.path.realpath(os.path.join(raiz, x))
        if not p.startswith(raiz + os.sep) or "/.git" in p:
            print("RECUSADO: %s fora do cofre" % x)
            return 2
        arqs.append(os.path.relpath(p, raiz))
    return 0 if sincronizar_cofre(cfg, a.mensagem, runner, arquivos=arqs) else 1


def cmd_fechar(a, cfg, runner):
    """Fecha job `desconhecido` (sumiu do escalonador) depois da checagem por texto."""
    try:
        with trava(cfg, "lock.eventos"):        # mesma trava da gravação do monitor
            jobs = registro.carregar_jobs(cfg["jobs"])
            alvo = [j for j in jobs if j["cluster"] == a.cluster and j["jobid"] == a.jobid]
            if not alvo:
                print("RECUSADO: %s:%s fora do registro" % (a.cluster, a.jobid))
                return 2
            if alvo[0]["estado"] != "desconhecido":
                print("RECUSADO: %s:%s está %s (fechar só serve para desconhecido; "
                      "ativo → orq cancel)" % (a.cluster, a.jobid, alvo[0]["estado"]))
                return 2
            alvo[0]["estado"], alvo[0]["atualizado"] = a.estado, _agora()
            registro.salvar_jobs(jobs, cfg["jobs"])
    except Ocupado:
        print("ERRO: registro ocupado; tente de novo")
        return 1
    _log(cfg, "FECHAR %s:%s → %s (%s)" % (a.cluster, a.jobid, a.estado, a.motivo or "-"))
    sincronizar_cofre(cfg, "orq fechar %s:%s %s" % (a.cluster, a.jobid, a.estado), runner)
    return 0


def cmd_decisoes(a, cfg, runner):
    print(decisoes.resumo(cfg["cofre"], a.projeto, time.time(), a.dias))
    return 0


def cmd_decidir(a, cfg, runner):
    n = decisoes.decidir(cfg["cofre"], a.projeto, a.frase, a.fecha, time.time())
    if n is None:
        print("RECUSADO: algum --fecha não casa com item aberto de %s; nada gravado. "
              "Veja `orq decisoes %s`" % (a.projeto, a.projeto))
        return 2
    print("decisão gravada; %d item(ns) fechado(s)" % n)
    _log(cfg, "DECIDIR %s: %s (%d fechado(s))" % (a.projeto, a.frase[:200], n))
    return 0 if sincronizar_cofre(cfg, "decisão %s: %s" % (a.projeto, a.frase[:60]), runner) else 1


def cmd_status(a, cfg, runner):
    jobs = registro.carregar_jobs(cfg["jobs"])
    if a.render:
        try:
            registro.atualizar_running_md(jobs, os.path.join(cfg["cofre"], "00_State",
                                                             "running_jobs.md"))
        except ValueError as e:
            print("NÃO RENDERIZEI: %s" % e)
            return 1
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
    r = runner(["tmux", "-V"], capture_output=True, text=True)
    if r.returncode != 0:
        probs.append("tmux ausente: sessões de aviso (orq-av) não sobem → avisos só por e-mail")
    if cfg.get("hub") != "access":
        r = runner(["systemd-run", "--version"], capture_output=True, text=True)
        if r.returncode != 0:
            probs.append("systemd-run ausente: sessões de aviso (orq-av) não sobem no PC")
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
    s.add_argument("--codigo", required=True, choices=registro.CODIGOS)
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
    s = sub.add_parser("sincronizar")
    s.add_argument("mensagem")
    s.add_argument("arquivos", nargs="*")
    s = sub.add_parser("montar")
    s.add_argument("projeto", nargs="?")
    s.add_argument("codigo", nargs="?")
    s.add_argument("tarefa", nargs="?")
    s.add_argument("--cancelar")
    s.add_argument("--pendentes", action="store_true")
    s.add_argument("--consumir", nargs="+")
    s = sub.add_parser("fechar")
    s.add_argument("cluster", choices=sorted(clusters.CLUSTERS))
    s.add_argument("jobid")
    s.add_argument("estado", choices=["fim", "falha", "cancelado"])
    s.add_argument("--motivo")
    s = sub.add_parser("decisoes")
    s.add_argument("projeto")
    s.add_argument("--dias", type=int, default=7)
    s = sub.add_parser("decidir")
    s.add_argument("projeto")
    s.add_argument("frase")
    s.add_argument("--fecha", nargs="+", default=[])
    s = sub.add_parser("status")
    s.add_argument("--render", action="store_true")
    sub.add_parser("doctor")
    return ap


CMDS = {"submit": cmd_submit, "cancel": cmd_cancel, "ler": cmd_ler, "put": cmd_put,
        "sh": cmd_sh, "criterio": cmd_criterio, "mover": cmd_mover, "novo": cmd_novo, "lider": cmd_lider, "eventos": cmd_eventos,
        "sincronizar": cmd_sincronizar, "fechar": cmd_fechar, "montar": cmd_montar,
        "decisoes": cmd_decisoes, "decidir": cmd_decidir, "status": cmd_status, "doctor": cmd_doctor}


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
