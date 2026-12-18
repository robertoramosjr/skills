#!/usr/bin/env python3
"""submissoes.py — fila de submissões CONDICIONAIS à vaga na fila do cluster (sem LLM).

Chamado pelo tick do monitor (20 min, só no hub líder). Para cada item da fila, na ordem:
conta os jobs do usuário na fila do cluster (`qstat -u`); havendo vaga, roda `orq submit`
(que continua aplicando o gate: nó inteiro, e-mail, run_watched, pastas). Item submetido sai
da fila; quando a fila esvazia, o arquivo é apagado e o mecanismo deixa de fazer qualquer coisa.

Arquivo (cofre, compartilhado pelos 2 hubs): 00_State/orq_submissoes.json
  {"versao": 1, "itens": [{"id", "cluster", "fila", "limite", "projeto", "codigo", "etapa",
                           "dir", "script", "saida", "vigiar", "recusou_com", "erro"}]}
- `limite`: teto de jobs do usuário na `fila` (a regra real é do grupo e só o qsub sabe).
- `recusou_com`: quando o qsub recusa por limite de grupo, guarda a contagem daquele momento;
  só tenta de novo com contagem MENOR (o limite efetivo é no máximo essa contagem).
- `erro`: recusa do gate/pós-check/qsub que não é limite → item parado e aviso urgente; o
  seguinte NÃO fica preso atrás dele. Para reativar, apague o campo `erro`.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import clusters  # noqa: E402
import orq  # noqa: E402
from orq import Ocupado, sincronizar_cofre, trava  # noqa: E402

ARQ = "orq_submissoes.json"
FORA_DA_FILA = ("C", "F", "X")      # concluído/finalizado: não conta no limite
LIMITE_PADRAO = 14
AQUI = os.path.dirname(os.path.realpath(__file__))


def caminho(cfg):
    return os.path.join(cfg["cofre"], "00_State", ARQ)


def contar(cluster, fila, runner):
    """Jobs do usuário na `fila` (Q, R, H, ...), via `qstat -u`. None se não deu para contar."""
    user = clusters.CLUSTERS[cluster]["user"]
    rc, out = clusters.run(cluster, "qstat -u %s 2>&1" % user, runner=runner)
    if rc != 0:
        return None
    n = 0
    for ln in out.splitlines():
        p = ln.split()
        if len(p) >= 10 and re.match(r"^\d+", p[0]) and p[1] == user and p[2] == fila \
                and p[9] not in FORA_DA_FILA:
            n += 1
    return n


def _submeter(it, runner, cfg):
    """`orq submit` do item. Devolve (rc, saída)."""
    argv = ["submit", it["cluster"], it["dir"], it["script"], "--projeto", it["projeto"],
            "--codigo", it["codigo"], "--etapa", it["etapa"]]
    if it.get("saida"):
        argv += ["--saida", it["saida"]]
    if it.get("vigiar"):
        argv += ["--vigiar", it["vigiar"]]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = orq.main(argv, runner=runner, cfg=cfg)
    return rc, buf.getvalue()


def _avisar(texto, tipo, urgente=False, it=None, jobid=None):
    argv = [sys.executable, os.path.join(AQUI, "notificar.py"), "enviar", texto, "--tipo", tipo]
    if urgente:
        argv.append("--urgente")
    if it:
        argv += ["--projeto", it["projeto"], "--cluster", it["cluster"]]
    if jobid:
        argv += ["--jobid", jobid]
    try:
        subprocess.run(argv, capture_output=True, timeout=60)
    except Exception:
        pass


def _ler(p):
    try:
        with open(p) as fh:
            d = json.load(fh)
        return d if isinstance(d.get("itens"), list) else None
    except (IOError, OSError, ValueError, AttributeError):
        return None


def _gravar(p, dados):
    if dados["itens"]:
        with open(p + ".tmp", "w") as fh:
            json.dump(dados, fh, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)
    elif os.path.exists(p):
        os.remove(p)


def processar(cfg, runner=subprocess.run, submeter=None, avisar=None):
    """Um passe pela fila. Devolve a lista de (id do item, jobid) submetidos neste passe."""
    p = caminho(cfg)
    if cfg.get("dry") or not os.path.exists(p):
        return []
    submeter = submeter or _submeter
    avisar = avisar or _avisar
    feitos, mudou, msgs = [], False, []
    try:
        with trava(cfg, "lock.submissoes"):
            dados = _ler(p)
            if dados is None:
                return []
            cheios = set()                      # cluster/fila sem vaga neste passe: mantém a ordem
            for it in list(dados["itens"]):
                chave = (it["cluster"], it["fila"])
                if it.get("erro") or chave in cheios:
                    continue
                try:
                    n = contar(it["cluster"], it["fila"], runner)
                except clusters.Inacessivel:
                    n = None
                if n is None:
                    cheios.add(chave)           # não deu para contar: tenta no próximo tick
                    continue
                teto = min(it.get("limite", LIMITE_PADRAO), it.get("recusou_com") or 10 ** 6)
                if n >= teto:
                    cheios.add(chave)
                    continue
                rc, out = submeter(it, runner, cfg)
                ultima = out.strip().splitlines()[-1] if out.strip() else ""
                if rc == 0 and re.match(r"^\d+$", ultima):
                    dados["itens"].remove(it)
                    feitos.append((it["id"], ultima))
                    mudou = True
                    msgs.append("submetido %s:%s (%s)" % (it["cluster"], ultima, it["etapa"]))
                    avisar("submetida %s %s: job %s (fila com %d → vaga aberta)" % (
                        it["cluster"], it["etapa"], ultima, n), "submetida", False, it, ultima)
                    continue
                if "Maximum number of jobs" in out:
                    it["recusou_com"] = n       # limite de grupo: espera contagem menor
                    mudou = True
                    cheios.add(chave)
                    continue
                if rc == 1 and ("INACESSIVEL" in out or "às cegas" in out):
                    cheios.add(chave)           # transitório: tenta no próximo tick
                    continue
                it["erro"] = out.strip()[-300:] or "rc=%d" % rc
                mudou = True
                msgs.append("ERRO %s: %s" % (it["id"], it["erro"][:80]))
                avisar("submissão condicional %s (%s) PARADA: %s" % (
                    it["id"], it["etapa"], it["erro"][:200]), "problema", True, it)
            if mudou:
                _gravar(p, dados)
                if not dados["itens"]:
                    msgs.append("fila de submissões esvaziada e extinta")
                    avisar("fila de submissões condicionais concluída e extinta", "rotina")
    except Ocupado:
        return feitos
    if mudou:
        orq._log(cfg, "SUBMISSOES " + "; ".join(msgs))
        sincronizar_cofre(cfg, "orq submissoes: " + "; ".join(msgs)[:120], runner)
    return feitos


def main():
    cfg = orq.cfg_padrao()
    feitos = processar(cfg)
    print("submissoes: %d submetida(s)" % len(feitos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
