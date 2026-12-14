"""Exercita a CLI com um candidato rastreado pelo Git e não registra entrega."""
from pathlib import Path
import json
import os
import subprocess
import sys
from uuid import uuid4


def executar():
    nome = "ci-" + uuid4().hex[:12]
    pasta = Path("fabrica/execucoes") / nome
    destino = Path("recibos")
    destino.mkdir(exist_ok=True)

    def cli(acao, *args):
        subprocess.run([sys.executable, "-B", "-X", "utf8", "fabrica/fluxo.py", acao, nome, *args], check=True)

    fontes = subprocess.check_output(["git", "ls-files", "-z"], encoding="utf8").split("\0")
    arquivos = [p for p in fontes if p and not p.startswith("fabrica/execucoes/")]
    cli("iniciar", "--alvo", ".", "--pedido", "Verificar a revisão atual do template.")
    (pasta / "spec.md").write_text("- [AC-1] A suíte de verificação detecta as regressões previstas.\n", encoding="utf8")
    (pasta / "plan.md").write_text("1. Rodar a suíte avançada e o catálogo do candidato.\n", encoding="utf8")
    cli("planejar", "--risco", "baixo")
    cli("candidatar", *arquivos)
    py = Path("fabrica/verificacao/.venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        cli("checar", "--timeout", "420", "AC-1", "--", py, "-B", "-X", "utf8", "-m",
            "unittest", "discover", "-s", "fabrica/verificacao")
        cli("visao-pr")
        cli("verificar-politicas")
        cli("revisar", "--decisao", "aprovar", "--evidencias", "Suíte e políticas da revisão atual.")
        cli("prontidao")
    finally:
        for arquivo in (pasta / "evidencias").glob("*.json"):
            (destino / arquivo.name).write_bytes(arquivo.read_bytes())
            if arquivo.name.startswith("politicas-"):
                for item in json.loads(arquivo.read_bytes())["resultados"]:
                    print(item["id"], item["modo"], item["status"], str(item["duracao_ms"]) + " ms",
                          item["evidencia"][:200], flush=True)


if __name__ == "__main__":
    executar()
