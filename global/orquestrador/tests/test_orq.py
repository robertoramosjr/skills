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

import orq  # noqa: E402
import registro  # noqa: E402

J = {"jobid": "4242", "cluster": "bohr", "projeto": "azo", "codigo": "cp2k", "etapa": "opt",
     "dir": "~/work_cp2k/azo/opt_dzvp_pbe", "saida": "x.out", "vigiar": "material_novo",
     "estado": "rodando", "submetido": "2026-12-15T09:00:00",
     "atualizado": "2026-12-15T09:00:00"}

SCONTROL_OK = "JobId=4242 NumCPUs=48 MailUser=robeerto.aguiar.ramos@gmail.com " \
              "MailType=INVALID_DEPEND,BEGIN,END,FAIL,REQUEUE,STAGE_OUT\n"


class RunnerFake:
    """Resposta = primeira chave contida no argv unido; valor (rc, saida)."""

    def __init__(self, respostas=None):
        self.respostas = respostas or {}
        self.chamadas = []

    def __call__(self, argv, **kw):
        txt = " ".join(argv)
        self.chamadas.append(txt)
        for chave, (rc, saida) in self.respostas.items():
            if chave in txt:
                return subprocess.CompletedProcess(argv, rc, saida, "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    def chamou(self, trecho):
        return any(trecho in c for c in self.chamadas)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = {"jobs": os.path.join(self.tmp, "jobs.json"), "cofre": self.tmp,
                    "estado": os.path.join(self.tmp, "state"), "dry": False, "git": False,
                    "hub": "pc"}
        os.makedirs(self.cfg["estado"])

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def main(self, argv, runner):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = orq.main(argv, runner=runner, cfg=self.cfg)
        self.saida = buf.getvalue()
        return rc


class TestCancel(Base):
    def test_cancel_fora_do_registro_recusa(self):
        R = RunnerFake()
        self.assertEqual(self.main(["cancel", "coaraci", "999", "--motivo", "x"], R), 2)
        self.assertFalse(R.chamou("scancel") or R.chamou("qdel"))

    def test_cancel_outro_cluster_recusa(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["cancel", "coaraci", "4242", "--motivo", "x"], R), 2)
        self.assertFalse(R.chamou("scancel"))

    def test_cancel_vigiar_null_recusa(self):
        registro.salvar_jobs([dict(J, vigiar=None)], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["cancel", "bohr", "4242", "--motivo", "x"], R), 2)
        self.assertFalse(R.chamou("qdel"))

    def test_cancel_ok_marca_e_loga(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["cancel", "bohr", "4242", "--motivo", "SCF divergindo"], R), 0)
        self.assertTrue(R.chamou("qdel 4242"))
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "cancelado")
        self.assertIn("SCF divergindo", orq.ler_acoes(self.cfg))


class TestSubmit(Base):
    ARGS = ["submit", "coaraci", "~/work_vasp/nacoo2/paw_pbe_2xENMAX_stress", "job.sh",
            "--projeto", "nacoo2", "--codigo", "vasp", "--etapa", "stress-k",
            "--vigiar", "material_novo"]

    def test_submit_gate_reprova_nao_submete(self):
        R = RunnerFake({"gate.py": (1, "MAIL: END,FAIL\n")})
        self.assertEqual(self.main(self.ARGS, R), 2)
        self.assertFalse(R.chamou("sbatch"))
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"]), [])
        self.assertIn("MAIL", self.saida)

    def test_submit_registra_jobid(self):
        R = RunnerFake({"sbatch": (0, "Submitted batch job 4242\n"),
                        "scontrol": (0, SCONTROL_OK)})
        self.assertEqual(self.main(self.ARGS, R), 0)
        j = registro.carregar_jobs(self.cfg["jobs"])[0]
        self.assertEqual((j["jobid"], j["estado"], j["vigiar"]), ("4242", "fila", "material_novo"))
        self.assertIn("4242", self.saida)

    def test_submit_pos_check_numcpus(self):
        R = RunnerFake({"sbatch": (0, "Submitted batch job 4242\n"),
                        "scontrol": (0, SCONTROL_OK.replace("NumCPUs=48", "NumCPUs=16"))})
        self.assertEqual(self.main(self.ARGS, R), 2)
        self.assertTrue(R.chamou("scancel 4242"))
        jobs = registro.carregar_jobs(self.cfg["jobs"])   # registrado ANTES do pós-check
        self.assertEqual([(j["jobid"], j["estado"]) for j in jobs], [("4242", "cancelado")])

    def test_submit_recusa_pasta_com_job_ativo(self):
        d = "/home/users/roarj/work_vasp/nacoo2/paw_pbe_2xENMAX_stress"
        R = RunnerFake({"pwd -P": (0, d + "\n"), "WorkDir": (0, "777|RUNNING|%s\n" % d)})
        self.assertEqual(self.main(self.ARGS, R), 2)
        self.assertFalse(R.chamou("sbatch"))
        self.assertIn("777", self.saida)

    def test_submit_job_terminado_na_pasta_nao_bloqueia(self):
        d = "/home/users/roarj/work_vasp/nacoo2/paw_pbe_2xENMAX_stress"
        R = RunnerFake({"pwd -P": (0, d + "\n"), "WorkDir": (0, "777|COMPLETED|%s\n" % d),
                        "sbatch": (0, "Submitted batch job 4242\n"), "scontrol": (0, SCONTROL_OK)})
        self.assertEqual(self.main(self.ARGS, R), 0)

    def test_submit_consulta_workdir_falha_recusa(self):
        R = RunnerFake({"pwd -P": (0, "/x\n"), "WorkDir": (1, "sacct: error")})
        self.assertEqual(self.main(self.ARGS, R), 1)
        self.assertFalse(R.chamou("sbatch"))

    def test_submit_dir_com_metacaractere_recusa_sem_ssh(self):
        args = list(self.ARGS)
        args[2] = "~/work_vasp/x; rm -rf ~"
        R = RunnerFake()
        self.assertEqual(self.main(args, R), 2)
        self.assertEqual(R.chamadas, [])

    def test_submit_codigo_invalido_recusa_no_parse(self):
        args = list(self.ARGS)
        args[args.index("vasp")] = "fortran"
        with self.assertRaises(SystemExit):
            self.main(args, RunnerFake())

    def test_submit_pbs_recusa_workdir_ativo_com_quebra_de_linha(self):
        d = "/home/des01/zacarias/roarj/work_cp2k/azo/opt_dzvp_pbe"
        qf = ("Job Id: 1.bohr\n    job_state = R\n    Variable_List = PBS_O_HOME=/h,PBS_O_WO\n"
              "\tRKDIR=%s,PBS_O_HOST=bohr\n" % d)
        R = RunnerFake({"pwd -P": (0, d + "\n"), "PBS_O_WORKDIR": (0, qf)})
        args = ["submit", "bohr", "~/work_cp2k/azo/opt_dzvp_pbe", "job.sh", "--projeto", "azo",
                "--codigo", "cp2k", "--etapa", "opt"]
        self.assertEqual(self.main(args, R), 2)
        self.assertFalse(R.chamou("qsub"))

    def test_submit_commita_cofre(self):
        self.cfg["git"] = True
        R = RunnerFake({"sbatch": (0, "Submitted batch job 4242\n"),
                        "scontrol": (0, SCONTROL_OK), "diff --cached --quiet": (1, "")})
        self.assertEqual(self.main(self.ARGS, R), 0)
        self.assertTrue(R.chamou("git -C %s commit" % self.tmp))
        self.assertTrue(R.chamou("git -C %s push" % self.tmp))

    def test_submit_pbs_jobid_e_mail(self):
        args = ["submit", "bohr", "~/work_cp2k/azo/opt_dzvp_pbe", "job.sh", "--projeto", "azo",
                "--codigo", "cp2k", "--etapa", "opt"]
        R = RunnerFake({"qsub": (0, "367600.bohr\n"),
                        "qstat -f": (0, "    Mail_Points = abe\n    Mail_Users = "
                                        "robeerto.aguiar.ramos@gmail.com\n")})
        self.assertEqual(self.main(args, R), 0)
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["jobid"], "367600")

    def test_submit_dry_nao_executa(self):
        self.cfg["dry"] = True
        R = RunnerFake()
        self.assertEqual(self.main(self.ARGS, R), 0)
        self.assertFalse(R.chamou("sbatch"))
        self.assertIn("DRY", self.saida)

    def test_submit_atualiza_etapa_do_plano(self):
        self.main(["novo", "vasp", "nacoo2", "coaraci", "--vigiar", "material_novo"],
                  RunnerFake())
        R = RunnerFake({"sbatch": (0, "Submitted batch job 4242\n"),
                        "scontrol": (0, SCONTROL_OK)})
        args = list(self.ARGS)
        args[args.index("stress-k")] = "etot"
        self.main(args, R)
        self.assertEqual(registro.carregar_plano("vasp", "nacoo2", raiz=self.tmp)["etapa_atual"],
                         "etot")


class TestSh(Base):
    def test_sh_recusa_scancel(self):
        R = RunnerFake()
        self.assertEqual(self.main(["sh", "coaraci", "scancel 123"], R), 2)
        self.assertEqual(R.chamadas, [])

    def test_sh_recusa_sbatch_qsub_qdel_rmr(self):
        for cmd in ("cd x && sbatch job.sh", "qsub a", "qdel 1", "rm -rf ~/work_vasp"):
            R = RunnerFake()
            self.assertEqual(self.main(["sh", "bohr", cmd], R), 2, cmd)
            self.assertEqual(R.chamadas, [])

    def test_sh_recusa_mv_em_dir_rodando(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["sh", "bohr", "mv ~/work_cp2k/azo/opt_dzvp_pbe /tmp/x"], R), 2)

    def test_sh_recusa_rm_recursivo_variantes(self):
        for cmd in ("rm -f -r x", "rm --recursive x", "cd a && rm -Rf b"):
            R = RunnerFake()
            self.assertEqual(self.main(["sh", "bohr", cmd], R), 2, cmd)

    def test_sh_recusa_mv_relativo_em_dir_ativo(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["sh", "bohr", "cd ~/work_cp2k/azo && mv opt_dzvp_pbe x"], R), 2)

    def test_sh_permite_leitura(self):
        R = RunnerFake({"grep": (0, "linha\n")})
        self.assertEqual(self.main(["sh", "bohr", "grep -c ENERGY x.out"], R), 0)
        self.assertIn("linha", self.saida)

    def test_put_so_em_work(self):
        R = RunnerFake()
        self.assertEqual(self.main(["put", "bohr", __file__, "~/.bashrc"], R), 2)
        self.assertEqual(self.main(["put", "bohr", __file__, "~/work_cp2k/azo/x/INCAR"], R), 0)


class TestMoverNovo(Base):
    def test_mover_com_job_rodando_recusa(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        R = RunnerFake()
        self.assertEqual(self.main(["mover", "azo", "bohr", "coaraci", "--dir",
                                    "work_cp2k/azo"], R), 2)
        self.assertFalse(R.chamou("rsync"))

    def test_mover_confere_contagem(self):
        R = RunnerFake({"find": (0, "10 2048\n")})
        self.assertEqual(self.main(["mover", "azo", "bohr", "coaraci", "--dir",
                                    "work_cp2k/azo"], R), 0)
        self.assertEqual(sum("rsync" in c for c in R.chamadas), 2)

    def test_mover_contagem_divergente_falha(self):
        class R2(RunnerFake):
            n = 0

            def __call__(self, argv, **kw):
                if "find" in " ".join(argv):
                    R2.n += 1
                    return subprocess.CompletedProcess(argv, 0, "%d 2048\n" % (10 + R2.n), "")
                return RunnerFake.__call__(self, argv, **kw)
        self.assertEqual(self.main(["mover", "azo", "bohr", "coaraci", "--dir",
                                    "work_cp2k/azo"], R2()), 1)

    def test_novo_gera_plano_valido(self):
        self.assertEqual(self.main(["novo", "vasp", "x", "coaraci", "--vigiar", "metodo_novo"],
                                   RunnerFake()), 0)
        p = registro.carregar_plano("vasp", "x", raiz=self.tmp)
        self.assertEqual(registro.validar_plano(p), [])
        self.assertTrue(any(e["decisao_usuario"] for e in p["etapas"]))

    def test_novo_nao_sobrescreve(self):
        self.main(["novo", "vasp", "x", "coaraci"], RunnerFake())
        self.assertEqual(self.main(["novo", "vasp", "x", "coaraci"], RunnerFake()), 2)


class TestCriterio(Base):
    def test_criterio_usa_caminho_remoto_e_py_do_cluster(self):
        R = RunnerFake({"remote_check.py criterio": (0, '{"ok": true, "faltando": []}')})
        self.assertEqual(self.main(["criterio", "bohr", "~/work_cp2k/azo/opt_dzvp_pbe",
                                    "--json", '[{"arquivo": "x.out", "contem": "ENDED"}]'], R), 0)
        cmd = [c for c in R.chamadas if "remote_check.py" in c][0]
        self.assertIn(orq.REMOTO + "/remote_check.py criterio", cmd)
        self.assertIn("miniforge3/bin/python3", cmd)
        self.assertIn('"ok": true', self.saida)

    def test_criterio_falso_exit_3(self):
        R = RunnerFake({"remote_check.py criterio": (0, '{"ok": false, "faltando": ["x"]}')})
        self.assertEqual(self.main(["criterio", "bohr", "~/d", "--json", "[]"], R), 3)


class TestSincronizar(Base):
    def test_pull_falha_nao_commita(self):
        self.cfg["git"] = True
        R = RunnerFake({" pull ": (1, "CONFLICT"), "diff --cached --quiet": (1, "")})
        self.assertFalse(orq.sincronizar_cofre(self.cfg, "x", R))
        self.assertFalse(R.chamou(" commit"))

    def test_rebase_do_usuario_em_curso_nao_mexe(self):
        self.cfg["git"] = True
        os.makedirs(os.path.join(self.tmp, ".git", "rebase-merge"))
        R = RunnerFake()
        self.assertFalse(orq.sincronizar_cofre(self.cfg, "x", R))
        self.assertEqual(R.chamadas, [])


class TestEventos(Base):
    def test_pendentes_e_consumir(self):
        ev = orq.eventos_path(self.cfg)
        os.makedirs(os.path.dirname(ev), exist_ok=True)
        with open(ev, "w") as fh:
            for i in ("a", "b"):
                fh.write(json.dumps({"id": i, "tipo": "fim"}) + "\n")
        self.main(["eventos", "--consumir", "a"], RunnerFake())
        self.main(["eventos", "--pendentes"], RunnerFake())
        ids = [json.loads(l)["id"] for l in self.saida.splitlines() if l.strip()]
        self.assertEqual(ids, ["b"])
        with open(ev) as fh:            # arquivo guarda só pendentes
            self.assertEqual([json.loads(l)["id"] for l in fh], ["b"])

    def test_consumir_com_trava_ocupada_falha_sem_mexer(self):
        import fcntl
        ev = orq.eventos_path(self.cfg)
        os.makedirs(os.path.dirname(ev), exist_ok=True)
        with open(ev, "w") as fh:
            fh.write(json.dumps({"id": "a"}) + "\n")
        self.cfg["trava_s"] = 0
        with open(os.path.join(self.cfg["estado"], "lock.eventos"), "w") as t:
            fcntl.flock(t, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.main(["eventos", "--consumir", "a"], RunnerFake()), 1)
        with open(ev) as fh:
            self.assertIn('"a"', fh.read())


if __name__ == "__main__":
    unittest.main()


class TestWorkdirPbsShellReal(unittest.TestCase):
    """O comando PBS gerado, rodado num bash de verdade com qstat falso que falha."""

    def test_qstat_falho_no_shell_real_vira_rc_nao_zero(self):
        import subprocess, tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "qstat"), "w") as fh:
            fh.write("#!/bin/sh\necho 'qstat: cannot connect to server' >&2\nexit 1\n")
        os.chmod(os.path.join(d, "qstat"), 0o755)
        visto = {}

        def runner(argv, **kw):
            visto["cmd"] = argv[-1]
            r = subprocess.run(["bash", "-c", argv[-1]], capture_output=True, text=True,
                               env=dict(os.environ, PATH=d + ":" + os.environ["PATH"]))
            return subprocess.CompletedProcess(argv, r.returncode, r.stdout + r.stderr, "")

        with self.assertRaises(orq.clusters.SchedIndisponivel):
            orq._workdirs_ativos("bohr", runner)
