"""Avalia a matriz em pasta descartável. Só o resumo por lista positiva pode sair no CI."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parents[1]
CASOS = ("entrega-pequena", "recuperacao-media", "entrega-grande", "tempo-excedido",
         "verificador-trivial", "catalogo-e-autorizacao", "evidencia-ausente-na-revisao",
         "evidencia-alterada-apos-revisao")
FONTES = ("fluxo.py", "politicas.py", "revisao_pr.py", "politicas.json")
BATERIA = ("avaliar.py", "casos_controle.py", "casos_entrega.py")


def hashes(pasta, nomes):
    return {nome: sha256((pasta / nome).read_bytes()).hexdigest() for nome in nomes}


def resumir(dados, codigo):
    fontes = hashes(RAIZ / "fabrica", FONTES)
    bateria = hashes(RAIZ / "fabrica/avaliacao", BATERIA)
    erros = []
    casos = dados.get("casos", [])
    if not isinstance(casos, list) or not all(isinstance(c, dict) for c in casos):
        casos = []
    if len(casos) != len(CASOS) or {c.get("id") for c in casos if isinstance(c.get("id"), str)} != set(CASOS):
        erros.append("Matriz incompleta")
    if dados.get("versao") != 1 or dados.get("fabrica_sha256") != fontes or dados.get("bateria_sha256") != bateria:
        erros.append("Versão ou hashes divergentes")
    if codigo:
        erros.append(f"Executor saiu com código {codigo}")
    registros = []
    for nome in CASOS:
        encontrados = [c for c in casos if c.get("id") == nome]
        caso = encontrados[0] if len(encontrados) == 1 else {}
        duracao = caso.get("duracao_ms")
        estado = caso.get("status")
        metricas = caso.get("metricas")
        causa = None
        if len(encontrados) != 1:
            causa = "Caso ausente ou repetido"
        elif estado != "PASSOU":
            causa = "Asserção não atendida" if estado == "FALHOU" else "Erro de execução"
        elif not isinstance(metricas, dict) or metricas.get("fase_final") != "fechada":
            causa = "Ciclo não fechado"
        elif type(duracao) is not int or duracao < 0:
            causa = "Duração inválida"
        if causa:
            erros.append(f"{nome} · {causa}")
        registros.append(dict(id=nome, status=estado if estado in ("PASSOU", "FALHOU", "ERRO") and
                              (estado != "PASSOU" or not causa) else "ERRO",
                              duracao_ms=duracao if type(duracao) is int else None, causa=causa))
    return dict(versao=1, fabrica_sha256=fontes, bateria_sha256=bateria, casos=registros, erros=erros)


def main():
    contraprova = os.environ.get("FABRICA_CONTRAPROVA") == "1"
    with TemporaryDirectory(prefix="matriz-") as tmp:
        arquivo = Path(tmp) / "execucao.json"
        try:
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "fabrica/avaliacao/avaliar.py",
                                   "--saida", arquivo], cwd=RAIZ, capture_output=True, timeout=540)
            dados = json.loads(arquivo.read_bytes())
            if not isinstance(dados, dict):
                raise ValueError("Relatório inválido")
            codigo = proc.returncode
        except (OSError, ValueError, subprocess.TimeoutExpired):
            dados, codigo = {}, 2
    base = resumir(dados, codigo)
    # A segunda execução de checar deve preservar até os tempos da primeira.
    if not contraprova:
        destino = RAIZ / "recibos/matriz-resumo.json"
        destino.parent.mkdir(exist_ok=True)
        conteudo = (json.dumps({**base, "modo": "principal"}, ensure_ascii=False, indent=2) + "\n").encode("utf8")
        destino.write_bytes(conteudo)
        print("Resumo principal SHA-256", sha256(conteudo).hexdigest())
    for caso in base["casos"]:
        print(caso["id"], caso["status"], caso["duracao_ms"], "ms", caso["causa"] or "")
    if base["erros"]:
        print(*base["erros"], sep="\n", file=sys.stderr)
        return 2
    # O controle sempre usa dados da rodada real. Não publica o relatório bruto.
    incompleta = resumir({**dados, "casos": dados["casos"][:-1]}, 0)
    if "Matriz incompleta" not in incompleta["erros"]:
        raise RuntimeError("A ausência de um caso passou despercebida")
    for estado in ("FALHOU", "ERRO"):
        falha = {**dados["casos"][0], "status": estado, "detalhe": "conteudo-privado"}
        controle = resumir({**dados, "casos": [falha, *dados["casos"][1:]]}, 0)
        if not controle["erros"] or "conteudo-privado" in json.dumps(controle):
            raise RuntimeError("O controle de falha ou de privacidade não funcionou")
    if not resumir(dados, 1)["erros"]:
        raise RuntimeError("O código de erro foi ignorado")
    if contraprova:
        print(incompleta["erros"][0], file=sys.stderr)
        return 1
    print("Oito ciclos fechados. Ausência, falha, erro e saída anormal detectados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
