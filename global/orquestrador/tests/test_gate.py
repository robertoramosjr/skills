import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from gate import checar  # noqa: E402

EMAIL = "robeerto.aguiar.ramos@gmail.com"
D = "~/work_vasp/nacoo2/paw_pbe_2xENMAX_stress"

S_OK = """#!/bin/bash
#SBATCH --partition=par48-x
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH --mem=0
#SBATCH --ntasks=48
#SBATCH --cpus-per-task=1
#SBATCH --mail-user=%s
#SBATCH --mail-type=ALL
source ~/skills/global/job_watchdog.sh
run_watched mpirun -np 48 vasp_std > saida.out 2>&1; rc=$?
""" % EMAIL

GPUX = """#!/bin/bash
#SBATCH --partition=gpu-x
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=16
#SBATCH --mem=32G
#SBATCH --mail-user=%s --mail-type=ALL
source ~/skills/global/job_watchdog.sh
run_watched ridft > ridft.out 2>&1
""" % EMAIL

PBS_OK = """#!/bin/bash
#PBS -q par40
#PBS -l nodes=1:ppn=40
#PBS -M %s
#PBS -m abe
source ~/skills/global/job_watchdog.sh
run_watched mpirun cp2k.psmp -i x.inp > x.out 2>&1
""" % EMAIL


def regras(falhas):
    return {f.split(":")[0] for f in falhas}


class TestGate(unittest.TestCase):
    def test_script_completo_passa(self):
        self.assertEqual(checar("coaraci", S_OK, D, {}), [])

    def test_orfao_reprova(self):
        src = "source ~/skills/global/job_watchdog.sh"
        for ruim in (S_OK + "setsid ./x &\n", S_OK + "nohup ./x &\n",
                     S_OK.replace(src, "source ../job_watchdog.sh"), S_OK + "run_watched() {\n:\n}\n"):
            self.assertIn("ORFAO", regras(checar("coaraci", ruim, D, {})))

    def test_orfao_aceita_variantes(self):
        src = "source ~/skills/global/job_watchdog.sh"
        for bom in ('source "$HOME/skills/global/job_watchdog.sh"', ". $HOME/skills/global/job_watchdog.sh",
                    src + "\n# antes usava setsid"):
            self.assertEqual(checar("coaraci", S_OK.replace(src, bom), D, {}), [])

    def test_slurm_mail_end_fail_reprova(self):
        self.assertIn("MAIL", regras(checar("harpia", S_OK.replace("=ALL", "=END,FAIL"), D, {})))

    def test_slurm_sem_mail_user_reprova(self):
        self.assertIn("MAIL", regras(checar("harpia", S_OK.replace(EMAIL, "x@y.z"), D, {})))

    def test_slurm_mail_com_espaco_aceito(self):
        s = S_OK.replace("--mail-type=ALL", "--mail-type ALL")
        self.assertEqual(checar("coaraci", s, D, {}), [])

    def test_pbs_ok(self):
        self.assertEqual(checar("bohr", PBS_OK, "~/work_cp2k/azo/opt_dzvp_pbe", {}), [])

    def test_pbs_sem_M_reprova(self):
        s = PBS_OK.replace("#PBS -M %s\n" % EMAIL, "")
        self.assertIn("MAIL", regras(checar("bohr", s, "~/work_cp2k/azo/opt_dzvp_pbe", {})))

    def test_pbs_m_ae_reprova(self):
        s = PBS_OK.replace("-m abe", "-m ae")
        self.assertIn("MAIL", regras(checar("bohr", s, "~/work_cp2k/azo/opt_dzvp_pbe", {})))

    def test_sem_run_watched_reprova(self):
        s = S_OK.replace("run_watched ", "")
        self.assertIn("WATCHDOG", regras(checar("access", s, D, {})))

    def test_coaraci_16_cpus_reprova(self):
        s = S_OK.replace("--ntasks=48", "--ntasks=16")
        self.assertIn("COARACI", regras(checar("coaraci", s, D, {})))

    def test_coaraci_sem_exclusive_reprova(self):
        s = S_OK.replace("#SBATCH --exclusive\n", "")
        self.assertIn("COARACI", regras(checar("coaraci", s, D, {})))

    def test_coaraci_particao_errada_reprova(self):
        s = S_OK.replace("par48-x", "par16")
        self.assertIn("COARACI", regras(checar("coaraci", s, D, {})))

    def test_coaraci_ntasks_x_threads_48_ok(self):
        s = S_OK.replace("--ntasks=48", "--ntasks=4").replace("--cpus-per-task=1",
                                                              "--cpus-per-task=12")
        self.assertEqual(checar("coaraci", s, D, {}), [])

    def test_coaraci_gpux_sem_exclusive_ok(self):
        self.assertEqual(checar("coaraci", GPUX, "~/work_turbomole/x/opt_tzvp_hse06", {}), [])

    def test_coaraci_gpux_com_exclusive_reprova(self):
        s = GPUX.replace("--mem=32G", "--mem=32G\n#SBATCH --exclusive")
        self.assertIn("COARACI", regras(checar("coaraci", s, "~/work_turbomole/x/opt_tzvp_hse06",
                                               {})))

    def test_outro_cluster_nao_exige_48(self):
        s = S_OK.replace("--ntasks=48", "--ntasks=16").replace("par48-x", "par16")
        self.assertEqual(checar("harpia", s, D, {}), [])

    def test_tm_scfiterlimit(self):
        self.assertIn("TURBOMOLE", regras(checar("access", S_OK, D,
                                                 {"control": "$scfiterlimit 100\n$end"})))
        self.assertNotIn("TURBOMOLE", regras(checar("access", S_OK, D,
                                                    {"control": "$scfiterlimit 1500\n$end"})))

    def test_tm_control_sem_scfiterlimit_reprova(self):
        self.assertIn("TURBOMOLE", regras(checar("access", S_OK, D, {"control": "$end"})))

    def test_tm_jobex_c(self):
        s = S_OK.replace("mpirun -np 48 vasp_std", "jobex -ri -c 200")
        self.assertIn("TURBOMOLE", regras(checar("access", s, D, {"control": "$scfiterlimit 1500"})))
        s = S_OK.replace("mpirun -np 48 vasp_std", "jobex -ri -c 800")
        self.assertEqual(checar("access", s, D, {"control": "$scfiterlimit 1500"}), [])

    def test_tm_pkill_jobex_nao_conta(self):
        s = S_OK + "trap 'pkill -TERM -u $USER -x jobex' TERM\n"
        self.assertEqual(checar("access", s, D, {}), [])
        s = S_OK.replace("mpirun -np 48 vasp_std", "jobex -ri -c 200") + "pkill -x jobex\n"
        self.assertIn("TURBOMOLE", regras(checar("access", s, D, {})))

    def test_pasta_legada_sh_bohr(self):
        d = "~/work_turbomole/azobenzeno/sh_bohr/trans425/_run_01"
        self.assertEqual(checar("access", S_OK, d, {}), [])

    def test_pasta_fora_do_padrao(self):
        self.assertIn("PASTA", regras(checar("access", S_OK, "~/scratch/teste", {})))

    def test_pasta_vasp_sem_enmax_reprova(self):
        self.assertIn("PASTA", regras(checar("access", S_OK, "~/work_vasp/nacoo2/relax_pbe_x", {})))

    def test_pasta_ok_com_sufixo_OK(self):
        self.assertEqual(checar("coaraci", S_OK, D + "_OK", {}), [])

    def test_pasta_legada_dispensa(self):
        self.assertEqual(checar("coaraci", S_OK, "~/work_crystal/2x2-lote", {}, legado=True), [])


if __name__ == "__main__":
    unittest.main()
