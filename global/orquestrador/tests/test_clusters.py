import os
import subprocess
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
FIX = os.path.join(AQUI, "fixtures") + os.sep


def ler(nome):
    with open(FIX + nome) as fh:
        return fh.read()

from clusters import (CLUSTERS, Inacessivel, estados, parse_qstat,  # noqa: E402
                      parse_sacct, parse_squeue, run, ssh_argv, ssh_cmd,
                      SchedIndisponivel)


class RunnerFake:
    """Responde a comandos ssh conforme a primeira chave contida no comando remoto."""

    def __init__(self, respostas=None, rc=0, timeout=False):
        self.respostas = respostas or {}
        self.rc = rc
        self.timeout = timeout
        self.chamadas = []

    def __call__(self, argv, **kw):
        self.chamadas.append(argv)
        if self.timeout:
            raise subprocess.TimeoutExpired(argv, 1)
        remoto = argv[-1]
        for chave, saida in self.respostas.items():
            if chave in remoto:
                rc, saida = saida if isinstance(saida, tuple) else (self.rc, saida)
                return subprocess.CompletedProcess(argv, rc, saida, "")
        return subprocess.CompletedProcess(argv, self.rc, "", "")


class TestParsers(unittest.TestCase):
    def test_slurm_mapeia_estados(self):
        self.assertEqual(parse_squeue("123|RUNNING\n124|PENDING\n"),
                         {"123": "rodando", "124": "fila"})
        self.assertEqual(
            parse_sacct("125|COMPLETED|0:0\n126|FAILED|1:0\n127|CANCELLED by 1|0:15\n128|TIMEOUT|0:0\n"
                        "129|PENDING|0:0\n130|RUNNING|0:0\n131|OUT_OF_MEMORY|0:125\n"),
            {"125": "fim", "126": "falha", "127": "cancelado", "128": "falha",
             "129": "fila", "130": "rodando", "131": "falha"})

    def test_sacct_fixture_real(self):
        d = parse_sacct(ler("sacct.txt"))
        self.assertTrue(d)
        self.assertLessEqual(set(d.values()), {"fila", "rodando", "fim", "falha", "cancelado"})

    def test_squeue_fixture_real_com_array(self):
        d = parse_squeue(ler("squeue.txt"))
        self.assertEqual(d["1355"], "rodando")
        self.assertEqual(d["1427_10"], "rodando")
        self.assertEqual(d["1427_[13-21%3]"], "fila")

    def test_pbs_qstat_f(self):
        d = parse_qstat(ler("qstat_f.txt"))
        self.assertEqual(d["367573"], "rodando")

    def test_pbs_qstat_x_exit_status(self):
        d = parse_qstat(ler("qstat_x.txt"))
        self.assertEqual(d["367572"], "falha")      # F com Exit_status = 255
        self.assertEqual(d["367573"], "rodando")


class TestEstados(unittest.TestCase):
    def test_job_sumido_vira_desconhecido(self):
        fake = RunnerFake({"sacct": "", "squeue": ""})
        self.assertEqual(estados("coaraci", ["999"], runner=fake), {"999": "desconhecido"})

    def test_lista_vazia_nao_chama_ssh(self):
        fake = RunnerFake()
        self.assertEqual(estados("coaraci", [], runner=fake), {})
        self.assertEqual(fake.chamadas, [])

    def test_array_agrega_tarefas(self):
        fake = RunnerFake({"sacct": "1427_1|COMPLETED|0:0\n1427_2|RUNNING|0:0\n"})
        self.assertEqual(estados("harpia", ["1427"], runner=fake), {"1427": "rodando"})
        fake = RunnerFake({"sacct": "1427_1|COMPLETED|0:0\n1427_2|COMPLETED|0:0\n"})
        self.assertEqual(estados("harpia", ["1427"], runner=fake), {"1427": "fim"})
        fake = RunnerFake({"sacct": "1427_1|COMPLETED|0:0\n1427_2|FAILED|1:0\n"})
        self.assertEqual(estados("harpia", ["1427"], runner=fake), {"1427": "falha"})

    def test_picasso_nao_usa_squeue(self):
        fake = RunnerFake({"sacct": ""})
        estados("picasso", ["1"], runner=fake)
        self.assertFalse(any("squeue" in c[-1] for c in fake.chamadas))

    def test_pbs_usa_qstat(self):
        fake = RunnerFake({"qstat": ler("qstat_f.txt")})
        self.assertEqual(estados("bohr", ["367573"], runner=fake), {"367573": "rodando"})


class TestEscalonadorFora(unittest.TestCase):
    def test_sacct_falha_levanta(self):
        fake = RunnerFake({"sacct": (1, "sacct: error: slurmdbd: Connection refused")})
        with self.assertRaises(SchedIndisponivel):
            estados("picasso", ["1"], runner=fake)

    def test_sched_indisponivel_e_inacessivel(self):
        self.assertTrue(issubclass(SchedIndisponivel, Inacessivel))

    def test_pbs_qstat_falha_sem_unknown_levanta(self):
        fake = RunnerFake({"qstat": (2, "Connection refused\nqstat: cannot connect to server")})
        with self.assertRaises(SchedIndisponivel):
            estados("bohr", ["1"], runner=fake)

    def test_pbs_unknown_job_nao_levanta(self):
        fake = RunnerFake({"qstat -x": (0, "Job Id: 1.bohr\n    job_state = F\n    Exit_status = 0\n"),
                           "qstat -f": (153, "qstat: Unknown Job Id 1.bohr\n")})
        self.assertEqual(estados("bohr", ["1"], runner=fake), {"1": "fim"})


class TestRun(unittest.TestCase):
    def test_ssh_255_levanta_inacessivel(self):
        with self.assertRaises(Inacessivel):
            run("harpia", "true", runner=RunnerFake(rc=255))

    def test_timeout_levanta_inacessivel(self):
        with self.assertRaises(Inacessivel):
            run("harpia", "true", runner=RunnerFake(timeout=True))

    def test_opcoes_ssh_obrigatorias(self):
        fake = RunnerFake()
        run("coaraci", "true", runner=fake)
        argv = " ".join(fake.chamadas[0])
        for opt in ("BatchMode=yes", "ConnectTimeout=15", "ControlMaster=auto",
                    "ControlPersist=10m"):
            self.assertIn(opt, argv)

    def test_destino_explicito_e_salto_pelo_gate(self):
        fake = RunnerFake()
        run("coaraci", "true", runner=fake)
        argv = fake.chamadas[0]
        self.assertIn("roarj@coaraci.ifi.unicamp.br", argv)
        proxy = [x for x in argv if x.startswith("ProxyCommand=")][0]
        self.assertIn("roarj@gate.ifi.unicamp.br", proxy)
        self.assertIn("IdentitiesOnly=yes", proxy)
        fake = RunnerFake()
        run("harpia", "true", runner=fake)
        self.assertIn("rramos@harpia.fc.unesp.br", fake.chamadas[0])
        self.assertFalse(any(x.startswith("ProxyCommand=") for x in fake.chamadas[0]))

    def test_chave_explicita(self):
        argv = ssh_argv("picasso")
        self.assertIn("-i", argv)
        self.assertIn("IdentitiesOnly=yes", argv)

    def test_ssh_cmd_para_rsync_tem_proxy(self):
        self.assertIn("ProxyCommand", ssh_cmd("bohr"))

    def test_cinco_clusters_com_py(self):
        self.assertEqual(set(CLUSTERS), {"harpia", "access", "picasso", "coaraci", "bohr"})
        self.assertEqual(CLUSTERS["bohr"]["sched"], "pbs")
        for c in CLUSTERS.values():
            self.assertTrue(c["py"].endswith("python3"))


if __name__ == "__main__":
    unittest.main()
