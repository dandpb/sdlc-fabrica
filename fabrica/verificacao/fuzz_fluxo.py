"""Fuzzing diferencial do ciclo de aceite, com redução e reprodução por ações."""

import argparse
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from random import Random
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from hypothesis import Phase, configuration, find, settings, strategies as st
from hypothesis.errors import NoSuchExample

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fabrica import fluxo
from fabrica.test_modelo_fluxo import ADULTERACOES, CHECAGENS, Modelo, PERMITIDAS, executar


BASE = ("planejar", "candidatar")
PRONTA = BASE + ("ok1", "ok2", "politicas", "aprovar")
ACOES = sorted(set.union(*PERMITIDAS.values()) | {
    "mudar", *ADULTERACOES, "catalogo", "fraco", "outro-erro", "sem-contraprova",
})
# Garantem cobertura de decisões importantes mesmo com orçamento de geração pequeno.
CORPUS = (
    PRONTA + ("entregar", "fechar", "planejar"),
    PRONTA + ("adulterar", "entregar", "ok1", "politicas", "aprovar"),
    PRONTA + ("adulterar2", "entregar", "ok1", "politicas", "aprovar", "ok2", "politicas", "aprovar"),
    PRONTA + ("mudar", "entregar", "candidatar", "aprovar"),
    PRONTA + ("catalogo", "prontidao", "politicas", "entregar"),
    BASE + ("ok2", "sem-contraprova", "fraco", "outro-erro", "politicas", "aprovar"),
)


class _PoliticasAntigas(fluxo.Execucao):
    """Regressão local à instância. A rodada ignora checagens feitas depois dela."""

    def _validar_gate_politicas(self, estado):
        sem_checagens = [e for e in estado["eventos"] if e["evento"] != "checagem"]
        super()._validar_gate_politicas({**estado, "eventos": sem_checagens})


def _processo(comando, *, env, **kwargs):
    """Só o processo externo é simulado. Os eventos e recibos vão ao disco."""
    acao = comando[1]
    if env.get("FABRICA_CONTRAPROVA") == "1":
        erro = "causa alheia" if acao == "outro-erro" else "soma incorreta"
        return CompletedProcess(comando, int(acao != "fraco"), "", erro)
    return CompletedProcess(comando, int(acao.startswith("falha")), "5", "")


def _aplicar(modelo, acao):
    if acao == "catalogo":
        modelo.politicas = False
        return 0
    if acao == "sem-contraprova":
        return 2
    if acao in ("fraco", "outro-erro"):
        acao = "falha1"
    return modelo.aplicar(acao)


def _executar(execucao, acao):
    if acao == "catalogo":
        with (execucao.raiz / "fabrica/politicas.json").open("ab") as arquivo:
            arquivo.write(b"\n")
        return 0
    if acao in CHECAGENS or acao in ("fraco", "outro-erro", "sem-contraprova"):
        criterio = CHECAGENS[acao][0] if acao in CHECAGENS else "AC-1"
        critica = criterio == "AC-1" and acao != "sem-contraprova"
        return execucao.checar(SimpleNamespace(
            criterio=criterio, comando=["verificador", acao], timeout=5,
            contraprova="soma incorreta" if critica else None,
        ))
    return executar(execucao, acao)


def reproduzir(acoes, *, mutante=False):
    """Reaplica uma trilha sem depender da semente ou da versão do gerador."""
    acoes = list(acoes)
    if not acoes or any(acao not in ACOES for acao in acoes):
        raise ValueError(f"Use uma sequência não vazia com ações de {ACOES}.")
    contagem = Counter()
    fases = {"triagem"}
    divergencia = None
    with TemporaryDirectory(prefix="fuzz-fabrica-") as pasta, redirect_stdout(StringIO()), \
            patch.object(fluxo, "subprocess", SimpleNamespace(run=_processo)):
        raiz = Path(pasta)
        (raiz / "fabrica").mkdir()
        (raiz / "fabrica/politicas.json").write_text(
            '{"politicas":[{"id":"caminhos","tipo":"path_hygiene","escopo":["*.txt"]}]}', encoding="utf-8")
        (raiz / "produto.txt").write_text("5", encoding="utf-8")
        execucao = (_PoliticasAntigas if mutante else fluxo.Execucao)(raiz, "fuzz")
        execucao.iniciar(SimpleNamespace(alvo=".", pedido="Conferir soma"))
        (execucao.pasta / "spec.md").write_text(
            "- [AC-1] [crítico] Soma.\n- [AC-2] Formato.\n", encoding="utf-8")
        modelo = Modelo()
        antes = execucao.arquivo.read_bytes()
        for passo, acao in enumerate(acoes, 1):
            esperado = _aplicar(modelo, acao)
            try:
                codigo = _executar(execucao, acao)
            except fluxo.ErroFluxo:
                codigo = 2
            depois = execucao.arquivo.read_bytes()
            fase = json.loads(depois)["fase"]
            fases.add(fase)
            contagem[f"{acao}/{codigo}"] += 1
            if (codigo, fase) != (esperado, modelo.fase) or (
                (esperado == 2 or acao == "prontidao") and antes != depois
            ):
                divergencia = {"acao": acao, "esperado": [esperado, modelo.fase],
                               "observado": [codigo, fase], "estado_alterado": antes != depois}
                break
            antes = depois
    return {"passos": passo, "fases": sorted(fases), "decisoes": dict(contagem), "divergencia": divergencia}


def _trilhas():
    # Prefixos válidos levam a fases profundas. O corpo livre também alcança sequências inválidas.
    prefixo = st.sampled_from((BASE + ("ok1", "ok2", "politicas", "ok1"), (), BASE, PRONTA,
                              BASE + ("ok2", "ok1"), PRONTA + ("mudar", "candidatar")))
    meio = st.lists(st.sampled_from(ACOES), max_size=16)
    fim = st.sampled_from((("aprovar",), (), ("prontidao", "entregar"), ("politicas", "aprovar"),
                           ("ok2", "ok1", "politicas", "aprovar", "entregar", "fechar")))
    return st.builds(lambda a, b, c: a + tuple(b) + c or ("aprovar",), prefixo, meio, fim)


def _reduzir(acoes, divergencia, executar_caso):
    # Hypothesis reduz os sorteios. Aqui também se retiram ações dos blocos fixos.
    while len(acoes) > 1:
        for i in range(len(acoes)):
            menor = acoes[:i] + acoes[i + 1:]
            if executar_caso(menor)["divergencia"] == divergencia:
                acoes = menor
                break
        else:
            break
    return acoes


def verificar(mutante=False, *, semente=20261213, exemplos=40):
    if exemplos < 1:
        raise ValueError("Informe ao menos um exemplo.")
    decisoes = Counter()
    fases = set()
    geradas = set()

    def rodar(acoes):
        geradas.add(acoes)
        try:
            resultado = reproduzir(acoes, mutante=mutante)
        except Exception as erro:
            raise RuntimeError(f"Semente {semente}. Use --reproduzir {' '.join(acoes)}") from erro
        decisoes.update(resultado["decisoes"])
        fases.update(resultado["fases"])
        return resultado["divergencia"] is not None

    trilha = next((acoes for acoes in CORPUS if rodar(acoes)), None)
    if trilha is None:
        anterior = configuration.storage_directory(intent_to_write=False).home_directory
        with TemporaryDirectory(prefix="hypothesis-fabrica-") as cache:
            configuration.set_hypothesis_home_dir(cache)
            try:
                trilha = find(_trilhas(), rodar, random=Random(semente), settings=settings(
                    max_examples=exemplos, database=None, deadline=None, phases=(Phase.generate, Phase.shrink),
                ))
            except NoSuchExample:
                if mutante:
                    raise AssertionError("A regressão de políticas antigas não foi detectada.")
            finally:
                configuration.set_hypothesis_home_dir(anterior)
    relatorio = {
        "semente": semente, "limite_exemplos": exemplos, "corpus": len(CORPUS),
        "trilhas_distintas": len(geradas), "passos": sum(decisoes.values()), "fases": sorted(fases),
        "entregas_aceitas": decisoes["entregar/0"], "entregas_recusadas": decisoes["entregar/2"],
        "contraprova": False,
    }
    if trilha is None:
        return relatorio
    divergencia = reproduzir(trilha, mutante=mutante)["divergencia"]
    if divergencia is None:
        raise AssertionError(f"Divergência instável na semente {semente}: {trilha}")
    minima = _reduzir(trilha, divergencia, lambda a: reproduzir(a, mutante=mutante))
    if (not mutante or divergencia["acao"] != "aprovar"
            or divergencia["esperado"] != [2, "verificacao"] or divergencia["observado"] != [0, "pronta"]
            or reproduzir(minima)["divergencia"] is not None):
        raise AssertionError(f"Semente {semente}. Use --reproduzir {' '.join(minima)}. {divergencia}")
    return {**relatorio, "contraprova": True, "testemunha": list(minima), "divergencia": divergencia}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reproduzir", nargs="+", choices=ACOES, required=True)
    parser.add_argument("--mutante", action="store_true")
    args = parser.parse_args()
    resultado = reproduzir(args.reproduzir, mutante=args.mutante)
    print(json.dumps(resultado, ensure_ascii=False))
    raise SystemExit(int(resultado["divergencia"] is not None))
