import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import monitor  # noqa: E402
import orq  # noqa: E402
import registro  # noqa: E402

T = 1_800_000_000.0
J = {"jobid": "4242", "cluster": "harpia", "projeto": "luminol", "codigo": "turbomole",
     "etapa": "opt", "dir": "~/work_turbomole/luminol/opt_def2-TZVP_m06-2x", "saida": "",
     "vigiar": None, "estado": "rodando", "submetido": "2026-12-15T09:00:00",
     "atualizado": "2026-12-15T09:00:00"}


class R:
    """Runner: chave contida no comando remoto → (rc, saida). rc 255 = inacessível."""

    def __init__(self, respostas=None, inacessivel=()):
        self.respostas = respostas or {}
        self.inacessivel = inacessivel
        self.chamadas = []

    def __call__(self, argv, **kw):
        txt = " ".join(argv)
        self.chamadas.append(txt)
        for c in self.inacessivel:
            if "@%s" % c in txt:
                return subprocess.CompletedProcess(argv, 255, "", "")
        for chave, (rc, out) in self.respostas.items():
            if chave in txt:
                return subprocess.CompletedProcess(argv, rc, out, "")
        return subprocess.CompletedProcess(argv, 0, "", "")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = {"jobs": os.path.join(self.tmp, "jobs.json"), "cofre": self.tmp,
                    "estado": os.path.join(self.tmp, "state"), "dry": False}
        os.makedirs(self.cfg["estado"])
        self.disparos = 0

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def disparar(self):
        self.disparos += 1

    def tick(self, agora, runner):
        return monitor.tick(agora, runner, self.disparar, self.cfg)

    def linhas(self):
        p = orq.eventos_path(self.cfg)
        return [json.loads(l) for l in open(p)] if os.path.exists(p) else []

    @contextmanager
    def flock_tomado(self, nome):
        with open(os.path.join(self.cfg["estado"], nome), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


class TestDisparar(unittest.TestCase):
    def test_pc_usa_systemd(self):
        chamadas = []
        monitor._disparar("pc", runner=lambda argv, **kw: chamadas.append(argv))
        self.assertEqual(chamadas[0][:4], ["systemctl", "--user", "start", "--no-block"])

    def test_access_destaca_run_claude(self):
        chamadas = []
        monitor._disparar("access", popen=lambda argv, **kw: chamadas.append((argv, kw)))
        argv, kw = chamadas[0]
        self.assertEqual(argv[0], "setsid")
        self.assertTrue(argv[-2].endswith("run_claude.sh") and argv[-1] == "evento")
        self.assertTrue(kw.get("start_new_session"))


class TestTick(Base):
    def test_inacessivel_nao_vira_fim(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        ev = self.tick(T, R(inacessivel=("harpia",)))
        self.assertEqual({e["tipo"] for e in ev}, {"inacessivel"})
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "rodando")
        with open(os.path.join(self.cfg["estado"], "ultimo_tick.json")) as fh:
            self.assertEqual(json.load(fh)["clusters"]["harpia"], "inacessivel")

    def test_inacessivel_1x_por_6h(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        self.tick(T, R(inacessivel=("harpia",)))
        self.assertEqual(self.tick(T + 3600, R(inacessivel=("harpia",))), [])
        self.assertEqual(len(self.tick(T + 6 * 3600 + 1, R(inacessivel=("harpia",)))), 1)

    def test_sumido_vira_desconhecido(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        ev = self.tick(T, R({"sacct": (0, ""), "squeue": (0, "")}))
        self.assertEqual([e["tipo"] for e in ev], ["desconhecido"])
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "desconhecido")

    def test_fim_dispara_uma_vez(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|COMPLETED|0:0\n")})
        self.tick(T, r)
        self.tick(T + 1200, r)
        self.assertEqual(len(self.linhas()), 1)
        self.assertEqual(self.linhas()[0]["tipo"], "fim")   # evento não duplica (disparo repete: I8)

    def test_cancelado_fora_do_orq_vira_falha(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        ev = self.tick(T, R({"sacct": (0, "4242|CANCELLED by 1|0:0\n")}))
        self.assertEqual(ev[0]["tipo"], "falha")

    def test_sem_mudanca_sem_evento(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        self.assertEqual(self.tick(T, R({"sacct": (0, "4242|RUNNING|0:0\n")})), [])
        self.assertEqual(self.disparos, 0)

    def test_ruim_imediato_suspeito_2x(self):
        registro.salvar_jobs([dict(J, vigiar="material_novo")], self.cfg["jobs"])
        ruim = R({"sacct": (0, "4242|RUNNING|0:0\n"),
                  "remote_check.py saude": (0, '{"nivel": "ruim", "motivos": ["PARADO"]}')})
        ev = self.tick(T, ruim)
        self.assertEqual([e["tipo"] for e in ev], ["saude"])

        shutil.rmtree(self.cfg["estado"])
        os.makedirs(self.cfg["estado"])
        susp = R({"sacct": (0, "4242|RUNNING|0:0\n"),
                  "remote_check.py saude": (0, '{"nivel": "suspeito", "motivos": ["x"]}')})
        self.assertEqual(self.tick(T, susp), [])
        self.assertEqual([e["tipo"] for e in self.tick(T + 1200, susp)], ["saude"])

    def test_nao_vigiado_sem_checagem_de_saude(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|RUNNING|0:0\n")})
        self.tick(T, r)
        self.assertFalse(any("remote_check" in c for c in r.chamadas))

    def test_coaraci_passa_nos_para_cpu(self):
        j = dict(J, cluster="coaraci", vigiar="metodo_novo", codigo="vasp",
                 rodando_desde=T - 3600)
        registro.salvar_jobs([j], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|RUNNING|0:0\n"), "squeue": (0, "cn042|par48-x\n"),
               "remote_check.py saude": (0, '{"nivel": "ok", "motivos": []}')})
        self.tick(T, r)
        chk = [c for c in r.chamadas if "remote_check.py saude" in c][0]
        self.assertIn("--nos cn042", chk)
        self.assertIn("--cpu-min 3600", chk)

    def test_mudanca_sincroniza_cofre(self):
        self.cfg["git"] = True
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|COMPLETED|0:0\n"), "diff --cached --quiet": (1, "")})
        self.tick(T, r)
        self.assertTrue(any(c.startswith("git -C %s pull" % self.tmp) for c in r.chamadas))
        self.assertTrue(any(c.startswith("git -C %s commit" % self.tmp) for c in r.chamadas))

    def test_sem_mudanca_nao_commita(self):
        self.cfg["git"] = True
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|RUNNING|0:0\n")})
        self.tick(T, r)
        self.assertFalse(any(" commit" in c for c in r.chamadas))

    def test_evento_fica_no_cofre_e_nao_reemite_apos_consumo(self):
        registro.salvar_jobs([dict(J, vigiar="material_novo")], self.cfg["jobs"])
        ruim = R({"sacct": (0, "4242|RUNNING|0:0\n"),
                  "remote_check.py saude": (0, '{"nivel": "ruim", "motivos": ["PARADO"]}')})
        ev = self.tick(T, ruim)
        self.assertTrue(orq.eventos_path(self.cfg).startswith(self.cfg["cofre"]))
        orq.main(["eventos", "--consumir", ev[0]["id"]], runner=ruim, cfg=self.cfg)
        self.assertEqual(self.tick(T + 1200, ruim), [])   # mesmo id já visto neste hub
        self.assertEqual(self.linhas(), [])

    def test_saude_reemite_em_outro_bloco_de_6h(self):
        registro.salvar_jobs([dict(J, vigiar="material_novo")], self.cfg["jobs"])
        ruim = R({"sacct": (0, "4242|RUNNING|0:0\n"),
                  "remote_check.py saude": (0, '{"nivel": "ruim", "motivos": ["PARADO"]}')})
        ev = self.tick(T, ruim)
        orq.main(["eventos", "--consumir", ev[0]["id"]], runner=ruim, cfg=self.cfg)
        self.assertEqual(self.tick(T + 1200, ruim), [])
        self.assertEqual(len(self.tick(T + 6 * 3600 + 1, ruim)), 1)

    def test_dispara_enquanto_houver_pendente(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|COMPLETED|0:0\n")})
        self.tick(T, r)
        self.tick(T + 1200, r)          # nada novo, mas o evento segue pendente
        self.assertEqual(self.disparos, 2)

    def test_trava_eventos_ocupada_nao_salva_estado(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        self.cfg["trava_s"] = 0
        with self.flock_tomado("lock.eventos"):
            self.assertEqual(self.tick(T, R({"sacct": (0, "4242|COMPLETED|0:0\n")})), [])
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "rodando")

    def test_fim_com_criterio_falso_vira_falha(self):
        registro.salvar_plano({"projeto": "luminol", "codigo": "turbomole", "cluster": "harpia",
                               "vigiar": None, "etapa_atual": "opt", "etapas": [
                                   {"id": "opt", "descricao": "x", "dir": "d",
                                    "criterio_ok": [{"arquivo": "job.last",
                                                     "nao_contem": "abnormally"}],
                                    "proxima": None, "decisao_usuario": False,
                                    "o_que_levanta": "-"}]}, raiz=self.cfg["cofre"])
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|COMPLETED|0:0\n"),
               "remote_check.py criterio": (0, '{"ok": false, "faltando": ["job.last contém x"]}')})
        ev = self.tick(T, r)
        self.assertEqual(ev[0]["tipo"], "falha")
        self.assertIn("criterio", ev[0]["detalhe"])

    def test_dir_com_espaco_vai_citado_na_saude(self):
        registro.salvar_jobs([dict(J, vigiar="material_novo", codigo="vasp",
                                   dir="~/work_vasp/a b")], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|RUNNING|0:0\n"),
               "remote_check.py saude": (0, '{"nivel": "ok", "motivos": []}')})
        self.tick(T, r)
        chk = [c for c in r.chamadas if "remote_check.py saude" in c][0]
        self.assertIn("--dir ~/'work_vasp/a b'", chk)

    def test_lock_ocupado_pula(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R()
        with self.flock_tomado("lock.monitor"):
            self.assertEqual(self.tick(T, r), [])
        self.assertEqual(r.chamadas, [])

    def test_ronda_rodando_nao_bloqueia_monitor(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        r = R({"sacct": (0, "4242|RUNNING|0:0\n")})
        with self.flock_tomado("lock.claude"):
            self.tick(T, r)
        self.assertNotEqual(r.chamadas, [])

    def test_nao_perde_job_adicionado_durante_tick(self):
        registro.salvar_jobs([J], self.cfg["jobs"])
        novo = dict(J, jobid="5555", estado="fila")
        cfg = self.cfg

        class R2(R):
            def __call__(self, argv, **kw):  # orq submit grava no meio da consulta
                registro.salvar_jobs(registro.carregar_jobs(cfg["jobs"]) + [novo], cfg["jobs"])
                return R.__call__(self, argv, **kw)
        self.tick(T, R2({"sacct": (0, "4242|COMPLETED|0:0\n")}))
        ids = {j["jobid"]: j["estado"] for j in registro.carregar_jobs(self.cfg["jobs"])}
        self.assertEqual(ids["4242"], "fim")
        self.assertIn("5555", ids)


if __name__ == "__main__":
    unittest.main()
