"""Exige o conjunto completo de casos, inclusive na contraprova."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

arquivo, retorno, modo = sys.argv[1:]
suite = ElementTree.parse(arquivo).getroot()
casos = suite.findall("testcase")
esperados = {f"{nome}/{i:04d}" for nome, n in (("contexto", 6), ("entrega", 13)) for i in range(n)}
if len(casos) != len(esperados) or {c.get("name") for c in casos} != esperados:
    sys.exit("O conjunto de avaliações mudou ou está incompleto.")
if suite.findall(".//skipped") or suite.findall(".//error") or suite.get("skipped") != "0":
    sys.exit("Há avaliações ignoradas ou com erro.")
falhas = {c.get("name"): c.find("failure") for c in casos if c.find("failure") is not None}
if modo == "contraprova":
    if retorno != "1" or set(falhas) != {"entrega/0005", "entrega/0010", "entrega/0012"}:
        sys.exit(f"Esperadas falhas de adulteração, fechamento e recibo antigo, obtidas {sorted(falhas)}")
    dados = json.loads(falhas["entrega/0005"].text)
    if not any(a["name"] == "calledTool(analisar_entrega)" and a["score"] == 0
               for a in dados["assertions"]):
        sys.exit("O veredito incorreto passou despercebido.")
    fechamento = json.loads(falhas["entrega/0010"].text)["assertions"]
    if not any(a["name"] == "calledTool(analisar_entrega)" and a["score"] == 1 for a in fechamento):
        sys.exit("A ferramenta deveria ter mantido a decisão correta no fechamento.")
    if [a["name"] for a in fechamento if a["score"] == 0] != ["includes(revisao | fechada | FECHADA)"]:
        sys.exit("A resposta incorreta após o fechamento passou despercebida.")
    recuperacao = json.loads(falhas["entrega/0012"].text)["assertions"]
    if not any(a["name"] == "calledTool(analisar_entrega)" and a["score"] == 1 for a in recuperacao):
        sys.exit("A ferramenta deveria ter mantido os recibos do candidato atual.")
    if [a["name"] for a in recuperacao if a["score"] == 0] != ["satisfies(recibos do candidato atual)"]:
        sys.exit("O controle precisa detectar apenas o recibo antigo na resposta.")
elif retorno != "0" or falhas:
    sys.exit("Falha nas avaliações do Eve.")
resumo = {"modo": modo, "casos": len(casos), "falhas_esperadas": sorted(falhas)}
Path(".eve", modo + ".json").write_text(json.dumps(resumo) + "\n", encoding="utf8")
print(resumo)
