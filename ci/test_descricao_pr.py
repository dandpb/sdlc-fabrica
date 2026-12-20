"""Regressões do contrato público de entrega."""
from pathlib import Path
import unittest

from descricao_pr import validar

RAIZ = Path(__file__).resolve().parents[1]
IMAGEM = "![TraceToon em dois quadros](https://example.org/comic.png?raw=true)"
EXEMPLO = f"""{IMAGEM}

<details>
<summary>Transcrição dos quadrinhos</summary>

1. Uma data tenta passar.
2. O calendário recusa 30 de fevereiro.

</details>

## Intenção

Recusar datas inexistentes.

## Documentação

Siga o primeiro ciclo.

## Evidências

AC-1 recusou 30/02/2024 e aceitou 29/02/2024.
"""


class Descricao(unittest.TestCase):
    def test_aceita_descricao_e_transcricao_recolhivel(self):
        self.assertEqual(list(validar(EXEMPLO)), [])
        self.assertEqual(list(validar(EXEMPLO.replace("\n", "\r\n"))), [])

    def test_modelo_vazio_nao_conta_como_entrega(self):
        modelo = (RAIZ / ".github/pull_request_template.md").read_text(encoding="utf8")
        self.assertEqual(len(list(validar(modelo))), 5)

    def test_recusa_ausencia_duplicacao_e_exemplo_comentado(self):
        for novo in ("", IMAGEM + "\n" + IMAGEM, "<!-- " + IMAGEM + " -->",
                     IMAGEM + "\n" + IMAGEM.replace("TraceToon", "Cópia"),
                     "```md\n" + IMAGEM + "\n```", IMAGEM.replace("https:", "http:")):
            with self.subTest(novo=novo):
                self.assertEqual(len(list(validar(EXEMPLO.replace(IMAGEM, novo)))), 1)

    def test_recusa_omissao_de_cada_secao(self):
        for secao in ("Intenção", "Documentação", "Evidências", "Transcrição dos quadrinhos"):
            with self.subTest(secao=secao):
                self.assertIn(secao, " ".join(validar(EXEMPLO.replace(secao, "Outro título"))))

    def test_instrucoes_remetem_a_regra_versionada(self):
        for arquivo in ("README.md", "docs/primeiros-passos.md", ".agents/skills/fabrica-software/SKILL.md",
                        ".agents/skills/fabrica-entregar/SKILL.md"):
            with self.subTest(arquivo=arquivo):
                caminho = RAIZ / arquivo
                self.assertIn("CONTRIBUTING.md", caminho.read_text(encoding="utf8"))
        guia = (RAIZ / "CONTRIBUTING.md").read_text(encoding="utf8")
        for etapa in ("candidatar", "checar", "verificar-politicas", "commit", "TraceToon", "merge",
                      "entregar", "fechar", "issue"):
            self.assertIn(etapa, guia)
