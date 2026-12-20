import unittest

from datas import valida


class Calendario(unittest.TestCase):
    def test_bissexto(self):
        self.assertTrue(valida("29/02/2024"))
        self.assertFalse(valida("29/02/2023"))

    def test_dia_inexistente(self):
        self.assertFalse(valida("30/02/2024"), "Aceitou 30/02/2024")

    def test_formato(self):
        for data in ("3/2/2024", "2024-02-03", "03/02/2024 "):
            with self.subTest(data=data):
                self.assertFalse(valida(data))
