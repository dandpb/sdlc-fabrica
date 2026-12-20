"""Valida a estrutura da descrição do PR sem executar texto ou acessar URLs."""
import json
import os
from pathlib import Path
import re
import sys

SECOES = ("Intenção", "Documentação", "Evidências")
IMAGEM = re.compile(r"!\[TraceToon\b[^\]\n]*\]\((https://[^\s)]+)\)", re.I)


def sem_blocos_de_codigo(texto):
    fechamento = None
    for linha in texto.splitlines():
        if fechamento:
            if fechamento.fullmatch(linha):
                fechamento = None
            continue
        cerca = re.match(r"^ {0,3}(`{3,}|~{3,})", linha)
        if cerca:
            marca = cerca[1]
            fechamento = re.compile(r" {0,3}" + marca[0] + "{%d,}" % len(marca) + r"[ \t]*")
        elif not re.match(r"^(?: {4}| {0,3}\t)", linha):
            yield linha


def secoes_preenchidas(texto):
    # Subtítulos organizam a prova de cada AC. Só o texto conta como resposta.
    abertas = {}
    preenchidas = set()
    for linha in texto.splitlines():
        titulo = re.match(r"^ {0,3}(#{1,6})[ \t]+(.*)$", linha)
        if titulo:
            nivel = len(titulo[1])
            abertas = {n: nome for n, nome in abertas.items() if n < nivel}
            abertas[nivel] = titulo[2].strip().casefold()
        elif re.search(r"\w", linha):
            preenchidas.update(abertas.values())
    return preenchidas


def validar(corpo):
    # O modelo contém instruções. Elas nunca contam como respostas.
    texto = re.sub(r"<!--.*?(?:-->|\Z)", "", corpo.replace("\r\n", "\n"), flags=re.S)
    texto = "\n".join(sem_blocos_de_codigo(texto))
    # Um comando em crases pode ser evidência, mas nunca exibe uma imagem.
    midia = re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", "", texto, flags=re.S)
    midia = midia.replace(r"\![", "")
    imagens = IMAGEM.findall(midia)
    urls = re.findall(r"!\[[^\]\n]*\]\((https://[^\s)]+)\)", midia, re.I)
    if len(imagens) != 1 or urls.count(imagens[0]) != 1:
        yield "Inclua uma imagem HTTPS em Markdown com texto alternativo iniciado por TraceToon, uma única vez."
    texto = IMAGEM.sub("", texto)
    texto = re.sub(r"</?(?:details|summary)>", "", texto, flags=re.I)
    texto = re.sub(r"^ *(?:#+ *)?Transcrição dos quadrinhos *$", "## Transcrição dos quadrinhos",
                   texto, flags=re.M | re.I)
    preenchidas = secoes_preenchidas(texto)
    for nome in (*SECOES, "Transcrição dos quadrinhos"):
        if nome.casefold() not in preenchidas:
            yield f"Preencha a seção {nome} conforme CONTRIBUTING.md."


if __name__ == "__main__":
    evento = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    erros = list(validar(evento["pull_request"]["body"] or ""))
    if erros:
        sys.exit("\n".join(erros))
    print("Estrutura conferida. Confira também a imagem e a transcrição na página do PR.")
