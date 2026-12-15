import io
import os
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


class TestNotificar(Base):
    def test_enfileira_push_sem_email_quando_rc_vivo(self):
        r = R()
        self.assertEqual(N.notificar("job 1 fechou", False, runner=r, fila=self.fila), "push")
        self.assertFalse(any("mail" in c for c in r.chamadas))
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "job 1 fechou\n")

    def test_urgente_tambem_manda_email(self):
        r = R()
        self.assertEqual(N.notificar("SCF divergiu", True, runner=r, fila=self.fila),
                         "push+email")
        self.assertTrue(any("mail -s" in c and "access2" in c for c in r.chamadas))

    def test_rc_parado_vai_por_email(self):
        r = R(rc_active="inactive")
        self.assertEqual(N.notificar("x", False, runner=r, fila=self.fila), "push+email")

    def test_email_corta_300(self):
        r = R()
        N.notificar("x" * 500, True, runner=r, fila=self.fila)
        self.assertLessEqual(len(r.stdin), 340)
        with open(self.fila) as fh:
            self.assertLessEqual(len(fh.read().strip()), 300)

    def test_quebra_de_linha_vira_espaco_na_fila(self):
        N.notificar("a\nb", False, runner=R(), fila=self.fila)
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "a b\n")

    def test_email_falha_com_rc_parado_retorna_falhou_se_fila_ilegivel(self):
        r = R(rc_ssh=255, rc_active="inactive")
        fila = os.path.join(self.tmp, "nao", "existe", "\0")
        self.assertEqual(N.notificar("x", True, runner=r, fila=fila), "falhou")

    def test_email_falha_mas_push_enfileirado(self):
        r = R(rc_ssh=255)
        self.assertEqual(N.notificar("x", True, runner=r, fila=self.fila), "push")


class TestDry(Base):
    def test_dry_nao_manda_email(self):
        os.environ["ORQ_DRY"] = "1"
        try:
            r = R()
            self.assertEqual(N.notificar("x", True, runner=r, fila=self.fila), "push")
            self.assertFalse(any("mail" in c for c in r.chamadas))
        finally:
            del os.environ["ORQ_DRY"]


class TestEnfileirar(Base):
    def test_enfileirar_so_fila_sem_email(self):
        r = R(rc_active="inactive")
        N.enfileirar("volta", fila=self.fila)
        self.assertFalse(r.chamadas)
        with open(self.fila) as fh:
            self.assertEqual(fh.read(), "volta\n")


class TestDrenar(Base):
    def test_drenar_imprime_e_esvazia(self):
        N.notificar("um", False, runner=R(), fila=self.fila)
        N.notificar("dois", False, runner=R(), fila=self.fila)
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
