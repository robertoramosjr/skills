import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import submissoes  # noqa: E402

CAB = ("Job ID          Username Queue    Jobname    SessID NDS TSK Memory Time  S Time\n"
       "--------------- -------- -------- ---------- ------ --- --- ------ ----- - -----\n")


def qstat(n_par40, estados="R", outra=0):
    ln = "%d.bohr     roarj    %s    job%d      --    1  40    --  72:00 %s   -- \n"
    txt = CAB + "".join(ln % (100 + i, "par40", i, estados[i % len(estados)]) for i in range(n_par40))
    txt += "".join(ln % (900 + i, "par8", i, "R") for i in range(outra))
    return txt


def runner_com(txt, rc=0):
    def r(argv, **kw):
        return subprocess.CompletedProcess(argv, rc, txt, "")
    return r


A3 = {"id": "a3", "cluster": "bohr", "fila": "par40", "limite": 14, "projeto": "azo-au-bridge",
      "codigo": "cp2k", "etapa": "A3-trans-pulay", "dir": "~/work_cp2k/x", "script": "job_mol.sh",
      "saida": "trans_mol.out", "vigiar": None}
AG = dict(A3, id="ag2", projeto="ag2seo3", codigo="crystal", etapa="t2b", script="t2b.pbs")


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "00_State"))
        self.cfg = {"jobs": os.path.join(self.tmp, "jobs.json"), "cofre": self.tmp,
                    "estado": os.path.join(self.tmp, "state"), "dry": False, "git": False}
        self.avisos = []
        self.chamadas = []

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def fila(self, *itens):
        with open(submissoes.caminho(self.cfg), "w") as fh:
            json.dump({"versao": 1, "itens": [dict(i) for i in itens]}, fh)

    def lida(self):
        with open(submissoes.caminho(self.cfg)) as fh:
            return json.load(fh)["itens"]

    def roda(self, txt, respostas):
        def sub(it, runner, cfg):
            self.chamadas.append(it["id"])
            return respostas.pop(0)
        return submissoes.processar(
            self.cfg, runner_com(txt), submeter=sub,
            avisar=lambda *a: self.avisos.append(a))

    def test_contar_ignora_outra_fila_e_concluidos(self):
        txt = qstat(5, "RQHC") + qstat(0, outra=3)[len(CAB):]
        self.assertEqual(submissoes.contar("bohr", "par40", runner_com(txt)), 4)

    def test_sem_arquivo_nada_faz(self):
        self.assertEqual(self.roda(qstat(0), []), [])

    def test_cheia_nao_tenta(self):
        self.fila(A3, AG)
        self.assertEqual(self.roda(qstat(14), []), [])
        self.assertEqual(self.chamadas, [])

    def test_ordem_e_extincao(self):
        self.fila(A3, AG)
        r = self.roda(qstat(10), [(0, "AVISO\n111\n"), (0, "112\n")])
        self.assertEqual(r, [("a3", "111"), ("ag2", "112")])
        self.assertEqual(self.chamadas, ["a3", "ag2"])
        self.assertFalse(os.path.exists(submissoes.caminho(self.cfg)))

    def test_limite_de_grupo_guarda_contagem_e_mantem_ordem(self):
        self.fila(A3, AG)
        r = self.roda(qstat(13), [(1, "ERRO submit: qsub: Maximum number of jobs for group x")])
        self.assertEqual(r, [])
        self.assertEqual(self.chamadas, ["a3"])          # ag2 não fura a fila
        self.assertEqual([i.get("recusou_com") for i in self.lida()], [13, None])
        self.chamadas.clear()
        self.roda(qstat(13), [])                          # mesma contagem: nem tenta
        self.assertEqual(self.chamadas, [])
        self.roda(qstat(12), [(0, "111\n"), (1, "ERRO submit: Maximum number of jobs")])
        self.assertEqual([i["id"] for i in self.lida()], ["ag2"])

    def test_erro_duro_para_o_item_mas_nao_o_seguinte(self):
        self.fila(A3, AG)
        r = self.roda(qstat(3), [(2, "GATE REPROVOU:\nsem e-mail"), (0, "112\n")])
        self.assertEqual(r, [("ag2", "112")])
        itens = self.lida()
        self.assertEqual([i["id"] for i in itens], ["a3"])
        self.assertIn("GATE", itens[0]["erro"])
        self.assertTrue(any(a[2] for a in self.avisos if a[1] == "problema"))   # urgente
        self.chamadas.clear()
        self.roda(qstat(3), [])                           # item com erro não é retentado
        self.assertEqual(self.chamadas, [])

    def test_inacessivel_nao_conta_nem_submete(self):
        self.fila(A3)
        r = submissoes.processar(self.cfg, runner_com("", rc=255),
                                 submeter=lambda *a: self.fail("não deveria submeter"),
                                 avisar=lambda *a: None)
        self.assertEqual(r, [])
        self.assertEqual(len(self.lida()), 1)

    def test_dry_nao_mexe(self):
        self.fila(A3)
        self.cfg["dry"] = True
        self.assertEqual(self.roda(qstat(0), []), [])
        self.assertEqual(len(self.lida()), 1)

    def test_orq_submit_enfileira_no_limite_de_grupo(self):
        import argparse
        a = argparse.Namespace(cluster="bohr", projeto="p", codigo="cp2k", etapa="e1", dir="~/w/x",
                               script="j.sh", saida="o.out", vigiar=None)
        out = "qsub: Maximum number of jobs for group zacarias already in queue par40"
        self.assertEqual(submissoes.enfileirar(self.cfg, a, out, runner_com("")), "novo")
        self.assertEqual(submissoes.enfileirar(self.cfg, a, out, runner_com("")), "já estava")
        it, = self.lida()
        self.assertEqual((it["fila"], it["etapa"], it["script"]), ("par40", "e1", "j.sh"))


if __name__ == "__main__":
    unittest.main()
