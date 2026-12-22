#!/usr/bin/env python3
"""monitor.py — tick de 20 min SEM LLM: fila + saúde dos vigiados → eventos → orq-evento.service.

Rodado pelo orq-monitor.timer. Nunca espera o Claude (lock próprio: lock.monitor).
"""
import datetime
import fcntl
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import clusters  # noqa: E402
import registro  # noqa: E402
import cadeia  # noqa: E402
import orq  # noqa: E402
from orq import REMOTO, Ocupado, cfg_padrao, q, sincronizar_cofre, trava  # noqa: E402

POLL = ("fila", "rodando", "desconhecido")
SEIS_H = 6 * 3600
CPU_MIN_COARACI = 3600      # 75 % de 4800 (nó inteiro, regra COARACI)
CODIGOS_SAUDE = ("vasp", "turbomole", "cp2k", "crystal")
PULL_SKILLS = orq.PULL_SKILLS


def _json(path, padrao):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return padrao


def _gravar(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _iso(t):
    return datetime.datetime.fromtimestamp(t).replace(microsecond=0).isoformat()


def _evento(agora, tipo, cluster, jobid, projeto, detalhe, estado=""):
    return {"id": "%s:%s:%s:%s" % (cluster, jobid, tipo, estado or detalhe[:20]),
            "ts": _iso(agora), "tipo": tipo, "cluster": cluster, "jobid": jobid,
            "projeto": projeto, "detalhe": detalhe}


def _saude(job, agora, runner):
    c = job["cluster"]
    cmd = "%s %s/remote_check.py saude --codigo %s --dir %s" % (
        clusters.CLUSTERS[c]["py"], REMOTO, job["codigo"], q(job["dir"]))
    if job.get("saida"):
        cmd += " --saida %s" % q(job["saida"])
    if c == "coaraci" and agora - job.get("rodando_desde", agora) >= 600:
        _, out = clusters.run(c, 'squeue -h -j %s -o "%%N|%%P"' % job["jobid"], runner=runner)
        partes = out.strip().split("|")
        if len(partes) == 2 and partes[0] and partes[1] != "gpu-x":
            cmd += " --nos %s --usuario %s --cpu-min %d" % (
                partes[0], clusters.CLUSTERS[c]["user"], CPU_MIN_COARACI)
    rc, out = clusters.run(c, cmd, runner=runner, timeout=180)
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"nivel": "erro", "motivos": [out.strip()[-200:]]}


def _criterio_falho(job, cfg, runner):
    """Fim de job: roda o criterio_ok da etapa do plano (se houver). Devolve texto do que falta,
    ou None (ok / sem plano / não deu para checar — a ronda confere de novo)."""
    try:
        plano = registro.carregar_plano(job["codigo"], job["projeto"], raiz=cfg["cofre"])
    except (IOError, OSError, ValueError):
        return None
    etapa = next((e for e in (plano or {}).get("etapas", []) if e["id"] == job["etapa"]), None)
    if not etapa or not etapa.get("criterio_ok"):
        return None
    c = job["cluster"]
    try:
        _, out = clusters.run(c, "%s %s/remote_check.py criterio --dir %s --json %s" % (
            clusters.CLUSTERS[c]["py"], REMOTO, q(job["dir"]),
            orq.shlex.quote(json.dumps(etapa["criterio_ok"]))), runner=runner, timeout=180)
        r = json.loads(out.strip().splitlines()[-1])
    except (clusters.Inacessivel, ValueError, IndexError):
        return None
    return None if r.get("ok") else "; ".join(r.get("faltando", []))[:300] or "?"


def tick(agora, runner, disparar, cfg=None):
    cfg = cfg or cfg_padrao()
    est = cfg["estado"]
    os.makedirs(est, exist_ok=True)
    lock = open(os.path.join(est, "lock.monitor"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return []
    try:
        return _tick(agora, runner, disparar, cfg)
    finally:
        lock.close()


def _tick(agora, runner, disparar, cfg):
    est = cfg["estado"]
    t0, orcamento = time.monotonic(), cfg.get("orcamento_s", 300)   # cabe no TimeoutStartSec (10 min)

    def estourou():
        return time.monotonic() - t0 >= orcamento

    if cfg.get("git") and not orq._rebase_em_curso(cfg["cofre"]):   # estado do outro hub antes de ler
        g = ["git", "-C", cfg["cofre"]]
        try:
            with trava(cfg, "lock.git"):
                r = runner(g + ["pull", "--rebase", "--autostash", "-q"],
                           capture_output=True, text=True, timeout=120)
                if r.returncode != 0 and orq._rebase_em_curso(cfg["cofre"]):
                    runner(g + ["rebase", "--abort"], capture_output=True, text=True, timeout=60)
        except (Ocupado, subprocess.TimeoutExpired):
            pass                                   # segue com o estado local
    jobs = registro.carregar_jobs(cfg["jobs"])
    inac = _json(os.path.join(est, "inacessivel.json"), {})
    prev = _json(os.path.join(est, "saude_prev.json"), {})
    puxado = _json(os.path.join(est, "skills_pull.json"), {})
    novos_prev, eventos, mudancas, status = {}, [], {}, {}

    por_cluster = {}
    for j in jobs:
        if j["estado"] in POLL:
            por_cluster.setdefault(j["cluster"], []).append(j)

    for c, lista in sorted(por_cluster.items()):
        if estourou():          # clusters travados: o resto fica para o próximo tick (sem perder o ping)
            status[c] = "adiado"
            continue
        if agora - puxado.get(c, 0) >= 24 * 3600:   # saúde/critério rodam o código do cluster
            try:
                clusters.run(c, PULL_SKILLS, runner=runner,
                             timeout=90)
                puxado[c] = agora
            except clusters.Inacessivel:
                pass
        try:
            est_novo = clusters.estados(c, [j["jobid"] for j in lista], runner=runner)
            status[c] = "ok"
            inac.pop(c, None)
        except clusters.Inacessivel:
            status[c] = "inacessivel"
            if agora - inac.get(c, 0) >= SEIS_H:
                inac[c] = agora
                eventos.append(_evento(agora, "inacessivel", c, "-", "-",
                                       "SSH falhou; jobs mantêm o último estado",
                                       estado=str(int(agora))))
            continue
        for j in lista:
            novo = est_novo.get(j["jobid"], "desconhecido")
            chave = "%s:%s" % (c, j["jobid"])
            upd = {}
            if novo != j["estado"]:
                upd = {"estado": novo, "atualizado": _iso(agora)}
                if novo == "rodando":
                    upd["rodando_desde"] = agora
                det = "cancelado fora do orq" if novo == "cancelado" else novo
                if novo == "fim":
                    falta = _criterio_falho(j, cfg, runner)
                    if falta:
                        novo, det = "falha", "criterio não ok: " + falta
                        upd["estado"] = novo
                tipo = {"fim": "fim", "falha": "falha", "cancelado": "falha",
                        "desconhecido": "desconhecido"}.get(novo)
                if tipo:
                    eventos.append(_evento(agora, tipo, c, j["jobid"], j["projeto"], det,
                                           estado=novo))
            if upd:
                mudancas[chave] = upd
            if (novo == "rodando" and j.get("vigiar")
                    and j["codigo"] in CODIGOS_SAUDE and not estourou()):
                jj = dict(j, **upd)
                try:
                    s = _saude(jj, agora, runner)
                except clusters.Inacessivel:
                    continue
                nivel = s.get("nivel")
                novos_prev[chave] = nivel
                if nivel == "ruim" or (nivel in ("suspeito", "erro") and prev.get(chave) == nivel):
                    eventos.append(_evento(agora, "saude", c, j["jobid"], j["projeto"],
                                           "; ".join(s.get("motivos", []))[:300],
                                           estado="%s:%d" % (nivel, int(agora // SEIS_H))))

    evp = orq.eventos_path(cfg)                      # pendentes, no cofre
    vp = os.path.join(est, "vistos.txt")              # ids já emitidos por ESTE hub
    try:
        with trava(cfg, "lock.eventos"):              # mesma trava de `orq eventos --consumir`
            if mudancas:  # relê para não perder job gravado por `orq submit` durante a consulta
                atuais = registro.carregar_jobs(cfg["jobs"])
                for j in atuais:
                    upd = mudancas.get("%s:%s" % (j["cluster"], j["jobid"]))
                    if upd:
                        j.update(upd)
                registro.salvar_jobs(atuais, cfg["jobs"])
            vistos = set(open(vp).read().split()) if os.path.exists(vp) else set()
            pend = []
            if os.path.exists(evp):
                with open(evp) as fh:
                    pend = [l for l in fh if l.strip()]
            vistos |= {json.loads(l)["id"] for l in pend}
            novos = [e for e in eventos if e["id"] not in vistos]
            if novos:
                os.makedirs(os.path.dirname(evp), exist_ok=True)
                with open(evp, "a") as fh:
                    for e in novos:
                        fh.write(json.dumps(e, ensure_ascii=False) + "\n")
                with open(vp, "a") as fh:
                    fh.write("".join(e["id"] + "\n" for e in novos))
            pendentes = len(pend) + len(novos)
    except Ocupado:
        return []        # nada gravado: o próximo tick refaz a consulta

    try:
        for a in cadeia.encadear(novos, cfg, runner):
            print("CADEIA " + a)
    except Exception as exc:  # não derruba o tick
        print("CADEIA erro: %s" % exc)
    if mudancas or novos:
        sincronizar_cofre(cfg, "orq monitor: %d mudança(s), %d evento(s)"
                          % (len(mudancas), len(novos)), runner)
    _gravar(os.path.join(est, "inacessivel.json"), inac)
    _gravar(os.path.join(est, "saude_prev.json"), novos_prev)
    _gravar(os.path.join(est, "skills_pull.json"), puxado)
    _gravar(os.path.join(est, "ultimo_tick.json"),
            {"ts": _iso(agora), "clusters": status, "eventos": len(novos)})
    if pendentes:        # enquanto houver pendente, o modo evento é chamado (ele sai se o lock.claude estiver ocupado)
        disparar()
    return novos


def _disparar(hub="pc", runner=subprocess.run, popen=subprocess.Popen):
    """Roda o modo evento já. PC: unidade systemd; access (sem systemd de usuário): processo
    destacado do cron (o run_claude.sh espera o lock.claude e checa a liderança)."""
    if hub == "pc":
        runner(["systemctl", "--user", "start", "--no-block", "orq-evento.service"])
        return
    rc = os.path.join(os.path.dirname(os.path.realpath(__file__)), "run_claude.sh")
    est = cfg_padrao()["estado"]
    os.makedirs(est, exist_ok=True)
    log = open(os.path.join(est, "evento.out"), "a")
    popen(["setsid", "nohup", "bash", rc, "evento"], stdout=log, stderr=log,
          stdin=subprocess.DEVNULL, start_new_session=True)


def main():
    import time
    if orq.main(["lider"]) != 0:   # hub duplo: só o líder monitora e faz ping
        print("não sou o hub ativo agora")
        return 0
    hub = cfg_padrao()["hub"]
    novos = tick(time.time(), subprocess.run, lambda: _disparar(hub))   # exceção → sem ping → dead-man avisa
    print("tick ok: %d evento(s)" % len(novos))
    try:   # submissões condicionais à vaga na fila (no-op sem 00_State/orq_submissoes.json)
        import submissoes
        feitos = submissoes.processar(cfg_padrao())
        if feitos:
            print("submissoes: %s" % feitos)
    except Exception as e:   # nunca derruba o tick nem o ping do dead-man
        print("submissoes: erro %s" % e)
    url = os.environ.get("HC_PING_URL")
    if url:
        subprocess.run(["curl", "-fsS", "-m", "10", "--retry", "3", "-o", "/dev/null", url])
    return 0


if __name__ == "__main__":
    sys.exit(main())
