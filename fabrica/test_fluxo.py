"""Avaliações determinísticas do fluxo, em projetos temporários."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).with_name("fluxo.py").resolve()


class FluxoTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.execucao = self.raiz / "fabrica" / "execucoes" / "teste"
        self.alvo = self.raiz / "projeto"
        self.alvo.mkdir()
        self.cli("iniciar", "--alvo", "projeto", "--pedido", "Entregar um resultado local")
        self.spec = self.execucao / "spec.md"
        self.candidato = self.alvo / "resultado.txt"

    def cli(self, acao, *args, esperado=0):
        comando = [sys.executable, "-X", "utf8", str(CLI), "--raiz", str(self.raiz), acao, "teste", *args]
        resultado = subprocess.run(comando, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(resultado.returncode, esperado, resultado.stdout + resultado.stderr)
        return resultado.stdout

    def preparar(self, criterios="- [AC-1] Traz o resultado esperado.\n"):
        self.spec.write_text(criterios, encoding="utf-8")
        self.cli("planejar", "--risco", "baixo")
        self.candidato.write_text("resultado", encoding="utf-8")
        self.cli("candidatar", self.candidato.name)

    def checar(self, criterio, codigo, esperado=0):
        self.cli("checar", criterio, "--", sys.executable, "-c", codigo, esperado=esperado)

    def revisar(self, esperado=0):
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Resultado inspecionado", esperado=esperado)

    def entregar(self, *args, esperado=0):
        self.cli("entregar", "--referencia", "projeto/resultado.txt", "--prova", "Smoke local",
                 *args, esperado=esperado)

    def estado(self):
        return json.loads(self.cli("status", "--json"))

    def test_entrega_exige_ultimo_resultado_valido_de_cada_criterio(self):
        self.preparar("- [AC-1] Traz o resultado esperado.\n- [AC-2] Mantém a saída acessível.\n")
        self.entregar(esperado=2)
        self.checar("AC-1", "from pathlib import Path; assert Path('resultado.txt').read_text() == 'resultado'")
        self.checar("AC-2", "raise SystemExit(1)", esperado=1)
        self.revisar(esperado=1)
        self.assertEqual(self.estado()["eventos"][-1]["pendentes"], ["AC-2"])
        self.checar("AC-2", "from pathlib import Path; assert Path('resultado.txt').is_file()")
        self.revisar()
        self.cli("prontidao")
        self.entregar("--ambiente", "externo", esperado=2)
        self.entregar()
        self.cli("fechar", "--sinal", "Smoke observado")
        self.assertEqual(self.estado()["fase"], "fechada")

    def test_mudancas_no_candidato_e_na_spec_exigem_nova_evidencia(self):
        self.preparar()
        self.checar("AC-1", "pass")
        self.revisar()
        self.candidato.write_text("outro resultado", encoding="utf-8")
        self.cli("prontidao", esperado=2)
        self.entregar(esperado=2)
        self.cli("candidatar", self.candidato.name)
        self.revisar(esperado=1)
        self.spec.write_text("- [AC-1] Traz a saída revisada.\n", encoding="utf-8")
        self.cli("candidatar", self.candidato.name, esperado=2)
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", self.candidato.name)
        self.revisar(esperado=1)

    def test_gate_de_escopo_e_criterios_unicos(self):
        self.cli("planejar", "--risco", "baixo", esperado=2)
        self.spec.write_text("- [AC-1] Um resultado.\n- [AC-1] Outro.\n", encoding="utf-8")
        self.cli("planejar", "--risco", "baixo", esperado=2)
        self.spec.write_text("- [AC-1] Um resultado.\n", encoding="utf-8")
        self.cli("planejar", "--risco", "alto", esperado=2)
        self.cli("planejar", "--risco", "alto", "--decisao", "Decisão registrada na simulação")
        (self.raiz / "externo.txt").touch()
        self.cli("candidatar", "../externo.txt", esperado=2)

    def test_teste_que_modifica_o_candidato_perde_validade(self):
        self.preparar()
        self.checar("AC-1", "from pathlib import Path; Path('resultado.txt').write_text('editado')", esperado=1)
        evento = self.estado()["eventos"][-1]
        self.assertEqual(evento["evento"], "checagem")
        self.assertNotEqual(evento["codigo"], 0)
        self.revisar(esperado=2)


if __name__ == "__main__":
    unittest.main()
