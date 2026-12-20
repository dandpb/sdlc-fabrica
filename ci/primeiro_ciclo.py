"""Percorra uma demanda real em uma raiz nova, sem instalar pacotes ou publicar."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-B", "-X", "utf8"]
DIAGNOSTICO = "O teste detectou a aceitação de 30/02/2024"


def praticar(raiz, interativo=False):
    projeto = raiz / "projeto"
    projeto.mkdir()
    (raiz / "fabrica").mkdir()
    shutil.copyfile(RAIZ / "fabrica/politicas.json", raiz / "fabrica/politicas.json")
    pasta = raiz / "fabrica/execucoes/datas"
    motor = RAIZ / "fabrica/fluxo.py"

    def etapa(numero, titulo):
        print(f"\n{numero}/5  {titulo}", flush=True)
        if interativo:
            input("Pressione Enter para executar esta etapa. ")

    def cli(acao, *args, codigo=0):
        comando = [*PYTHON, motor, "--raiz", raiz, acao, "datas", *args]
        print("  ", acao, "datas", *args, flush=True)
        proc = subprocess.run(comando, capture_output=True, encoding="utf8", timeout=60)
        if proc.returncode != codigo:
            raise RuntimeError(f"{acao} retornou {proc.returncode}, esperado {codigo}.\n"
                               f"{proc.stdout}{proc.stderr}\nConfira {pasta}")
        return proc.stderr if codigo else proc.stdout

    def fase(esperada):
        dados = json.loads(cli("orientar", "--json"))
        if dados["fase"] != esperada or dados["pronta_para_entrega"] != (esperada == "pronta"):
            raise RuntimeError(f"Esperava {esperada}. Recebi {dados}")
        print("  Fase", esperada, "·", dados["proximo_passo"])

    print("Raiz do exercício", raiz)
    etapa(1, "Especificar. O que deve acontecer em ano bissexto?")
    cli("iniciar", "--alvo", "projeto", "--pedido", "Recusar datas inválidas.")
    (pasta / "intent.md").write_text(
        "Validar datas de calendário no terminal, sem rede ou persistência.\n", encoding="utf8")
    (pasta / "spec.md").write_text(
        "- [AC-1] Aceitar 29/02/2024, recusar 29/02/2023, 30/02/2024 e formatos fora de DD/MM/AAAA.\n",
        encoding="utf8")
    (pasta / "plan.md").write_text(
        "1. Validar o formato e o calendário.\n2. Testar as duas saídas da CLI.\n", encoding="utf8")
    cli("planejar", "--risco", "baixo")
    fase("construcao")

    etapa(2, "Construir e verificar. A suíte recusa 30 de fevereiro?")
    arquivos = ["datas.py", "test_datas.py"]
    for nome in arquivos:
        shutil.copyfile(RAIZ / "exemplos/datas" / nome, projeto / nome)
    produto = projeto / "datas.py"
    controle = os.environ.get("FABRICA_CONTRAPROVA") == "1"
    if controle:
        original = produto.read_text(encoding="utf8")
        trecho = "except ValueError:\n        return False"
        if original.count(trecho) != 1:
            raise RuntimeError("Atualize a mutação do calendário.")
        produto.write_text(original.replace(trecho, 'except ValueError:\n        return texto == "30/02/2024"'),
                           encoding="utf8")
    cli("candidatar", *arquivos)
    cli("checar", "AC-1", "--", *PYTHON, "-m", "unittest", "test_datas", codigo=int(controle))
    if controle:
        recibo, = (pasta / "evidencias").glob("checagem-*.json")
        erro = json.loads(recibo.read_bytes())["stderr_trecho"]
        if "AssertionError: True is not false : Aceitou 30/02/2024" not in erro or "FAILED (failures=1)" not in erro:
            raise RuntimeError("O teste falhou por outro motivo.\n" + erro)
        sys.exit(DIAGNOSTICO)
    fase("verificacao")

    etapa(3, "Revisar. A aprovação vale só para os arquivos verificados.")
    cli("visao-pr")
    cli("verificar-politicas")
    cli("revisar", "--decisao", "aprovar", "--evidencias", "Testes de formato e calendário passaram.")
    cli("visao-pr")
    cli("prontidao")
    fase("pronta")

    etapa(4, "Experimentar. Uma edição posterior deve impedir a entrega.")
    aprovado = produto.read_bytes()
    try:
        produto.write_bytes(aprovado + b"\n# edicao posterior\n")
        for acao, opcoes in [("prontidao", []), ("entregar", ["--referencia", "local", "--prova", "controle"])]:
            if "O candidato mudou" not in cli(acao, *opcoes, codigo=2):
                raise RuntimeError(f"{acao} recusou a edição por outro motivo.")
    finally:
        produto.write_bytes(aprovado)
    print("  Edição detectada. Cópia aprovada restaurada.")
    cli("prontidao")

    etapa(5, "Entregar e fechar. O programa funciona no destino local?")
    for data, codigo, mensagem in [("29/02/2024", 0, "Data válida"), ("30/02/2024", 1, "Data inválida")]:
        teste = subprocess.run([*PYTHON, produto, data], capture_output=True, encoding="utf8", timeout=10)
        if teste.returncode != codigo or (teste.stderr if codigo else teste.stdout).strip() != mensagem:
            raise RuntimeError(f"Falha no destino para {data}. {teste}")
        print("  ", data, "·", mensagem)
    cli("entregar", "--ambiente", "local", "--referencia", "projeto/datas.py",
        "--prova", "CLI aceitou 29/02/2024 e recusou 30/02/2024.")
    fase("entregue")
    cli("fechar", "--sinal", "Duas saídas conferidas no destino.")
    fase("fechada")
    cli("visao-pr")
    print("Ciclo fechado. O exercício não publicou nada.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, help="preservar o exercício em uma pasta que ainda não existe")
    parser.add_argument("--interativo", action="store_true", help="pausar antes de cada etapa")
    args = parser.parse_args()
    if args.destino:
        try:
            args.destino.mkdir(parents=True)
        except FileExistsError:
            parser.error("O destino já existe. Escolha uma pasta nova.")
        praticar(args.destino.resolve(), args.interativo)
        print("Consulte", args.destino / "fabrica/execucoes/datas/pr-review.md")
    else:
        with TemporaryDirectory(prefix="primeiro ciclo ") as tmp:
            praticar(Path(tmp).resolve(), args.interativo)


if __name__ == "__main__":
    main()
