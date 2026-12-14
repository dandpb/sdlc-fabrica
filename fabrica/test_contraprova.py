"""Exercita o protocolo de contraprova na CLI com verificadores reais e arquivos temporários."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import fluxo
else:
    import fluxo


VERIFICADOR = """import os
from pathlib import Path
import sys
from produto import somar

modo = sys.argv[1]
variante = os.environ["FABRICA_CONTRAPROVA"] == "1"
total = (2 * 3) if variante else somar(2, 3)
print(total)
if modo == "original-errado" and not variante:
    raise SystemExit("Original inválido")
if variante and modo == "ambiente":
    raise SystemExit("Dados indisponíveis")
if variante and modo == "codigo-errado":
    print("Esperava 5, recebi 6", file=sys.stderr)
    raise SystemExit(2)
if variante and modo == "altera":
    Path("produto.py").write_text("def somar(a, b): return a * b")
if type(total) is not int:
    raise SystemExit("Esperava inteiro")
if modo != "tipo" and total != 5:
    raise SystemExit(f"Esperava 5, recebi {total}")
"""


class ContraprovaTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.alvo = self.raiz / "projeto"
        self.alvo.mkdir()
        self.execucao = self.raiz / "fabrica" / "execucoes" / "soma"
        self.cli("iniciar", "--alvo", "projeto", "--pedido", "Somar dois números")
        (self.execucao / "spec.md").write_text("- [AC-1] [crítico] Somar 2 e 3 resulta em 5.\n", encoding="utf-8")
        (self.execucao / "plan.md").write_text("- Conferir soma e multiplicação.\n", encoding="utf-8")
        (self.alvo / "produto.py").write_text("def somar(a, b): return a + b\n", encoding="utf-8")
        (self.alvo / "verificar.py").write_text(VERIFICADOR, encoding="utf-8")
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", "produto.py", "verificar.py")

    def cli(self, acao, *args, esperado=0):
        argv = ["fluxo.py", "--raiz", str(self.raiz), acao, "soma", *args]
        saida = StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(saida), redirect_stderr(saida):
            retorno = fluxo.main()
        self.assertEqual(retorno, esperado, saida.getvalue())
        return saida.getvalue()

    def checar(self, modo, esperado):
        self.cli("checar", "--contraprova", "Esperava 5, recebi 6", "AC-1", "--",
                 sys.executable, "-B", "-X", "utf8", "verificar.py", modo, esperado=esperado)
        evento = json.loads(self.cli("status", "--json"))["eventos"][-1]
        self.recibo = self.execucao / evento["evidencia_arquivo"]
        return json.loads(self.recibo.read_text(encoding="utf-8"))

    def aprovar(self, esperado=0):
        return self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Soma conferida", esperado=esperado)

    def entregar(self, esperado=0):
        return self.cli("entregar", "--referencia", "produto.py", "--prova", "2 + 3 = 5", esperado=esperado)

    def test_tipo_nao_detecta_mutacao_valor_detecta_e_permite_entrega(self):
        guia = json.loads(self.cli("orientar", "--json"))
        self.assertIn("--contraprova", guia["proximo_passo"])
        erro = self.cli("checar", "AC-1", "--", sys.executable, "-c", "pass", esperado=2)
        self.assertIn("--contraprova", erro)
        fraco = self.checar("tipo", 1)
        self.assertEqual(fraco["codigo_original"], 0)
        self.assertEqual(fraco["contraprova"]["codigo"], 0)
        self.assertFalse(fraco["contraprova"]["confirmada"])
        self.assertIn("AC-1", self.aprovar(esperado=1))
        forte = self.checar("valor", 0)
        self.assertEqual(forte["stdout_trecho"].strip(), "5")
        self.assertEqual(forte["contraprova"]["stdout_trecho"].strip(), "6")
        self.assertEqual(forte["contraprova"]["codigo"], 1)
        self.assertTrue(forte["contraprova"]["confirmada"])
        self.aprovar()
        self.cli("visao-pr")
        self.assertIn("Contraprova confirmada", (self.execucao / "pr-review.md").read_text(encoding="utf-8"))
        self.cli("prontidao")
        self.entregar()

    def test_nova_falha_revoga_aprovacao_e_erro_alheio_nao_conta(self):
        self.checar("valor", 0)
        self.aprovar()
        for modo, codigo in (("ambiente", 1), ("codigo-errado", 2)):
            with self.subTest(modo=modo):
                recibo = self.checar(modo, 1)
                self.assertEqual(recibo["contraprova"]["codigo"], codigo)
                self.assertFalse(recibo["contraprova"]["confirmada"])
                self.entregar(esperado=2)
                self.aprovar(esperado=1)
        original = self.checar("original-errado", 1)
        self.assertIn("Original inválido", original["stderr_trecho"])
        self.assertNotIn("contraprova", original)

    def test_adulterar_contraprova_bloqueia_prontidao_e_entrega(self):
        dados = self.checar("valor", 0)
        self.aprovar()
        dados["contraprova"]["codigo"] = 0
        self.recibo.write_text(json.dumps(dados), encoding="utf-8")
        self.assertIn("divergente", self.cli("prontidao", esperado=2))
        self.assertIn("divergente", self.entregar(esperado=2))

    def test_nova_versao_nao_herda_contraprova(self):
        self.checar("valor", 0)
        self.aprovar()
        (self.alvo / "produto.py").write_text("def somar(a, b): return b + a\n", encoding="utf-8")
        self.cli("candidatar", "produto.py", "verificar.py")
        self.cli("visao-pr")
        visao = (self.execucao / "pr-review.md").read_text(encoding="utf-8")
        self.assertNotIn("Contraprova confirmada", visao)
        self.assertIn("DESATUALIZADO", visao)
        self.aprovar(esperado=1)

    def test_variante_que_altera_o_candidato_perde_validade(self):
        recibo = self.checar("altera", 1)
        self.assertEqual(recibo["codigo"], 125)
        self.assertFalse(recibo["contraprova"]["confirmada"])
        self.assertIn("candidato mudou", self.aprovar(esperado=2))


if __name__ == "__main__":
    unittest.main()
