"""Exige os casos essenciais, com asserções executadas, mesmo se o pytest sair com zero."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pytest


MODELO = {
    "test_simulacao_padrao_invariantes",
    "test_reprodutibilidade_seed",
    "test_sensibilidade_crenca_inicial",
    "test_sensibilidade_custo_obras",
    "test_sensibilidade_eventos_climaticos",
    "test_app_streamlit_renderiza",
}
PROPRIEDADES = {
    f"test_totais_por_localizacao[{caso}]"
    for caso in ("padrao", "sem-torres", "torres-lotadas", "vagas-livres")
}


class Execucao:
    def __init__(self):
        self.aprovados = set()
        self.com_assercao = set()

    def pytest_assertion_pass(self, item):
        self.com_assercao.add(item.nodeid)

    def pytest_runtest_logreport(self, report):
        if report.when == "call" and report.passed and not hasattr(report, "wasxfail"):
            self.aprovados.add(report.nodeid)


def main():
    parser = ArgumentParser()
    parser.add_argument("grupo", choices=["modelo", "propriedades"])
    grupo = parser.parse_args().grupo
    arquivo = "tests/test_model.py" if grupo == "modelo" else "tests/test_propriedades.py"
    nomes = MODELO if grupo == "modelo" else PROPRIEDADES
    obrigatorios = {f"{arquivo}::{nome}" for nome in nomes}
    selecao = ["tests", "--ignore=tests/test_propriedades.py"] if grupo == "modelo" else [arquivo]
    execucao = Execucao()
    # Bytecode gravado por pytest sem o hook não registra as asserções.
    with TemporaryDirectory() as cache:
        sys.pycache_prefix = cache
        codigo = pytest.main(["-q", "-p", "no:cacheprovider", "--rootdir", str(Path.cwd()),
                              "-o", "enable_assertion_pass_hook=true", *selecao], plugins=[execucao])
    if codigo:
        return codigo
    faltantes = obrigatorios - (execucao.aprovados & execucao.com_assercao)
    if faltantes:
        print("Sem aprovação com asserção executada:", ", ".join(sorted(faltantes)))
        return 1
    print(f"{len(obrigatorios)} casos obrigatórios de {grupo} com asserções executadas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
