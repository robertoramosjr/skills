#!/usr/bin/env python3
"""notificar.py — avisos ao usuário.

Canal 1: push do app Claude. `claude -p` NÃO envia push ("Remote Control inactive", testado
2026-12-15); por isso o texto vai para push.queue e a sessão residente orq-rc (Remote Control)
é acordada por tmux send-keys (DRENAR), drena a fila e chama PushNotification (sem /loop). Canal 2 (urgente, ou orq-rc parado): e-mail via `mail` da
access (sem credencial no PC).

  notificar.py enviar "texto" [--urgente] [--assunto-novo "motivo"]
      (urgente com --projeto já avisado/decidido há <= 3 dias → exit 4, só log; ver repetido())
  notificar.py cutucar         (acorda a sessão orq-rc: DRENAR)
  notificar.py drenar          (imprime e esvazia a fila; usado pela sessão orq-rc)
  notificar.py enfileirar "t"  (só fila; a sessão orq-rc devolve push não enviado)
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import clusters  # noqa: E402
import decisoes  # noqa: E402

TIPOS = ("rotina", "submetida", "debug", "paper", "problema", "relatorio")
PREFIXO = "orq-av-"
MAX_LOG = 2000
CAMPO_IDADE = "session_activity"   # spike (g): se avançar com a TUI ociosa, usar "session_created"
OCIOSA_H = 12
AMB = ("PATH", "ORQ_COFRE", "ORQ_STATE", "ORQ_HUB", "ORQ_PATH_EXTRA")
DADOS = ("projeto", "cluster", "jobid", "arquivo")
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


def _cofre():
    return os.environ.get("ORQ_COFRE", os.path.expanduser("~/cofre"))


def log_path(cofre, agora):
    return os.path.join(cofre, "04_Archive", "orq", "avisos-%s.jsonl" % time.strftime("%Y-%m", time.localtime(agora)))


def registrar(texto, tipo, urgente, dados, cofre, agora):
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(agora)),
           "hub": os.environ.get("ORQ_HUB", ""), "tipo": tipo, "urgente": bool(urgente),
           "texto": texto[:MAX_LOG]}
    for k in DADOS:
        if (dados or {}).get(k):
            rec[k] = dados[k]
    try:
        p = log_path(cofre, agora)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except (OSError, ValueError):
        return False


def listar(horas, cofre, agora):
    ini, out = agora - horas * 3600, []
    t = time.localtime(agora)
    meses = [agora, time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1)) - 86400]
    for m in reversed(meses):
        try:
            with open(log_path(cofre, m)) as fh:
                for ln in fh:
                    try:
                        r = json.loads(ln)
                        if ini <= time.mktime(time.strptime(r["ts"], "%Y-%m-%dT%H:%M:%S")) <= agora:
                            out.append(r)
                    except (ValueError, KeyError, TypeError):
                        continue
        except OSError:
            continue
    return sorted(out, key=lambda r: r["ts"])


def nome_sessao(agora, texto):
    return "%s%s-%s" % (PREFIXO, time.strftime("%Y%m%d-%H%M%S", time.localtime(agora)),
                        hashlib.sha1(texto.encode()).hexdigest()[:4])


def prompt_aviso(texto, dados, d):
    with open(os.path.join(d, "prompts", "aviso.md")) as fh:
        p = fh.read()
    dd = "\n".join("%s: %s" % (k, v) for k, v in (dados or {}).items() if v) or "(nenhum)"
    return p.replace("{aviso}", texto).replace("{dados}", dd).replace("~/skills/global/orquestrador", d)


def abrir_sessao(texto, dados, runner, hub, agora, d, cofre=None):
    cofre = cofre or _cofre()
    nome = nome_sessao(agora, texto)
    amb = [(k, os.environ[k]) for k in AMB if os.environ.get(k)]
    allow = ("PushNotification,Read,Grep,Glob,Bash(orq status*),Bash(orq ler *),Bash(orq criterio *),"
             "Bash(orq eventos --pendentes),Bash(orq decisoes *),Bash(orq decidir *),Bash(python3 %s/tools/cofre.py start *)" % cofre)
    claude = shutil.which("claude") or "claude"
    cmd = " ".join(shlex.quote(x) for x in [
        "env", "-u", "CLAUDE_CODE_OAUTH_TOKEN", "-u", "CLAUDECODE", claude, "--remote-control",
        "orq: " + " ".join(texto.split())[:60], "--model", "haiku", "--allowedTools", allow,
        "--", prompt_aviso(texto, dados, d)])
    tm = ["tmux", "-L", nome, "new-session", "-d", "-s", nome, "-x", "200", "-y", "50", "-c", cofre]
    if hub == "access":
        cmd = "env " + " ".join(shlex.quote("%s=%s" % kv) for kv in amb) + " " + cmd
        argv = ["setsid"] + tm + [cmd]
    else:
        argv = ["systemd-run", "--user", "--collect", "--unit", nome, "-p", "Type=forking"] + \
               ["--setenv=%s=%s" % kv for kv in amb] + tm + [cmd]
    try:
        if runner(argv, capture_output=True, text=True).returncode != 0:
            return None
        if runner(["tmux", "-L", nome, "has-session", "-t", nome], capture_output=True, text=True).returncode != 0:
            return None
    except OSError:
        return None
    return nome


def varrer(runner, agora, dir_sock=None):
    """Ceifador: mata servidores orq-av-* ociosos há > OCIOSA_H h; apaga socket órfão."""
    dir_sock = dir_sock or os.path.join(os.environ.get("TMUX_TMPDIR", "/tmp"), "tmux-%d" % os.getuid())
    mortos = []
    try:
        nomes = sorted(n for n in os.listdir(dir_sock) if n.startswith(PREFIXO))
    except OSError:
        return []
    for n in nomes:
        r = runner(["tmux", "-L", n, "display", "-p", "-t", n, "#{%s}" % CAMPO_IDADE], capture_output=True, text=True)
        if r.returncode != 0:
            try:
                os.unlink(os.path.join(dir_sock, n))
            except OSError:
                pass
            mortos.append(n)
            continue
        try:
            idade = agora - int(r.stdout.strip())
        except ValueError:
            continue
        if idade > OCIOSA_H * 3600:
            runner(["tmux", "-L", n, "kill-server"], capture_output=True, text=True)
    return mortos


def cutucar(runner=subprocess.run):
    """Acorda a sessão orq-rc (evento): sem /loop, ela só gasta token quando recebe DRENAR."""
    try:
        runner(["tmux", "-L", "orq", "send-keys", "-t", "orq-rc", "-l", "DRENAR"],
               capture_output=True, text=True)
        runner(["tmux", "-L", "orq", "send-keys", "-t", "orq-rc", "Enter"],
               capture_output=True, text=True)
    except OSError:
        pass


def notificar(texto, urgente=False, tipo=None, dados=None, runner=subprocess.run, fila=FILA,
              cofre=None, agora=None):
    """Todo aviso vai ao log do cofre. Só urgente chega ao usuário (sessão orq-av ou relé)."""
    t = _curto(texto)
    agora = time.time() if agora is None else agora
    cofre = cofre or _cofre()
    tipo = tipo or ("problema" if urgente else "rotina")
    canais = ["log"] if registrar(texto, tipo, urgente, dados, cofre, agora) else []
    if not urgente:
        return "+".join(canais) or "falhou"
    modo = os.environ.get("ORQ_AVISO_URGENTE", "sessao")
    dry = os.environ.get("ORQ_DRY") == "1"
    if modo == "sessao":
        if dry:
            return "+".join(canais + ["sessao-dry"])
        nome = abrir_sessao(texto, dados, runner, os.environ.get("ORQ_HUB", "pc"), agora,
                            os.path.dirname(os.path.realpath(__file__)), cofre)
        if nome:
            return "+".join(canais + ["sessao"])
        return _email(t, runner, canais)
    try:
        os.makedirs(os.path.dirname(fila), exist_ok=True)
        with open(fila, "a") as fh:
            fh.write(t + "\n")
        canais.append("push")
    except (OSError, ValueError):
        pass
    if dry:
        return "+".join(canais[:-1] + ["push-dry"]) if "push" in canais else "+".join(canais)
    vivo = _rc_vivo(runner)
    if vivo and "push" in canais:
        cutucar(runner)
    return _email(t, runner, canais)


def repetido(projeto, cofre, agora):
    """Urgente do projeto em cima de aviso ou decisão recente → texto da recusa; senão ''."""
    antes = [r for r in listar(decisoes.JANELA_D * 24, cofre, agora)
             if r.get("urgente") and r.get("projeto") == projeto]
    if not antes and not decisoes.decididos(cofre, projeto, agora):
        return ""
    return "\n".join(
        ["NÃO ENVIADO (só log): %s já teve aviso urgente ou decisão nos últimos %d dias." % (projeto, decisoes.JANELA_D)]
        + ["  aviso %s: %s" % (r["ts"], r["texto"][:300]) for r in antes]
        + [decisoes.resumo(cofre, projeto, agora),
           "Mesmo assunto (mesmo que por outro job) → NÃO reenvie: já decidido, siga a decisão "
           "(`orq montar`); ainda aberto, atualize o item existente com o resultado novo.",
           'Assunto diferente de todos acima → repita com --assunto-novo "<o que é diferente>".'])


def _email(t, runner, canais):
    assunto = "[orq] " + t[:60]
    try:
        rc, _ = clusters.run("access", "mail -s %s %s" % (_aspas(assunto), EMAIL), runner=runner, entrada=t + "\n")
        if rc == 0:
            canais = canais + ["email"]
    except clusters.Inacessivel:
        pass
    return "+".join(canais) or "falhou"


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
    e.add_argument("--tipo", choices=TIPOS)
    e.add_argument("--assunto-novo")
    for k in DADOS:
        e.add_argument("--" + k)
    l = sub.add_parser("avisos")
    l.add_argument("--horas", type=float, default=24)
    sub.add_parser("varrer")
    q = sub.add_parser("enfileirar")
    q.add_argument("texto")
    sub.add_parser("drenar")
    sub.add_parser("cutucar")
    a = ap.parse_args(argv)
    if a.cmd == "enviar":
        dados = {k: getattr(a, k) for k in DADOS}
        if a.urgente and a.projeto and not a.assunto_novo:
            recusa = repetido(a.projeto, _cofre(), time.time())
            if recusa:
                notificar(a.texto, False, a.tipo, dados)     # fica no log e no relatório das 10h
                print(recusa)
                return 4
        print(notificar(a.texto, a.urgente, a.tipo, dados))
        return 0
    if a.cmd == "avisos":
        for r in listar(a.horas, _cofre(), time.time()):
            print(json.dumps(r, ensure_ascii=False))
        return 0
    if a.cmd == "varrer":
        for n in varrer(subprocess.run, time.time()):
            print(n)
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
