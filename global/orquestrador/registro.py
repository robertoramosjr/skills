"""Registro de jobs (00_State/jobs.json), planos por material e vista de running_jobs.md."""
import json
import os
import re
import tempfile

COFRE = os.environ.get("ORQ_COFRE", os.path.expanduser("~/cofre"))
JOBS = os.path.join(COFRE, "00_State", "jobs.json")
RUNNING_MD = os.path.join(COFRE, "00_State", "running_jobs.md")

CLUSTERS_OK = ("harpia", "access", "picasso", "coaraci", "bohr")
ESTADOS = ("fila", "rodando", "fim", "falha", "cancelado", "desconhecido")
VIGIAR = (None, "metodo_novo", "material_novo")
CODIGOS = ("vasp", "turbomole", "cp2k", "crystal", "lobster", "multiwfn")
CAMPOS_JOB = ("jobid", "cluster", "projeto", "codigo", "etapa", "dir", "saida", "vigiar",
              "estado", "submetido", "atualizado")


def _gravar_json(obj, path):
    pasta = os.path.dirname(path) or "."
    os.makedirs(pasta, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=pasta, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def carregar_jobs(path=None):
    path = path or JOBS
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return json.load(fh).get("jobs", [])


def validar_job(d):
    erros = ["falta %s" % c for c in CAMPOS_JOB if c not in d]
    if d.get("cluster") not in CLUSTERS_OK:
        erros.append("cluster inválido: %r" % d.get("cluster"))
    if d.get("estado") not in ESTADOS:
        erros.append("estado inválido: %r" % d.get("estado"))
    if d.get("vigiar") not in VIGIAR:
        erros.append("vigiar inválido: %r" % d.get("vigiar"))
    if d.get("codigo") not in CODIGOS:
        erros.append("codigo inválido: %r" % d.get("codigo"))
    return erros


def salvar_jobs(jobs, path=None):
    for j in jobs:
        erros = validar_job(j)
        if erros:
            raise ValueError("job %s: %s" % (j.get("jobid"), "; ".join(erros)))
    _gravar_json({"versao": 1, "jobs": jobs}, path or JOBS)


def _caminho_plano(codigo, material, raiz=None):
    return os.path.join(raiz or COFRE, "02_Memory", codigo, "_plano", material + ".json")


def carregar_plano(codigo, material, raiz=None):
    with open(_caminho_plano(codigo, material, raiz)) as fh:
        return json.load(fh)


def salvar_plano(plano, raiz=None):
    erros = validar_plano(plano)
    if erros:
        raise ValueError("; ".join(erros))
    _gravar_json(plano, _caminho_plano(plano["codigo"], plano["projeto"], raiz))


def validar_plano(p):
    erros = ["falta %s" % c for c in ("projeto", "codigo", "cluster", "etapa_atual", "etapas")
             if c not in p]
    etapas = p.get("etapas", [])
    ids = [e.get("id") for e in etapas]
    if len(ids) != len(set(ids)):
        erros.append("ids de etapa repetidos")
    for e in etapas:
        if e.get("proxima") is not None and e.get("proxima") not in ids:
            erros.append("etapa %s: proxima %r inexistente" % (e.get("id"), e.get("proxima")))
        if not e.get("criterio_ok") and not e.get("decisao_usuario"):
            erros.append("etapa %s: sem criterio_ok e sem decisao_usuario (encadearia às cegas)"
                         % e.get("id"))
        for c in e.get("criterio_ok", []):
            if "arquivo" not in c or not ({"contem", "nao_contem"} & set(c)):
                erros.append("etapa %s: criterio_ok mal formado" % e.get("id"))
    if p.get("etapa_atual") not in ids:
        erros.append("etapa_atual %r inexistente" % p.get("etapa_atual"))
    if p.get("vigiar") not in VIGIAR:
        erros.append("vigiar inválido: %r" % p.get("vigiar"))
    return erros


CABECALHO = ("| Máq. | Job(s) | Projeto | O quê | Dir | Ao terminar |\n"
             "|---|---|---|---|---|---|\n")


SIGLA = {"fila": "F", "rodando": "R", "desconhecido": "?"}


def _curto(txt, n):
    txt = " ".join(str(txt).split())
    return txt if len(txt) <= n else txt[:n - 1] + "…"


def _dir_curto(d):
    partes = d.rstrip("/").split("/")
    return d if len(partes) <= 3 else "…/" + "/".join(partes[-2:])


def render_running(jobs):
    """Vista COMPACTA (teto 4 KB do cofre): agrupa por (cluster, projeto, ao_terminar);
    detalhe completo fica em 00_State/jobs.json (`orq status`)."""
    grupos, ordem = {}, []
    for j in jobs:
        if j["estado"] not in SIGLA:
            continue
        k = (j["cluster"], j["projeto"], j.get("ao_terminar", ""))
        if k not in grupos:
            grupos[k] = []
            ordem.append(k)
        grupos[k].append(j)
    linhas = [CABECALHO]
    for k in ordem:
        g = grupos[k]
        ids = ", ".join("`%s`%s%s" % (j["jobid"], SIGLA[j["estado"]], "👁" if j.get("vigiar") else "")
                        for j in g)
        oq = _curto(g[0].get("o_que") or g[0]["etapa"], 38)
        dirs = sorted({_dir_curto(j["dir"]) for j in g})
        d = dirs[0] + (" (+%d)" % (len(dirs) - 1) if len(dirs) > 1 else "")
        linhas.append("| %s | %s %s | %s | %s | `%s` | %s → [[%s]] |\n" % (
            k[0], ids, min(j["submetido"] for j in g)[5:10], k[1], oq, d,
            _curto(k[2], 40), k[1]))
    linhas.append("<!-- F fila · R rodando · ? desconhecido · 👁 vigiado; detalhe: `orq status` -->\n")
    return "".join(linhas)


def _ids_da_celula(cel):
    """`1355`, `1424` e faixas `3934787–790` (sufixo abreviado) → ids base."""
    ids = []
    for m in re.finditer(r"(\d{4,})(?:_\d+)?(?:\s*[–-]\s*(\d+))?", cel):
        a, b = m.group(1), m.group(2)
        if b:
            fim = int(a[:len(a) - len(b)] + b) if len(b) < len(a) else int(b)
            if 0 <= fim - int(a) <= 500:
                ids.extend(str(i) for i in range(int(a), fim + 1))
                continue
        ids.append(a)
    return ids


def atualizar_running_md(jobs, path=None):
    """Troca só a TABELA da seção '## Rodando / na fila'; texto fora da tabela fica."""
    path = path or RUNNING_MD
    with open(path) as fh:
        txt = fh.read()
    marca = "## Rodando / na fila"
    i = txt.index(marca)
    ini = txt.index("\n", i) + 1
    fim = txt.find("\n## ", ini)
    fim = len(txt) if fim < 0 else fim + 1
    secao = [ln for ln in txt[ini:fim].splitlines(True) if not ln.startswith("<!-- F fila")]
    tabela = [k for k, ln in enumerate(secao) if ln.lstrip().startswith("|")]
    # guarda: nunca apagar linha de job que o registro não conhece (registro incompleto/bootstrap)
    conhecidos = {j["jobid"].split("_")[0] for j in jobs}
    orfaos = []
    for k in tabela:
        celulas = secao[k].split("|")
        if len(celulas) > 3 and not set(celulas[2].strip()) <= set("-: "):
            orfaos += [x for x in _ids_da_celula(celulas[2]) if x not in conhecidos]
    if orfaos:
        raise ValueError("running_jobs.md tem jobs fora do registro (%s): registre-os "
                         "antes de renderizar" % ", ".join(orfaos))
    if tabela:
        antes, depois = secao[:tabela[0]], secao[tabela[-1] + 1:]
    else:
        antes, depois = [], secao
    corpo = "".join(antes) + render_running(jobs) + "".join(depois)
    if not corpo.endswith("\n\n") and fim < len(txt):
        corpo += "\n"
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(txt[:ini] + corpo + txt[fim:])
    os.replace(tmp, path)
