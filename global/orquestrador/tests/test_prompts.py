"""Trava o essencial da classificação de avisos e do debug autônomo nos prompts (design 2026-12-15)."""
import os
import unittest

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts")


def ler(n):
    with open(os.path.join(P, n)) as fh:
        return fh.read()


def linha(txt, ini):
    for ln in txt.splitlines():
        if ln.lstrip(" -").startswith(ini):
            return ln
    raise AssertionError("linha %r não achada" % ini)


class TestPrompts(unittest.TestCase):
    def test_comum_limite_debug(self):
        c = ler("comum.md")
        self.assertIn("1,5×", c)
        self.assertIn("mesmo nível de teoria", c)
        aj = linha(c, "**Ajuste no plano** =")
        for k in ("funcional", "malha k"):
            self.assertIn(k, aj)
        self.assertNotIn("cluster", aj)
        self.assertIn("cluster", linha(c, "**Não é ajuste**"))

    def test_comum_lista_urgente(self):
        c = ler("comum.md")
        self.assertIn("inacessivel", c)
        self.assertIn("relatório pronto", c)
        self.assertNotIn("Urgente só para: decisão do usuário, cancelamento", c)

    def test_evento_separa_plano_encerrado(self):
        e = ler("evento.md")
        self.assertIn("--tipo paper", linha(e, "ok e não há próxima"))
        self.assertIn("--urgente", linha(e, "ok e a próxima tem `decisao_usuario`"))
        self.assertNotIn("--urgente", linha(e, "ok e não há próxima"))

    def test_evento_inacessivel_sempre_urgente(self):
        ln = linha(ler("evento.md"), "**inacessivel**")
        self.assertIn("--urgente", ln)
        self.assertNotIn("2º evento", ln)

    def test_evento_saude_erro_debug(self):
        self.assertIn("--tipo debug", linha(ler("evento.md"), "**saude erro**"))

    def test_relatorio_secoes(self):
        r = ler("relatorio.md")
        for k in ("## Debug (estudo)", "## Pronto para escrita do paper",
                  "notificar.py avisos --horas 24", "--urgente --tipo relatorio"):
            self.assertIn(k, r)

    def test_montagem_submetida_tipo(self):
        m = ler("montagem.md")
        self.assertIn("--tipo submetida", m)
        self.assertIn("--tipo debug", m)

    def test_ronda_tipos(self):
        r = ler("ronda.md")
        self.assertIn("--urgente --tipo problema", linha(r, "1. `orq doctor`"))
        self.assertIn("--tipo rotina", linha(r, "5. Avise"))

    def test_nenhum_prompt_muda_regra_dura(self):
        for n in os.listdir(P):
            t = ler(n)
            self.assertNotIn("--partition", t, n)
            self.assertNotIn("cpus-per-task", t, n)


if __name__ == "__main__":
    unittest.main()
