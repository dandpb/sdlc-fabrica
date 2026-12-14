"""Confere se o teste dos totais detecta vítimas copiadas para a coluna de sobreviventes."""

import ast
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree


RAIZ = Path(__file__).resolve().parent
TESTE = Path("tests/test_propriedades.py")
CASO = "test_totais_por_localizacao[padrao]"


def trocar_coluna(fonte: bytes) -> bytes:
    """Localiza o valor da coluna pela árvore e preserva os demais bytes do modelo."""
    alvos = []
    for tabela in ast.walk(ast.parse(fonte)):
        if not isinstance(tabela, ast.Dict):
            continue
        campos = {k.value: v for k, v in zip(tabela.keys, tabela.values) if isinstance(k, ast.Constant)}
        vivos, mortos = campos.get("sobreviventes"), campos.get("vitimas")
        if isinstance(vivos, ast.Name) and isinstance(mortos, ast.Name) and vivos.id != mortos.id:
            alvos.append((vivos, mortos))
    if len(alvos) != 1:
        raise ValueError("Esperava uma única tabela com as colunas de sobreviventes e vítimas.")
    alvo, origem = alvos[0]
    linhas = fonte.splitlines(keepends=True)
    linha = linhas[alvo.lineno - 1]
    linhas[alvo.lineno - 1] = linha[:alvo.col_offset] + origem.id.encode() + linha[alvo.end_col_offset:]
    return b"".join(linhas)


def verificar(fonte: bytes, teste: bytes, *, mutante: bool) -> None:
    python = RAIZ / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    with TemporaryDirectory(prefix="tsunami-mutacao-") as pasta:
        copia = Path(pasta)
        (copia / "model.py").write_bytes(fonte)
        (copia / TESTE).parent.mkdir()
        (copia / TESTE).write_bytes(teste)
        proc = subprocess.run(
            [str(python) if python.is_file() else sys.executable, "-I", "-B", "-X", "utf8",
             "-m", "pytest", "-p", "no:cacheprovider", "-q", "--junitxml=resultado.xml",
             f"{TESTE.as_posix()}::{CASO}"],
            cwd=copia, capture_output=True, encoding="utf-8", errors="replace", timeout=45,
        )
        xml = copia / "resultado.xml"
        casos = ElementTree.parse(xml).findall(".//testcase") if xml.is_file() else []
        if len(casos) != 1 or casos[0].get("name") != CASO:
            raise SystemExit(f"Teste ausente ou inesperado.\n{proc.stdout}\n{proc.stderr}")
        caso = casos[0]
        falha = caso.find("failure")
        motivo = falha.get("message", "") if falha is not None else ""
        resultado = "mutante" if mutante else "original"
        if (caso.find("skipped") is not None or caso.find("error") is not None
                or proc.returncode != (1 if mutante else 0)
                or (not mutante and falha is not None)
                or (mutante and not motivo.startswith("AssertionError: Total incoerente em "))):
            raise SystemExit(f"Resultado inesperado no {resultado}.\n{proc.stdout}\n{proc.stderr}")
        print(f"{resultado} {sha256(fonte).hexdigest()} · {motivo.splitlines()[0] if motivo else 'passou'}")


if __name__ == "__main__":
    fonte = (RAIZ / "model.py").read_bytes()
    teste = (RAIZ / TESTE).read_bytes()
    modo = os.getenv("FABRICA_CONTRAPROVA")
    if modo not in (None, "0", "1"):
        raise SystemExit("FABRICA_CONTRAPROVA deve ser 0 ou 1.")
    if modo != "1":
        verificar(fonte, teste, mutante=False)
    if modo != "0":
        verificar(trocar_coluna(fonte), teste, mutante=True)
    if modo == "1":
        raise SystemExit("Totais por local inconsistentes")
