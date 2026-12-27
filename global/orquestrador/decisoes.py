"""decisoes.py — leitura e fechamento de itens de 00_State/decisoes.md (usado por orq e notificar).

Motivo (2026-12-27): a resposta do usuário ficava só na sessão de aviso; cada job novo do mesmo
assunto abria outro item `[ ]` e outro push. `orq decidir` fecha o item e grava a frase do usuário;
`orq decisoes` mostra o que já foi pedido/decidido; notificar.py barra o urgente repetido.
"""
import os
import re
import time

ITEM = re.compile(r"^- \[(.)\] \(user\)\s*(.*)")
DECIDIDO = re.compile(r"DECIDIDO (\d{4}-\d{2}-\d{2})")
JANELA_D = 3     # dias em que aviso/decisão do projeto barra outro urgente sem --assunto-novo


def caminho(cofre):
    return os.path.join(cofre, "00_State", "decisoes.md")


def ler(cofre):
    try:
        with open(caminho(cofre), encoding="utf-8") as fh:
            return fh.read().splitlines(True)
    except OSError:
        return []


def _do_projeto(texto, titulo, projeto):
    if re.match(re.escape(projeto) + r"(?![\w-])", texto):
        return True
    outro = re.match(r"[\w-]+\s*[:—]", texto)      # item que nomeia outro projeto
    return not outro and re.search(r"(?<![\w-])" + re.escape(projeto) + r"(?![\w-])", titulo) is not None


def itens(linhas, projeto):
    """[{i, fim, marca, texto, decidido}] do projeto; [i, fim) = item + linhas indentadas."""
    out, titulo = [], ""
    for i, ln in enumerate(linhas):
        if ln.startswith("#"):
            titulo = ln
        m = ITEM.match(ln)
        if not m or not _do_projeto(m.group(2), titulo, projeto):
            continue
        fim = i + 1
        while fim < len(linhas) and linhas[fim].startswith("  "):
            fim += 1
        datas = DECIDIDO.findall("".join(linhas[i:fim]))
        out.append({"i": i, "fim": fim, "marca": m.group(1), "texto": "".join(linhas[i:fim]).rstrip(),
                    "decidido": max(datas) if datas else ""})
    return out


def _desde(dias, agora):
    return time.strftime("%Y-%m-%d", time.localtime(agora - dias * 86400))


def decididos(cofre, projeto, agora, dias=JANELA_D):
    ini = _desde(dias, agora)
    return [x for x in itens(ler(cofre), projeto) if x["decidido"] >= ini]


def resumo(cofre, projeto, agora, dias=7, corte=600):
    """Texto: decisões recentes do usuário e itens ainda abertos."""
    rec = decididos(cofre, projeto, agora, dias)
    ab = [x for x in itens(ler(cofre), projeto) if x["marca"] == " " and x not in rec]

    def bloco(x):
        # a decisão fica no fim do bloco: corta só a 1ª linha
        ls = x["texto"].splitlines()
        return "\n".join([ls[0][:corte]] + [l[:corte] for l in ls[1:]])
    return "\n".join(["== DECIDIDO pelo usuário (%d dias) — não perguntar de novo" % dias]
                     + ([bloco(x) for x in rec] or ["(nada)"])
                     + ["== ABERTO — já perguntado; atualize o item, não abra outro"]
                     + ([bloco(x) for x in ab] or ["(nada)"]))


def decidir(cofre, projeto, frase, trechos, agora):
    """Fecha os itens abertos do projeto que contêm algum trecho e grava a decisão. → nº fechado,
    ou None (nada escrito) se algum trecho não casou."""
    linhas = ler(cofre)
    hoje = time.strftime("%Y-%m-%d", time.localtime(agora))
    dec = '**DECIDIDO %s (usuário: "%s")**\n' % (hoje, " ".join(frase.split()))
    abertos = [x for x in itens(linhas, projeto) if x["marca"] == " "]
    alvo = [x for x in abertos if any(t.lower() in x["texto"].lower() for t in trechos)]
    if any(not any(t.lower() in x["texto"].lower() for x in abertos) for t in trechos):
        return None
    if linhas and not linhas[-1].endswith("\n"):
        linhas[-1] += "\n"
    for x in reversed(alvo):
        linhas[x["i"]] = linhas[x["i"]].replace("- [ ]", "- [x]", 1)
        linhas.insert(x["fim"], "  - " + dec)
    if not alvo:
        linhas += ["\n## %s — %s: decisão do usuário\n" % (hoje, projeto),
                   "- [x] (user) %s: %s" % (projeto, dec)]
    p = caminho(cofre)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        fh.writelines(linhas)
    os.replace(p + ".tmp", p)
    return len(alvo)
