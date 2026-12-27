"""`orq sincronizar` tem de levar os planos (o pathspec '02_Memory/*/_plano' não casava nada; 2026-12-27)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import orq  # noqa: E402


class TestPlanos(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.repo = os.path.join(self.t, "cofre")
        origem = os.path.join(self.t, "origem.git")
        self.sh("git", "init", "-q", "--bare", origem)
        self.sh("git", "clone", "-q", origem, self.repo)
        self.g("config", "user.email", "t@t")
        self.g("config", "user.name", "t")
        self.plano = os.path.join(self.repo, "02_Memory", "vasp", "_plano", "x.json")
        os.makedirs(os.path.dirname(self.plano))
        self.grava(self.plano, "{}")
        self.nota = os.path.join(self.repo, "02_Memory", "vasp", "x.md")
        self.grava(self.nota, "a")
        self.g("add", "-A")
        self.g("commit", "-qm", "0")
        self.g("push", "-q", "-u", "origin", "HEAD")

    def tearDown(self):
        shutil.rmtree(self.t)

    def sh(self, *a):
        return subprocess.run(a, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()

    def g(self, *a):
        return self.sh("git", "-C", self.repo, *a)

    def grava(self, p, s):
        with open(p, "w") as fh:
            fh.write(s)

    def test_plano_editado_e_novo_vao_nota_nao(self):
        self.grava(self.plano, '{"a": 1}')
        self.grava(os.path.join(os.path.dirname(self.plano), "novo.json"), "{}")
        self.grava(self.nota, "edição do usuário em andamento")
        cfg = {"cofre": self.repo, "estado": self.t, "git": True, "trava_s": 1}
        self.assertTrue(orq.sincronizar_cofre(cfg, "m"))
        nomes = self.g("show", "--name-only", "--format=", "@{u}").split()
        self.assertEqual(nomes, ["02_Memory/vasp/_plano/novo.json", "02_Memory/vasp/_plano/x.json"])


if __name__ == "__main__":
    unittest.main()
