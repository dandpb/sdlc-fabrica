"""Prova indutiva do controle de políticas para uma regra e um conjunto de arquivos.

As sequências são inteiros positivos estritamente crescentes. Zero significa ausência.
Pressupomos um catálogo obrigatório, documentos e recibos íntegros. A prova compara a
consulta por sequência com duas flags mantidas por eventos. A comparação contra o
Python real é uma verificação diferencial separada, em históricos concretos.
"""

from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import z3

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fabrica import fluxo


@dataclass(frozen=True)
class Estado:
    candidato: z3.ArithRef | int
    checagem: z3.ArithRef | int
    rodada: z3.ArithRef | int
    # Candidato da última dispensa para a regra e os arquivos em questão.
    dispensado: z3.ArithRef | int
    vigente: z3.BoolRef | bool
    liberada: z3.BoolRef | bool

    def passo(self, acao, seq):
        if acao == "candidatar":
            return replace(self, candidato=seq, vigente=False, liberada=False)
        if acao == "checar":
            return replace(self, checagem=seq, vigente=False)
        if acao == "verificar":
            return replace(self, rodada=seq, vigente=True)
        if acao == "dispensar":
            return replace(self, dispensado=self.candidato, liberada=True)
        raise ValueError(acao)

    def rodada_atual(self):
        return z3.And(self.rodada > self.candidato, self.rodada > self.checagem)

    def invariante(self):
        return z3.And(self.candidato > 0, self.checagem >= 0, self.rodada >= 0,
                      self.dispensado >= 0, self.dispensado <= self.candidato,
                      self.vigente == self.rodada_atual(),
                      self.liberada == (self.dispensado == self.candidato))

    def aceita(self, falhou, dispensavel, mutante=False):
        # O mutante considera suficiente qualquer dispensa dos mesmos arquivos.
        vale = self.dispensado > 0 if mutante else self.dispensado == self.candidato
        return z3.And(self.rodada_atual(), z3.Or(z3.Not(falhou), z3.And(dispensavel, vale)))


def _consulta(nome, *formulas):
    solver = z3.Solver()
    solver.set(timeout=5_000)
    solver.add(*formulas)
    resultado = solver.check()
    if resultado == z3.unknown:
        raise RuntimeError(f"Z3 inconclusivo em {nome}: {solver.reason_unknown()}")
    return solver.model() if resultado == z3.sat else None


def _historico(inicio, dispensa, rodada, falhou, dispensavel):
    """Projeção do histórico lido pelo gate. Inclui dispensas alheias ou inválidas."""
    arquivos = {"produto": "a" * 64}
    atual = inicio + 4
    rodada_seq = {"anterior": inicio + 1, "vencida": atual + 1, "vigente": atual + 3}[rodada]
    eventos = [
        {"evento": "candidato-registrado", "seq": inicio, "arquivos": arquivos},
        {"evento": "plano-registrado", "seq": inicio + 3},
        {"evento": "candidato-registrado", "seq": atual, "arquivos": arquivos},
        {"evento": "checagem", "seq": atual + 2, "candidato": atual},
        {"evento": "verificacao-politicas", "seq": rodada_seq,
         "candidato": inicio if rodada == "anterior" else atual,
         "candidato_arquivos": arquivos, "politicas_reprovadas": [
             {"id": "A", "dispensavel": dispensavel}
         ] if falhou else []},
    ]
    if dispensa != "ausente":
        concedida = inicio if dispensa == "anterior" else atual
        eventos.append({"evento": "dispensa-politica", "seq": inicio + 2 if dispensa == "anterior" else atual + 4,
                        "politica": "B" if dispensa == "outra" else "A",
                        "candidato": concedida, "candidato_arquivos":
                        {"produto": "b" * 64} if dispensa == "arquivos" else arquivos})
    eventos.sort(key=lambda e: e["seq"])
    modelo = Estado(inicio, 0, 0, 0, False, False)
    acoes = {"candidato-registrado": "candidatar", "checagem": "checar",
             "verificacao-politicas": "verificar"}
    for evento in eventos[1:]:
        tipo = evento["evento"]
        if tipo in acoes:
            modelo = modelo.passo(acoes[tipo], evento["seq"])
        elif (tipo == "dispensa-politica" and evento["politica"] == "A"
              and evento["candidato_arquivos"] == arquivos):
            modelo = modelo.passo("dispensar", evento["seq"])
    return modelo, {"candidato": {"seq": atual, "arquivos": arquivos}, "eventos": eventos}


def _real(execucao, estado, metadados, vigente):
    rodada = next(e for e in estado["eventos"] if e["evento"] == "verificacao-politicas")
    rodada.update(metadados)
    try:
        execucao._validar_gate_politicas(estado)
    except fluxo.ErroPoliticasReprovadas:
        return False
    except fluxo.ErroFluxo:
        # Se a rodada é vigente, só uma reprovação de política explica a recusa.
        if vigente:
            raise
        return False
    return True


def _comparar(inicio):
    """Exercita a implementação com arquivos temporários e classes de igualdade distintas."""
    aceitos = recusados = 0
    with TemporaryDirectory(prefix="sdlc-z3-") as tmp:
        raiz = Path(tmp)
        execucao = fluxo.Execucao(raiz, "z3")
        execucao.pasta.mkdir(parents=True)
        for nome in ("intent.md", "spec.md", "plan.md", "recibo.json"):
            (execucao.pasta / nome).write_text("{}", encoding="utf-8")
        catalogo = raiz / "fabrica/politicas.json"
        catalogo.write_text(
            '{"politicas": [{"id": "A", "tipo": "path_hygiene", "dispensavel": true},'
            ' {"id": "B", "tipo": "path_hygiene", "dispensavel": true}]}', encoding="utf-8")
        metadados = {"documentos": execucao.documentos(), "catalogo_caminho": "fabrica/politicas.json",
                     "catalogo_hash": fluxo.resumo_arquivo(catalogo), "evidencia_arquivo": "recibo.json",
                     "evidencia_hash": fluxo.resumo_arquivo(execucao.pasta / "recibo.json")}
        for caso in product((inicio, 2**65), ("ausente", "anterior", "atual", "outra", "arquivos"),
                            ("anterior", "vencida", "vigente"), ((False, False), (True, False), (True, True))):
            n, dispensa, rodada, (falhou, dispensavel) = caso
            modelo, estado = _historico(n, dispensa, rodada, falhou, dispensavel)
            esperado = z3.is_true(z3.simplify(modelo.aceita(falhou, dispensavel)))
            observado = _real(execucao, estado, metadados, modelo.vigente)
            if esperado != observado:
                raise AssertionError(f"Divergência em {caso}: Z3={esperado}, fábrica={observado}")
            aceitos += int(observado)
            recusados += int(not observado)
    return {"aceitos": aceitos, "recusados": recusados}


def verificar(mutante=False) -> dict:
    """Toda obrigação verifica primeiro se suas hipóteses admitem ao menos um estado."""
    c, q, r, d, n = z3.Ints("candidato checagem rodada dispensado proximo")
    atual = Estado(c, q, r, d, *z3.Bools("vigente liberada"))
    falhou, dispensavel = z3.Bools("falhou dispensavel")
    propriedades = []

    def provar(nome, hipoteses, tese):
        if _consulta(nome, hipoteses) is None:
            raise AssertionError(f"Hipóteses impossíveis em {nome}")
        contra = _consulta(nome, hipoteses, z3.Not(tese))
        if contra is not None:
            raise AssertionError(f"Contraexemplo em {nome}: {contra}")
        propriedades.append(nome)

    provar("base", c > 0, Estado(c, 0, 0, 0, False, False).invariante())
    passo = z3.And(atual.invariante(), n > c, n > q, n > r)
    for acao in ("candidatar", "checar", "verificar", "dispensar"):
        provar(f"passo_{acao}", passo, atual.passo(acao, n).invariante())

    # Especificação independente por flags. As falhas são bloqueantes por padrão.
    bloqueio = z3.And(falhou, z3.Or(z3.Not(dispensavel), z3.Not(atual.liberada)))
    especificacao = z3.And(atual.vigente, z3.Not(bloqueio))
    provar("decisao", atual.invariante(), atual.aceita(falhou, dispensavel) == especificacao)

    # Replanejar preservando o conteúdo pode produzir outro candidato com os mesmos hashes.
    # A consulta usa uma sequência alcançável, incluindo uma nova rodada após a checagem.
    anterior = Estado(c, 0, 0, 0, False, False).passo("dispensar", c + 2)
    novo = anterior.passo("candidatar", c + 4).passo("checar", c + 6).passo("verificar", c + 7)
    provar("nova_dispensa_desbloqueia", c >= 3, novo.passo("dispensar", c + 8).aceita(True, True))
    testemunha = _consulta("dispensa_antiga", c >= 3, novo.aceita(True, True, mutante))
    if (testemunha is not None) != mutante:
        raise AssertionError(f"Resultado inesperado na recandidatura: {testemunha}")
    resultado = {"contraprova": testemunha is not None, "versao": z3.get_version_string(),
                 "propriedades": propriedades}
    inicio = 3
    if testemunha is not None:
        inicio = testemunha[c].as_long()
        resultado["testemunha"] = {
            campo: testemunha.eval(getattr(novo, campo)).as_long()
            for campo in ("dispensado", "candidato", "checagem", "rodada")
        }
    else:
        propriedades.append("dispensa_antiga_bloqueada")
    resultado["diferencial"] = _comparar(inicio)
    return resultado
