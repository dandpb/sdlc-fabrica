"""Instala as dependências dos exemplos em ambientes locais de um checkout novo."""
from pathlib import Path
import os
import shutil
import subprocess
import sys


def preparar():
    sim = Path("simulador-tsunami")
    app = Path("gerenciador-skills")
    subprocess.run([sys.executable, "-m", "venv", ".venv"], cwd=sim, check=True)
    python = sim / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([python, "-m", "pip", "install", "--only-binary=:all:", "-r", sim / "requirements.txt"], check=True)
    subprocess.run([python, "-m", "pip", "check"], check=True)
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Instale Node 24 com npm.")
    subprocess.run([npm, "ci", "--no-fund", "--no-audit"], cwd=app, check=True)
    subprocess.run(["node", "node_modules/playwright/cli.js", "install", "chromium", "--only-shell"],
                   cwd=app, check=True)


if __name__ == "__main__":
    preparar()
