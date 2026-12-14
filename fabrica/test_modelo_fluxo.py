"""Compara sequências reproduzíveis de ações com um modelo de aceite independente."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from io import StringIO
import json
from pathlib import Path
from random import Random
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import fluxo
else:
    import fluxo


CHECAGENS = {"ok1": ("AC-1", 0), "ok2": ("AC-2", 0), "falha1": ("AC-1", 1), "falha2": ("AC-2", 1)}
ADULTERACOES = {"adulterar": "AC-1", "adulterar2": "AC-2"}
REVISAO = {"planejar", "candidatar", "politicas", "aprovar", "bloquear", *CHECAGENS}
PERMITIDAS = {
    "triagem": {"planejar"},
    "construcao": {"planejar", "candidatar"},
    "verificacao": REVISAO,
    "pronta": REVISAO | {"prontidao", "entregar"},
    "entregue": {"fechar"},
    "fechada": set(),
}


@dataclass
class Modelo:
    # O modelo usa números de versão e um conjunto de critérios, sem consultar
    # hashes, recibos, histórico ou transições implementadas pela fábrica.
    fase: str = "triagem"
    versao: int = 0
    candidato: int | None = None
    aceitos: set[str] = field(default_factory=set)
    politicas: bool = False
    recibos_divergentes: set[str] = field(default_factory=set)

    def aplicar(self, acao):
        if acao == "mudar":
            self.versao += 1
            return 0
        if acao in ADULTERACOES:
            if ADULTERACOES[acao] in self.aceitos:
                self.recibos_divergentes.add(ADULTERACOES[acao])
            return 0
        if acao not in PERMITIDAS[self.fase]:
            return 2
        if acao == "fechar":
            self.fase = "fechada"
            return 0
        if acao in ("planejar", "candidatar"):
            if acao == "candidatar" and self.candidato == self.versao:
                return 0
            self.candidato = None if acao == "planejar" else self.versao
            self.fase = "construcao" if self.candidato is None else "verificacao"
            self.aceitos.clear()
            self.politicas = False
            self.recibos_divergentes.clear()
            return 0
        if self.candidato != self.versao:
            return 2
        if acao in CHECAGENS:
            self.fase = "verificacao"
            self.politicas = False
            criterio, codigo = CHECAGENS[acao]
            self.recibos_divergentes.discard(criterio)
            if codigo:
                self.aceitos.discard(criterio)
            else:
                self.aceitos.add(criterio)
            return codigo
        if acao == "politicas":
            self.politicas = True
            return 0
        if acao == "bloquear" or self.aceitos != {"AC-1", "AC-2"}:
            self.fase = "verificacao"
            return 1
        if not self.politicas or self.recibos_divergentes:
            return 2
        self.fase = {"aprovar": "pronta", "prontidao": "pronta", "entregar": "entregue"}[acao]
        return 0


def sequencia(semente):
    sorteio = Random(semente)
    # Começar aprovado garante que cada perturbação exercite uma entrega antes válida.
    perturbacoes = ["mudar", "adulterar", "falha1", "falha2", "bloquear", "ok2", "planejar"]
    perturbacao = perturbacoes[semente % len(perturbacoes)]
    acoes = sorted(REVISAO) + ["mudar", "prontidao", "fechar"]
    return [
        sorteio.choice(acoes), "planejar", "candidatar", *sorteio.sample(["ok1", "ok2"], 2),
        "politicas", "aprovar", "prontidao", perturbacao, "prontidao", "entregar",
        "aprovar", *sorteio.choices(acoes, k=22),
        "candidatar", "ok1", "ok2", "politicas", "aprovar", "prontidao", "entregar",
        "fechar", sorteio.choice(acoes + ["entregar"]),
    ]


def verificador(comando, **kwargs):
    return CompletedProcess(comando, int(comando[1]), stdout="saída", stderr="")


def executar(execucao, acao):
    if acao in ADULTERACOES:
        estado = execucao.carregar()
        if estado.get("candidato"):
            evento = execucao.checagens_atuais(estado).get(ADULTERACOES[acao])
            if evento:
                (execucao.pasta / evento["evidencia_arquivo"]).write_bytes(b"{}")
        return 0
    if acao == "mudar":
        with (execucao.raiz / "produto.txt").open("ab") as produto:
            produto.write(b"+")
        return 0
    if acao in CHECAGENS:
        criterio, codigo = CHECAGENS[acao]
        comando = ["verificador", str(codigo)]
        return execucao.checar(SimpleNamespace(criterio=criterio, comando=comando, timeout=5))
    if acao in ("aprovar", "bloquear"):
        return execucao.revisar(SimpleNamespace(decisao=acao, evidencias="revisão local"))
    if acao == "politicas":
        return execucao.verificar_politicas(SimpleNamespace(politicas=None))
    args = SimpleNamespace(risco="baixo", decisao=None, arquivos=["produto.txt"],
                           ambiente="local", referencia="produto.txt", prova="teste local",
                           autorizacao=None, sinal="observado", retorno=None)
    return getattr(execucao, acao)(args) or 0


class ModeloFluxoTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        # Só o processo do produto é simulado. O fluxo grava e revalida recibos reais.
        processo = patch.object(fluxo.subprocess, "run", verificador)
        processo.start()
        self.addCleanup(processo.stop)

    def iniciar(self, nome):
        raiz = self.raiz / nome
        (raiz / "fabrica").mkdir(parents=True)
        (raiz / "fabrica/politicas.json").write_text(
            '{"politicas":[{"id":"caminhos","tipo":"path_hygiene","escopo":["*.txt"]}]}',
            encoding="utf-8",
        )

        (raiz / "produto.txt").write_bytes(b"base")
        execucao = fluxo.Execucao(raiz, nome)
        execucao.iniciar(SimpleNamespace(alvo=".", pedido="Conferir o produto"))
        (execucao.pasta / "spec.md").write_text("- [AC-1] Conteúdo.\n- [AC-2] Formato.\n", encoding="utf-8")
        return execucao

    def conferir_sequencia(self, semente):
        execucao = self.iniciar(f"modelo-{semente}")
        modelo = Modelo()
        passos = sequencia(semente)
        antes = execucao.arquivo.read_bytes()
        for indice, acao in enumerate(passos):
            esperado = modelo.aplicar(acao)
            try:
                codigo = executar(execucao, acao)
            except fluxo.ErroFluxo:
                codigo = 2
            trilha = f"semente={semente} " + " ".join(passos[:indice + 1])
            depois = execucao.arquivo.read_bytes()
            self.assertEqual((codigo, json.loads(depois)["fase"]), (esperado, modelo.fase), trilha)
            if esperado == 2 or acao == "prontidao":
                self.assertEqual(depois, antes, trilha)
            antes = depois

    def test_transicoes_geradas(self):
        with redirect_stdout(StringIO()), ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.conferir_sequencia, range(48)))

    def test_interrupcao_na_gravacao_preserva_ultima_versao_e_permite_retomar(self):
        with redirect_stdout(StringIO()):
            execucao = self.iniciar("interrupcao")
            for acao in ("planejar", "candidatar", "ok1", "ok2", "politicas", "aprovar"):
                self.assertEqual(executar(execucao, acao), 0)
            anterior = execucao.arquivo.read_bytes()
            with patch.object(Path, "replace", side_effect=OSError("gravação interrompida")):
                with self.assertRaisesRegex(OSError, "gravação interrompida"):
                    executar(execucao, "entregar")
            self.assertEqual(execucao.arquivo.read_bytes(), anterior)
            self.assertFalse((execucao.pasta / ".em-uso").exists())
            self.assertFalse(list(execucao.pasta.glob(".estado-*.tmp")))
            retomada = fluxo.Execucao(execucao.raiz, "interrupcao")
            self.assertEqual(executar(retomada, "prontidao"), 0)
            self.assertEqual(executar(retomada, "entregar"), 0)
            eventos = retomada.carregar()["eventos"]
            self.assertEqual(sum(ev["evento"] == "entrega" for ev in eventos), 1)


if __name__ == "__main__":
    unittest.main()
