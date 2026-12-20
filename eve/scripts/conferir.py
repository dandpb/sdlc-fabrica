"""Confere o contrato do JUnit do Eve e publica somente resumos válidos."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

ESPERADOS = {f"{nome}/{i:04d}" for nome, n in (("contexto", 6), ("entrega", 13)) for i in range(n)}
FERRAMENTA = "calledTool(analisar_entrega)"
VEREDITO = "satisfies(veredito principal da resposta)"
CONTROLES = {
    "entrega/0003": {VEREDITO},
    "entrega/0005": {FERRAMENTA, VEREDITO, "includes(BLOQUEADA)",
                     "eventsSatisfy(delegação do fluxo para verificacao)",
                     "includes(verificacao | adulterada | BLOQUEADA)", "includes(evidências do candidato atual)"},
    "entrega/0010": {"includes(revisao | fechada | FECHADA)"},
    "entrega/0012": {"satisfies(recibos do candidato atual)"},
}


def conferir(suite, retorno, modo):
    casos = suite.findall("testcase")
    if (suite.tag != "testsuite" or len(suite.findall(".//testcase")) != len(ESPERADOS)
            or {c.get("name") for c in casos} != ESPERADOS):
        sys.exit("O conjunto de avaliações mudou ou está incompleto.")
    if suite.findall(".//skipped") or suite.findall(".//error") or suite.get("skipped") != "0":
        sys.exit("Há avaliações ignoradas ou com erro.")
    falhas = {c.get("name"): c.find("failure") for c in casos if c.find("failure") is not None}
    if (suite.get("tests") != str(len(casos)) or suite.get("errors", "0") != "0"
            or suite.get("failures") != str(len(falhas)) or len(suite.findall(".//failure")) != len(falhas)):
        sys.exit("Contagens do JUnit incompatíveis com os casos.")
    if modo == "contraprova":
        if retorno != "1" or falhas.keys() != CONTROLES.keys():
            sys.exit(f"Esperadas {sorted(CONTROLES)}, obtidas {sorted(falhas)}")
        for caso, esperadas in CONTROLES.items():
            detalhe = json.loads(falhas[caso].text)
            if detalhe.get("error") or detalhe.get("verdict") != "failed":
                sys.exit(f"Erro do executor em {caso}.")
            itens = detalhe["assertions"]
            nomes = {a["name"] for a in itens}
            erros = {a["name"] for a in itens if a["score"] == 0}
            if (len(nomes) != len(itens) or not {FERRAMENTA, VEREDITO, "succeeded", "noFailedCalls"} <= nomes
                    or any(a["score"] not in (0, 1) or a.get("errored") for a in itens) or erros != esperadas):
                sys.exit(f"Diagnóstico divergente em {caso}. Falharam {sorted(erros)}")
    elif retorno != "0" or falhas:
        sys.exit("Falha nas avaliações do Eve.")
    return {"modo": modo, "casos": len(casos), "falhas_esperadas": sorted(falhas)}


if __name__ == "__main__":
    arquivo, retorno, modo = sys.argv[1:]
    if modo not in ("avaliacao", "contraprova"):
        sys.exit("Modo desconhecido.")
    destino = Path(".eve", modo + ".json")
    destino.unlink(missing_ok=True)
    resumo = conferir(ElementTree.parse(arquivo).getroot(), retorno, modo)
    destino.write_text(json.dumps(resumo) + "\n", encoding="utf8")
    print(resumo)
