"""Explora o modelo TLA+ e confere testemunhas de entrega na fábrica real."""

import json
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

from jdk4py import JAVA

if __package__:
    from .preparar import JAR, PASTA, conferir_jar
    from .repetir_trilha import repetir
else:
    from preparar import JAR, PASTA, conferir_jar
    from repetir_trilha import repetir


def _rodar(config):
    with TemporaryDirectory(prefix="tlc-fabrica-") as tmp:
        shutil.copyfile(PASTA / "Fluxo.tla", Path(tmp) / "Fluxo.tla")
        (Path(tmp) / "Fluxo.cfg").write_text(config, encoding="utf-8")
        return subprocess.run([
            str(JAVA), "-Dfile.encoding=UTF-8", "-XX:+UseParallelGC", "-Xmx384m",
            "-cp", str(JAR), "tlc2.TLC", "-workers", "1", "-fp", "0", "-seed", "42",
            "-config", "Fluxo.cfg", "Fluxo",
        ], cwd=tmp, text=True, capture_output=True, encoding="utf-8", errors="replace", timeout=60)


def _trilha(saida):
    """Lê o subconjunto de valores TLA+ das testemunhas curtas do TLC 2.19."""
    estados = []
    for numero, acao, corpo in re.findall(r"^State (\d+): <(\w+)[^\n]*>\n((?:/\\ [^\n]*\n)+)", saida, re.M):
        if int(numero) != len(estados) + 1:
            raise ValueError("Trilha TLC incompleta.")
        campos = dict(linha[3:].split(" = ", 1) for linha in corpo.splitlines())
        estado = {"acao": "Inicial" if acao == "Initial" else acao,
                  "autorizacao": {"TRUE": True, "FALSE": False}[campos["autorizacao"]]}
        for nome in ("fase", "destino"):
            estado[nome] = json.loads(campos[nome])
        for nome in ("originais", "divergentes"):
            bruto = campos[nome]
            if not bruto.startswith("{") or not bruto.endswith("}"):
                raise ValueError(f"Conjunto inválido em {nome}.")
            estado[nome] = sorted(json.loads("[" + bruto[1:-1] + "]"))
        estados.append(estado)
    if not estados or len(estados) != len(re.findall("^State ", saida, re.M)):
        raise ValueError("O TLC não produziu uma trilha legível.")
    return estados


def _erro(proc):
    return RuntimeError(f"Resultado inesperado do TLC (código {proc.returncode}). "
                        f"{(proc.stdout + proc.stderr).strip()[-1200:]}")


def _testemunha(config, invariante):
    proc = _rodar(config)
    erros = re.findall(r"^Error: Invariant (\w+) is violated\.$", proc.stdout, re.M)
    if proc.returncode != 12 or erros != [invariante]:
        raise _erro(proc)
    return _trilha(proc.stdout)


def verificar(mutante=False):
    conferir_jar()
    config = (PASTA / "Fluxo.cfg").read_text(encoding="utf-8")
    constante = "CONSTANT IgnorarRecibos = FALSE"
    exigidas = {constante, "SPECIFICATION Spec", "PROPERTY FechamentoDefinitivo",
                "INVARIANT Tipos", "INVARIANT RevisaoIntegra", "INVARIANT EntregaIntegra",
                "INVARIANT DestinoValido"}
    if {linha.strip() for linha in config.splitlines() if linha.strip()} != exigidas:
        raise ValueError("Configuração do TLC divergente das propriedades esperadas.")
    if mutante:
        estados = _testemunha(config.replace(constante, "CONSTANT IgnorarRecibos = TRUE"), "EntregaIntegra")
        replay = repetir(estados)
        if replay["resultado"] != "recibo_rejeitado":
            raise AssertionError("A fábrica precisa rejeitar a entrega com recibo divergente.")
        return {"contraprova": True, "invariante": "EntregaIntegra",
                "acoes": [e["acao"] for e in estados], "reexecucao": replay}

    proc = _rodar(config)
    contagem = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left on queue\.", proc.stdout)
    profundidade = re.search(r"The depth of the complete state graph search is (\d+)\.", proc.stdout)
    if (proc.returncode or "Model checking completed. No error has been found." not in proc.stdout
            or not contagem or not profundidade):
        raise _erro(proc)
    fechamentos = []
    for destino, sentinela in (("local", "NuncaFechadaLocal"), ("externo", "NuncaFechadaExterna")):
        estados = _testemunha(f"{config}\nINVARIANT {sentinela}\n", sentinela)
        replay = repetir(estados)
        if replay["resultado"] != "fechada" or replay["destino"] != destino:
            raise AssertionError(f"Fechamento {destino} não reproduzido.")
        fechamentos.append(replay)
    return {"contraprova": False, "gerados": int(contagem[1]), "estados_distintos": int(contagem[2]),
            "profundidade": int(profundidade[1]), "fechamentos": fechamentos}
