import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import registro  # noqa: E402

J = {"jobid": "4242", "cluster": "coaraci", "projeto": "nacoo2", "codigo": "vasp",
     "etapa": "stress-k", "dir": "~/work_vasp/nacoo2/paw_pbe_2xENMAX_stress",
     "saida": "saida.out", "vigiar": "material_novo", "estado": "rodando",
     "submetido": "2026-12-15T09:00:00", "atualizado": "2026-12-15T09:00:00"}

P = {"projeto": "nacoo2", "codigo": "vasp", "cluster": "coaraci", "vigiar": "material_novo",
     "etapa_atual": "stress-k",
     "etapas": [
         {"id": "stress-k", "descricao": "convergência k ISIF=3", "dir": "x",
          "criterio_ok": [{"arquivo": "OUTCAR", "contem": "reached required accuracy"}],
          "proxima": "escolha-malha", "decisao_usuario": False, "o_que_levanta": "malha k"},
         {"id": "escolha-malha", "descricao": "usuário escolhe", "dir": "x", "criterio_ok": [],
          "proxima": None, "decisao_usuario": True, "o_que_levanta": "-"}]}

MD = """# Onde cada coisa está rodando

## Máquinas
|Nome|Notas|
|---|---|
| `access` | home `/home/rramos` |

## Rodando / na fila
| Máq. | Job(s) | Projeto | O quê | Dir | Ao terminar |
|---|---|---|---|---|---|
| velho | `1` | x | y | z | w |

## Concluídos recentes
- algo
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = os.path.join(self.tmp, "jobs.json")

    def tearDown(self):
        shutil.rmtree(self.tmp)


class TestJobs(Base):
    def test_salvar_e_carregar_ida_e_volta(self):
        registro.salvar_jobs([J], self.p)
        self.assertEqual(registro.carregar_jobs(self.p), [J])

    def test_carregar_inexistente_vazio(self):
        self.assertEqual(registro.carregar_jobs(self.p), [])

    def test_salvar_atomico_sem_tmp_sobrando(self):
        registro.salvar_jobs([J], self.p)
        self.assertEqual(os.listdir(self.tmp), ["jobs.json"])

    def test_validar_ok(self):
        self.assertEqual(registro.validar_job(J), [])

    def test_validar_rejeita_vigiar_invalido(self):
        self.assertTrue(registro.validar_job(dict(J, vigiar="sim")))

    def test_validar_rejeita_cluster_e_estado(self):
        self.assertTrue(registro.validar_job(dict(J, cluster="marte")))
        self.assertTrue(registro.validar_job(dict(J, estado="feito")))

    def test_salvar_recusa_job_invalido(self):
        with self.assertRaises(ValueError):
            registro.salvar_jobs([dict(J, vigiar="sim")], self.p)


class TestPlano(Base):
    def test_plano_valido(self):
        self.assertEqual(registro.validar_plano(P), [])

    def test_plano_proxima_inexistente(self):
        q = dict(P, etapas=[dict(P["etapas"][0], proxima="nada"), P["etapas"][1]])
        self.assertIn("proxima", " ".join(registro.validar_plano(q)))

    def test_plano_ids_repetidos_e_etapa_atual(self):
        q = dict(P, etapas=[P["etapas"][0], P["etapas"][0]], etapa_atual="zzz")
        erros = " ".join(registro.validar_plano(q))
        self.assertIn("repetid", erros)
        self.assertIn("etapa_atual", erros)

    def test_salvar_carregar_plano(self):
        registro.salvar_plano(P, raiz=self.tmp)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "02_Memory", "vasp", "_plano",
                                                    "nacoo2.json")))
        self.assertEqual(registro.carregar_plano("vasp", "nacoo2", raiz=self.tmp), P)


class TestRender(Base):
    def test_render_tem_job(self):
        txt = registro.render_running([J])
        self.assertIn("4242", txt)
        self.assertIn("[[nacoo2]]", txt)
        self.assertTrue(txt.startswith("| Máq."))

    def test_render_omite_terminados(self):
        self.assertNotIn("4242", registro.render_running([dict(J, estado="fim")]))

    def test_render_preserva_outras_secoes(self):
        md = os.path.join(self.tmp, "running_jobs.md")
        with open(md, "w") as fh:
            fh.write(MD)
        registro.atualizar_running_md([J, dict(J, jobid="1", estado="fim")], md)
        with open(md) as fh:
            novo = fh.read()
        antes, depois = MD.split("## Rodando / na fila")
        self.assertTrue(novo.startswith(antes))
        self.assertIn("## Concluídos recentes\n- algo\n", novo)
        self.assertIn("4242", novo)
        self.assertNotIn("| velho |", novo)


class TestGuarda(Base):
    def test_render_recusa_apagar_linha_de_job_fora_do_registro(self):
        md = os.path.join(self.tmp, "running_jobs.md")
        with open(md, "w") as fh:
            fh.write(MD.replace("| velho | `1` |", "| harpia | `1355` (par48a) |"))
        with self.assertRaises(ValueError) as cm:
            registro.atualizar_running_md([J], md)
        self.assertIn("1355", str(cm.exception))
        with open(md) as fh:
            self.assertIn("`1355`", fh.read())

    def test_render_aceita_quando_job_antigo_esta_no_registro(self):
        md = os.path.join(self.tmp, "running_jobs.md")
        with open(md, "w") as fh:
            fh.write(MD.replace("| velho | `1` |", "| harpia | `1355` (par48a) |"))
        registro.atualizar_running_md([J, dict(J, jobid="1355", estado="fim")], md)
        with open(md) as fh:
            self.assertNotIn("`1355`", fh.read())


if __name__ == "__main__":
    unittest.main()
