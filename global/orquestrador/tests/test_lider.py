import datetime
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import lider  # noqa: E402
import orq  # noqa: E402
import clusters  # noqa: E402


def ts(dia, h, m=0):
    """2026-12-14 é segunda-feira."""
    return datetime.datetime(2026, 12, dia, h, m).timestamp()


SEG_10, SEG_17_05, SAB_10, SEG_08 = ts(14, 10), ts(14, 17, 5), ts(19, 10), ts(14, 8)


class TestJanela(unittest.TestCase):
    def test_janela(self):
        self.assertTrue(lider.janela_pc(SEG_10))
        self.assertTrue(lider.janela_pc(ts(14, 8, 30)))
        self.assertFalse(lider.janela_pc(ts(14, 17, 0)))
        self.assertFalse(lider.janela_pc(SEG_08))
        self.assertFalse(lider.janela_pc(SAB_10))


class TestDecidir(unittest.TestCase):
    def test_pc_na_janela_sem_concessao(self):
        self.assertTrue(lider.decidir("pc", SEG_10, None, False))

    def test_pc_fora_da_janela_nao_reivindica(self):
        self.assertFalse(lider.decidir("pc", SAB_10, None, False))
        self.assertFalse(lider.decidir("pc", SEG_17_05, {"hub": "pc", "ate": SEG_17_05 + 600},
                                       False))

    def test_pc_espera_access_ocupada(self):
        lease = {"hub": "access", "ate": SEG_10 + 600}
        self.assertFalse(lider.decidir("pc", SEG_10, lease, True))
        self.assertTrue(lider.decidir("pc", SEG_10, lease, False))

    def test_access_respeita_concessao_valida_do_pc(self):
        self.assertFalse(lider.decidir("access", SEG_10, {"hub": "pc", "ate": SEG_10 + 60}, False))

    def test_access_assume_concessao_vencida(self):
        self.assertTrue(lider.decidir("access", SEG_10, {"hub": "pc", "ate": SEG_10 - 1}, False))
        self.assertTrue(lider.decidir("access", SEG_10, None, False))

    def test_access_renova_a_propria(self):
        self.assertTrue(lider.decidir("access", SAB_10, {"hub": "access", "ate": SAB_10 + 60},
                                      False))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def lease(self):
        with open(os.path.join(self.tmp, "lease.json")) as fh:
            return json.load(fh)

    def cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = lider.main(argv + ["--estado", self.tmp])
        return rc, buf.getvalue().strip()


class TestCli(Base):
    def test_reivindicar_grava_concessao(self):
        rc, out = self.cli(["reivindicar", "--hub", "pc", "--minutos", "40", "--agora", str(SEG_10)])
        self.assertEqual((rc, out), (0, "sim"))
        self.assertEqual(self.lease()["hub"], "pc")
        self.assertAlmostEqual(self.lease()["ate"], SEG_10 + 2400)

    def test_access_negada_com_concessao_do_pc(self):
        self.cli(["reivindicar", "--hub", "pc", "--agora", str(SEG_10)])
        rc, out = self.cli(["reivindicar", "--hub", "access", "--agora", str(SEG_10 + 60)])
        self.assertEqual((rc, out), (1, "nao"))

    def test_pc_espera_lock_claude_da_access(self):
        self.cli(["reivindicar", "--hub", "access", "--agora", str(SEG_08)])
        with open(os.path.join(self.tmp, "lock.claude"), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            rc, _ = self.cli(["reivindicar", "--hub", "pc", "--agora", str(ts(14, 8, 30))])
        self.assertEqual(rc, 1)
        rc, _ = self.cli(["reivindicar", "--hub", "pc", "--agora", str(ts(14, 8, 30))])
        self.assertEqual(rc, 0)

    def test_renovar_nao_encurta(self):
        self.cli(["reivindicar", "--hub", "pc", "--minutos", "50", "--agora", str(SEG_10)])
        self.cli(["reivindicar", "--hub", "pc", "--minutos", "40", "--agora", str(SEG_10 + 60)])
        self.assertAlmostEqual(self.lease()["ate"], SEG_10 + 3000)

    def test_liberar(self):
        self.cli(["reivindicar", "--hub", "pc", "--agora", str(SEG_10)])
        self.cli(["liberar", "--hub", "pc", "--agora", str(SEG_10 + 5)])
        rc, _ = self.cli(["reivindicar", "--hub", "access", "--agora", str(SEG_10 + 10)])
        self.assertEqual(rc, 0)

    def test_liberar_de_outro_hub_nao_mexe(self):
        self.cli(["reivindicar", "--hub", "access", "--agora", str(SAB_10)])
        self.cli(["liberar", "--hub", "pc", "--agora", str(SAB_10 + 5)])
        self.assertEqual(self.lease()["hub"], "access")


class R:
    def __init__(self, rc=0, out="sim\n", inacessivel=False):
        self.rc, self.out, self.inac = rc, out, inacessivel
        self.chamadas = []

    def __call__(self, argv, **kw):
        self.chamadas.append(" ".join(argv))
        if self.inac and argv[0] == "ssh":
            return subprocess.CompletedProcess(argv, 255, "", "")
        return subprocess.CompletedProcess(argv, self.rc, self.out, "")


class TestOrqLider(Base):
    def cfg(self, hub):
        return {"jobs": os.path.join(self.tmp, "j.json"), "cofre": self.tmp, "estado": self.tmp,
                "dry": False, "git": False, "hub": hub}

    def rodar(self, argv, runner, hub, agora):
        buf = io.StringIO()
        with redirect_stdout(buf):
            return orq.main(argv + ["--agora", str(agora)], runner=runner, cfg=self.cfg(hub))

    def test_pc_pergunta_a_access_por_ssh(self):
        r = R()
        self.assertEqual(self.rodar(["lider"], r, "pc", SEG_10), 0)
        self.assertTrue(any("access2" in c and "lider.py reivindicar --hub pc" in c
                            for c in r.chamadas))

    def test_pc_access_inacessivel_na_janela_assume(self):
        self.assertEqual(self.rodar(["lider"], R(inacessivel=True), "pc", SEG_10), 0)

    def test_pc_fora_da_janela_libera_e_nao_lidera(self):
        r = R()
        self.assertEqual(self.rodar(["lider"], r, "pc", SAB_10), 1)
        self.assertTrue(any("lider.py liberar --hub pc" in c for c in r.chamadas))

    def test_pc_fora_da_janela_com_claude_rodando_nao_libera(self):
        r = R()
        with open(os.path.join(self.tmp, "lock.claude"), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.rodar(["lider"], r, "pc", SEG_17_05)
        self.assertFalse(any("liberar" in c for c in r.chamadas))

    def test_access_decide_localmente(self):
        r = R()
        self.assertEqual(self.rodar(["lider"], r, "access", SAB_10), 0)
        self.assertFalse(any(c.startswith("ssh") for c in r.chamadas))


if __name__ == "__main__":
    unittest.main()
