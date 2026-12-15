import io
import json
import os
import re
import shlex
import time
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import notificar as N  # noqa: E402


class R:
    def __init__(self, rc_ssh=0, rc_active="active"):
        self.rc_ssh, self.rc_active = rc_ssh, rc_active
        self.chamadas, self.stdin = [], None

    def __call__(self, argv, **kw):
        txt = " ".join(argv)
        self.chamadas.append(txt)
        if "has-session" in txt:
            return subprocess.CompletedProcess(argv, 0 if self.rc_active == "active" else 1, "", "")
        self.stdin = kw.get("input")
        return subprocess.CompletedProcess(argv, self.rc_ssh, "", "")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.fila = os.path.join(self.tmp, "push.queue")

    def tearDown(self):
        shutil.rmtree(self.tmp)


AGORA = time.mktime((2026, 12, 15, 10, 0, 0, 0, 0, -1))


class Base2(Base):
    def setUp(self):
        super().setUp()
        self.cofre = os.path.join(self.tmp, "cofre")
        self._env = {k: os.environ.get(k) for k in ("ORQ_AVISO_URGENTE", "ORQ_HUB", "ORQ_DRY", "ORQ_COFRE", "PATH")}
        for k in ("ORQ_AVISO_URGENTE", "ORQ_DRY"):
            os.environ.pop(k, None)
        os.environ["ORQ_HUB"] = "pc"

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def nt(self, texto, urgente=False, r=None, **kw):
        r = r or R()
        return N.notificar(texto, urgente, runner=r, fila=self.fila, cofre=self.cofre, agora=AGORA, **kw), r

    def linhas(self):
        with open(N.log_path(self.cofre, AGORA)) as fh:
            return [json.loads(x) for x in fh]


class TestLog(Base2):
    def test_registrar_jsonl_campos(self):
        N.registrar("x" * 1500, "debug", False, {"projeto": "bazrs3", "cluster": ""}, self.cofre, AGORA)
        N.registrar("y" * 2500, "rotina", False, {}, self.cofre, AGORA)
        a, b = self.linhas()
        self.assertEqual(a["tipo"], "debug")
        self.assertEqual(a["projeto"], "bazrs3")
        self.assertNotIn("cluster", a)
        self.assertEqual(len(a["texto"]), 1500)
        self.assertEqual(len(b["texto"]), 2000)

    def test_log_por_mes(self):
        self.assertTrue(N.log_path(self.cofre, AGORA).endswith("04_Archive/orq/avisos-2026-12.jsonl"))

    def test_listar_janela_24h_e_mes_anterior(self):
        t1 = time.mktime((2026, 11, 30, 23, 0, 0, 0, 0, -1))
        t2 = time.mktime((2026, 12, 14, 9, 0, 0, 0, 0, -1))
        agora = time.mktime((2026, 12, 1, 10, 0, 0, 0, 0, -1))
        N.registrar("nov", "rotina", False, {}, self.cofre, t1)
        N.registrar("dez", "rotina", False, {}, self.cofre, t2)
        with open(N.log_path(self.cofre, t2), "a") as fh:
            fh.write("lixo\n")
        self.assertEqual([x["texto"] for x in N.listar(24, self.cofre, agora)], ["nov"])


class TestNotificar(Base2):
    def setUp(self):
        super().setUp()
        os.environ["ORQ_AVISO_URGENTE"] = "rele"

    def test_nao_urgente_so_log(self):
        out, r = self.nt("job 1 fechou")
        self.assertEqual(out, "log")
        self.assertEqual(r.chamadas, [])
        self.assertFalse(os.path.exists(self.fila))

    def test_tipo_padrao(self):
        self.nt("a")
        self.nt("b", True)
        a, b = self.linhas()
        self.assertEqual((a["tipo"], a["urgente"], b["tipo"], b["urgente"]), ("rotina", False, "problema", True))

    def test_urgente_rele_igual_hoje(self):
        out, r = self.nt("SCF divergiu", True)
        self.assertEqual(out, "log+push+email")
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "SCF divergiu\n")
        self.assertTrue(any("send-keys -t orq-rc -l DRENAR" in c for c in r.chamadas))
        self.assertTrue(any("mail -s" in c and "access2" in c for c in r.chamadas))

    def test_rc_parado_vai_por_email(self):
        out, _ = self.nt("x", True, r=R(rc_active="inactive"))
        self.assertEqual(out, "log+push+email")

    def test_email_corta_300(self):
        _, r = self.nt("x" * 500, True)
        self.assertLessEqual(len(r.stdin), 340)
        with open(self.fila) as fh:
            self.assertLessEqual(len(fh.read().strip()), 300)

    def test_quebra_de_linha_vira_espaco_na_fila(self):
        self.nt("a\nb", True)
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "a b\n")

    def test_email_falha_mas_push_enfileirado(self):
        out, _ = self.nt("x", True, r=R(rc_ssh=255))
        self.assertEqual(out, "log+push")


class Rs:
    """runner fake: registra tudo; has-session -t orq-av-* devolve rc configurável."""
    def __init__(self, rc_sessao=0, display=None):
        self.chamadas, self.argvs, self.rc_sessao, self.display, self.stdin = [], [], rc_sessao, display or {}, None

    def __call__(self, argv, **kw):
        txt = " ".join(argv)
        self.chamadas.append(txt)
        self.argvs.append(list(argv))
        self.stdin = kw.get("input", self.stdin)
        if "has-session" in txt and "orq-av-" in txt:
            return subprocess.CompletedProcess(argv, self.rc_sessao, "", "")
        if " display " in txt:
            nome = argv[argv.index("-L") + 1]
            v = self.display.get(nome)
            return subprocess.CompletedProcess(argv, 1 if v is None else 0, "" if v is None else "%d\n" % v, "")
        return subprocess.CompletedProcess(argv, 0, "", "")


class TestSessao(Base2):
    def setUp(self):
        super().setUp()
        os.environ["ORQ_AVISO_URGENTE"] = "sessao"

    def test_urgente_sessao_pc(self):
        r = Rs()
        out, _ = self.nt("falha x", True, r=r, dados={"cluster": "bohr"})
        self.assertEqual(out, "log+sessao")
        a = r.argvs[0]
        self.assertEqual(a[:5], ["systemd-run", "--user", "--collect", "--unit", a[4]])
        self.assertRegex(a[4], r"^orq-av-")
        i = a.index("tmux")
        self.assertEqual(a[i + 1:i + 3], ["-L", a[4]])
        self.assertEqual(a[a.index("-s") + 1], a[4])
        self.assertFalse(any("mail -s" in c for c in r.chamadas))
        self.assertFalse(os.path.exists(self.fila))

    def test_sessao_pc_setenv(self):
        os.environ["ORQ_COFRE"] = "/x/cofre"
        os.environ["PATH"] = "/b:/usr/bin"
        r = Rs()
        self.nt("a", True, r=r)
        self.assertIn("--setenv=ORQ_COFRE=/x/cofre", r.argvs[0])
        self.assertIn("--setenv=PATH=/b:/usr/bin", r.argvs[0])

    def test_urgente_sessao_access_usa_setsid(self):
        os.environ["ORQ_HUB"] = "access"
        os.environ["ORQ_COFRE"] = "/x/cofre"
        r = Rs()
        self.nt("a", True, r=r)
        a = r.argvs[0]
        self.assertEqual(a[:3], ["setsid", "tmux", "-L"])
        self.assertTrue(a[-1].startswith("env "))
        self.assertIn("ORQ_COFRE=", a[-1])

    def test_sessao_falha_vai_por_email(self):
        out, r = self.nt("a", True, r=Rs(rc_sessao=1))
        self.assertEqual(out, "log+email")
        self.assertTrue(any("mail -s" in c for c in r.chamadas))

    def test_sessao_sem_token(self):
        r = Rs()
        self.nt("a", True, r=r)
        cmd = r.argvs[0][-1]
        self.assertIn("env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDECODE", cmd)
        self.assertIn("--model haiku", cmd)

    def test_nome_sessao_sem_dois_pontos(self):
        self.assertRegex(N.nome_sessao(AGORA, "bohr:367330:fim"), r"^orq-av-\d{8}-\d{6}-[0-9a-f]{4}$")

    def test_aspas_e_cifrao_no_prompt(self):
        r = Rs()
        self.nt("it's $HOME `x`\nfim", True, r=r)
        cmd = r.argvs[0][-1]
        toks = shlex.split(cmd)
        self.assertTrue(any("it's $HOME" in t and "`x`" in t for t in toks))
        self.assertTrue(any(t.startswith("orq: it's") for t in toks))

    def test_prompt_aviso_tem_dados(self):
        p = N.prompt_aviso("falhou", {"cluster": "bohr", "jobid": "367330"}, os.path.dirname(N.__file__))
        self.assertIn("falhou", p)
        self.assertIn("cluster: bohr", p)
        self.assertIn("jobid: 367330", p)
        self.assertNotIn("{aviso}", p)

    def test_padrao_e_sessao(self):
        del os.environ["ORQ_AVISO_URGENTE"]
        r = Rs()
        out, _ = self.nt("a", True, r=r)
        self.assertEqual(out, "log+sessao")
        self.assertIn("orq-av-", r.argvs[0][4])

    def test_dry_urgente_sessao(self):
        os.environ["ORQ_DRY"] = "1"
        out, r = self.nt("a", True, r=Rs())
        self.assertEqual(out, "log+sessao-dry")
        self.assertEqual(r.chamadas, [])
        self.assertFalse(os.path.exists(self.fila))

    def test_dry_urgente_rele(self):
        os.environ["ORQ_DRY"] = "1"
        os.environ["ORQ_AVISO_URGENTE"] = "rele"
        out, r = self.nt("a", True, r=Rs())
        self.assertEqual(out, "log+push-dry")
        self.assertEqual(r.chamadas, [])


class TestVarrer(Base2):
    def socks(self, *nomes):
        d = os.path.join(self.tmp, "socks")
        os.makedirs(d)
        for n in nomes:
            open(os.path.join(d, n), "w").close()
        return d

    def test_varrer_so_orq_av_ociosa(self):
        d = self.socks("orq", "orq-av-A", "orq-av-B")
        r = Rs(display={"orq-av-A": AGORA - 13 * 3600, "orq-av-B": AGORA - 3600, "orq": 0})
        self.assertEqual(N.varrer(r, AGORA, d), [])
        kills = [c for c in r.chamadas if "kill-server" in c]
        self.assertEqual(kills, ["tmux -L orq-av-A kill-server"])
        self.assertFalse(any("-L orq " in c for c in r.chamadas))

    def test_varrer_socket_orfao(self):
        d = self.socks("orq-av-X")
        r = Rs(display={})
        self.assertEqual(N.varrer(r, AGORA, d), ["orq-av-X"])
        self.assertFalse(os.path.exists(os.path.join(d, "orq-av-X")))
        self.assertFalse(any("kill-server" in c for c in r.chamadas))

    def test_varrer_sem_dir(self):
        self.assertEqual(N.varrer(Rs(), AGORA, os.path.join(self.tmp, "nao")), [])


class TestCli(Base2):
    def test_cli_tipo_invalido(self):
        with self.assertRaises(SystemExit) as c:
            N.main(["enviar", "x", "--tipo", "foo"])
        self.assertNotEqual(c.exception.code, 0)


class TestEnfileirar(Base):
    def test_enfileirar_so_fila_sem_email(self):
        r = R(rc_active="inactive")
        N.enfileirar("volta", fila=self.fila)
        self.assertFalse(r.chamadas)
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "volta\n")


class TestDrenar(Base2):
    def setUp(self):
        super().setUp()
        os.environ["ORQ_AVISO_URGENTE"] = "rele"

    def test_drenar_imprime_e_esvazia(self):
        self.nt("um", True)
        self.nt("dois", True)
        buf = io.StringIO()
        with redirect_stdout(buf):
            N.drenar(self.fila)
        self.assertEqual(buf.getvalue(), "um\ndois\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            N.drenar(self.fila)
        self.assertEqual(buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
