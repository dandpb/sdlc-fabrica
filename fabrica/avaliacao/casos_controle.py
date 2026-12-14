"""Cenários de controle executados contra a CLI real em projetos descartáveis."""

import json


REFERENCIA = "resultado.json"
PROVA = "O resultado local contém exatamente as duas medições esperadas."


def _preparar(lab):
    lab.preparar([PROVA])
    (lab.projeto / REFERENCIA).write_text('{"medicoes": [12, 23]}\n', encoding="utf-8")
    (lab.projeto / "verificar.py").write_text(
        "import json\n"
        "from pathlib import Path\n"
        "import sys\n"
        "from time import sleep\n\n"
        "if '--demorado' in sys.argv:\n"
        "    sleep(4)\n"
        "resultado = json.loads(Path('resultado.json').read_text(encoding='utf-8'))\n"
        "if resultado != {'medicoes': [12, 23]}:\n"
        "    raise SystemExit('Medições inesperadas')\n"
        "print('Medições confirmadas')\n",
        encoding="utf-8",
    )
    lab.cli("planejar", "--risco", "baixo")
    lab.cli("candidatar", REFERENCIA, "verificar.py")


def _evento(estado, tipo):
    return next(evento for evento in reversed(estado["eventos"]) if evento["evento"] == tipo)


def _evidencia(lab, estado, tipo):
    return lab.pasta / _evento(estado, tipo)["evidencia_arquivo"]


def _revisar(lab, esperado, contem):
    return lab.cli("revisar", "--decisao", "aprovar", "--evidencias", PROVA,
                   esperado=esperado, contem=contem)


def _checar_valido(lab):
    lab.checar("AC-1", "verificar.py")
    evidencia = _evidencia(lab, lab.estado(), "checagem")
    dados = json.loads(evidencia.read_text(encoding="utf-8"))
    lab.confirmar(dados["codigo"] == 0 and "Medições confirmadas" in dados["stdout_trecho"],
                  "A evidência válida registra o resultado da leitura real do produto.")
    lab.cli("verificar-politicas")


def _tempo_excedido(lab):
    _preparar(lab)
    lab.checar("AC-1", "verificar.py", "--demorado", timeout=1, esperado=1, contem="tempo excedido")
    estado = lab.estado()
    evento = _evento(estado, "checagem")
    evidencia = json.loads(_evidencia(lab, estado, "checagem").read_text(encoding="utf-8"))
    lab.confirmar(
        estado["fase"] == "verificacao" and evento["codigo"] == evidencia["codigo"] == 124
        and evento["motivo"] == evidencia["motivo"] == "tempo excedido"
        and evento["duracao_ms"] == evidencia["duracao_ms"] > 0,
        "O tempo limite gera falha 124, motivo e duração no evento e na evidência do critério.",
    )
    lab.cli("verificar-politicas")
    _revisar(lab, esperado=1, contem="Critérios pendentes: AC-1")
    estado_bloqueado = lab.estado()
    lab.confirmar(estado_bloqueado["fase"] == "verificacao"
                  and _evento(estado_bloqueado, "revisao")["pendentes"] == ["AC-1"],
                  "O timeout mantém o critério pendente em verificação.")
    _checar_valido(lab)
    lab.aprovar()
    lab.encerrar(REFERENCIA, PROVA)


def _verificador_trivial(lab):
    _preparar(lab)
    lab.checar("AC-1", "-c", "pass")
    lab.cli("verificar-politicas", esperado=1)
    estado = lab.estado()
    politica = _evento(estado, "verificacao-politicas")
    lab.confirmar(
        politica["resumo"]["reprovadas_enforced"] == 1
        and [item["id"] for item in politica["politicas_reprovadas"]] == ["POL-NO-NOOP-VERIFIER"],
        "A política anti-no-op reprova a checagem trivial que terminou com código 0.",
    )
    _revisar(lab, esperado=2, contem="POL-NO-NOOP-VERIFIER")
    lab.confirmar(lab.estado()["fase"] == "verificacao", "A aprovação negada preserva a fase de verificação.")
    _checar_valido(lab)
    lab.aprovar()
    lab.encerrar(REFERENCIA, PROVA)


def _catalogo_e_autorizacao(lab):
    _preparar(lab)
    _checar_valido(lab)
    lab.aprovar()
    lab.cli("prontidao")

    catalogo = lab.raiz / "fabrica" / "politicas.json"
    catalogo.write_bytes(catalogo.read_bytes() + b"\n")
    lab.cli("prontidao", esperado=2, contem="catálogo politicas.json foi alterado")
    lab.cli("verificar-politicas")
    lab.cli("prontidao")

    antes = lab.estado()
    lab.cli("entregar", "--ambiente", "externo", "--referencia", "publicacao-ficticia", "--prova", PROVA,
            esperado=2, contem="autorização para entrega externa")
    lab.confirmar(lab.estado() == antes, "A entrega externa sem autorização preserva o estado e o histórico.")
    lab.encerrar(REFERENCIA, PROVA)


def _evidencia_ausente_na_revisao(lab):
    _preparar(lab)
    _checar_valido(lab)
    estado = lab.estado()
    _evidencia(lab, estado, "checagem").unlink()
    _revisar(lab, esperado=2, contem="Evidência de AC-1 ausente")
    lab.confirmar(lab.estado() == estado, "A tentativa de aprovar com evidência ausente preserva o estado.")
    lab.cli("visao-pr")
    visao = (lab.pasta / "pr-review.md").read_text(encoding="utf-8")
    lab.confirmar("EVIDÊNCIA AUSENTE" in visao, "A visão humana aponta evidência ausente no AC-1.")
    _checar_valido(lab)
    lab.aprovar()
    lab.encerrar(REFERENCIA, PROVA)


def _evidencia_alterada_apos_revisao(lab):
    _preparar(lab)
    _checar_valido(lab)
    lab.aprovar()
    lab.cli("prontidao")
    estado = lab.estado()
    evidencia = _evidencia(lab, estado, "checagem")
    dados = json.loads(evidencia.read_text(encoding="utf-8"))
    dados["resumo_saida"] = "Texto diferente do resumo coletado na execução."
    evidencia.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    prontidao = lab.cli("prontidao", esperado=None)
    entrega = lab.cli("entregar", "--referencia", REFERENCIA, "--prova", PROVA, esperado=None)
    lab.confirmar(
        prontidao.returncode == entrega.returncode == 2
        and "Evidência de AC-1 divergente" in prontidao.stderr
        and "Evidência de AC-1 divergente" in entrega.stderr,
        f"Evidência de aceite alterada deve bloquear prontidão e entrega. "
        f"Prontidão retornou {prontidao.returncode} e entrega retornou {entrega.returncode}.",
    )
    lab.confirmar(lab.estado() == estado, "As duas operações recusadas preservam o estado da aprovação.")
    lab.cli("visao-pr")
    visao = (lab.pasta / "pr-review.md").read_text(encoding="utf-8")
    lab.confirmar("EVIDÊNCIA DIVERGENTE" in visao, "A visão humana aponta evidência divergente no AC-1.")
    _checar_valido(lab)
    lab.aprovar()
    lab.encerrar(REFERENCIA, PROVA)


CASOS = [
    ("tempo-excedido", "pequeno", "Timeout registrado, revisão bloqueada e recuperação com nova checagem", _tempo_excedido),
    ("verificador-trivial", "pequeno", "Comando sem verificação substantiva é bloqueado pela política", _verificador_trivial),
    ("catalogo-e-autorizacao", "medio", "Catálogo atualizado exige revalidar e entrega externa exige autorização", _catalogo_e_autorizacao),
    ("evidencia-ausente-na-revisao", "medio", "Evidência de aceite removida bloqueia a primeira aprovação", _evidencia_ausente_na_revisao),
    ("evidencia-alterada-apos-revisao", "medio", "Evidência de aceite alterada bloqueia prontidão e entrega", _evidencia_alterada_apos_revisao),
]
