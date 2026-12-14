"""Entregas sintéticas de três portes, com entradas e resultados conhecidos."""

import json
import subprocess
import sys
from textwrap import dedent


def _gravar(pasta, arquivos):
    for nome, conteudo in arquivos.items():
        (pasta / nome).write_text(dedent(conteudo).lstrip("\n"), encoding="utf-8")


def _aprovar_com_visao(lab, decisao=None):
    lab.cli("verificar-politicas")
    lab.aprovar()
    lab.cli("visao-pr")
    estado = lab.estado()
    candidato = estado["candidato"]
    visao = (lab.pasta / "pr-review.md").read_text(encoding="utf-8")
    linhas = visao.splitlines()
    lab.confirmar("| Fase atual | `pronta` |" in linhas and "| Prontidão | Pronto |" in linhas,
                  "A visão final de PR registra a prontidão confirmada")
    lab.confirmar(f"### Candidato Registrado (#{candidato['seq']})" in linhas
                  and all(f"| `{nome}` |" in visao for nome in candidato["arquivos"]),
                  "A visão final de PR registra o candidato aprovado e os seus arquivos")

    checagens = {evento["criterio"]: evento for evento in estado["eventos"]
                 if evento["evento"] == "checagem" and evento["candidato"] == candidato["seq"]}
    lab.confirmar(set(checagens) == set(estado["plano"]["criterios"])
                  and all(evento["evidencia_arquivo"] in visao and (lab.pasta / evento["evidencia_arquivo"]).is_file()
                          for evento in checagens.values()),
                  "A visão final de PR aponta para cada recibo de aceite do candidato aprovado")
    politica = next(evento for evento in reversed(estado["eventos"]) if evento["evento"] == "verificacao-politicas")
    lab.confirmar(politica["evidencia_arquivo"] in visao
                  and (lab.pasta / politica["evidencia_arquivo"]).is_file()
                  and "Válida para o candidato e documentos atuais" in visao
                  and "| POL-NO-NOOP-VERIFIER | enforced | PASSOU |" in visao,
                  "A visão final de PR inclui a política anti-no-op aprovada no recibo vigente")
    if decisao:
        lab.confirmar(f"| {decisao} | decisao | decidida |" in visao,
                      "A visão final de PR identifica a decisão sintética de escopo")


def entrega_pequena(lab):
    lab.preparar(["Converter títulos em identificadores ASCII estáveis, inclusive com acentos e pontuação."])
    lab.cli("planejar", "--risco", "baixo")
    arquivos = {
        "slug.py": '''
            import re
            import sys
            import unicodedata

            titulo = unicodedata.normalize("NFKD", sys.argv[1])
            ascii_titulo = titulo.encode("ascii", errors="ignore").decode("ascii").lower()
            print(re.sub(r"[^a-z0-9]+", "-", ascii_titulo).strip("-"))
        ''',
        "verificar.py": '''
            import subprocess
            import sys

            exemplos = {"  Café & Pão! ": "cafe-pao", "V2.1__ALFA": "v2-1-alfa", "?!": ""}
            for entrada, esperado in exemplos.items():
                observado = subprocess.check_output([sys.executable, "-B", "slug.py", entrada], text=True).strip()
                if observado != esperado:
                    raise SystemExit(f"{entrada!r}: esperado {esperado!r}, obtido {observado!r}")
            print("Três títulos convertidos conforme o contrato.")
        ''',
    }
    _gravar(lab.projeto, arquivos)
    lab.cli("candidatar", *arquivos)
    lab.checar("AC-1", "verificar.py")
    _aprovar_com_visao(lab)
    lab.encerrar("slug.py", "A CLI converteu três títulos com acentos, separadores e pontuação.")


def recuperacao_media(lab):
    lab.preparar([
        "Somar compras repetidas da mesma categoria em centavos inteiros.",
        "Excluir compras canceladas do resumo entregue.",
    ])
    lab.cli("planejar", "--risco", "moderado")
    implementacao = '''
        import csv
        import json
        from pathlib import Path
        import sys

        totais = {}
        with Path(sys.argv[1]).open(encoding="utf-8", newline="") as entrada:
            for linha in csv.DictReader(entrada):
                if linha["status"] == "confirmada":
                    categoria = linha["categoria"]
                    totais[categoria] = int(linha["centavos"])
        print(json.dumps(totais, sort_keys=True))
    '''
    arquivos = {
        "resumo.py": implementacao,
        "compras.csv": "categoria,centavos,status\nlivros,1250,confirmada\n"
                       "livros,375,confirmada\ntransporte,980,confirmada\nviagem,6000,cancelada\n",
        "verificar.py": '''
            import json
            import subprocess
            import sys

            observado = json.loads(subprocess.check_output(
                [sys.executable, "-B", "resumo.py", "compras.csv"], text=True
            ))
            if sys.argv[1] == "AC-1":
                esperado = {"livros": 1625, "transporte": 980}
                confirmadas = {chave: observado.get(chave) for chave in esperado}
                if confirmadas != esperado:
                    raise SystemExit(f"Totais esperados: {esperado}; obtidos: {confirmadas}")
            elif sys.argv[1] == "AC-2":
                if set(observado) != {"livros", "transporte"}:
                    raise SystemExit(f"Categorias incorretas: {sorted(observado)}")
            else:
                raise SystemExit("Critério desconhecido")
            print(f"{sys.argv[1]} confirmado no resumo da CLI.")
        ''',
    }
    _gravar(lab.projeto, arquivos)
    lab.cli("candidatar", *arquivos)
    lab.checar("AC-1", "verificar.py", "AC-1", esperado=1)
    lab.checar("AC-2", "verificar.py", "AC-2")
    lab.cli("verificar-politicas")
    lab.cli("revisar", "--decisao", "aprovar", "--evidencias", "Forçar decisão com um critério falho",
            esperado=1, contem="Critérios pendentes: AC-1.")
    estado_bloqueado = lab.estado()
    lab.confirmar(estado_bloqueado["fase"] == "verificacao", "Retomada encontra a revisão bloqueada")
    lab.confirmar(estado_bloqueado["eventos"][-1]["pendentes"] == ["AC-1"],
                  "A revisão identifica só o critério com erro de comportamento")
    falha = next(evento for evento in estado_bloqueado["eventos"]
                 if evento["evento"] == "checagem" and evento["criterio"] == "AC-1")
    prova = json.loads((lab.pasta / falha["evidencia_arquivo"]).read_text(encoding="utf-8"))
    lab.confirmar("obtidos: {'livros': 375, 'transporte': 980}" in prova["stderr_trecho"],
                  "O teste falhou pelo total incorreto da categoria repetida")

    corrigida = implementacao.replace('= int(linha["centavos"])',
                                       '= totais.get(categoria, 0) + int(linha["centavos"])')
    _gravar(lab.projeto, {"resumo.py": corrigida})
    lab.cli("candidatar", *arquivos)
    lab.cli("revisar", "--decisao", "aprovar", "--evidencias", "Verificar invalidação do candidato anterior",
            esperado=1, contem="Critérios pendentes: AC-1, AC-2.")
    lab.confirmar(lab.estado()["candidato"]["seq"] != estado_bloqueado["candidato"]["seq"],
                  "A correção tem identidade própria e exige evidências novas")
    lab.checar("AC-1", "verificar.py", "AC-1")
    lab.checar("AC-2", "verificar.py", "AC-2")
    _aprovar_com_visao(lab)
    lab.encerrar("resumo.py", "Totais corretos para compras repetidas e exclusão das canceladas.")


def entrega_grande(lab):
    lab.preparar([
        "Conciliar os saldos e a quantidade de movimentos de entrada e saída em dois inventários distintos.",
        "Sinalizar todos os estoques abaixo do mínimo com ordem estável.",
        "Recusar códigos e quantidades inválidos preservando um relatório existente.",
        "Gerar a mesma saída ao repetir ou reordenar os movimentos.",
    ])
    _gravar(lab.pasta, {
        "intent.md": "# Intenção\n\nConciliar um inventário local de treinamento para a equipe de estoque.\n\n"
                     "Entrada e saída usam arquivos da simulação. Substituir um relatório requer decisão registrada.\n",
        "plan.md": "# Plano\n\n## Próximos Passos\n\n1. Registrar a decisão de escopo fictícia.\n"
                   "2. Separar leitura, conciliação e interface de comando.\n"
                   "3. Conferir saldo, alertas, erros e repetibilidade antes da entrega local.\n",
    })
    lab.cli("planejar", "--risco", "alto", esperado=2, contem="--decisao")
    lab.confirmar(lab.estado()["fase"] == "triagem", "Sem decisão a execução permanece em triagem")
    decisao = "DEC-SINTETICA"
    comprovante = "autorizacao-sintetica.md"
    _gravar(lab.pasta, {comprovante: "# DEC-SINTETICA\n\n"
                       "Autorização fictícia para substituir o relatório local da simulação de estoque.\n"})
    lab.cli("planejar", "--risco", "alto", "--decisao", comprovante)
    plano = lab.estado()["eventos"][-1]
    lab.confirmar(plano["evento"] == "plano-registrado" and plano["risco"] == "alto"
                  and plano["decisao"] == comprovante,
                  "O planejamento de alto risco preserva a referência ao comprovante sintético")
    lab.cli("decidir", "--decisao-id", decisao, "--tipo", "decisao",
            "--resumo", f"Substituição local para simulação registrada em {comprovante}",
            "--racional", "Os dados e a saída pertencem ao laboratório descartável",
            "--autor", "Simulação")
    arquivos = {
        "movimentos.py": '''
            import csv
            from pathlib import Path

            def ler_csv(nome):
                with Path(nome).open(encoding="utf-8", newline="") as arquivo:
                    return list(csv.DictReader(arquivo))
        ''',
        "estoque.py": '''
            def conciliar(catalogo, movimentos):
                saldos = {linha["item"]: int(linha["inicial"]) for linha in catalogo}
                minimos = {linha["item"]: int(linha["minimo"]) for linha in catalogo}
                for linha in movimentos:
                    item = linha["item"]
                    if item not in saldos:
                        raise ValueError(f"Item desconhecido: {item}")
                    saldos[item] += int(linha["variacao"])
                alertas = sorted(item for item, saldo in saldos.items() if saldo < minimos[item])
                return {"movimentos": len(movimentos), "saldos": saldos, "abaixo_do_minimo": alertas}
        ''',
        "relatorio.py": '''
            import json
            from pathlib import Path
            import sys

            from estoque import conciliar
            from movimentos import ler_csv

            catalogo, movimentos, saida = sys.argv[1:]
            try:
                resultado = conciliar(ler_csv(catalogo), ler_csv(movimentos))
            except ValueError as erro:
                raise SystemExit(f"Movimento inválido: {erro}")
            Path(saida).write_text(json.dumps(resultado, sort_keys=True) + "\\n", encoding="utf-8")
        ''',
        "catalogo.csv": "item,inicial,minimo\ntomada,135,300\nluz,480,100\ncabo,10,100\n",
        "movimentos.csv": "item,variacao\n" + "tomada,3\nluz,-1\ncabo,2\n" * 40,
        "catalogo-alternativo.csv": "item,inicial,minimo\npino,8,14\nplaca,1,15\nvedacao,0,2\nluz,3,9\n",
        "movimentos-alternativos.csv": "item,variacao\npino,7\nplaca,24\npino,-1\nvedacao,6\n"
                                      "luz,-2\nplaca,-13\nvedacao,-5\n",
        "README.md": "# Relatório de inventário\n\nExecute `python -B relatorio.py catalogo.csv movimentos.csv estoque.json`.\n",
        "verificar.py": r'''
            import json
            from pathlib import Path
            import subprocess
            import sys
            from tempfile import TemporaryDirectory

            def gerar(catalogo, movimentos, saida, check=True):
                return subprocess.run(
                    [sys.executable, "-B", "relatorio.py", catalogo, str(movimentos), str(saida)],
                    capture_output=True, encoding="utf-8", check=check,
                )

            lotes = [
                ("principal", "catalogo.csv", "movimentos.csv", 120,
                 {"cabo": 90, "luz": 440, "tomada": 255}, ["cabo", "tomada"]),
                ("alternativo", "catalogo-alternativo.csv", "movimentos-alternativos.csv", 7,
                 {"luz": 1, "pino": 14, "placa": 12, "vedacao": 1}, ["luz", "placa", "vedacao"]),
            ]
            criterio = sys.argv[1]
            with TemporaryDirectory(dir=".") as pasta:
                pasta = Path(pasta)
                saida = pasta / "estoque.json"
                for lote, catalogo, movimentos, quantidade, saldos, alertas in lotes:
                    gerar(catalogo, movimentos, saida)
                    anterior = saida.read_bytes()
                    relatorio = json.loads(anterior)
                    if criterio == "AC-1":
                        if relatorio["saldos"] != saldos or relatorio["movimentos"] != quantidade:
                            raise SystemExit(f"Lote {lote}: saldos esperados {saldos}, obtidos {relatorio['saldos']}; "
                                             f"movimentos esperados {quantidade}, obtidos {relatorio['movimentos']}")
                    elif criterio == "AC-2":
                        if relatorio["abaixo_do_minimo"] != alertas:
                            raise SystemExit(f"Lote {lote}: alertas esperados {alertas}, "
                                             f"obtidos {relatorio['abaixo_do_minimo']}")
                    elif criterio == "AC-3":
                        invalido = pasta / "invalido.csv"
                        item_valido = next(iter(saldos))
                        erros = [("desconhecido,3", "Item desconhecido"), (f"{item_valido},x", "invalid literal")]
                        for linha, erro in erros:
                            invalido.write_text(f"item,variacao\n{item_valido},4\n{linha}\n", encoding="utf-8")
                            resultado = gerar(catalogo, invalido, saida, check=False)
                            if resultado.returncode != 1 or erro not in resultado.stderr or saida.read_bytes() != anterior:
                                raise SystemExit(f"Lote {lote}: falha de rejeição ou preservação para {linha}")
                    elif criterio == "AC-4":
                        gerar(catalogo, movimentos, saida)
                        if saida.read_bytes() != anterior:
                            raise SystemExit(f"Lote {lote}: a reexecução alterou o relatório")
                        ordem_inversa = pasta / "inverso.csv"
                        linhas = Path(movimentos).read_text(encoding="utf-8").splitlines()
                        ordem_inversa.write_text("\n".join([linhas[0], *reversed(linhas[1:])]) + "\n", encoding="utf-8")
                        gerar(catalogo, ordem_inversa, saida)
                        if saida.read_bytes() != anterior:
                            raise SystemExit(f"Lote {lote}: a ordem dos movimentos alterou o relatório")
                    else:
                        raise SystemExit("Critério desconhecido")
            print(f"{criterio} confirmado no relatório gerado pela CLI.")
        ''',
    }
    _gravar(lab.projeto, arquivos)
    estoque = arquivos["estoque.py"]
    fixo = estoque.replace(
        '"saldos": saldos, "abaixo_do_minimo": alertas',
        '"saldos": {"cabo": 90, "luz": 440, "tomada": 255}, "abaixo_do_minimo": ["cabo", "tomada"]',
    )
    _gravar(lab.projeto, {"estoque.py": fixo})
    lab.cli("candidatar", *arquivos)
    falhas_esperadas = {
        "AC-1": "Lote alternativo: saldos esperados {'luz': 1, 'pino': 14, 'placa': 12, 'vedacao': 1}, "
                "obtidos {'cabo': 90, 'luz': 440, 'tomada': 255}; movimentos esperados 7, obtidos 7",
        "AC-2": "Lote alternativo: alertas esperados ['luz', 'placa', 'vedacao'], obtidos ['cabo', 'tomada']",
    }
    for criterio in falhas_esperadas:
        lab.checar(criterio, "verificar.py", criterio, esperado=1)
    checagens = {evento["criterio"]: evento for evento in lab.estado()["eventos"] if evento["evento"] == "checagem"}
    for criterio, mensagem in falhas_esperadas.items():
        recibo = json.loads((lab.pasta / checagens[criterio]["evidencia_arquivo"]).read_text(encoding="utf-8"))
        lab.confirmar(recibo["codigo"] == 1 and mensagem in recibo["stderr_trecho"],
                      f"{criterio}: o lote alternativo reprova a saída constante ({mensagem})")
    _gravar(lab.projeto, {"estoque.py": estoque})
    lab.cli("candidatar", *arquivos)
    for numero in range(1, 5):
        criterio = f"AC-{numero}"
        lab.checar(criterio, "verificar.py", criterio)
    _aprovar_com_visao(lab, decisao)

    saida_smoke = "estoque-smoke.json"
    subprocess.run(
        [sys.executable, "-B", "relatorio.py", "catalogo.csv", "movimentos.csv", saida_smoke],
        cwd=lab.projeto, capture_output=True, check=True, timeout=10,
    )
    relatorio = json.loads((lab.projeto / saida_smoke).read_text(encoding="utf-8"))
    lab.confirmar(relatorio["movimentos"] == 120, "Smoke local produziu o relatório de 120 movimentos")
    lab.encerrar("relatorio.py", "Relatório de 120 movimentos gerado pela CLI após a revisão.")


CASOS = [
    ("entrega-pequena", "pequeno", "Entrega simples de uma CLI de títulos com três exemplos concretos.",
     entrega_pequena),
    ("recuperacao-media", "medio", "Agregação incorreta bloqueia a revisão até correção e rechecagem.",
     recuperacao_media),
    ("entrega-grande", "grande", "Conciliação em múltiplos arquivos com decisão e quatro critérios.",
     entrega_grande),
]
