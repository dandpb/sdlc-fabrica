"""Execute os evals locais da fábrica em uma cópia previamente preparada."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

RAIZ = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-B", "-X", "utf8"]
NPM = shutil.which("npm.cmd" if os.name == "nt" else "npm")
RESUMO = RAIZ / "recibos/rodada.json"


def pendencias():
    python = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    if not shutil.which("git") or not (RAIZ / ".git").exists():
        yield "Abra uma cópia com histórico Git."
    if not NPM or not shutil.which("node"):
        yield "Instale Node.js 24 com npm."
    if not all((RAIZ / "fabrica/verificacao" / p).is_file() for p in (".venv/" + python, ".tools/tla2tools.jar")):
        yield "python -B -X utf8 fabrica/verificacao/preparar.py"
    if not ((RAIZ / "simulador-tsunami/.venv" / python).is_file()
            and (RAIZ / "gerenciador-skills/node_modules/playwright/cli.js").is_file()):
        yield "python -B -X utf8 ci/preparar.py"
    if not (RAIZ / "eve/node_modules/eve/bin/eve.js").is_file():
        yield "npm --prefix eve ci --no-fund --no-audit"


def salvar(dados):
    RESUMO.parent.mkdir(exist_ok=True)
    temporario = RESUMO.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    temporario.replace(RESUMO)


def executar(nome, comando, controle=False):
    print("Iniciando", nome, flush=True)
    inicio = monotonic()
    env = {**os.environ, "FABRICA_PYTHON": sys.executable, "PYTHONUTF8": "1", "FABRICA_OFFLINE": "1"}
    env.pop("FABRICA_CONTRAPROVA", None)
    if controle:
        env["FABRICA_CONTRAPROVA"] = "1"
    try:
        proc = subprocess.run(comando, cwd=RAIZ, env=env, timeout=1300, capture_output=True,
                              encoding="utf8", errors="replace")
        codigo = proc.returncode
        saida = proc.stdout + "\n" + proc.stderr
        ok = (codigo == 1 and proc.stderr.strip().splitlines()[-1:] == ["Prontidão indevida durante escrita"]
              if controle else codigo == 0)
    except (OSError, subprocess.TimeoutExpired) as erro:
        codigo, saida, ok = None, str(erro), False
    lacuna = "SEM COBERTURA:" in saida
    estado = "FALHOU" if not ok else "PARCIAL" if lacuna else "PASSOU"
    segundos = round(monotonic() - inicio, 1)
    print(nome, estado, segundos, "s", flush=True)
    if not ok:
        print(saida[-2000:], file=sys.stderr, flush=True)
    elif lacuna:
        print(*[linha for linha in saida.splitlines() if "SEM COBERTURA:" in linha], sep="\n", flush=True)
    return dict(etapa=nome, resultado=estado, codigo=codigo, segundos=segundos)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnostico", action="store_true", help="conferir somente pré-requisitos básicos")
    parser.add_argument("--serial", action="store_true", help="uma etapa por vez para máquinas menores")
    args = parser.parse_args()
    faltam = list(pendencias())
    if not args.diagnostico:
        salvar(dict(resultado="PREPARO_INCOMPLETO" if faltam else "EM_EXECUCAO", etapas=[]))
    if faltam:
        print("Antes da rodada completa, confira", *faltam, sep="\n  ", file=sys.stderr)
        return 2
    if args.diagnostico:
        print("Arquivos e executáveis básicos presentes. A rodada ainda precisa validar as ferramentas.")
        return 0

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=RAIZ, encoding="utf8").strip()

    dados = dict(commit=git("rev-parse", "HEAD"), alteracoes_locais=bool(git("status", "--porcelain")))
    # Catálogo e gerenciador compartilham a instalação do navegador. A estabilidade usa cópias.
    grupos = [
        [("catalogo", [*PY, "ci/catalogo.py", "--completo"]),
         ("gerenciador", [NPM, "--prefix", "gerenciador-skills", "run", "verify"])],
        [("estabilidade", [*PY, "ci/estabilidade.py", "--local"]),
         ("controles", [*PY, "-m", "unittest", "discover", "-s", "ci", "-v"])],
        [("eve", [NPM, "--prefix", "eve", "run", "aceite"]),
         ("prontidao", [*PY, "ci/prontidao.py"]),
         ("contraprova-prontidao", [*PY, "ci/prontidao.py"], True),
         ("matriz", [*PY, "ci/matriz.py"])],
    ]

    def rodar(grupo):
        return [executar(*etapa) for etapa in grupo]

    with ThreadPoolExecutor(max_workers=1 if args.serial else len(grupos)) as pool:
        etapas = [r for grupo in pool.map(rodar, grupos) for r in grupo]
    resultados = {r["resultado"] for r in etapas}
    estado = "FALHOU" if "FALHOU" in resultados else "PARCIAL" if "PARCIAL" in resultados else "PASSOU"
    salvar(dict(**dados, resultado=estado, etapas=etapas))
    print("Rodada", estado, "·", RESUMO)
    return int(estado == "FALHOU")


if __name__ == "__main__":
    sys.exit(main())
