"""Repete seis comandos com modo obrigatório apenas em memória, em cópia descartável."""
from contextlib import contextmanager, chdir
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from preparar import preparar

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from fabrica import politicas

SIM = Path("simulador-tsunami")
APP = Path("gerenciador-skills")
ALVOS = {
    "POL-TSUNAMI-TESTS": SIM / "app.py",
    "POL-PROPERTY-TESTS": SIM / "model.py",
    "POL-MUTATION": SIM / "model.py",
    "POL-DEAD-CODE": APP / "shared/model.ts",
    "POL-INTEGRATION": APP / "server/store.ts",
    "POL-E2E": APP / "src/Detail.tsx",
}


@contextmanager
def alterar(arquivo, antes, depois):
    original = arquivo.read_bytes()
    texto = original.decode("utf8")
    if not antes or antes not in texto:
        raise ValueError(f"Atualize o controle para {arquivo}")
    try:
        arquivo.write_bytes(texto.replace(antes, depois).encode("utf8"))
        yield
    finally:
        arquivo.write_bytes(original)


def campanha(dados, regras):
    # O motor registra a última linha. Para as contraprovas, confira também a causa.
    executar = subprocess.run
    # O diretório temporário do Windows pode usar um alias curto ou uma junção.
    # A CLI normaliza a raiz antes da validação de contenção do diretório de trabalho.
    raiz = Path.cwd().resolve(strict=True)
    for pasta in (SIM, APP):
        destino = (raiz / pasta).resolve(strict=True)
        if not destino.is_dir() or not destino.is_relative_to(raiz):
            raise ValueError(f"Diretório de ensaio inválido: {pasta}")

    def medir(id_regra, caso, esperado="PASSOU", sinal="", exploratorio=False):
        regra = dict(regras[id_regra], modo="enforced")
        caminho = ALVOS[id_regra]
        nome = caminho.as_posix()
        inicio = monotonic()
        saida = []

        def registrar(*args, **kwargs):
            processo = executar(*args, **kwargs)
            saida.append(processo.stdout + "\n" + processo.stderr)
            return processo

        with patch.object(politicas.subprocess, "run", registrar):
            status, _, _, detalhe = politicas._avaliar_command(
                regra, [(nome, nome, caminho.resolve())], raiz, raiz)
        ms = round(1000 * (monotonic() - inicio))
        valido = status == esperado and len(saida) == 1 and sinal in saida[0]
        item = dict(id=id_regra, caso=caso, esperado=esperado, status=status, ms=ms,
                    sinal=sinal, confirmado=valido, exploratorio=exploratorio, evidencia=detalhe[:400])
        dados["medidas"].append(item)
        print(id_regra, caso, status, ms, "ms", "ok" if valido else "divergência", flush=True)
        if not valido and not exploratorio:
            print((saida or [detalhe])[0][-1500:], flush=True)

    for nome in ALVOS:
        medir(nome, "original", sinal="Total incoerente em" if nome == "POL-MUTATION" else "")

    with alterar(SIM / "app.py", "k5.metric(", "# k5.metric("):
        medir("POL-TSUNAMI-TESTS", "indicador ausente", "REPROVADO", "assert 4 == 5")
    with alterar(SIM / "model.py", "vagas_ocupadas_torres=vagas_ocupadas,", "vagas_ocupadas_torres=vagas_ocupadas+1,"):
        medir("POL-PROPERTY-TESTS", "ocupação excedente", "REPROVADO", "vagas_ocupadas_torres")
    with alterar(SIM / "model.py", "sob =", "pessoas_vivas ="), \
         alterar(SIM / "model.py", ": sob,", ": pessoas_vivas,"), \
         alterar(SIM / "model.py", "(sob /", "(pessoas_vivas /"):
        medir("POL-MUTATION", "variável renomeada", sinal="Total incoerente em")
    teste = SIM / "tests/test_propriedades.py"
    with alterar(teste, "def test_totais_por_localizacao(", "@pytest.mark.skip\ndef test_totais_por_localizacao("):
        medir("POL-PROPERTY-TESTS", "casos ignorados", "REPROVADO", "Sem aprovação com asserção")
        medir("POL-MUTATION", "mutante sem teste", "REPROVADO", "Resultado inesperado")

    flags = APP / "shared/controle_ci.ts"
    with flags.open("x", encoding="utf8") as f:
        f.write("export const soNaConfig = 1;\n")
    try:
        medir("POL-DEAD-CODE", "exportação órfã", "REPROVADO", "soNaConfig")
        vite = APP / "vite.config.ts"
        src = vite.read_text(encoding="utf8")
        with alterar(vite, src, src + "\nimport { soNaConfig } from './shared/controle_ci.ts'; console.log(soNaConfig);\n"):
            medir("POL-DEAD-CODE", "consumidor Vite")
        flags.write_text("export const soNaConfig = 1;\n", encoding="utf8")
        outro = APP / "tests/incerto-ci.mjs"
        with outro.open("x", encoding="utf8") as f:
            f.write("export async function usar(nome) { return import('./' + nome); }\n")
        try:
            medir("POL-DEAD-CODE", "órfã com importação calculada em outro diretório",
                  "REPROVADO", "soNaConfig")
        finally:
            outro.unlink()
    finally:
        flags.unlink()

    exportacoes = APP / "tests/exports.test.mjs"
    with alterar(exportacoes, exportacoes.read_bytes().decode("utf8"), ""):
        medir("POL-INTEGRATION", "suíte de exportações vazia", "REPROVADO", "Cobertura de exportações incompleta")
    with alterar(APP / "server/store.ts", "notes: stringColumn(row, 'notes')", "notes: ''"):
        medir("POL-INTEGRATION", "nota perdida", "REPROVADO", "Sonda de persistência")
    with patch.dict(os.environ, {"SKILLS_CLAUDE_HOME": str(Path.cwd() / "perfil-alternativo")}):
        medir("POL-INTEGRATION", "perfil alternativo", sinal="# fail 0")
    with alterar(APP / "src/Detail.tsx", "curated.examples.map(", "curated.examples.slice(0,1).map("):
        medir("POL-E2E", "exemplo ausente", "REPROVADO", "1 !== 2")
    with alterar(APP / "src/Detail.tsx", "example-card", "card-exemplo"), \
         alterar(APP / "src/styles.css", "example-card", "card-exemplo"):
        medir("POL-E2E", "classe CSS renomeada", sinal="# pass 2")

    # Exigir a falha do plano de asserções, nunca aceitar falhas de ambiente.
    with alterar(APP / "tests/e2e.mjs", "async t => village(page, t)", "async () => {}"):
        medir("POL-E2E", "Vila sem verificações", "REPROVADO", "plan expected 4 assertions but received 0")
    with alterar(APP / "tests/e2e.mjs", "async t => catalog(page, t)", "async () => {}"):
        medir("POL-E2E", "catálogo sem verificações", "REPROVADO", "plan expected 2 assertions but received 0")
    app_test = APP / "tests/app.test.ts"
    corpo = re.search(r"test\('AC-3 .*?async \(t: TestContext\) => \{(.*?)\n\}\);", app_test.read_text(encoding="utf8"), re.S)
    if not corpo:
        raise ValueError("Caso de persistência ausente")
    with alterar(app_test, corpo.group(1), "\n"):
        medir("POL-INTEGRATION", "persistência sem verificações", "REPROVADO", "plan expected 12 assertions but received 0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="reutilizar ambientes já preparados sem baixar pacotes")
    args = parser.parse_args()
    catalogo = (RAIZ / "fabrica/politicas.json").read_bytes()
    regras = {r["id"]: r for r in json.loads(catalogo)["politicas"] if r["id"] in ALVOS}
    if regras.keys() != ALVOS.keys():
        raise ValueError("Confira os identificadores dos seis exemplos")
    destino = RAIZ / "recibos"
    destino.mkdir(exist_ok=True)
    dados = dict(sistema=platform.system(), python=platform.python_version(),
                 node=subprocess.check_output(["node", "-v"], text=True).strip(),
                 commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=RAIZ, text=True).strip(),
                 catalogo=sha256(catalogo).hexdigest(), medidas=[])
    arquivos = subprocess.check_output(["git", "ls-files", "-z", "--", SIM, APP], cwd=RAIZ).decode().split("\0")
    hashes = {p: sha256((RAIZ / p).read_bytes()).hexdigest() for p in arquivos if p}
    dados["fontes"] = hashes
    try:
        # Caminhos do TEMP com '#' quebram a resolução dos recursos CSS pelo Vite.
        with TemporaryDirectory(prefix="seis-", dir=destino) as tmp, chdir(tmp):
            for p in hashes:
                Path(p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(RAIZ / p, p)
            if args.local:
                for pasta in (SIM / ".venv", APP / "node_modules"):
                    shutil.copytree(RAIZ / pasta, pasta, symlinks=True,
                                    ignore=shutil.ignore_patterns("__pycache__", ".vite", ".cache"))
            else:
                preparar()
            campanha(dados, regras)
            dados["intactos"] = all(sha256(Path(p).read_bytes()).hexdigest() == h for p, h in hashes.items())
            if (not dados["intactos"] or len(dados["medidas"]) != 22
                    or any(not r["confirmado"] for r in dados["medidas"])):
                raise SystemExit("Verificações divergentes. Consulte o recibo.")
    finally:
        (destino / "estabilidade.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
