"""Ensaios sem rede, inclusive em uma cópia ainda sem Node ou ambientes virtuais."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import rodada

RAIZ = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-B", "-X", "utf8"]


class PrimeiroCiclo(unittest.TestCase):
    def test_copia_nova_recusa_reuso_e_detecta_mutacao(self):
        with TemporaryDirectory() as tmp:
            destino = Path(tmp) / "treino com espaço"
            comando = [*PYTHON, RAIZ / "ci/primeiro_ciclo.py"]

            def testar(*args, controle="0"):
                return subprocess.run([*comando, *args], cwd=tmp, capture_output=True, encoding="utf8",
                                      env={**os.environ, "FABRICA_CONTRAPROVA": controle}, timeout=90)

            ciclo = testar("--destino", destino)
            self.assertEqual(ciclo.returncode, 0, ciclo.stderr)
            pasta = destino / "fabrica/execucoes/datas"
            estado = (pasta / "estado.json").read_bytes()
            self.assertEqual(json.loads(estado)["fase"], "fechada")
            self.assertIn("AC-1", (pasta / "pr-review.md").read_text(encoding="utf8"))
            repetido = testar("--destino", destino)
            self.assertEqual(repetido.returncode, 2)
            self.assertIn("destino já existe", repetido.stderr)
            self.assertEqual((pasta / "estado.json").read_bytes(), estado)
            falha = testar(controle="1")
            self.assertEqual(falha.returncode, 1)
            self.assertEqual(falha.stderr.strip(), "O teste detectou a aceitação de 30/02/2024")


class RelatorioEve(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.resumo = self.raiz / ".eve/avaliacao.json"
        self.resumo.parent.mkdir()
        self.suite = ET.Element("testsuite", tests="19", failures="0", skipped="0")
        for nome, total in (("contexto", 6), ("entrega", 13)):
            for i in range(total):
                ET.SubElement(self.suite, "testcase", name=f"{nome}/{i:04d}")

    def conferir(self, codigo="0", modo="avaliacao"):
        xml = self.raiz / "casos.xml"
        ET.ElementTree(self.suite).write(xml, encoding="utf8")
        return subprocess.run([*PYTHON, RAIZ / "eve/scripts/conferir.py", xml, codigo, modo],
                              cwd=self.raiz, capture_output=True, encoding="utf8", timeout=15)

    def test_reexecucao_invalida_apaga_apenas_resumo_correspondente(self):
        vizinho = self.resumo.with_name("contraprova.json")
        vizinho.write_bytes(b"anterior")
        self.assertEqual(self.conferir().returncode, 0)
        self.assertEqual(json.loads(self.resumo.read_bytes())["casos"], 19)
        self.suite.remove(self.suite[0])
        self.assertNotEqual(self.conferir().returncode, 0)
        self.assertFalse(self.resumo.exists())
        self.assertEqual(vizinho.read_bytes(), b"anterior")

    def test_contagens_incoerentes(self):
        for chave, valor in [("tests", "0"), ("failures", "1"), ("errors", "2"), ("skipped", "1")]:
            with self.subTest(chave=chave):
                self.suite.set(chave, valor)
                self.assertNotEqual(self.conferir().returncode, 0)
                self.suite.set(chave, "19" if chave == "tests" else "0")

    def test_duplicata_e_modo_desconhecido(self):
        self.assertNotEqual(self.conferir(modo="outro").returncode, 0)
        self.suite[0].set("name", self.suite[1].get("name"))
        self.assertNotEqual(self.conferir().returncode, 0)

    def test_erro_do_executor_nao_substitui_contraprova(self):
        self.suite.set("failures", "4")
        for indice in (3, 5, 10, 12):
            caso = self.suite.find(f"testcase[@name='entrega/{indice:04d}']")
            ET.SubElement(caso, "failure").text = json.dumps({"verdict": "failed", "error": "timeout"})
        proc = self.conferir("1", "contraprova")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Erro do executor em entrega/0003", proc.stderr)


class Rodada(unittest.TestCase):
    def test_teste_omitido_nao_fica_verde_e_erro_exige_causa(self):
        for codigo, erro, controle, esperado in [
            (0, "SEM COBERTURA: vínculo", False, "PARCIAL"),
            (1, "SEM COBERTURA: vínculo", False, "FALHOU"),
            (0, "", True, "FALHOU"),
            (1, "Outro erro", True, "FALHOU"),
            (1, "Prontidão indevida durante escrita\n", True, "PASSOU"),
        ]:
            with self.subTest(erro=erro, codigo=codigo), patch("builtins.print"), patch.object(
                rodada.subprocess, "run", return_value=subprocess.CompletedProcess([], codigo, "", erro)
            ):
                self.assertEqual(rodada.executar("ensaio", [], controle)["resultado"], esperado)

    def test_preparo_incompleto_substitui_sucesso_anterior(self):
        with TemporaryDirectory() as tmp, patch.object(rodada, "RESUMO", Path(tmp) / "rodada.json"), \
                patch.object(rodada, "pendencias", return_value=["Instale Node"]), \
                patch.object(sys, "argv", ["rodada.py"]), patch("builtins.print"):
            rodada.salvar({"resultado": "PASSOU"})
            self.assertEqual(rodada.main(), 2)
            self.assertEqual(json.loads(rodada.RESUMO.read_bytes())["resultado"], "PREPARO_INCOMPLETO")


if __name__ == "__main__":
    unittest.main()
