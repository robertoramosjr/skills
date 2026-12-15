"""Testes dos achados menores M1–M12 da revisão final (2026-12-15)."""
import json
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))

import clusters  # noqa: E402
import lider  # noqa: E402
import orq  # noqa: E402
import registro  # noqa: E402
import remote_check  # noqa: E402
import test_monitor as tm  # noqa: E402
import test_orq as to  # noqa: E402
import test_lider as tl  # noqa: E402


def _md(tmp, corpo):
    p = os.path.join(tmp, "running_jobs.md")
    with open(p, "w") as fh:
        fh.write("# Jobs\n\n## Rodando / na fila\n" + corpo + "\n## Outra\nfica\n")
    return p


class TestM1Guarda(to.Base):
    J = dict(to.J, cluster="harpia", jobid="1355")

    def test_segundo_id_da_linha_tambem_e_conferido(self):
        p = _md(self.tmp, "| Máq. | Job(s) |\n|---|---|\n| harpia | `1355`, `1424` | x |\n")
        with self.assertRaises(ValueError) as cm:
            registro.atualizar_running_md([self.J], p)
        self.assertIn("1424", str(cm.exception))

    def test_faixa_de_ids_e_expandida(self):
        p = _md(self.tmp, "| Máq. | Job(s) |\n|---|---|\n| picasso | `3934787–790` | x |\n")
        jobs = [dict(self.J, jobid=str(i)) for i in (3934787, 3934788, 3934789)]
        with self.assertRaises(ValueError) as cm:
            registro.atualizar_running_md(jobs, p)
        self.assertIn("3934790", str(cm.exception))

    def test_texto_fora_da_tabela_na_secao_e_preservado(self):
        p = _md(self.tmp, "| Máq. | Job(s) |\n|---|---|\n| harpia | `1355` | x |\n\n"
                          "Nota do usuário: não mexer.\n")
        registro.atualizar_running_md([self.J], p)
        txt = open(p).read()
        self.assertIn("Nota do usuário: não mexer.", txt)
        self.assertIn("## Outra\nfica", txt)
        self.assertFalse(os.path.exists(p + ".tmp"))


class TestM2Sincronizar(to.Base):
    def test_sem_add_A_geral_e_arquivos_explicitos(self):
        self.cfg["git"] = True
        r = to.RunnerFake({"diff --cached --quiet": (1, "")})
        os.makedirs(os.path.join(self.tmp, "02_Memory", "vasp"))
        open(os.path.join(self.tmp, "02_Memory", "vasp", "bazrs3.md"), "w").close()
        rc = self.main(["sincronizar", "msg", "02_Memory/vasp/bazrs3.md"], r)
        self.assertEqual(rc, 0)
        add = " ".join(c for c in r.chamadas if " add " in c)
        self.assertIn("02_Memory/vasp/bazrs3.md", add)
        self.assertNotIn(" 02_Memory ", add + " ")       # nunca a pasta inteira
        self.assertIn("02_Memory/*/_plano", add)

    def test_arquivo_fora_do_cofre_recusado(self):
        self.cfg["git"] = True
        r = to.RunnerFake()
        self.assertEqual(self.main(["sincronizar", "msg", "../fora.md"], r), 2)
        self.assertFalse(r.chamou("commit"))


class TestM3Fechar(to.Base):
    def test_fecha_desconhecido(self):
        registro.salvar_jobs([dict(to.J, estado="desconhecido")], self.cfg["jobs"])
        self.assertEqual(self.main(["fechar", "bohr", "4242", "fim", "--motivo", "ok por texto"],
                                   to.RunnerFake()), 0)
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "fim")

    def test_nao_fecha_rodando(self):
        registro.salvar_jobs([to.J], self.cfg["jobs"])
        self.assertEqual(self.main(["fechar", "bohr", "4242", "fim"], to.RunnerFake()), 2)
        self.assertEqual(registro.carregar_jobs(self.cfg["jobs"])[0]["estado"], "rodando")


class TestM4RemoteCheck(unittest.TestCase):
    def test_dir_inexistente_vira_erro(self):
        r = remote_check.saude("vasp", "/nao/existe/xyz", "x.out")
        self.assertEqual(r["nivel"], "erro")
        self.assertIn("DIR_INEXISTENTE", " ".join(r["motivos"]))

    def test_contem_varre_o_arquivo_inteiro_em_blocos(self):
        import tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "a.out"), "w") as fh:
            fh.write("abnormally terminated\n" + "x" * 5000 + "\nfim normal\n")
        r = remote_check.criterio(d, [{"arquivo": "a.out", "nao_contem": "abnormally"}],
                                  bloco=64)
        self.assertFalse(r["ok"])
        r = remote_check.criterio(d, [{"arquivo": "a.out", "contem": "terminated"}], bloco=7)
        self.assertTrue(r["ok"])


class TestM4Monitor(tm.Base):
    def test_erro_de_saude_2x_vira_evento(self):
        registro.salvar_jobs([dict(tm.J, vigiar="material_novo")], self.cfg["jobs"])
        r = tm.R({"sacct": (0, "4242|RUNNING|0:0\n"),
                  "remote_check.py saude": (0, '{"nivel": "erro", "motivos": ["DIR_INEXISTENTE"]}')})
        self.assertEqual(self.tick(tm.T, r), [])
        ev = self.tick(tm.T + 1200, r)
        self.assertEqual([e["tipo"] for e in ev], ["saude"])
        self.assertTrue(ev[0]["id"].split(":")[3].startswith("erro"))


class TestM5Criterio(unittest.TestCase):
    def test_lista_vazia_nao_e_ok(self):
        self.assertFalse(remote_check.criterio("/tmp", [])["ok"])

    def test_plano_etapa_automatica_sem_criterio_invalida(self):
        p = {"projeto": "x", "codigo": "vasp", "cluster": "harpia", "vigiar": None,
             "etapa_atual": "a", "etapas": [
                 {"id": "a", "descricao": "", "dir": "d", "criterio_ok": [], "proxima": None,
                  "decisao_usuario": False, "o_que_levanta": "-"}]}
        self.assertTrue(any("criterio" in e for e in registro.validar_plano(p)))
        p["etapas"][0]["decisao_usuario"] = True
        self.assertEqual(registro.validar_plano(p), [])


class TestM6Orcamento(tm.Base):
    def test_orcamento_estourado_adia_clusters(self):
        registro.salvar_jobs([tm.J], self.cfg["jobs"])
        self.cfg["orcamento_s"] = 0
        r = tm.R({"sacct": (0, "4242|COMPLETED|0:0\n")})
        self.assertEqual(self.tick(tm.T, r), [])
        self.assertFalse(any("sacct" in c for c in r.chamadas))
        with open(os.path.join(self.cfg["estado"], "ultimo_tick.json")) as fh:
            self.assertEqual(json.load(fh)["clusters"]["harpia"], "adiado")


class TestM7Sincroniza(to.Base):
    def test_novo_sincroniza(self):
        self.cfg["git"] = True
        r = to.RunnerFake()
        self.assertEqual(self.main(["novo", "vasp", "bazrs3", "harpia"], r), 0)
        self.assertTrue(r.chamou("pull --rebase"))


class TestM8Put(to.Base):
    def test_put_recusa_config_e_ssh(self):
        for local in ("~/.config/orquestrador/env", "~/.ssh/id_ed25519"):
            rc = self.main(["put", "harpia", os.path.expanduser(local),
                            "~/work_vasp/x/a/INCAR"], to.RunnerFake())
            self.assertEqual(rc, 2, local)

    def test_put_recusa_pasta_com_job_ativo(self):
        registro.salvar_jobs([dict(to.J, cluster="harpia", dir="~/work_vasp/x/a")],
                             self.cfg["jobs"])
        local = os.path.join(self.tmp, "INCAR")
        open(local, "w").close()
        self.assertEqual(self.main(["put", "harpia", local, "~/work_vasp/x/a/INCAR"],
                                   to.RunnerFake()), 2)

    def test_put_do_cofre_ok(self):
        local = os.path.join(self.tmp, "INCAR")
        open(local, "w").close()
        self.assertEqual(self.main(["put", "harpia", local, "~/work_vasp/x/b/INCAR"],
                                   to.RunnerFake()), 0)


class TestM9Estados(unittest.TestCase):
    def test_estados_de_requeue_e_pausa(self):
        d = clusters.parse_sacct("1|REQUEUE_HOLD|0:0\n2|STOPPED|0:0\n3|PREEMPTED|0:0\n"
                                 "4|RESV_DEL_HOLD|0:0\n")
        self.assertEqual(d, {"1": "fila", "2": "rodando", "3": "desconhecido", "4": "fila"})


class TestM10Lider(unittest.TestCase):
    def test_pc_nao_toma_concessao_vencida_com_access_ocupada(self):
        vencida = {"hub": "access", "ate": tl.SEG_10 - 60}
        self.assertFalse(lider.decidir("pc", tl.SEG_10, vencida, True))
        self.assertTrue(lider.decidir("pc", tl.SEG_10, vencida, False))


if __name__ == "__main__":
    unittest.main()


class TestStatusGuardaSemTraceback(to.Base):
    def test_status_render_com_orfao_rc1_e_mensagem(self):
        os.makedirs(os.path.join(self.tmp, "00_State"))
        p = os.path.join(self.tmp, "00_State", "running_jobs.md")
        with open(p, "w") as fh:
            fh.write("## Rodando / na fila\n| M | J |\n|---|---|\n| bohr | `999999` |\n")
        registro.salvar_jobs([to.J], self.cfg["jobs"])
        self.assertEqual(self.main(["status", "--render"], to.RunnerFake()), 1)
        self.assertIn("999999", self.saida)


class TestRenderCompacto(unittest.TestCase):
    def test_vinte_jobs_cabem_no_teto_e_todos_os_ids_aparecem(self):
        base = dict(to.J, cluster="picasso", projeto="bazrs3", codigo="vasp",
                    o_que="AIMD Ca+V_S 1200 K, 1500 passos, muitos detalhes extras aqui",
                    ao_terminar="`GEOMETRY OPTIMIZATION COMPLETED` nos quatro diretórios",
                    dir="/mnt/fscratch/users/uv120_res/resh001242/mig/work_vasp/BaZrS3/"
                        "paw_pbe_1.125xENMAX_Etot/DEFECT_MODELS/aimd_1200K_CaVS_v2")
        jobs = [dict(base, jobid=str(4000000 + i), projeto="p%d" % (i % 6),
                     cluster=("picasso", "bohr", "harpia")[i % 3]) for i in range(20)]
        txt = registro.render_running(jobs)
        self.assertLess(len(txt.encode("utf-8")), 3200)
        for j in jobs:
            self.assertIn(j["jobid"], txt)
        self.assertIn("…/DEFECT_MODELS/aimd_1200K_CaVS_v2", txt)


class TestLegendaNaoDuplica(to.Base):
    def test_render_duas_vezes_uma_legenda(self):
        p = _md(self.tmp, "")
        registro.atualizar_running_md([to.J], p)
        registro.atualizar_running_md([to.J], p)
        self.assertEqual(open(p).read().count("<!-- F fila"), 1)


class TestDoctorSocketOrq(to.Base):
    def test_doctor_checa_tmux_e_nao_exige_orq_rc(self):
        r = to.RunnerFake()
        self.main(["doctor"], r)
        self.assertTrue(r.chamou("tmux -V"))
        self.assertFalse(r.chamou("has-session -t orq-rc"))


class TestShMutacaoDeFila(to.Base):
    def test_recusa_comandos_que_mexem_no_escalonador(self):
        for c in ("scontrol release 4009171", "scontrol hold 1", "scontrol update JobId=1 X=y",
                  "scontrol requeue 1", "qalter -l walltime=1 1", "qrls 1", "qhold 1",
                  "qrerun 1", "srun -n1 hostname", "salloc -N1", "cd x && sbatch j.sh"):
            self.assertEqual(self.main(["sh", "picasso", c], to.RunnerFake()), 2, c)

    def test_scontrol_show_permitido(self):
        self.assertEqual(self.main(["sh", "picasso", "scontrol show job 4009171"],
                                   to.RunnerFake()), 0)


class TestPullSkillsDiario(tm.Base):
    def test_monitor_atualiza_skills_do_cluster_1x_por_dia(self):
        registro.salvar_jobs([tm.J], self.cfg["jobs"])
        r = tm.R({"sacct": (0, "4242|RUNNING|0:0\n")})
        self.tick(tm.T, r)
        self.tick(tm.T + 1200, r)
        n = sum("skills" in c and "pull" in c and "@harpia" in c for c in r.chamadas)
        self.assertEqual(n, 1)
        self.tick(tm.T + 25 * 3600, r)
        n = sum("skills" in c and "pull" in c and "@harpia" in c for c in r.chamadas)
        self.assertEqual(n, 2)


class TestMontar(to.Base):
    def test_enfileira_lista_e_consome(self):
        r = to.RunnerFake()
        self.assertEqual(self.main(["montar", "bazrs3", "vasp", "refazer AIMD pristino",
                                    "--cancelar", "picasso:4003113"], r), 0)
        self.main(["montar", "--pendentes"], r)
        t = json.loads(self.saida.strip().splitlines()[0])
        self.assertEqual((t["projeto"], t["cancelar"]), ("bazrs3", "picasso:4003113"))
        self.assertEqual(self.main(["montar", "--consumir", t["id"]], r), 0)
        self.main(["montar", "--pendentes"], r)
        self.assertEqual(self.saida.strip(), "")

    def test_cancelar_mal_formado_recusado(self):
        self.assertEqual(self.main(["montar", "x", "vasp", "t", "--cancelar", "4003113"],
                                   to.RunnerFake()), 2)

    def test_sincronizar_leva_a_fila_de_montagem(self):
        self.cfg["git"] = True
        r = to.RunnerFake({"diff --cached --quiet": (1, "")})
        self.main(["sincronizar", "m"], r)
        self.assertTrue(r.chamou("00_State/orq_montagem.jsonl"))
