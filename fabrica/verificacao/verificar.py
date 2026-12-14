"""Executa as provas e o fuzzing com controles negativos, sem instalar ferramentas."""

import argparse
from importlib import import_module
import json
import os
from pathlib import Path
import subprocess
import sys

if __package__:
    from .preparar import AMBIENTE, PASTA, PREPARO, PYTHON
else:
    from preparar import AMBIENTE, PASTA, PREPARO, PYTHON

DIAGNOSTICOS = {
    "tla": "TLC detectou entrega com recibo inválido",
    "z3": "Z3 detectou dispensa de outra versão",
    "fuzz": "Fuzzing detectou política desatualizada",
}


def _executar(motor, mutante, args):
    modulo = {"tla": "verificar_tla", "z3": "provar_z3", "fuzz": "fuzz_fluxo"}[motor]
    ferramenta = import_module(f"{__package__}.{modulo}" if __package__ else modulo)
    if motor == "fuzz":
        return ferramenta.verificar(mutante, exemplos=args.exemplos, semente=args.semente)
    return ferramenta.verificar(mutante)


def avaliar(args, modo):
    if modo not in (None, "0", "1") or (modo is not None and args.motor == "todos"):
        raise ValueError("Para uma contraprova use um único motor e FABRICA_CONTRAPROVA=0 ou 1.")
    if args.exemplos < 1:
        raise ValueError("Informe ao menos um exemplo.")
    resultados = {}
    for motor in DIAGNOSTICOS if args.motor == "todos" else [args.motor]:
        casos = {}
        for mutante in (False, True) if modo is None else (modo == "1",):
            resultado = _executar(motor, mutante, args)
            if resultado.get("contraprova") is not mutante:
                raise ValueError(f"{motor} não confirmou a variante solicitada.")
            casos["controle" if mutante else "original"] = resultado
        resultados[motor] = casos
    return resultados


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("motor", choices=["todos", *DIAGNOSTICOS], nargs="?", default="todos")
    parser.add_argument("--semente", type=int, default=20261213, help="Semente do fuzzing")
    parser.add_argument("--exemplos", type=int, default=40, help="Limite de exemplos gerados por variante")
    parser.add_argument("--saida", type=Path, help="Grava o relatório JSON em um arquivo novo")
    args = parser.parse_args()
    try:
        if Path(sys.prefix).resolve() != AMBIENTE.resolve():
            if not PYTHON.is_file():
                raise RuntimeError(f"Ambiente de verificação ausente. Execute {PREPARO}")
            return subprocess.run([PYTHON, "-B", "-X", "utf8", PASTA / "verificar.py", *sys.argv[1:]]).returncode
        modo = os.environ.get("FABRICA_CONTRAPROVA")
        resultados = avaliar(args, modo)
        if args.saida:
            with args.saida.open("x", encoding="utf-8") as arquivo:
                json.dump(resultados, arquivo, ensure_ascii=False, indent=2)
                arquivo.write("\n")
        print(json.dumps(resultados, ensure_ascii=False))
        if modo == "1":
            print(DIAGNOSTICOS[args.motor], file=sys.stderr)
            return 1
        return 0
    except Exception as erro:
        # Somente o controle confirmado acima pode devolver o diagnóstico de uma contraprova.
        print(f"Verificação falhou ({type(erro).__name__}). {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
