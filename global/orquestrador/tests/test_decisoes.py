"""Decisão do usuário não pode ser pedida de novo (caso AL9, 2026-12-27: 1 assunto, 3 itens abertos)."""
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import notificar as N  # noqa: E402
import orq  # noqa: E402

HOJE = time.strftime("%Y-%m-%d")
TXT = """# Decisões
## %s — bazrs3: AL9 retreino
- [ ] (user) bazrs3: AL9 retreino concluído; testes val_AL9? — %s
- [ ] (user) bazrs3: CaVS_s2 parada — %s
## 2020-01-01 — bazrs3: antiga
- [x] (user) bazrs3: coisa velha — 2020-01-01
## %s — mxenes
- [ ] (user) mxenes: val_AL9 citado de passagem — %s
""" % ((HOJE,) * 5)


class Base(unittest.TestCase):
    def setUp(self):
        self.cofre = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.cofre, "00_State"))
        self.p = os.path.join(self.cofre, "00_State", "decisoes.md")
        with open(self.p, "w") as fh:
            fh.write(TXT)
        self.cfg = {"cofre": self.cofre, "estado": self.cofre, "git": False, "hub": "pc", "trava_s": 1}

    def tearDown(self):
        shutil.rmtree(self.cofre)

    def orq(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = orq.main(list(argv), cfg=self.cfg)
        return rc, out.getvalue()

    def ler(self):
        with open(self.p) as fh:
            return fh.read()


class TestDecidir(Base):
    def test_lista_abertas_e_recentes(self):
        rc, s = self.orq("decisoes", "bazrs3")
        self.assertEqual(rc, 0)
        self.assertIn("AL9 retreino", s)
        self.assertIn("CaVS_s2", s)
        self.assertNotIn("coisa velha", s)
        self.assertNotIn("mxenes", s)

    def test_decidir_fecha_so_o_assunto(self):
        rc, _ = self.orq("decidir", "bazrs3", "manda brasa na validação", "--fecha", "val_AL9")
        t = self.ler()
        self.assertEqual(rc, 0)
        self.assertIn("- [x] (user) bazrs3: AL9 retreino", t)
        self.assertIn("- [ ] (user) bazrs3: CaVS_s2", t)
        self.assertIn("- [ ] (user) mxenes: val_AL9", t)
        self.assertIn("DECIDIDO %s" % HOJE, t)
        self.assertIn("manda brasa na validação", self.orq("decisoes", "bazrs3")[1])

    def test_decidir_sem_item_registra_mesmo_assim(self):
        rc, _ = self.orq("decidir", "bazrs3", "pode validar o AL10")
        self.assertEqual(rc, 0)
        self.assertIn("pode validar o AL10", self.orq("decisoes", "bazrs3")[1])

    def test_trecho_sem_casamento_nao_escreve(self):
        rc, _ = self.orq("decidir", "bazrs3", "x", "--fecha", "inexistente")
        self.assertEqual(rc, 2)
        self.assertEqual(self.ler(), TXT)


class TestPortaUrgente(Base):
    def enviar(self, *extra):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ORQ_COFRE": self.cofre, "ORQ_DRY": "1"}), redirect_stdout(out):
            rc = N.main(["enviar", "bazrs3: AL9 próximo passo", "--tipo", "problema"] + list(extra))
        return rc, out.getvalue()

    def test_repetido_recusado_e_vai_ao_log(self):
        self.assertEqual(self.enviar("--urgente", "--projeto", "bazrs3")[0], 0)
        rc, s = self.enviar("--urgente", "--projeto", "bazrs3")
        self.assertEqual(rc, 4)
        self.assertIn("val_AL9", s)          # mostra as decisões do projeto
        self.assertIn("--assunto-novo", s)
        av = N.listar(1, self.cofre, time.time() + 1)
        self.assertEqual([r["urgente"] for r in av], [True, False])

    def test_decisao_recente_barra_mesmo_sem_aviso(self):
        self.orq("decidir", "bazrs3", "valida", "--fecha", "val_AL9")
        self.assertEqual(self.enviar("--urgente", "--projeto", "bazrs3")[0], 4)

    def test_assunto_novo_passa(self):
        self.enviar("--urgente", "--projeto", "bazrs3")
        self.assertEqual(self.enviar("--urgente", "--projeto", "bazrs3", "--assunto-novo", "job caiu")[0], 0)

    def test_outro_projeto_sem_projeto_e_rotina_passam(self):
        self.enviar("--urgente", "--projeto", "bazrs3")
        self.assertEqual(self.enviar("--urgente", "--projeto", "azo")[0], 0)
        self.assertEqual(self.enviar("--urgente")[0], 0)
        self.assertEqual(self.enviar("--projeto", "bazrs3")[0], 0)


if __name__ == "__main__":
    unittest.main()
