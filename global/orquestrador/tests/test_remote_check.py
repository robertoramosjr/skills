import os
import shutil
import sys
import tempfile
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from remote_check import criterio, saude, soma_cpu_top  # noqa: E402

DAV = "DAV:  %3d    -0.123E+03   %s   -0.1E-02  1000   0.1E+00\n"


def oszicar(ciclos_fechados, passos_abertos, dE="0.1E-01", energias=None):
    linhas = []
    for c in range(ciclos_fechados):
        for k in range(1, 6):
            linhas.append(DAV % (k, "-0.1E-%02d" % (k + 1)))
        e = energias[c] if energias else -100.0 - c
        linhas.append("   %d F= %.8E E0= -.1E+03  d E =-.1E-01\n" % (c + 1, e))
    for k in range(1, passos_abertos + 1):
        linhas.append(DAV % (k, dE))
    return "".join(linhas)


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def escrever(self, nome, txt):
        with open(os.path.join(self.d, nome), "w") as fh:
            fh.write(txt)


class TestVasp(Base):
    def test_ok_ok(self):
        self.escrever("OSZICAR", oszicar(3, 4))
        self.escrever("saida.out", "running on 48 total cores\n")
        self.assertEqual(saude("vasp", self.d, "saida.out")["nivel"], "ok")

    def test_vasp_sloshing_ruim(self):
        self.escrever("OSZICAR", oszicar(2, 75))
        r = saude("vasp", self.d)
        self.assertEqual(r["nivel"], "ruim")
        self.assertIn("SCF", " ".join(r["motivos"]))

    def test_vasp_fatal_na_saida_ruim(self):
        self.escrever("OSZICAR", oszicar(1, 2))
        self.escrever("saida.out", "ZBRENT: fatal error in bracketing\n")
        self.assertEqual(saude("vasp", self.d, "saida.out")["nivel"], "ruim")

    def test_energia_subindo_suspeito(self):
        self.escrever("OSZICAR", oszicar(6, 2, energias=[-100, -99, -98, -97, -96, -95]))
        self.assertEqual(saude("vasp", self.d)["nivel"], "suspeito")


class TestOutros(Base):
    def test_tm_abnormal_ruim(self):
        self.escrever("job.last", "ridft ended abnormally\n")
        self.assertEqual(saude("turbomole", self.d)["nivel"], "ruim")

    def test_tm_ok(self):
        self.escrever("job.last", "ridft : all done\n**** ridft : all done ****\n")
        self.assertEqual(saude("turbomole", self.d)["nivel"], "ok")

    def test_cp2k_abort_ruim_notconv_suspeito(self):
        self.escrever("cp2k.out", " *** ABORT ***\n")
        self.assertEqual(saude("cp2k", self.d, "cp2k.out")["nivel"], "ruim")
        self.escrever("cp2k.out", " SCF run NOT converged\n")
        self.assertEqual(saude("cp2k", self.d, "cp2k.out")["nivel"], "suspeito")

    def test_crystal_toomany_ruim(self):
        self.escrever("crystal.out", "== SCF ENDED - TOO MANY CYCLES\n")
        self.assertEqual(saude("crystal", self.d, "crystal.out")["nivel"], "ruim")

    def test_crystal_error_ruim_warning_ok(self):
        self.escrever("crystal.out", " WARNING **** something ****\n")
        self.assertEqual(saude("crystal", self.d, "crystal.out")["nivel"], "ok")
        self.escrever("crystal.out", " ERROR **** CAPPA **** SHRINK BREAKS SYMMETRY\n")
        self.assertEqual(saude("crystal", self.d, "crystal.out")["nivel"], "ruim")


class TestParado(Base):
    def test_parado_ruim(self):
        self.escrever("saida.out", "x\n")
        mt = os.path.getmtime(os.path.join(self.d, "saida.out"))
        r = saude("vasp", self.d, "saida.out", idle=60, agora=mt + 120)
        self.assertEqual(r["nivel"], "ruim")
        self.assertIn("PARADO", " ".join(r["motivos"]))

    def test_escrita_em_subpasta_nao_e_parado(self):
        # STRESS do VASP: malha k em subpastas (k05/, k10/...); raiz parada, subpasta ativa
        self.escrever("saida.out", "x\n")
        mt = os.path.getmtime(os.path.join(self.d, "saida.out"))
        os.makedirs(os.path.join(self.d, "k10"))
        sub = os.path.join(self.d, "k10", "OSZICAR")
        with open(sub, "w") as fh:
            fh.write("x\n")
        os.utime(sub, (mt + 100, mt + 100))
        r = saude("vasp", self.d, "saida.out", idle=60, agora=mt + 120)
        self.assertNotIn("PARADO", " ".join(r["motivos"]))

    def test_recente_nao_parado(self):
        self.escrever("saida.out", "x\n")
        self.assertEqual(saude("vasp", self.d, "saida.out", idle=60, agora=time.time())["nivel"],
                         "ok")


class TestCriterio(Base):
    def test_criterio_completed_sem_conv(self):
        self.escrever("job.last", "ridft ended abnormally\n")
        r = criterio(self.d, [{"arquivo": "job.last", "nao_contem": "ended abnormally"}])
        self.assertIs(r["ok"], False)

    def test_criterio_ok(self):
        self.escrever("OUTCAR", "reached required accuracy - stopping\n")
        r = criterio(self.d, [{"arquivo": "OUTCAR", "contem": "reached required accuracy"}])
        self.assertEqual(r, {"ok": True, "faltando": []})

    def test_criterio_arquivo_ausente(self):
        r = criterio(self.d, [{"arquivo": "OUTCAR", "contem": "x"}])
        self.assertIs(r["ok"], False)
        self.assertIn("OUTCAR", r["faltando"][0])

    def test_criterio_glob_todos(self):  # padrão com * exige em todos os arquivos
        self.escrever("a.out", "PROGRAM ENDED\n")
        self.escrever("b.out", "nada\n")
        r = criterio(self.d, [{"arquivo": "*.out", "contem": "PROGRAM ENDED"}])
        self.assertIs(r["ok"], False)
        self.assertIn("b.out", " ".join(r["faltando"]))


class TestCpu(unittest.TestCase):
    TOP = ("top - 10:00\nTasks: 1\n\n  PID USER  PR NI VIRT RES SHR S  %CPU %MEM TIME+ COMMAND\n"
           "  1 roarj 20 0 1 1 1 R 9999.0 1 1 vasp\n"
           "top - 10:00\nTasks: 1\n\n  PID USER  PR NI VIRT RES SHR S  %CPU %MEM TIME+ COMMAND\n"
           "  1 roarj 20 0 1 1 1 R 1500.0 1 1 vasp\n  2 roarj 20 0 1 1 1 S 100.5 1 1 bash\n")

    def test_soma_usa_segunda_iteracao(self):
        self.assertAlmostEqual(soma_cpu_top(self.TOP), 1600.5)


if __name__ == "__main__":
    unittest.main()
