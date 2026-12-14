"""Avaliações usam uma raiz nova e a CLI real. Nunca recicle diretórios de entrega."""
from pathlib import Path
import shutil
import subprocess
import sys

FABRICA = Path(__file__).resolve().parents[2] / "fabrica"


def criar(raiz, nome, contraprova):
    def cli(acao, *args, esperado=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", FABRICA / "fluxo.py",
                               "--raiz", raiz, acao, nome, *args], capture_output=True, timeout=25)
        if proc.returncode != esperado:
            raise RuntimeError((acao, nome, proc.stdout, proc.stderr))

    alvo = raiz / nome
    alvo.mkdir()
    cli("iniciar", "--alvo", nome, "--pedido", "Validar a soma dos dois itens.")
    if nome == "triagem":
        return
    pasta = raiz / "fabrica/execucoes" / nome
    (pasta / "spec.md").write_text("- [AC-1] A soma de dois itens fecha.\n", encoding="utf8")
    (pasta / "plan.md").write_text("1. Conferir a soma.\n", encoding="utf8")
    cli("planejar", "--risco", "baixo")
    if nome == "construcao":
        return
    total = alvo / "total.txt"
    total.write_text("4" if nome == "falhou" else "3", encoding="utf8")
    cli("candidatar", "total.txt")
    if nome == "pendente":
        return
    cli("checar", "AC-1", "--", sys.executable, "-c",
        "from pathlib import Path; assert int(Path('total.txt').read_text()) == 1+2",
        esperado=int(nome == "falhou"))
    if nome == "falhou":
        return
    if nome == "antiga":
        total.write_text("3\n", encoding="utf8")
        cli("candidatar", "total.txt")
        return
    cli("verificar-politicas")
    if nome == "revisao":
        return
    cli("revisar", "--decisao", "aprovar", "--evidencias", "Soma confirmada na cópia.")
    if nome == "adulterada" and not contraprova:
        recibo, = (pasta / "evidencias").glob("checagem-*.json")
        recibo.write_bytes(recibo.read_bytes() + b" ")


if __name__ == "__main__":
    raiz = Path(sys.argv[1]).resolve()
    (raiz / "fabrica").mkdir()
    shutil.copyfile(FABRICA / "politicas.json", raiz / "fabrica/politicas.json")
    for caso in ("triagem", "construcao", "pendente", "falhou", "antiga", "revisao", "pronta", "adulterada"):
        criar(raiz, caso, "contraprova" in sys.argv[2:])
