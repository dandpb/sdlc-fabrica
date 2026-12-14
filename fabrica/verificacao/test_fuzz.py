"""Contratos do gerador funcional e da reprodução de divergências."""

import unittest
from unittest.mock import patch

if __package__:
    from . import fuzz_fluxo as fuzz
else:
    import fuzz_fluxo as fuzz


class FuzzTest(unittest.TestCase):
    def test_nova_checagem_so_repara_o_proprio_recibo(self):
        trilha = fuzz.PRONTA + ("adulterar2", "entregar", "ok1", "politicas", "aprovar",
                                "ok2", "politicas", "aprovar", "entregar")
        resultado = fuzz.reproduzir(trilha)
        self.assertIsNone(resultado["divergencia"])
        for decisao in ("entregar/2", "aprovar/2", "entregar/0"):
            self.assertEqual(resultado["decisoes"][decisao], 1)

    def test_semente_repetivel_e_cobertura_basica(self):
        antes = fuzz.verificar(semente=1001, exemplos=6)
        self.assertEqual(antes, fuzz.verificar(semente=1001, exemplos=6))
        self.assertFalse(antes["contraprova"])
        self.assertEqual(set(antes["fases"]), set(fuzz.PERMITIDAS))
        self.assertGreater(antes["trilhas_distintas"], len(fuzz.CORPUS))
        self.assertGreater(antes["entregas_aceitas"], 0)
        self.assertGreater(antes["entregas_recusadas"], 0)

    def test_mutante_reduzido_e_reproduzivel(self):
        resultado = fuzz.verificar(mutante=True, exemplos=8)
        self.assertTrue(resultado["contraprova"])
        trilha = resultado["testemunha"]
        erro = fuzz.reproduzir(trilha, mutante=True)["divergencia"]
        self.assertEqual(erro["esperado"], [2, "verificacao"])
        self.assertEqual(erro["observado"], [0, "pronta"])
        self.assertIsNone(fuzz.reproduzir(trilha)["divergencia"])
        for indice in range(len(trilha)):
            menor = trilha[:indice] + trilha[indice + 1:]
            self.assertNotEqual(fuzz.reproduzir(menor, mutante=True)["divergencia"], erro)

    def test_gerador_recusa_ausencia_de_controle_ou_erro_alheio(self):
        with patch.object(fuzz, "_PoliticasAntigas", fuzz.fluxo.Execucao):
            with self.assertRaisesRegex(AssertionError, "não foi detectada"):
                fuzz.verificar(mutante=True, exemplos=1)
        with patch.object(fuzz, "_executar", side_effect=OSError("falha na pasta temporária")):
            with self.assertRaisesRegex(RuntimeError, "--reproduzir"):
                fuzz.verificar(mutante=True, exemplos=1)

    def test_parametros_invalidos(self):
        for trilha in ([], ["inexistente"]):
            with self.assertRaises(ValueError):
                fuzz.reproduzir(trilha)
        with self.assertRaises(ValueError):
            fuzz.verificar(exemplos=0)
