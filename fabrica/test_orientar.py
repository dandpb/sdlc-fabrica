"""Provas pela CLI do diagnóstico de andamento e recuperação."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


FABRICA = Path(__file__).resolve().parent
CLI = FABRICA / "fluxo.py"


class OrientarTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.execucao = self.raiz / "fabrica" / "execucoes" / "teste"
        self.alvo = self.raiz / "projeto"
        self.alvo.mkdir()
        self.candidato = self.alvo / "resultado.txt"
        self.spec = self.execucao / "spec.md"
        self.cli("iniciar", "--alvo", "projeto", "--pedido", "Entregar resultado conferível")

    def cli(self, acao, *args, esperado=0, identificador="teste", cwd=None):
        resultado = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(CLI), "--raiz", str(self.raiz), acao, identificador, *args],
            cwd=cwd, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(resultado.returncode, esperado, resultado.stdout + resultado.stderr)
        return resultado.stdout

    def orientar(self, fase, proximo=None, identificador="teste"):
        orientacao = json.loads(self.cli("orientar", "--json", identificador=identificador))
        self.assertEqual(orientacao["id"], identificador)
        self.assertEqual(orientacao["fase"], fase)
        self.assertTrue(orientacao["proximo_passo"])
        if proximo:
            self.assertIn(proximo, orientacao["proximo_passo"].casefold())
        return orientacao

    def planejar(self, *criterios):
        self.spec.write_text("\n".join(f"- [{criterio}] Conferir o resultado." for criterio in criterios) + "\n",
                             encoding="utf-8")
        (self.execucao / "plan.md").write_text("## Próximos Passos\n\n- Conferir a saída.\n", encoding="utf-8")
        self.cli("planejar", "--risco", "baixo")

    def candidatar(self):
        self.candidato.write_text("resultado", encoding="utf-8")
        self.cli("candidatar", self.candidato.name)

    def checar(self, criterio="AC-1", sucesso=True):
        valor = "resultado" if sucesso else "outro resultado"
        comando = f"from pathlib import Path; assert Path('resultado.txt').read_text() == {valor!r}"
        self.cli("checar", criterio, "--", sys.executable, "-X", "utf8", "-c", comando,
                 esperado=0 if sucesso else 1)

    def aprovar(self):
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Saída conferida")

    def ultimo_recibo(self):
        estado = json.loads(self.cli("status", "--json"))
        return self.execucao / estado["eventos"][-1]["evidencia_arquivo"]

    def arquivos_no_disco(self):
        return {
            arquivo.relative_to(self.raiz): (arquivo.read_bytes(), arquivo.stat().st_mtime_ns)
            if arquivo.is_file() else None
            for arquivo in self.raiz.rglob("*")
        }

    def test_sugestao_opcional_preserva_orientacao_e_nao_exige_plugin(self):
        base = self.orientar("triagem")
        self.assertNotIn("sugestao_pstack", base)

        def dica(situacao):
            antes = self.arquivos_no_disco()
            atual = json.loads(self.cli("orientar", "--json", "--situacao", situacao))
            self.assertEqual(antes, self.arquivos_no_disco())
            sugestao = atual.pop("sugestao_pstack")
            self.assertEqual(atual, base)
            self.assertTrue(sugestao["alternativa"] and sugestao["evidencia"] and sugestao["opcional"])
            return sugestao

        self.assertEqual(dica("bug")["catalogo"], "indisponivel")
        arquivo = self.raiz / "gerenciador-skills/data/pstack.json"
        arquivo.parent.mkdir(parents=True)
        original = FABRICA.parent / "gerenciador-skills/data/pstack.json"
        dados = json.loads(original.read_bytes())
        arquivo.write_bytes(original.read_bytes())
        for situacao, nome in {"bug": "tdd", "formal": "create-formal-verification-skill",
                               "compartilhado": "blast-radius", "desempenho": "benchmark-checklist",
                               "requisito": "sharpen", "contrato": "architect", "interface": "create-verification-skill",
                               "estado": "statechart", "refatoracao": "maintain-verification-skill",
                               "recorrencia": "correct"}.items():
            self.assertEqual(dica(situacao)["skill"], nome)
        dados["source"]["plugin"]["version"] = "0.1"
        for raw in [json.dumps(dados), "{", "null", "{}"]:
            arquivo.write_text(raw, encoding="utf8")
            self.assertIsNone(dica("bug")["skill"])

    def test_orienta_todas_as_fases_sem_alterar_a_execucao(self):
        triagem = self.orientar("triagem", "planejar")
        self.assertEqual(triagem["alvo"], "projeto")
        self.assertEqual(triagem["ultimo_evento"]["evento"], "intencao-aberta")
        self.planejar("AC-1", "AC-2")
        self.orientar("construcao", "candidatar")
        self.candidatar()
        self.checar("AC-2")
        self.checar("AC-2", sucesso=False)

        antes = self.arquivos_no_disco()
        diagnostico = self.orientar("verificacao", "checar")
        self.cli("orientar")
        self.assertEqual(self.arquivos_no_disco(), antes)
        self.assertEqual(set(diagnostico["criterios_pendentes"]), {"AC-1", "AC-2"})
        self.assertEqual(diagnostico["criterios_falhos"], ["AC-2"])
        self.assertEqual(diagnostico["ultimo_evento"]["evento"], "checagem")
        self.assertEqual(diagnostico["ultimo_evento"]["criterio"], "AC-2")
        self.assertEqual(diagnostico["ultimo_evento"]["codigo"], 1)
        self.assertEqual(diagnostico["ultimo_evento"]["timeout_s"], 120)
        self.assertTrue(diagnostico["ultimo_evento"]["evidencia_arquivo"].endswith("-AC-2.json"))

        self.checar("AC-1")
        self.checar("AC-2")
        revisao = self.orientar("verificacao", "revisar")
        self.assertEqual(revisao["criterios_pendentes"], [])
        self.assertEqual(revisao["criterios_falhos"], [])
        motivo = "Falta confirmar a compatibilidade com a versão anterior."
        self.cli("revisar", "--decisao", "bloquear", "--evidencias", motivo, esperado=1)
        bloqueada = self.orientar("verificacao", "revisar")
        self.assertIn(motivo, " ".join(bloqueada["impedimentos"]))
        self.aprovar()
        pronta = self.orientar("pronta", "entregar teste")
        self.assertRegex(pronta["proximo_passo"].casefold(), r"extern\w*[^.]*\bprontidao teste\b")
        self.assertEqual(pronta["impedimentos"], [])
        self.assertTrue(pronta["pronta_para_entrega"])

        bloqueio = self.execucao / ".em-uso"
        bloqueio.mkdir()
        antes = self.arquivos_no_disco()
        ocupada = self.orientar("pronta")
        self.cli("prontidao", esperado=2)
        self.assertFalse(ocupada["pronta_para_entrega"])
        self.assertTrue(any(".em-uso" in motivo for motivo in ocupada["impedimentos"]))
        self.assertEqual(self.arquivos_no_disco(), antes)
        bloqueio.rmdir()

        self.cli("entregar", "--referencia", self.candidato.name, "--prova", "Smoke local")
        entregue = self.orientar("entregue", "fechar")
        self.assertEqual(entregue["entrega"]["referencia"], self.candidato.name)
        self.cli("fechar", "--sinal", "Resultado disponível")
        fechada = self.orientar("fechada")
        self.assertEqual(fechada["ultimo_evento"]["evento"], "fechamento")
        self.assertEqual(fechada["entrega"]["referencia"], self.candidato.name)
        self.assertEqual(fechada["fechamento"]["sinal"], "Resultado disponível")
        texto = self.cli("orientar")
        self.assertIn(self.candidato.name, texto)
        self.assertIn("Resultado disponível", texto)

    def test_mudancas_no_candidato_ou_especificacao_indicam_recuperacao(self):
        self.planejar("AC-1")
        self.candidatar()
        self.checar()
        self.aprovar()

        self.candidato.write_text("resultado de outra versão", encoding="utf-8")
        candidato_mudou = self.orientar("pronta", "candidatar")
        self.assertTrue(candidato_mudou["impedimentos"])
        self.assertFalse(candidato_mudou["pronta_para_entrega"])
        self.cli("prontidao", esperado=2)

        self.spec.write_text("- [AC-1] Conferir a versão nova.\n", encoding="utf-8")
        plano_mudou = self.orientar("pronta", "planejar")
        self.assertTrue(plano_mudou["impedimentos"])
        self.assertFalse(plano_mudou["pronta_para_entrega"])
        self.cli("candidatar", self.candidato.name, esperado=2)

    def test_checa_integridade_do_ultimo_recibo_de_aceite(self):
        self.planejar("AC-1")
        self.candidatar()
        self.checar()
        primeiro = self.ultimo_recibo()
        self.checar()
        ultimo = self.ultimo_recibo()
        self.aprovar()

        primeiro.write_text("{}", encoding="utf-8")
        self.assertEqual(self.orientar("pronta", "prontidao")["impedimentos"], [])
        ultimo.write_text("{}", encoding="utf-8")
        diagnostico = self.orientar("pronta", "checar")
        self.assertEqual(diagnostico["criterios_pendentes"], ["AC-1"])
        self.assertTrue(diagnostico["impedimentos"])
        self.assertFalse(diagnostico["pronta_para_entrega"])
        self.cli("prontidao", esperado=2)

        self.checar()
        self.orientar("verificacao", "revisar")

    def test_catalogo_exige_evidencia_atualizada_apos_checagem_ou_edicao(self):
        catalogo = self.raiz / "fabrica" / "politicas.json"
        catalogo.write_bytes((FABRICA / "politicas.json").read_bytes())
        self.planejar("AC-1")
        self.candidatar()
        self.checar()
        diagnostico = self.orientar("verificacao", "verificar-politicas")
        self.assertEqual(diagnostico["criterios_pendentes"], [])
        self.assertTrue(diagnostico["impedimentos"])

        self.cli("verificar-politicas")
        self.checar()
        self.orientar("verificacao", "verificar-politicas")
        self.cli("verificar-politicas")
        self.aprovar()
        self.orientar("pronta", "prontidao")

        catalogo.write_bytes(catalogo.read_bytes() + b"\n")
        diagnostico = self.orientar("pronta", "verificar-politicas")
        self.assertTrue(diagnostico["impedimentos"])
        self.assertFalse(diagnostico["pronta_para_entrega"])
        self.cli("prontidao", esperado=2)

    def test_revalidacao_preserva_catalogo_escolhido_na_execucao(self):
        padrao = self.raiz / "fabrica" / "politicas.json"
        padrao.write_bytes((FABRICA / "politicas.json").read_bytes())
        alternativo = padrao.with_name("politicas-da-loja.json")
        alternativo.write_bytes(padrao.read_bytes())
        self.planejar("AC-1")
        self.candidatar()
        self.checar()
        self.cli("verificar-politicas", "--politicas", "fabrica/politicas-da-loja.json")
        self.aprovar()

        regras = json.loads(alternativo.read_text(encoding="utf-8"))
        regras["politicas"].append({
            "id": "POL-CONTEUDO-LOJA", "titulo": "Conteúdo da loja", "tipo": "regex_forbid",
            "modo": "enforced", "dispensavel": False, "escopo": ["**/*"],
            "parametros": {"padroes": [{"nome": "Texto provisório", "regex": "^resultado$"}]},
        })
        alternativo.write_text(json.dumps(regras), encoding="utf-8")
        self.orientar("pronta", "verificar-politicas")
        self.cli("verificar-politicas", esperado=1)
        diagnostico = self.orientar("pronta", "corrija")
        self.assertIn("politicas-da-loja.json", diagnostico["proximo_passo"])
        self.assertIn("candidatar", diagnostico["proximo_passo"])
        self.assertIn("POL-CONTEUDO-LOJA", " ".join(diagnostico["impedimentos"]))
        self.cli("prontidao", esperado=2)

        self.cli("verificar-politicas", "--politicas", "fabrica/politicas.json")
        self.assertTrue(self.orientar("pronta", "prontidao")["pronta_para_entrega"])

    def test_catalogo_relativo_e_resolvido_a_partir_da_raiz_da_execucao(self):
        self.planejar("AC-1")
        self.candidatar()
        self.checar()
        caminho = Path("fabrica/politicas.json")
        dados = (FABRICA / "politicas.json").read_bytes()
        terminal = self.raiz / "outro-projeto"
        (terminal / "fabrica").mkdir(parents=True)
        (terminal / caminho).write_bytes(dados)
        catalogo = json.loads(dados)
        catalogo["politicas"].append({
            "id": "POL-RAIZ", "titulo": "Política da raiz", "tipo": "regex_forbid",
            "modo": "enforced", "dispensavel": False, "escopo": ["**/*"],
            "parametros": {"padroes": [{"nome": "Texto provisório", "regex": "^resultado$"}]},
        })
        (self.raiz / caminho).write_text(json.dumps(catalogo), encoding="utf-8")

        self.cli("verificar-politicas", "--politicas", caminho.as_posix(), cwd=terminal, esperado=1)
        politica = json.loads(self.cli("status", "--json"))["eventos"][-1]
        self.assertEqual(politica["catalogo_caminho"], caminho.as_posix())
        self.assertEqual([p["id"] for p in politica["politicas_reprovadas"]], ["POL-RAIZ"])
        self.cli("verificar-politicas", "--politicas", str(terminal / caminho), cwd=terminal)

    def test_execucao_legada_fechada_pode_ser_consultada_sem_artefatos(self):
        estado = Path("execucoes/piloto-guia/estado.json")
        arquivo = self.raiz / "fabrica" / estado
        arquivo.parent.mkdir()
        arquivo.write_bytes((FABRICA / estado).read_bytes())
        antes = self.arquivos_no_disco()

        orientacao = self.orientar("fechada", identificador="piloto-guia")

        self.assertEqual(orientacao["alvo"], ".")
        self.assertEqual(orientacao["ultimo_evento"]["evento"], "fechamento")
        self.assertEqual(self.arquivos_no_disco(), antes)


if __name__ == "__main__":
    unittest.main()
