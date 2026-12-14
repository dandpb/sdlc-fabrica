"""Contratos entre o catálogo, a CLI de checagem e as verificações obrigatórias."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import preparar, verificar, verificar_tla
else:
    import preparar
    import verificar
    import verificar_tla

from fabrica import politicas


class IntegracaoTest(unittest.TestCase):
    motores = {"POL-TLA": "tla", "POL-Z3": "z3", "POL-FUZZ": "fuzz"}

    def _catalogo_de_verificacao(self, pasta):
        catalogo, _ = politicas.carregar_catalogo(preparar.PASTA.parent / "politicas.json")
        regras = [p for p in catalogo["politicas"] if p["id"] in self.motores]
        self.assertCountEqual([p["id"] for p in regras], self.motores.keys())
        arquivo = pasta / "politicas.json"
        arquivo.write_text(json.dumps({"politicas": regras}), encoding="utf-8")
        return arquivo

    def test_escopo_e_bloqueio_sem_ferramentas(self):
        ids = set(self.motores)
        with TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / "fabrica/verificacao").mkdir(parents=True)
            arquivo = self._catalogo_de_verificacao(raiz / "fabrica")
            for caminho, esperadas in (
                ("fabrica/fluxo.py", ids), ("fabrica/politicas.json", ids), ("fabrica/politicas.py", ids),
                ("fabrica/test_modelo_fluxo.py", {"POL-FUZZ"}), ("fabrica/README.md", set()),
                ("fabrica/verificacao/Fluxo.cfg", {"POL-TLA"}), ("projeto/fluxo.py", set()),
            ):
                with self.subTest(caminho=caminho):
                    estado = {"candidato": {"seq": 1, "arquivos": {caminho: "0" * 64}}}
                    relatorio = politicas.avaliar_politicas(estado, raiz, raiz, raiz, arquivo, salvar_evidencia=False)
                    falhas = {r["id"]: r["evidencia"] for r in relatorio["resultados"] if r["status"] == "REPROVADO"}
                    self.assertEqual(set(falhas), esperadas)
                    self.assertTrue(all(".venv ausente" in msg for msg in falhas.values()))
                    self.assertEqual({p["id"] for p in relatorio["politicas_reprovadas"]}, esperadas)
                    self.assertEqual(relatorio["resumo"]["fora_de_escopo"], len(ids) - len(esperadas))

    def test_catalogo_preparado_exige_original_e_controle_dos_tres_motores(self):
        raiz = preparar.PASTA.parents[1]
        caminho = "fabrica/verificacao/verificar.py"
        assinatura = sha256((raiz / caminho).read_bytes()).hexdigest()
        estado = {"candidato": {"seq": 1, "arquivos": {caminho: assinatura}}}
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            arquivo = self._catalogo_de_verificacao(pasta)
            relatorio = politicas.avaliar_politicas(estado, pasta, raiz, raiz, arquivo, salvar_evidencia=False)
        self.assertEqual(len(relatorio["resultados"]), len(self.motores))
        for regra in relatorio["resultados"]:
            with self.subTest(politica=regra["id"]):
                self.assertEqual(regra["modo"], "enforced")
                self.assertFalse(regra["dispensavel"])
                self.assertEqual(regra["status"], "PASSOU", regra["evidencia"])
                motor = self.motores[regra["id"]]
                provas = json.loads(regra["evidencia"].partition(": ")[2])
                self.assertEqual(set(provas), {motor})
                self.assertIs(provas[motor]["original"]["contraprova"], False)
                self.assertIs(provas[motor]["controle"]["contraprova"], True)

    def test_contrato_do_checar_e_saida_preservada(self):
        with TemporaryDirectory() as tmp:
            comando = [preparar.PYTHON, "-B", "-X", "utf8", preparar.PASTA / "verificar.py", "z3"]
            def rodar(modo, *opcoes):
                return subprocess.run([*comando, *opcoes], cwd=tmp, capture_output=True, encoding="utf-8",
                                      timeout=30, env={**os.environ, "FABRICA_CONTRAPROVA": modo})
            saida = Path(tmp) / "prova.json"
            normal = rodar("0", "--saida", saida)
            self.assertEqual(normal.returncode, 0, normal.stderr)
            self.assertEqual(set(json.loads(normal.stdout)["z3"]), {"original"})
            controle = rodar("1")
            self.assertEqual(controle.returncode, 1, controle.stderr)
            self.assertEqual(controle.stderr.strip(), verificar.DIAGNOSTICOS["z3"])
            self.assertTrue(json.loads(controle.stdout)["z3"]["controle"]["contraprova"])
            falha = rodar("1", "--saida", saida)
            self.assertEqual(falha.returncode, 2)
            self.assertNotIn(verificar.DIAGNOSTICOS["z3"], falha.stderr)
            self.assertEqual(json.loads(saida.read_text(encoding="utf-8")), json.loads(normal.stdout))

    def test_sem_modo_exige_ambas_as_variantes(self):
        args = SimpleNamespace(motor="todos", exemplos=10, semente=42)
        with patch.object(verificar, "_executar", side_effect=lambda _, m, a: {"contraprova": m}):
            resultados = verificar.avaliar(args, None)
            self.assertEqual(set(resultados), {"tla", "z3", "fuzz"})
            for casos in resultados.values():
                self.assertEqual(set(casos), {"original", "controle"})
        with self.assertRaises(ValueError):
            verificar.avaliar(args, "1")
        args.motor = "tla"
        with patch.object(verificar, "_executar", return_value={"contraprova": False}):
            for modo in (None, "1", "invalido"):
                with self.assertRaises(ValueError):
                    verificar.avaliar(args, modo)

    def test_jar_ausente_ou_divergente(self):
        with TemporaryDirectory() as tmp:
            jar = Path(tmp) / "tlc.jar"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                preparar.conferir_jar(jar)
            jar.write_bytes(b"corrompido")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                preparar.conferir_jar(jar)

    def test_tlc_rejeita_resultados_incompletos_e_outra_invariante(self):
        for codigo, saida, erro in (
            (0, "Nenhum erro", RuntimeError),
            (12, "Error: Invariant DestinoValido is violated.", RuntimeError),
            (12, "Error: Invariant EntregaIntegra is violated.", ValueError),
        ):
            with patch.object(verificar_tla, "_rodar", return_value=subprocess.CompletedProcess([], codigo, saida, "")):
                with self.assertRaises(erro):
                    verificar_tla.verificar(True)
                with self.assertRaises(RuntimeError):
                    verificar_tla.verificar(False)
