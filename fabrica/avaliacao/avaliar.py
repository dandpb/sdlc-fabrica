"""Executa cenários sintéticos contra uma cópia isolada da CLI da fábrica."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from casos_controle import CASOS as CONTROLES
from casos_entrega import CASOS as ENTREGAS


PASTA = Path(__file__).resolve().parent
ARQUIVOS_FABRICA = ("fluxo.py", "politicas.py", "revisao_pr.py", "politicas.json")
ARQUIVOS_BATERIA = ("avaliar.py", "casos_entrega.py", "casos_controle.py")
LIMITE_COMANDO_S = 45
VERSAO = 1


def milissegundos(inicio):
    return round((monotonic() - inicio) * 1000)


class Laboratorio:
    def __init__(self, raiz, identificador, descricao, instantaneo):
        self.raiz = raiz
        self.id = identificador
        self.descricao = descricao
        self.projeto = raiz / "projeto"
        self.fabrica = raiz / "fabrica"
        self.pasta = self.fabrica / "execucoes" / identificador
        self.passos = []
        self.projeto.mkdir()
        self.fabrica.mkdir()
        for nome, conteudo in instantaneo.items():
            (self.fabrica / nome).write_bytes(conteudo)

    def confirmar(self, condicao, detalhe):
        self.passos.append({"verificacao": detalhe, "passou": bool(condicao)})
        if not condicao:
            raise AssertionError(detalhe)

    def cli(self, acao, *argumentos, esperado=0, contem=None):
        argv = [str(item) for item in argumentos]
        ambiente = os.environ.copy()
        for variavel in ("PYTHONPATH", "PYTHONOPTIMIZE", "PYTHONIOENCODING"):
            ambiente.pop(variavel, None)
        ambiente["PYTHONUTF8"] = "1"
        inicio = monotonic()
        passo = {"acao": acao, "argumentos": argv, "retorno_esperado": esperado, "trecho_esperado": contem}
        self.passos.append(passo)
        try:
            resultado = subprocess.run(
                [sys.executable, "-B", str(self.fabrica / "fluxo.py"), "--raiz", str(self.raiz),
                 acao, self.id, *argv],
                cwd=self.raiz, env=ambiente, capture_output=True, check=False,
                encoding="utf-8", errors="replace", timeout=LIMITE_COMANDO_S,
            )
        finally:
            passo["duracao_ms"] = milissegundos(inicio)
        passo["retorno"] = resultado.returncode
        saida = (resultado.stdout + resultado.stderr).replace(str(self.raiz), "<fixture>").strip()
        if acao != "status" or resultado.returncode != 0:
            passo["saida"] = saida[-800:]
        if esperado is not None and resultado.returncode != esperado:
            raise AssertionError(f"{acao}: esperado retorno {esperado}, obtido {resultado.returncode}. {saida[-400:]}")
        if contem is not None and contem not in saida:
            raise AssertionError(f"{acao}: saída sem {contem!r}. {saida[-400:]}")
        return resultado

    def preparar(self, criterios):
        self.cli("iniciar", "--alvo", "projeto", "--pedido", self.descricao)
        linhas = "\n".join(f"- [AC-{numero}] {criterio}" for numero, criterio in enumerate(criterios, 1))
        (self.pasta / "spec.md").write_text(f"# Especificação\n\n{linhas}\n", encoding="utf-8")
        (self.pasta / "plan.md").write_text(
            "# Plano\n\n## Próximos Passos\n\n1. Preparar a entrega e executar os verificadores.\n",
            encoding="utf-8",
        )

    def estado(self):
        return json.loads(self.cli("status", "--json").stdout)

    def checar(self, criterio, *argumentos, esperado=0, contem=None, timeout=None):
        opcoes = ["--timeout", timeout] if timeout is not None else []
        return self.cli("checar", *opcoes, criterio, "--", sys.executable, "-B", *argumentos,
                        esperado=esperado, contem=contem)

    def aprovar(self):
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Critérios exercitados no cenário sintético.")

    def encerrar(self, referencia, prova):
        self.cli("prontidao")
        self.cli("entregar", "--referencia", referencia, "--prova", prova)
        self.cli("fechar", "--sinal", "Entrega sintética conferida localmente.")
        self.confirmar(self.estado()["fase"] == "fechada", "A entrega termina na fase fechada.")

    def metricas(self):
        caminho = self.pasta / "estado.json"
        estado = json.loads(caminho.read_text(encoding="utf-8")) if caminho.is_file() else {}
        eventos = estado.get("eventos", [])
        checagens = [evento for evento in eventos if evento["evento"] == "checagem"]
        return {
            "fase_final": estado.get("fase"),
            "criterios": len(estado.get("plano", {}).get("criterios", [])),
            "arquivos_candidatos": len(estado.get("candidato", {}).get("arquivos", {})),
            "candidatos": sum(evento["evento"] == "candidato-registrado" for evento in eventos),
            "checagens": len(checagens),
            "checagens_reprovadas": sum(evento["codigo"] != 0 for evento in checagens),
            "revisoes_bloqueadas": sum(evento.get("resultado") == "bloqueada" for evento in eventos),
        }


def executar_caso(caso, instantaneo):
    identificador, porte, descricao, executar = caso
    inicio = monotonic()
    registro = {"id": identificador, "porte": porte, "descricao": descricao, "status": "PASSOU"}
    with TemporaryDirectory(prefix="avaliacao-fabrica-") as temporario:
        lab = Laboratorio(Path(temporario), identificador, descricao, instantaneo)
        try:
            executar(lab)
        except AssertionError as erro:
            registro.update(status="FALHOU", detalhe=str(erro))
        except Exception as erro:
            registro.update(status="ERRO", detalhe=f"{type(erro).__name__}: {erro}")
        registro["passos"] = lab.passos
        try:
            registro["metricas"] = lab.metricas()
        except (OSError, ValueError, TypeError, KeyError) as erro:
            registro.update(status="ERRO", detalhe=f"Estado ilegível: {erro}")
    registro["duracao_ms"] = milissegundos(inicio)
    return registro


def comparar(atual, anterior, caminho):
    if anterior.get("versao") != VERSAO:
        raise ValueError("A versão do relatório anterior difere da versão atual.")
    anteriores = {caso["id"]: caso for caso in anterior["casos"]}
    atuais = {caso["id"]: caso for caso in atual["casos"]}
    comparavel = (anterior["bateria_sha256"] == atual["bateria_sha256"]
                  and anterior["ambiente"] == atual["ambiente"]
                  and anteriores.keys() == atuais.keys())
    return {
        "referencia": caminho.name,
        "comparavel": comparavel,
        "adicionados": sorted(atuais.keys() - anteriores.keys()),
        "ausentes": sorted(anteriores.keys() - atuais.keys()),
        "mudancas": [
            {"id": identificador, "antes": anteriores[identificador]["status"], "depois": caso["status"]}
            for identificador, caso in atuais.items()
            if identificador in anteriores and caso["status"] != anteriores[identificador]["status"]
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origem", type=Path, default=PASTA.parents[1],
                        help="workspace com fabrica/fluxo.py e o catálogo a aferir")
    parser.add_argument("--saida", type=Path, help="novo arquivo JSON (o padrão fica em resultados/)")
    parser.add_argument("--comparar", type=Path, help="relatório JSON anterior")
    parser.add_argument("--caso", action="append", choices=[caso[0] for caso in ENTREGAS + CONTROLES],
                        help="executa um caso específico, pode ser repetido")
    args = parser.parse_args()
    inicio = monotonic()
    data = datetime.now(timezone.utc)
    destino = args.saida or PASTA / "resultados" / f"{data:%Y%m%dT%H%M%S}Z-{uuid4().hex[:8]}.json"
    if destino.exists():
        parser.error(f"Já existe um relatório em {destino}. Escolha outro arquivo.")
    try:
        instantaneo = {nome: (args.origem / "fabrica" / nome).read_bytes() for nome in ARQUIVOS_FABRICA}
        anterior = json.loads(args.comparar.read_text(encoding="utf-8")) if args.comparar else None
    except (OSError, ValueError) as erro:
        parser.error(str(erro))

    relatorio = {
        "versao": VERSAO,
        "inicio_utc": data.isoformat(),
        "ambiente": {"python": platform.python_implementation() + " " + platform.python_version(),
                     "sistema": platform.system(), "arquitetura": platform.machine(),
                     "limite_comando_s": LIMITE_COMANDO_S},
        "fabrica_sha256": {nome: sha256(conteudo).hexdigest() for nome, conteudo in instantaneo.items()},
        "bateria_sha256": {nome: sha256((PASTA / nome).read_bytes()).hexdigest() for nome in ARQUIVOS_BATERIA},
        "casos": [],
    }
    for caso in ENTREGAS + CONTROLES:
        if args.caso and caso[0] not in args.caso:
            continue
        resultado = executar_caso(caso, instantaneo)
        relatorio["casos"].append(resultado)
        print(f"{resultado['status']:7} {caso[0]} ({resultado['duracao_ms']} ms)", flush=True)
        if "detalhe" in resultado:
            print(f"        {resultado['detalhe']}", flush=True)
    relatorio["duracao_ms"] = milissegundos(inicio)
    relatorio["resumo"] = {status: sum(caso["status"] == status for caso in relatorio["casos"])
                           for status in ("PASSOU", "FALHOU", "ERRO")}
    try:
        if anterior is not None:
            relatorio["comparacao"] = comparar(relatorio, anterior, args.comparar)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("x", encoding="utf-8") as arquivo:
            json.dump(relatorio, arquivo, ensure_ascii=False, indent=2)
            arquivo.write("\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
        parser.error(f"Não foi possível concluir o relatório: {erro}")
    resumo = relatorio["resumo"]
    print(f"{resumo['PASSOU']} passaram, {resumo['FALHOU']} falharam, {resumo['ERRO']} erros de execução.")
    print(f"Relatório: {destino}")
    return int(bool(relatorio["resumo"]["FALHOU"] or relatorio["resumo"]["ERRO"]))


if __name__ == "__main__":
    raise SystemExit(main())
