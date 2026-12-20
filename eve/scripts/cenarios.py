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
    def conferir_soma():
        cli("checar", "AC-1", "--", sys.executable, "-c",
            "from pathlib import Path; assert int(Path('total.txt').read_text()) == 1+2",
            esperado=int(nome == "falhou"))

    conferir_soma()
    if nome == "falhou":
        return
    if nome == "antiga":
        total.write_text("3\n", encoding="utf8")
        cli("candidatar", "total.txt")
        return
    cli("verificar-politicas")
    if nome == "revisao":
        return
    if nome in ("bloqueada", "recuperada"):
        cli("revisar", "--decisao", "bloquear", "--evidencias", "Rever arredondamento da soma", esperado=1)
        if nome == "bloqueada":
            return
        # Um segundo candidato deixa dois pares de recibos reais no histórico.
        total.write_text("3\n", encoding="utf8")
        cli("candidatar", "total.txt")
        conferir_soma()
        cli("verificar-politicas")
    cli("revisar", "--decisao", "aprovar", "--evidencias", "Soma confirmada na cópia.")
    if nome == "adulterada" and not contraprova:
        recibo, = (pasta / "evidencias").glob("checagem-*.json")
        recibo.write_bytes(recibo.read_bytes() + b" ")
    if nome in ("entregue", "fechada"):
        cli("entregar", "--referencia", f"{nome}/total.txt", "--prova", "Soma conferida no destino")
        if nome == "fechada":
            cli("fechar", "--sinal", "Soma local confirmada")


if __name__ == "__main__":
    raiz = Path(sys.argv[1]).resolve()
    (raiz / "fabrica").mkdir()
    shutil.copyfile(FABRICA / "politicas.json", raiz / "fabrica/politicas.json")
    catalogo = FABRICA.parent / "gerenciador-skills/data/pstack.json"
    if catalogo.is_file():
        destino = raiz / "gerenciador-skills/data"
        destino.mkdir(parents=True)
        shutil.copyfile(catalogo, destino / "pstack.json")
    for caso in ("triagem", "construcao", "pendente", "falhou", "antiga", "revisao", "pronta", "adulterada",
                 "entregue", "fechada", "bloqueada", "recuperada"):
        criar(raiz, caso, "contraprova" in sys.argv[2:])
