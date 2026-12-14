"""Testes unitários e negativos (caixa-preta) do gerador e linter de PR agnóstico."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    from . import revisao_pr
except ImportError:
    import revisao_pr


PILOTO_GUIA_DIR = Path(__file__).with_name("execucoes").joinpath("piloto-guia").resolve()


def _sha256(texto: str) -> str:
    return sha256(texto.encode("utf-8")).hexdigest()


class ValidarMarkdownAgnosticoTest(unittest.TestCase):
    def test_markdown_limpo_commonmark_retorna_vazio(self):
        md = (
            "# Título\n\n"
            "Texto comum com `código inline` e **negrito**.\n\n"
            "| Coluna A | Coluna B |\n"
            "| :--- | :--- |\n"
            "| valor 1 | valor 2 |\n\n"
            "> Citação comum sem alerta proprietário.\n"
        )
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])

    def test_detecta_todos_os_padroes_proibidos(self):
        amostras = [
            ("github_alert", "> [!NOTE]\n> Nota"),
            ("github_alert", "  > [!TIP]\n"),
            ("github_alert", "> [!IMPORTANT]\n"),
            ("github_alert", "> [!WARNING]\n"),
            ("github_alert", "> [!CAUTION]\n"),
            ("gitlab_quick_action", "/approve"),
            ("gitlab_quick_action", "/merge"),
            ("gitlab_quick_action", "/reopen"),
            ("gitlab_quick_action", "/close"),
            ("gitlab_quick_action", "/label ~bug"),
            ("gitlab_quick_action", "/unlabel ~bug"),
            ("gitlab_quick_action", "/assign @dev"),
            ("gitlab_quick_action", "/unassign @dev"),
            ("gitlab_quick_action", "/spend 1h"),
            ("gitlab_quick_action", "/estimate 2h"),
            ("gitlab_toc", "Índice: [[_TOC_]]"),
            ("gitlab_block", "::: warning\nTexto\n:::"),
            ("html_raw_tag", "<details>"),
            ("html_raw_tag", "</details>"),
            ("html_raw_tag", "<summary>Resumo</summary>"),
            ("html_raw_tag", '<img src="a.png" alt="x">'),
            ("saas_review_ref", "Solicitar @aviator"),
            ("saas_review_ref", "Ver https://app.aviator.co/verify/123"),
        ]
        for regra_esperada, trecho in amostras:
            violacoes = revisao_pr.validar_markdown_agnostico(trecho)
            self.assertTrue(violacoes, f"Esperada violação para {trecho!r}")
            self.assertTrue(
                any(v["regra"] == regra_esperada for v in violacoes),
                f"Esperada regra {regra_esperada!r} em {violacoes!r}",
            )


class RenderizarVisaoPRTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.execucao = self.raiz / "fabrica" / "execucoes" / "demanda-pr"
        (self.execucao / "evidencias").mkdir(parents=True)
        self.alvo = self.raiz / "projeto"
        self.alvo.mkdir()

        self.intent_txt = "# Intenção\n\nImplementar revisão enxuta.\n"
        self.spec_txt = "# Spec\n\n- [AC-1] Primeiro critério.\n- [AC-2] Segundo critério.\n"
        self.plan_txt = "# Plano\n\n## Próximos Passos\n\n1. Criar módulos.\n"
        (self.execucao / "intent.md").write_bytes(self.intent_txt.encode("utf-8"))
        (self.execucao / "spec.md").write_bytes(self.spec_txt.encode("utf-8"))
        (self.execucao / "plan.md").write_bytes(self.plan_txt.encode("utf-8"))

        self.catalogo_path = self.raiz / "fabrica" / "politicas.json"
        self.catalogo_path.parent.mkdir(parents=True, exist_ok=True)
        self.catalogo_bytes = b'{"versao":1,"politicas":[]}\n'
        self.catalogo_path.write_bytes(self.catalogo_bytes)
        self.catalogo_hash = sha256(self.catalogo_bytes).hexdigest()

        self.cand_path = self.alvo / "app.py"
        self.cand_path.write_text("print('ok')\n", encoding="utf-8")
        self.cand_hash = sha256(self.cand_path.read_bytes()).hexdigest()

        self.docs_hashes = {
            "intent.md": _sha256(self.intent_txt),
            "spec.md": _sha256(self.spec_txt),
            "plan.md": _sha256(self.plan_txt),
        }

    def _evidencia_politicas(self, seq=6, resultados=None):
        payload = {
            "seq": seq,
            "em": "2026-12-05T02:00:00Z",
            "execucao_id": "demanda-pr",
            "candidato": 3,
            "candidato_arquivos": {"app.py": self.cand_hash},
            "catalogo_caminho": "fabrica/politicas.json",
            "catalogo_hash": self.catalogo_hash,
            "documentos": self.docs_hashes,
            "resumo": {"aprovadas": 1, "reprovadas_enforced": 0, "avisos_shadow": 0, "dispensadas": 0, "fora_de_escopo": 0},
            "resultados": resultados if resultados is not None else [
                {
                    "id": "POL-STDLIB-PYTHON",
                    "titulo": "Stdlib",
                    "modo": "enforced",
                    "dispensavel": False,
                    "status": "PASSOU",
                    "arquivos_avaliados": ["projeto/app.py"],
                    "duracao_ms": 2,
                    "violacoes": [],
                    "evidencia": "1 arquivo analisado por AST; 0 importações externas.",
                }
            ],
        }
        ev_rel = f"evidencias/politicas-{seq}.json"
        ev_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        (self.execucao / ev_rel).write_bytes(ev_bytes)
        return ev_rel, sha256(ev_bytes).hexdigest()

    def _estado_completo(self):
        ev_pol_rel, ev_pol_hash = self._evidencia_politicas(seq=6)
        ev_ac1_rel = "evidencias/checagem-4-AC-1.json"
        ev_ac2_rel = "evidencias/checagem-5-AC-2.json"
        for nome, stdout in ((ev_ac1_rel, "AC1_OK"), (ev_ac2_rel, "AC2_OK")):
            (self.execucao / nome).write_text(
                json.dumps({"stdout_trecho": stdout, "stderr_trecho": "", "codigo": 0}), encoding="utf-8",
            )
        return {
            "id": "demanda-pr",
            "fase": "pronta",
            "alvo": "projeto",
            "plano": {
                "seq": 2,
                "arquivos": dict(self.docs_hashes),
                "criterios": ["AC-1", "AC-2"],
            },
            "candidato": {
                "seq": 3,
                "arquivos": {"app.py": self.cand_hash},
            },
            "eventos": [
                {"seq": 1, "evento": "intencao-aberta", "alvo": "projeto"},
                {"seq": 2, "evento": "plano-registrado", "risco": "moderado", "arquivos": dict(self.docs_hashes), "criterios": ["AC-1", "AC-2"]},
                {"seq": 3, "evento": "candidato-registrado", "arquivos": {"app.py": self.cand_hash}},
                {
                    "seq": 4,
                    "evento": "checagem",
                    "candidato": 3,
                    "criterio": "AC-1",
                    "executavel": "python",
                    "codigo": 0,
                    "duracao_ms": 12,
                    "evidencia_arquivo": ev_ac1_rel,
                    "evidencia_hash": sha256((self.execucao / ev_ac1_rel).read_bytes()).hexdigest(),
                },
                {
                    "seq": 5,
                    "evento": "checagem",
                    "candidato": 3,
                    "criterio": "AC-2",
                    "executavel": "python",
                    "codigo": 0,
                    "duracao_ms": 8,
                    "evidencia_arquivo": ev_ac2_rel,
                    "evidencia_hash": sha256((self.execucao / ev_ac2_rel).read_bytes()).hexdigest(),
                    "resumo_saida": "AC2_OK",
                },
                {
                    "seq": 6,
                    "evento": "verificacao-politicas",
                    "candidato": 3,
                    "candidato_arquivos": {"app.py": self.cand_hash},
                    "documentos": dict(self.docs_hashes),
                    "catalogo_caminho": "fabrica/politicas.json",
                    "catalogo_hash": self.catalogo_hash,
                    "evidencia_arquivo": ev_pol_rel,
                    "evidencia_hash": ev_pol_hash,
                    "politicas_reprovadas": [],
                },
            ],
        }

    def test_sete_secoes_obrigatorias_e_tabelas_evidencia(self):
        estado = self._estado_completo()
        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)

        secoes = [
            "# Visão de Revisão de PR — demanda-pr",
            "## 1. Intenção e Contexto (Humano)",
            "## 2. Próximos Passos e Escopo Implementado (Humano)",
            "## 3. Decisões, Trade-offs e Dispensas (Humano)",
            "## 4. Critérios de Aceite Verificados (Evidências)",
            "## 5. Políticas e Invariantes Determinísticas do Repositório (Evidências)",
            "## 6. Integridade e Auditoria",
        ]
        for sec in secoes:
            self.assertIn(sec, md)

        self.assertIn("| Prontidão | Pronto |", md)
        self.assertIn("AC1_OK", md)
        self.assertIn("AC2_OK", md)
        self.assertIn("POL-STDLIB-PYTHON", md)
        self.assertIn("Nenhuma inconsistência ou evidência desatualizada detectada.", md)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])

    def test_deduplicacao_last_wins_decidir_e_dispensas_ativa_expirada(self):
        estado = self._estado_completo()
        estado["eventos"][-1]["politicas_reprovadas"] = [{"id": "POL-PATH-HYGIENE", "dispensavel": True}]
        ev_pol_rel, ev_pol_hash = self._evidencia_politicas(
            seq=6,
            resultados=[
                {
                    "id": "POL-PATH-HYGIENE",
                    "titulo": "Higiene",
                    "modo": "enforced",
                    "dispensavel": True,
                    "status": "REPROVADO",
                    "arquivos_avaliados": ["projeto/app.py"],
                    "duracao_ms": 1,
                    "violacoes": ["projeto/app.py:1: violação simulada"],
                    "evidencia": "1 violação",
                }
            ],
        )
        estado["eventos"][-1]["evidencia_arquivo"] = ev_pol_rel
        estado["eventos"][-1]["evidencia_hash"] = ev_pol_hash

        estado["eventos"].extend([
            {
                "seq": 7,
                "evento": "decisao-registrada",
                "id": "DEC-1",
                "tipo": "decisao",
                "status": "aberta",
                "resumo": "Versão inicial",
                "racional": "Racional inicial",
            },
            {
                "seq": 8,
                "evento": "decisao-registrada",
                "id": "DEC-1",
                "tipo": "decisao",
                "status": "decidida",
                "resumo": "Versão final",
                "racional": "Racional final",
            },
            {
                "seq": 9,
                "evento": "dispensa-politica",
                "politica": "POL-PATH-HYGIENE",
                "motivo": "Expirada do candidato 2",
                "autor": "dev",
                "candidato": 2,
                "candidato_arquivos": {"app.py": "0" * 64},
            },
            {
                "seq": 10,
                "evento": "dispensa-politica",
                "politica": "POL-PATH-HYGIENE",
                "motivo": "Dispensa ativa atual",
                "autor": "qa",
                "candidato": 3,
                "candidato_arquivos": {"app.py": self.cand_hash},
            },
        ])

        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertNotIn("Versão inicial", md)
        self.assertIn("Versão final", md)
        self.assertIn("Expirada (emitida para candidato #2)", md)
        self.assertIn("Ativa (candidato #3)", md)
        self.assertIn("DISPENSADO (original: REPROVADO)", md)
        self.assertIn("| Prontidão | Pronto |", md)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])

        estado["eventos"].pop()  # Sobra apenas a dispensa do candidato anterior.
        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertIn("Políticas bloqueantes sem dispensa válida", md)
        self.assertNotIn("| Prontidão | Pronto |", md)

    def test_visao_distingue_revisao_registrada_de_evidencia_vigente(self):
        estado = self._estado_completo()
        estado["eventos"].append({"seq": 7, "evento": "revisao", "candidato": 3,
                                  "resultado": "pronta", "evidencias": "Teste | com resultado esperado"})
        self.catalogo_path.unlink()
        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertIn(r"Teste \| com resultado esperado", md)
        self.assertIn("catálogo de políticas indisponível", md)
        self.assertNotIn("| Prontidão | Pronto |", md)

        self.catalogo_path.write_bytes(self.catalogo_bytes)
        estado["fase"] = "verificacao"
        estado["eventos"].append(dict(estado["eventos"][3], seq=8, timeout_s=30))
        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertIn("limite 30 s", md)
        self.assertIn("checagens posteriores", md)
        self.assertNotIn("Válida para o candidato e documentos atuais", md)

    def test_deteccao_stale_documentos_candidato_e_catalogo(self):
        estado = self._estado_completo()

        # Altera plan.md, candidato e politicas.json em disco após verificação
        (self.execucao / "plan.md").write_text("# Plano alterado\n", encoding="utf-8")
        self.cand_path.write_text("print('alterado')\n", encoding="utf-8")
        self.catalogo_path.write_bytes(b'{"versao":1,"politicas":[{"id":"X"}]}\n')

        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertIn("Não pronto (divergências detectadas na fase pronta)", md)
        self.assertIn("DESATUALIZADO", md)
        self.assertIn("catálogo politicas.json foi alterado", md)
        self.assertIn("Arquivo candidato alterado no disco após registro", md)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])

    def test_escape_de_entradas_adversariais_passa_linter_agnostico(self):
        estado = self._estado_completo()
        hostil = (
            "Texto | com pipe\n"
            "e quebra de linha\r\n"
            "> [!NOTE]\n"
            "/approve\n"
            "::: danger\n"
            "[[_TOC_]]\n"
            "<details><summary>Ver</summary><img src='x.png'></details>\n"
            "@aviator https://app.aviator.co/runs/9"
        )
        doc_hostil = (
            "# Título\n\n"
            "> [!WARNING]\n"
            "/merge\n"
            ":::\n"
            "[[_TOC_]]\n"
            "<details><summary>S</summary></details>\n"
            "@aviator app.aviator.co\n"
        )
        (self.execucao / "intent.md").write_text(doc_hostil, encoding="utf-8")
        (self.execucao / "plan.md").write_text(doc_hostil, encoding="utf-8")
        (self.execucao / "spec.md").write_text(
            "- [AC-1] Critério | <details> /approve @aviator\n",
            encoding="utf-8",
        )
        estado["eventos"].append({
            "seq": 7,
            "evento": "decisao-registrada",
            "id": "DEC-HOSTIL",
            "tipo": "risco",
            "status": "aceita",
            "resumo": hostil,
            "racional": hostil,
        })
        estado["eventos"].append({
            "seq": 8,
            "evento": "dispensa-politica",
            "politica": "POL-PATH-HYGIENE",
            "motivo": hostil,
            "autor": "a|b\n/close",
            "candidato": 3,
            "candidato_arquivos": {"app.py": self.cand_hash},
        })
        estado["eventos"][4]["resumo_saida"] = hostil

        md = revisao_pr.renderizar_visao_pr(estado, self.execucao, None)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])
        # Garante que pipes foram escapados nas tabelas
        self.assertIn(r"Texto \| com pipe", md)

    def test_degradacao_limpa_em_execucao_legada_piloto_guia(self):
        estado = json.loads((PILOTO_GUIA_DIR / "estado.json").read_text(encoding="utf-8"))
        md = revisao_pr.renderizar_visao_pr(estado, PILOTO_GUIA_DIR, None)
        self.assertIn("# Visão de Revisão de PR — piloto-guia", md)
        self.assertIn("_Plano detalhado (`plan.md`) ausente nesta execução._", md)
        self.assertIn("_Nenhuma verificação determinística de políticas executada até o momento._", md)
        self.assertIn("AC-1", md)
        self.assertIn("AC-2", md)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(md), [])


if __name__ == "__main__":
    unittest.main()
