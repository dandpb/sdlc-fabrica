"""Consulta a mesma demanda pela CLI e pelo adaptador do Eve em uma edição real."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "fabrica"))
sys.path.insert(0, str(RAIZ / "eve/scripts"))
from fluxo import Execucao
from cenarios import criar


def verificar(raiz, controle):
    pasta = raiz / "fabrica"
    pasta.mkdir()
    shutil.copyfile(RAIZ / "fabrica/politicas.json", pasta / "politicas.json")
    criar(raiz, "pronta", False)
    motor = RAIZ / "fabrica/fluxo.py"
    if controle:
        guarda = '        exigir(not (self.pasta / ".em-uso").exists(), "Execução ocupada.")'
        codigo = motor.read_text(encoding="utf8")
        if codigo.count(guarda) != 2:
            raise RuntimeError("Atualize a mutação da guarda de gravação.")
        for nome in ("politicas.py", "revisao_pr.py"):
            shutil.copyfile(motor.parent / nome, pasta / nome)
        motor = pasta / "fluxo.py"
        motor.write_text(codigo.replace(guarda, ""), encoding="utf8")

    def cli(acao, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", motor, "--raiz", raiz, acao, "pronta", *args],
                              capture_output=True, encoding="utf8", timeout=30)

    def fotografia():
        return {p.relative_to(raiz): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
                for p in raiz.rglob("*")}

    def conferir(ocupada):
        antes = fotografia()
        orientar = cli("orientar", "--json")
        orientar.check_returncode()
        dados = json.loads(orientar.stdout)
        consulta = subprocess.run(
            ["node", "--input-type=module", "-e",
             "import {consultar} from './agent/lib/fabrica.ts'; console.log(JSON.stringify(await consultar('pronta')))"],
            cwd=RAIZ / "eve", env={**os.environ, "FABRICA_RAIZ": str(raiz), "FABRICA_PYTHON": sys.executable,
                                    "FABRICA_OFFLINE": "1"}, timeout=30, check=True, capture_output=True)
        parecer = json.loads(consulta.stdout)
        esperado = "BLOQUEADA" if ocupada else "PRONTA_PARA_ENTREGA"
        if parecer["veredito"] != esperado or dados["pronta_para_entrega"] != (not ocupada):
            raise RuntimeError("Divergência na orientação do Eve ou da CLI")
        if ocupada:
            rejeitada = cli("entregar", "--referencia", "local", "--prova", "Teste de exclusão")
            if rejeitada.returncode != 2 or "ocupada" not in rejeitada.stderr:
                raise RuntimeError("Entrega não foi recusada pela gravação")
        resultado = cli("prontidao")
        if antes != fotografia():
            raise RuntimeError("Consulta ou recusa alterou arquivos")
        if ocupada and resultado.returncode == 0 and "pronto para entrega" in resultado.stdout:
            return False
        if resultado.returncode != (2 if ocupada else 0) or (ocupada and "ocupada" not in resultado.stderr):
            raise RuntimeError("Falha de prontidão por outro motivo")
        return True

    conferir(False)
    with Execucao(raiz, "pronta").editar():
        protegido = conferir(True)
    conferir(False)
    if not protegido:
        sys.exit("Prontidão indevida durante escrita")
    print("Prontidão, orientação, Eve, entrega, leitura sem efeitos e recuperação conferidos.")


if __name__ == "__main__":
    with TemporaryDirectory() as pasta:
        verificar(Path(pasta).resolve(), os.environ.get("FABRICA_CONTRAPROVA") == "1")
