"""cadeia.py — encadeamento e reenvio automáticos de etapas sequenciais (sem LLM).

Chamado pelo tick do monitor com os eventos NOVOS. Só age em planos com `"encadeia": true`
(etapas `<material>-s<j>`, mesmo `dir`, mesmo script `seg.sh`, `proxima` = j+1):
- evento `fim` (criterio ok) e `proxima` existe → submete `proxima` (orq submit, gate intacto);
- evento `falha` (sem DONE / criterio não ok) → reenvia a mesma etapa, até RETRY_MAX vezes;
- sem job pendente/rodando da etapa alvo (evita duplicata); tentativas em `<estado>/cadeia.json`.
Depois de RETRY_MAX, não reenvia: o evento `falha` segue para o agente (urgente).
"""
import json
import os
import re
import subprocess
import sys

import registro

AQUI = os.path.dirname(os.path.realpath(__file__))
RETRY_MAX = 3
SCRIPT = "seg.sh"
ATIVOS = ("fila", "rodando")


def _tent_path(cfg):
    return os.path.join(cfg["estado"], "cadeia.json")


def _carregar(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _plano_da_etapa(etapa, cfg):
    mat = re.sub(r"-s\d+$", "", etapa)
    try:
        p = registro.carregar_plano("vasp", mat, raiz=cfg["cofre"])
    except (OSError, ValueError):
        return None
    return p if p.get("encadeia") is True else None


def _etapa(plano, eid):
    for e in plano["etapas"]:
        if e["id"] == eid:
            return e
    return None


def _ativo(jobs, etapa):
    return any(j.get("etapa") == etapa and j.get("estado") in ATIVOS for j in jobs)


def _submeter(cfg, cluster, etapa_dict, projeto, runner):
    cmd = [sys.executable, os.path.join(AQUI, "orq.py"), "submit", cluster, etapa_dict["dir"], SCRIPT,
           "--projeto", projeto, "--codigo", "vasp", "--etapa", etapa_dict["id"]]
    r = runner(cmd, capture_output=True, text=True, timeout=900)
    return r.returncode == 0, (r.stdout + r.stderr).strip()[-300:]


def encadear(novos, cfg, runner=subprocess.run):
    """Retorna lista de ações feitas (texto). Não levanta exceção por etapa."""
    acoes = []
    tent_p = _tent_path(cfg)
    tent = _carregar(tent_p)
    jobs = registro.carregar_jobs(cfg["jobs"])
    for ev in novos:
        if ev.get("tipo") not in ("fim", "falha"):
            continue
        job = next((j for j in jobs if j.get("jobid") == ev.get("jobid")
                    and j.get("cluster") == ev.get("cluster")), None)
        if not job or not job.get("etapa"):
            continue
        plano = _plano_da_etapa(job["etapa"], cfg)
        if not plano:
            continue
        atual = _etapa(plano, job["etapa"])
        if not atual:
            continue
        if ev["tipo"] == "fim":
            prox = atual.get("proxima")
            if not prox or atual.get("decisao_usuario"):
                continue
            alvo = _etapa(plano, prox)
            if not alvo or _ativo(jobs, prox):
                continue
            ok, msg = _submeter(cfg, ev["cluster"], alvo, plano["projeto"], runner)
            acoes.append("encadeia %s → %s: %s" % (job["etapa"], prox, "ok" if ok else "ERRO " + msg))
        else:  # falha
            n = tent.get(job["etapa"], 0)
            if n >= RETRY_MAX or _ativo(jobs, job["etapa"]):
                continue
            tent[job["etapa"]] = n + 1
            ok, msg = _submeter(cfg, ev["cluster"], atual, plano["projeto"], runner)
            acoes.append("reenvia %s (%d/%d): %s" % (job["etapa"], n + 1, RETRY_MAX,
                                                    "ok" if ok else "ERRO " + msg))
    os.makedirs(cfg["estado"], exist_ok=True)
    with open(tent_p, "w") as fh:
        json.dump(tent, fh)
    return acoes
