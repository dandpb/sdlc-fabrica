"""Valida uma data de calendário no formato DD/MM/AAAA."""
from datetime import datetime
import re
import sys


def valida(texto):
    if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", texto):
        return False
    try:
        datetime.strptime(texto, "%d/%m/%Y")
    except ValueError:
        return False
    return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python datas.py DD/MM/AAAA")
    if not valida(sys.argv[1]):
        sys.exit("Data inválida")
    print("Data válida")
