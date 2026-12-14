"""Testes da análise SMT. Usar o ambiente de verificação da fábrica."""

import json
import unittest
from unittest.mock import patch

if __package__:
    from . import provar_z3 as prova
else:
    import provar_z3 as prova


class ProvaZ3Test(unittest.TestCase):
    def test_prova_e_historicos_concretos(self):
        dados = json.loads(json.dumps(prova.verificar()))
        self.assertFalse(dados["contraprova"])
        self.assertEqual(len(set(dados["propriedades"])), 8)
        self.assertIn("dispensa_antiga_bloqueada", dados["propriedades"])
        self.assertEqual(dados["diferencial"], {"aceitos": 12, "recusados": 78})

    def test_mutante_admite_dispensa_antiga(self):
        dados = prova.verificar(mutante=True)
        self.assertTrue(dados["contraprova"])
        self.assertNotIn("dispensa_antiga_bloqueada", dados["propriedades"])
        t = dados["testemunha"]
        self.assertLess(t["dispensado"], t["candidato"])
        self.assertLess(t["candidato"], t["checagem"])
        self.assertLess(t["checagem"], t["rodada"])
        caso, historico = prova._historico(t["dispensado"], "anterior", "vigente", True, True)
        self.assertEqual(caso.candidato, t["candidato"])
        self.assertEqual(prova.fluxo._dispensas_ativas_candidato(historico), [])

    def test_regressao_no_python_diverge_do_modelo(self):
        with patch.object(prova.fluxo.politicas, "ha_checagem_posterior", return_value=False):
            with self.assertRaisesRegex(AssertionError, "Divergência.*vencida"):
                prova.verificar()

    def test_dispensa_de_candidato_anterior_diverge_do_modelo(self):
        def ignorar_candidato(estado):
            return [e for e in estado["eventos"] if e["evento"] == "dispensa-politica"]

        with patch.object(prova.fluxo, "_dispensas_ativas_candidato", ignorar_candidato):
            with self.assertRaisesRegex(AssertionError, "Divergência.*anterior.*vigente"):
                prova.verificar(mutante=True)

    def test_falha_de_evidencia_nao_e_reprovacao_de_politica(self):
        erro = prova.fluxo.ErroFluxo("Evidência divergente")
        with patch.object(prova.fluxo.Execucao, "_validar_gate_politicas", side_effect=erro):
            with self.assertRaisesRegex(prova.fluxo.ErroFluxo, "Evidência divergente"):
                prova.verificar()

    def test_hipotese_impossivel_nao_prova_o_invariante(self):
        with patch.object(prova.z3, "Solver") as solver:
            solver.return_value.check.return_value = prova.z3.unsat
            with self.assertRaisesRegex(AssertionError, "Hipóteses impossíveis em base"):
                prova.verificar()

    def test_unknown_nao_conta_como_prova(self):
        with patch.object(prova.z3, "Solver") as solver:
            solver.return_value.check.return_value = prova.z3.unknown
            solver.return_value.reason_unknown.return_value = "timeout"
            with self.assertRaisesRegex(RuntimeError, "inconclusivo.*timeout"):
                prova.verificar()


if __name__ == "__main__":
    unittest.main()
