"""Prepara as ferramentas das políticas da fábrica sem alterar o Python global."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

PASTA = Path(__file__).resolve().parent
AMBIENTE = PASTA / ".venv"
PYTHON = AMBIENTE / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
JAR = PASTA / ".tools/tla2tools.jar"
URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar"
SHA256 = "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
PREPARO = "python -B -X utf8 fabrica/verificacao/preparar.py"


def conferir_jar(arquivo=JAR):
    if not arquivo.is_file() or sha256(arquivo.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"TLC ausente ou com SHA-256 divergente. Execute {PREPARO}")


def preparar_jar():
    try:
        conferir_jar()
    except ValueError:
        JAR.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=JAR.parent) as pasta:
            arquivo = Path(pasta) / JAR.name
            with urlopen(URL, timeout=60) as resposta:
                arquivo.write_bytes(resposta.read(4 * 1024 * 1024))
            conferir_jar(arquivo)
            arquivo.replace(JAR)


def preparar():
    if sys.version_info < (3, 11):
        raise RuntimeError("O ambiente de verificação requer Python 3.11 ou superior.")
    if not PYTHON.is_file():
        subprocess.run([sys.executable, "-m", "venv", AMBIENTE], check=True)
    pip = [PYTHON, "-B", "-X", "utf8", "-m", "pip", "--disable-pip-version-check"]
    subprocess.run([*pip, "install", "--only-binary=:all:", "--require-hashes",
                    "-r", PASTA / "requirements.txt"], check=True)
    subprocess.run([*pip, "check"], check=True)
    preparar_jar()
    print("Ambiente de verificação pronto. O TLC confere com o SHA-256 esperado.")


if __name__ == "__main__":
    try:
        preparar()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as erro:
        sys.exit(f"Falha ao preparar a verificação. {erro}")
