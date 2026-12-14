"""Confronta as trilhas de fechamento e de recibo divergente do TLC com a fábrica."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import fluxo
finally:
    sys.path.pop(0)


VERIFICADOR = """import json, os, sys
from pathlib import Path

itens = json.loads(Path('soma.json').read_text(encoding='utf-8'))
if os.getenv('FABRICA_CONTRAPROVA') == '1':
    itens['total'] += 1
if not all(type(n) is int for n in itens.values()):
    raise SystemExit('Valor inválido')
if sys.argv[1] == 'AC-2' and itens['a'] + itens['b'] != itens['total']:
    raise SystemExit('Soma divergente')
"""


def _iniciar(raiz):
    alvo = raiz / "projeto"
    alvo.mkdir()
    (alvo / "soma.json").write_text('{"a": 2, "b": 3, "total": 5}', encoding="utf-8")
    (alvo / "verificar.py").write_text(VERIFICADOR, encoding="utf-8")
    execucao = fluxo.Execucao(raiz, "trilha")
    execucao.iniciar(SimpleNamespace(alvo="projeto", pedido="Conferir a soma da fixture."))
    (raiz / "fabrica/politicas.json").write_text(json.dumps({
        "politicas": [{"id": "POL-NO-NOOP-VERIFIER", "tipo": "no_noop_verifier", "modo": "enforced"}]
    }), encoding="utf-8")
    (execucao.pasta / "spec.md").write_text(
        "- [AC-1] Todos os valores são inteiros.\n- [AC-2] [crítico] A soma confere.\n", encoding="utf-8"
    )
    (execucao.pasta / "plan.md").write_text("- Induzir total uma unidade maior.\n", encoding="utf-8")
    return execucao


def _entregar(execucao, passo, estado, divergencia):
    """A CLI só grava uma referência. O destino externo também é uma simulação local."""
    ambiente = passo["destino"]
    if ambiente not in ("local", "externo") or (ambiente == "externo" and not passo["autorizacao"]):
        raise ValueError("Destino ou autorização inválida na trilha.")
    try:
        execucao.entregar(SimpleNamespace(
            ambiente=ambiente, autorizacao="simulada" if passo["autorizacao"] else None,
            referencia="soma.json", prova="Simulação isolada do registro de entrega.",
        ))
    except fluxo.ErroFluxo as erro:
        if not divergencia or not str(erro).startswith(f"Evidência de {divergencia} divergente:"):
            raise
        if execucao.carregar() != estado:
            raise RuntimeError("Rejeitar a entrega alterou o estado da fábrica.") from erro
        return True
    if divergencia:
        raise RuntimeError("A fábrica entregou com recibo divergente.")
    return False


def repetir(estados):
    """Reproduz as testemunhas mínimas do TLC, inclusive a rejeição do mutante."""
    if not estados or estados[0]["acao"] != "Inicial" or estados[0]["fase"] != "triagem":
        raise ValueError("A trilha precisa começar em triagem.")
    with TemporaryDirectory(prefix="fabrica-trilha-") as pasta, redirect_stdout(StringIO()):
        execucao = _iniciar(Path(pasta))
        estado = execucao.carregar()
        aceitos = set()
        divergencia = None
        if estado["fase"] != estados[0]["fase"] or estados[0]["originais"] or estados[0]["divergentes"]:
            raise RuntimeError("O estado inicial da fábrica diverge da trilha.")
        for indice, passo in enumerate(estados[1:], 2):
            acao = passo["acao"]
            if acao == "Planejar":
                execucao.planejar(SimpleNamespace(risco="baixo", decisao=None))
            elif acao == "Candidatar":
                execucao.candidatar(SimpleNamespace(arquivos=["soma.json", "verificar.py"]))
            elif acao == "Checar":
                ac, = set(passo["originais"]) - aceitos
                codigo = execucao.checar(SimpleNamespace(
                    criterio=ac, timeout=15, contraprova="Soma divergente" if ac == "AC-2" else None,
                    comando=[sys.executable, "-B", "-X", "utf8", "verificar.py", ac],
                ))
                if codigo:
                    raise RuntimeError(f"A checagem de {ac} falhou durante a reprodução.")
            elif acao == "VerificarPoliticas":
                if execucao.verificar_politicas(SimpleNamespace(politicas=None)):
                    raise RuntimeError("A política rejeitou o verificador da trilha.")
            elif acao == "Aprovar":
                if execucao.revisar(SimpleNamespace(decisao="aprovar", evidencias="Trilha TLC")):
                    raise RuntimeError("A revisão da trilha foi bloqueada.")
            elif acao == "Alterar":
                divergencia, = passo["divergentes"]
                evento = execucao.checagens_atuais(estado)[divergencia]
                with (execucao.pasta / evento["evidencia_arquivo"]).open("ab") as recibo:
                    recibo.write(b"\n")
            elif acao == "Entregar":
                if passo["divergentes"] != ([divergencia] if divergencia else []):
                    raise ValueError("Divergência de recibo inesperada no estado de entrega.")
                if _entregar(execucao, passo, estado, divergencia):
                    if indice != len(estados) or passo["fase"] != "entregue" or estado["fase"] != "pronta":
                        raise ValueError("O contraexemplo não termina na tentativa de entrega.")
                    return {"resultado": "recibo_rejeitado", "criterio": divergencia,
                            "fase_real": estado["fase"], "estados": indice}
            elif acao == "Fechar":
                execucao.fechar(SimpleNamespace(sinal="Entrega simulada conferida", retorno=None))
            else:
                raise ValueError(f"Ação inesperada no estado {indice}: {acao}")

            estado = execucao.carregar()
            provas = execucao.checagens_atuais(estado) if "candidato" in estado else {}
            aceitos = {ac for ac, evento in provas.items() if evento["codigo"] == 0}
            if estado["fase"] != passo["fase"] or aceitos != set(passo["originais"]):
                raise RuntimeError(f"Fase ou critérios divergentes no estado {indice} ({acao}).")
        if estado["fase"] != "fechada":
            raise ValueError("A trilha terminou antes do fechamento.")
        entrega = next(ev for ev in estado["eventos"] if ev["evento"] == "entrega")
        if (entrega["ambiente"] != passo["destino"]
                or bool(entrega["autorizacao"]) != passo["autorizacao"]):
            raise RuntimeError("Destino ou referência divergente no registro da entrega.")
        return {"resultado": "fechada", "destino": entrega["ambiente"],
                "autorizacao": bool(entrega["autorizacao"]), "estados": len(estados)}
