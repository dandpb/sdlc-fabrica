"""Valida a estrutura da descrição do PR sem executar texto ou acessar URLs."""
import json
import os
from pathlib import Path
import re
import sys

SECOES = ("Intenção", "Documentação", "Evidências")
IMAGEM = re.compile(r"!\[TraceToon\b[^\]\n]*\]\((https://[^\s)]+)\)", re.I)


def validar(corpo):
    # O modelo contém instruções. Elas nunca contam como respostas.
    texto = re.sub(r"<!--.*?(?:-->|\Z)", "", corpo.replace("\r\n", "\n"), flags=re.S)
    texto = re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", "", texto, flags=re.M | re.S)
    imagens = IMAGEM.findall(texto)
    urls = re.findall(r"!\[[^\]\n]*\]\((https://[^\s)]+)\)", texto, re.I)
    if len(imagens) != 1 or urls.count(imagens[0]) != 1:
        yield "Inclua uma imagem HTTPS em Markdown com texto alternativo iniciado por TraceToon, uma única vez."
    texto = IMAGEM.sub("", texto)
    texto = re.sub(r"</?(?:details|summary)>", "", texto, flags=re.I)
    texto = re.sub(r"^ *(?:#+ *)?Transcrição dos quadrinhos *$", "## Transcrição dos quadrinhos",
                   texto, flags=re.M | re.I)
    blocos = re.split(r"^#{1,6}[ \t]+([^\n]+)$", texto, flags=re.M)
    for nome in (*SECOES, "Transcrição dos quadrinhos"):
        if not any(titulo.strip().casefold() == nome.casefold() and re.search(r"\w", conteudo)
                   for titulo, conteudo in zip(blocos[1::2], blocos[2::2])):
            yield f"Preencha a seção {nome} conforme CONTRIBUTING.md."


if __name__ == "__main__":
    evento = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    erros = list(validar(evento["pull_request"]["body"] or ""))
    if erros:
        sys.exit("\n".join(erros))
    print("Estrutura conferida. Confira também a imagem e a transcrição na página do PR.")
