"""Testes unitários e negativos (caixa-preta) do motor de políticas determinísticas."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from . import politicas
except ImportError:
    import politicas


CATALOGO_REAL = Path(__file__).with_name("politicas.json").resolve()


class GlobMatcherTest(unittest.TestCase):
    def test_glob_segmentado_nao_cruza_diretorios(self):
        self.assertTrue(politicas._casa_glob("fabrica/fluxo.py", "fabrica/*.py"))
        self.assertTrue(politicas._casa_glob("fabrica/politicas.py", "fabrica/*.py"))
        self.assertFalse(politicas._casa_glob("fabrica/execucoes/x/verificar.py", "fabrica/*.py"))
        self.assertFalse(politicas._casa_glob("fabrica/sub/mod.py", "fabrica/*.py"))

    def test_glob_duplo_asterisco_casa_raiz_e_subpastas(self):
        self.assertTrue(politicas._casa_glob("AI-NATIVE-SDLC.md", "**/*"))
        self.assertTrue(politicas._casa_glob("fabrica/fluxo.py", "**/*"))
        self.assertTrue(politicas._casa_glob("docs/guia/intro.md", "docs/**/*.md"))
        self.assertTrue(politicas._casa_glob("docs/intro.md", "docs/**/*.md"))
        self.assertTrue(politicas._casa_glob(".agents/skills/fabrica-verificar/SKILL.md", ".agents/skills/*/SKILL.md"))
        self.assertFalse(politicas._casa_glob(".agents/skills/a/b/SKILL.md", ".agents/skills/*/SKILL.md"))

    def test_glob_exclui_diretorios_infra_em_wildcards(self):
        self.assertFalse(politicas._casa_glob(".venv/Lib/site.py", "**/*"))
        self.assertFalse(politicas._casa_glob("fabrica/__pycache__/fluxo.cpython-314.pyc", "**/*"))
        self.assertFalse(politicas._casa_glob(".git/config", "**/*"))
        self.assertFalse(politicas._casa_glob("../fora.py", "**/*"))
        self.assertTrue(politicas._casa_glob(".venv/x.py", ".venv/**"))


class PoliticasMotorTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.alvo = self.raiz / "projeto"
        self.alvo.mkdir()
        self.execucao = self.raiz / "fabrica" / "execucoes" / "demanda-teste"
        self.execucao.mkdir(parents=True)
        self._escrever_docs_validos()

        catalogo_dados, _ = politicas.carregar_catalogo(CATALOGO_REAL)
        self.catalogo_base = catalogo_dados
        self.catalogo_path = self.raiz / "fabrica" / "politicas.json"
        self.catalogo_path.parent.mkdir(parents=True, exist_ok=True)
        self.catalogo_path.write_text(json.dumps(catalogo_dados, ensure_ascii=False, indent=2), encoding="utf-8")

    def _escrever_docs_validos(self):
        (self.execucao / "intent.md").write_text("# Intenção\n\nResolver problema real.\n", encoding="utf-8")
        (self.execucao / "spec.md").write_text("# Spec\n\n- [AC-1] Critério observável.\n", encoding="utf-8")
        (self.execucao / "plan.md").write_text("# Plano\n\n## Próximos Passos\n\n1. Implementar.\n", encoding="utf-8")

    def _estado_base(self, arquivos_candidatos=None, eventos=None, seq_cand=3):
        arquivos = {}
        for rel, conteudo in (arquivos_candidatos or {}).items():
            destino = self.alvo / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(conteudo, bytes):
                destino.write_bytes(conteudo)
                dados = conteudo
            else:
                destino.write_text(conteudo, encoding="utf-8")
                dados = conteudo.encode("utf-8")
            arquivos[rel] = politicas._sha256_bytes(dados)
        return {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": "projeto",
            "candidato": {"seq": seq_cand, "arquivos": arquivos},
            "eventos": list(eventos or []),
        }

    def _catalogo_somente(self, pol_id: str, **overrides) -> Path:
        pol = copy.deepcopy(next(p for p in self.catalogo_base["politicas"] if p["id"] == pol_id))
        pol.update(overrides)
        caminho = self.raiz / f"cat-{pol_id.lower()}.json"
        caminho.write_text(json.dumps({"versao": 1, "politicas": [pol]}, ensure_ascii=False, indent=2), encoding="utf-8")
        return caminho

    def _resultado(self, relatorio: dict, pol_id: str) -> dict:
        return next(r for r in relatorio["resultados"] if r["id"] == pol_id)

    def test_pol_doc_intent_positivo_e_negativos(self):
        cat = self._catalogo_somente("POL-DOC-INTENT")
        estado = self._estado_base({"readme.txt": "ok\n"})
        ok = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(ok, "POL-DOC-INTENT")["status"], "PASSOU")
        self.assertEqual(ok["resumo"]["reprovadas_enforced"], 0)

        # plan.md sem heading nem lista
        (self.execucao / "plan.md").write_text("# Plano\n\nTexto livre sem passos.\n", encoding="utf-8")
        sem_passos = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(sem_passos, "POL-DOC-INTENT")["status"], "REPROVADO")

        # spec.md sem critérios AC-N
        self._escrever_docs_validos()
        (self.execucao / "spec.md").write_text("# Spec\n\nSem critérios.\n", encoding="utf-8")
        sem_ac = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(sem_ac, "POL-DOC-INTENT")["status"], "REPROVADO")

        # intent.md com UTF-8 BOM
        self._escrever_docs_validos()
        (self.execucao / "intent.md").write_bytes(b"\xef\xbb\xbf# Intencao\n")
        com_bom = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(com_bom, "POL-DOC-INTENT")["status"], "REPROVADO")

        # plan.md vazio e ausente
        self._escrever_docs_validos()
        (self.execucao / "plan.md").write_text("   \n", encoding="utf-8")
        vazio = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(vazio, "POL-DOC-INTENT")["status"], "REPROVADO")

        (self.execucao / "plan.md").unlink()
        ausente = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(ausente, "POL-DOC-INTENT")["status"], "REPROVADO")

    def test_pol_no_noop_verifier_vacuo_noops_e_substantivo(self):
        cat = self._catalogo_somente("POL-NO-NOOP-VERIFIER")

        # 0 checagens -> passa vacuamente na Etapa 2
        estado_sem = self._estado_base({"app.txt": "ok"})
        res_sem = politicas.avaliar_politicas(estado_sem, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_sem, "POL-NO-NOOP-VERIFIER")["status"], "PASSOU")

        # Comandos no-op diversos devem reprovar
        casos_noop = [
            [sys.executable, "-c", "pass"],
            [sys.executable, "-B", "-c", "print('ok')"],
            [sys.executable, "-c", "exit(0)"],
            [sys.executable, "-m", "time"],
            [sys.executable, "nao_existe.py"],
            ["true"],
            ["exit", "0"],
            ["cmd", "/c", "exit", "0"],
        ]
        for argv in casos_noop:
            estado_bad = self._estado_base(
                {"app.txt": "ok"},
                eventos=[{"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": argv}],
            )
            res_bad = politicas.avaliar_politicas(estado_bad, self.execucao, self.raiz, self.alvo, cat)
            r = self._resultado(res_bad, "POL-NO-NOOP-VERIFIER")
            self.assertEqual(r["status"], "REPROVADO", f"Esperado REPROVADO para {argv!r}")
            self.assertTrue(r["violacoes"])

        # Script no-op em disco (apenas pass)
        estado_script_noop = self._estado_base(
            {"verif_noop.py": "pass\n"},
            eventos=[{"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": [sys.executable, "verif_noop.py"]}],
        )
        res_sn = politicas.avaliar_politicas(estado_script_noop, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_sn, "POL-NO-NOOP-VERIFIER")["status"], "REPROVADO")

        # Script real com assert deve passar
        estado_ok = self._estado_base(
            {"verif_real.py": "from pathlib import Path\nassert Path('verif_real.py').is_file()\n"},
            eventos=[
                {"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": [sys.executable, "-c", "pass"]},
                {"seq": 5, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": [sys.executable, "verif_real.py"]},
            ],
        )
        res_ok = politicas.avaliar_politicas(estado_ok, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_ok, "POL-NO-NOOP-VERIFIER")["status"], "PASSOU")

    def test_pol_no_noop_verifier_regressao_ast_flags_combinadas_e_powershell(self):
        cat = self._catalogo_somente("POL-NO-NOOP-VERIFIER")

        # AST no-ops que não devem ser tratados como verificação substantiva
        ast_noops = [
            "x = 1",
            "1 + 1",
            "def f(): pass",
            "class C: pass",
            "raise SystemExit",
            "raise SystemExit(0)",
            "import sys as s; s.exit(0)",
            "from sys import exit as se; se(0)",
            "import os as o; o._exit(0)",
        ]
        for codigo in ast_noops:
            argv = [sys.executable, "-c", codigo]
            estado_bad = self._estado_base(
                {"app.txt": "ok"},
                eventos=[{"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": argv}],
            )
            res_bad = politicas.avaliar_politicas(estado_bad, self.execucao, self.raiz, self.alvo, cat)
            self.assertEqual(
                self._resultado(res_bad, "POL-NO-NOOP-VERIFIER")["status"],
                "REPROVADO",
                f"Esperado REPROVADO para AST no-op {codigo!r}",
            )

        # Payloads vazios/triviais/aninhados em PowerShell/pwsh devem reprovar
        ps_noops = [
            ["powershell", "-Command", ""],
            ["powershell", "-Command", "exit 0"],
            ["powershell", "-Command", "Write-Output ok"],
            ["powershell", "-Command", "python -c pass"],
            ["pwsh", "-c", ""],
            ["pwsh", "-Command", "exit 0"],
            ["pwsh", "-Command", "Write-Output ok"],
            ["pwsh", "-Command", "python -c pass"],
        ]
        for argv in ps_noops:
            estado_ps_bad = self._estado_base(
                {"app.txt": "ok"},
                eventos=[{"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": argv}],
            )
            res_ps_bad = politicas.avaliar_politicas(estado_ps_bad, self.execucao, self.raiz, self.alvo, cat)
            self.assertEqual(
                self._resultado(res_ps_bad, "POL-NO-NOOP-VERIFIER")["status"],
                "REPROVADO",
                f"Esperado REPROVADO para PowerShell no-op {argv!r}",
            )

        # Flags curtas combinadas (-BO, -Bu) e invocação PowerShell com script real devem passar
        argvs_validos = [
            [sys.executable, "-BO", "real.py"],
            [sys.executable, "-Bu", "real.py"],
            ["powershell", "-Command", "python -BO real.py"],
            ["pwsh", "-Command", "python -BO real.py"],
        ]
        for argv in argvs_validos:
            estado_ok = self._estado_base(
                {"real.py": "assert 1 == 1\n"},
                eventos=[{"seq": 4, "evento": "checagem", "candidato": 3, "criterio": "AC-1", "comando_argv": argv}],
            )
            res_ok = politicas.avaliar_politicas(estado_ok, self.execucao, self.raiz, self.alvo, cat)
            self.assertEqual(
                self._resultado(res_ok, "POL-NO-NOOP-VERIFIER")["status"],
                "PASSOU",
                f"Esperado PASSOU para comando válido {argv!r}",
            )

    def test_pol_stdlib_python_positivo_negativo_e_escopo(self):
        cat = self._catalogo_somente("POL-STDLIB-PYTHON")
        alvo_raiz = self.raiz
        estado_ok = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {}},
            "eventos": [],
        }
        mod_ok = self.raiz / "fabrica" / "auxiliar.py"
        mod_ok.write_text("import json\nimport politicas\nfrom . import revisao_pr\n", encoding="utf-8")
        estado_ok["candidato"]["arquivos"]["fabrica/auxiliar.py"] = politicas._sha256_bytes(mod_ok.read_bytes())

        res_ok = politicas.avaliar_politicas(estado_ok, self.execucao, self.raiz, alvo_raiz, cat)
        self.assertEqual(self._resultado(res_ok, "POL-STDLIB-PYTHON")["status"], "PASSOU")

        # Importação externa em fabrica/*.py -> REPROVADO com arquivo:linha
        mod_bad = self.raiz / "fabrica" / "externo.py"
        mod_bad.write_text("import json\nimport requests\n", encoding="utf-8")
        estado_bad = copy.deepcopy(estado_ok)
        estado_bad["candidato"]["arquivos"] = {
            "fabrica/externo.py": politicas._sha256_bytes(mod_bad.read_bytes()),
        }
        res_bad = politicas.avaliar_politicas(estado_bad, self.execucao, self.raiz, alvo_raiz, cat)
        r = self._resultado(res_bad, "POL-STDLIB-PYTHON")
        self.assertEqual(r["status"], "REPROVADO")
        self.assertTrue(any("fabrica/externo.py:2:" in v and "requests" in v for v in r["violacoes"]))

        # Arquivo fora de fabrica/*.py (subpasta) -> FORA DE ESCOPO
        sub = self.raiz / "fabrica" / "execucoes" / "x" / "verificar.py"
        sub.parent.mkdir(parents=True, exist_ok=True)
        sub.write_text("import requests\n", encoding="utf-8")
        estado_fora = copy.deepcopy(estado_ok)
        estado_fora["candidato"]["arquivos"] = {
            "fabrica/execucoes/x/verificar.py": politicas._sha256_bytes(sub.read_bytes()),
        }
        res_fora = politicas.avaliar_politicas(estado_fora, self.execucao, self.raiz, alvo_raiz, cat)
        self.assertEqual(self._resultado(res_fora, "POL-STDLIB-PYTHON")["status"], "FORA DE ESCOPO")

    def test_pol_no_hardcoded_secrets_mascara_e_ignora_binarios(self):
        cat = self._catalogo_somente("POL-NO-HARDCODED-SECRETS")
        segredo_aws = "AKIA" + "1" * 16
        segredo_ghp = "ghp_" + "a" * 24
        segredo_sk = "sk-" + "x" * 24
        segredo_pem = "-----BEGIN RSA " + "PRIVATE KEY-----"

        estado = self._estado_base({
            "cfg.py": f'TOKEN_A = "{segredo_aws}"\nTOKEN_B = "{segredo_ghp}"\nTOKEN_C = "{segredo_sk}"\nPEM = "{segredo_pem}"\n',
            "img.png": b"\x89PNG\r\n\x1a\n" + segredo_aws.encode("ascii"),
            "blob.dat": b"bin\x00" + segredo_ghp.encode("ascii"),
        })
        res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        r = self._resultado(res, "POL-NO-HARDCODED-SECRETS")
        self.assertEqual(r["status"], "REPROVADO")
        self.assertEqual(r["arquivos_avaliados"], ["projeto/cfg.py"])
        joined = "\n".join(r["violacoes"])
        self.assertIn("projeto/cfg.py:1:", joined)
        self.assertNotIn(segredo_aws, joined)
        self.assertNotIn(segredo_ghp, joined)
        self.assertNotIn(segredo_sk, joined)
        self.assertIn("AKIA****", joined)
        self.assertIn("ghp_****", joined)

        # Somente binário -> FORA DE ESCOPO
        estado_bin = self._estado_base({"foto.png": b"\x89PNG\x00" + segredo_aws.encode("ascii")})
        res_bin = politicas.avaliar_politicas(estado_bin, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_bin, "POL-NO-HARDCODED-SECRETS")["status"], "FORA DE ESCOPO")

    def test_pol_path_hygiene_positivos_e_negativos(self):
        cat = self._catalogo_somente("POL-PATH-HYGIENE")

        # Permitidos: .agents/** e UTF-8 sem BOM
        estado_ok = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {}},
            "eventos": [],
        }
        ag_ok = self.raiz / ".agents" / "skills" / "demo" / "AGENTS.md"
        ag_ok.parent.mkdir(parents=True, exist_ok=True)
        ag_ok.write_text("# Skill notes\n", encoding="utf-8")
        estado_ok["candidato"]["arquivos"][".agents/skills/demo/AGENTS.md"] = politicas._sha256_bytes(ag_ok.read_bytes())

        res_ok = politicas.avaliar_politicas(estado_ok, self.execucao, self.raiz, self.raiz, cat)
        self.assertEqual(self._resultado(res_ok, "POL-PATH-HYGIENE")["status"], "PASSOU")

        # Violações: .tmp, .pyc, __pycache__, AGENTS.md fora de .agents/**, BOM
        estado_bad = self._estado_base({
            "rascunho.tmp": "tmp",
            "mod.pyc": b"\x00\x01",
            "__pycache__/mod.py": "x = 1\n",
            "AGENTS.md": "# Stray\n",
            "bom.txt": b"\xef\xbb\xbftexto\n",
        })
        res_bad = politicas.avaliar_politicas(estado_bad, self.execucao, self.raiz, self.alvo, cat)
        r = self._resultado(res_bad, "POL-PATH-HYGIENE")
        self.assertEqual(r["status"], "REPROVADO")
        self.assertGreaterEqual(len(r["violacoes"]), 5)

    def test_pol_skill_format_valido_e_invalido(self):
        cat = self._catalogo_somente("POL-SKILL-FORMAT")

        estado_ok = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {}},
            "eventos": [],
        }
        sk_ok = self.raiz / ".agents" / "skills" / "minha-skill" / "SKILL.md"
        sk_ok.parent.mkdir(parents=True, exist_ok=True)
        sk_ok.write_text("---\nname: minha-skill\ndescription: Faz algo útil.\n---\n\n# Instruções\n\nPasso 1.\n", encoding="utf-8")
        estado_ok["candidato"]["arquivos"][".agents/skills/minha-skill/SKILL.md"] = politicas._sha256_bytes(sk_ok.read_bytes())

        res_ok = politicas.avaliar_politicas(estado_ok, self.execucao, self.raiz, self.raiz, cat)
        self.assertEqual(self._resultado(res_ok, "POL-SKILL-FORMAT")["status"], "PASSOU")

        # Sem description e corpo vazio
        sk_bad = self.raiz / ".agents" / "skills" / "quebrada" / "SKILL.md"
        sk_bad.parent.mkdir(parents=True, exist_ok=True)
        sk_bad.write_text("---\nname: quebrada\n---\n\n", encoding="utf-8")
        estado_bad = copy.deepcopy(estado_ok)
        estado_bad["candidato"]["arquivos"] = {
            ".agents/skills/quebrada/SKILL.md": politicas._sha256_bytes(sk_bad.read_bytes()),
        }
        res_bad = politicas.avaliar_politicas(estado_bad, self.execucao, self.raiz, self.raiz, cat)
        r_bad = self._resultado(res_bad, "POL-SKILL-FORMAT")
        self.assertEqual(r_bad["status"], "REPROVADO")
        self.assertGreaterEqual(len(r_bad["violacoes"]), 2)

        # Sem frontmatter
        sk_nofm = self.raiz / ".agents" / "skills" / "semfm" / "SKILL.md"
        sk_nofm.parent.mkdir(parents=True, exist_ok=True)
        sk_nofm.write_text("# Apenas título\n", encoding="utf-8")
        estado_nofm = copy.deepcopy(estado_ok)
        estado_nofm["candidato"]["arquivos"] = {
            ".agents/skills/semfm/SKILL.md": politicas._sha256_bytes(sk_nofm.read_bytes()),
        }
        res_nofm = politicas.avaliar_politicas(estado_nofm, self.execucao, self.raiz, self.raiz, cat)
        self.assertEqual(self._resultado(res_nofm, "POL-SKILL-FORMAT")["status"], "REPROVADO")

    def test_pol_markdown_agnostic_pr_review_candidato_e_conceitos_ignorado(self):
        cat = self._catalogo_somente("POL-MARKDOWN-AGNOSTIC")

        # Sem pr-review.md e sem .md em escopo -> FORA DE ESCOPO
        estado_vazio = self._estado_base({"codigo.txt": "ok\n"})
        res_vazio = politicas.avaliar_politicas(estado_vazio, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_vazio, "POL-MARKDOWN-AGNOSTIC")["status"], "FORA DE ESCOPO")

        # pr-review.md limpo -> PASSOU via incluir_pr_review_execucao
        (self.execucao / "pr-review.md").write_text("# PR Review\n\nTexto limpo.\n", encoding="utf-8")
        res_pr_ok = politicas.avaliar_politicas(estado_vazio, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_pr_ok, "POL-MARKDOWN-AGNOSTIC")["status"], "PASSOU")

        # pr-review.md com sintaxe proprietária -> REPROVADO
        (self.execucao / "pr-review.md").write_text("# PR\n\n> [!NOTE]\n> Alerta\n", encoding="utf-8")
        res_pr_bad = politicas.avaliar_politicas(estado_vazio, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res_pr_bad, "POL-MARKDOWN-AGNOSTIC")["status"], "REPROVADO")
        (self.execucao / "pr-review.md").unlink()

        # CONCEITOS_*.md ignorado mesmo com sintaxe citada
        conceito = self.raiz / "docs" / "CONCEITOS_TESTE.md"
        conceito.parent.mkdir(parents=True, exist_ok=True)
        conceito.write_text("> [!NOTE]\n/approve\n<details>\n", encoding="utf-8")
        estado_conc = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {"docs/CONCEITOS_TESTE.md": politicas._sha256_bytes(conceito.read_bytes())}},
            "eventos": [],
        }
        res_conc = politicas.avaliar_politicas(estado_conc, self.execucao, self.raiz, self.raiz, cat)
        self.assertEqual(self._resultado(res_conc, "POL-MARKDOWN-AGNOSTIC")["status"], "FORA DE ESCOPO")

        # Candidato .md em fabrica/ ou docs/ com tokens proibidos -> REPROVADO
        doc_bad = self.raiz / "fabrica" / "guia.md"
        doc_bad.write_text("# Guia\n\n> [!NOTE]\n/approve\n<details><summary>x</summary></details>\n", encoding="utf-8")
        estado_doc = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {"fabrica/guia.md": politicas._sha256_bytes(doc_bad.read_bytes())}},
            "eventos": [],
        }
        res_doc = politicas.avaliar_politicas(estado_doc, self.execucao, self.raiz, self.raiz, cat)
        r_doc = self._resultado(res_doc, "POL-MARKDOWN-AGNOSTIC")
        self.assertEqual(r_doc["status"], "REPROVADO")
        self.assertGreaterEqual(len(r_doc["violacoes"]), 3)

    def test_pol_tests_pass_guarda_recursao_e_comando_objetivo(self):
        cat = self._catalogo_somente("POL-TESTS-PASS")
        mod = self.raiz / "fabrica" / "mod.py"
        mod.write_text("X = 1\n", encoding="utf-8")
        estado = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {"fabrica/mod.py": politicas._sha256_bytes(mod.read_bytes())}},
            "eventos": [],
        }

        anterior = os.environ.get("FABRICA_SKIP_RECURSIVE_TESTS")
        try:
            os.environ["FABRICA_SKIP_RECURSIVE_TESTS"] = "1"
            res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.raiz, cat)
            r = self._resultado(res, "POL-TESTS-PASS")
            self.assertEqual(r["status"], "PASSOU")
            self.assertIn("FABRICA_SKIP_RECURSIVE_TESTS=1", r["evidencia"])
        finally:
            if anterior is None:
                os.environ.pop("FABRICA_SKIP_RECURSIVE_TESTS", None)
            else:
                os.environ["FABRICA_SKIP_RECURSIVE_TESTS"] = anterior

        # Sem guarda ativa usando comando rápido determinístico de falha e sucesso
        cat_fail = self._catalogo_somente(
            "POL-TESTS-PASS",
            parametros={
                "comando": ["{python}", "-c", "import sys; sys.exit(2)"],
                "timeout": 10,
                "guarda_recursao_env": "FABRICA_GUARD_INEXISTENTE_TEST",
            },
        )
        res_fail = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.raiz, cat_fail)
        self.assertEqual(self._resultado(res_fail, "POL-TESTS-PASS")["status"], "REPROVADO")

        cat_ok = self._catalogo_somente(
            "POL-TESTS-PASS",
            parametros={
                "comando": ["{python}", "-c", "print('TESTS_OK')"],
                "timeout": 10,
                "guarda_recursao_env": "FABRICA_GUARD_INEXISTENTE_TEST",
            },
        )
        res_ok = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.raiz, cat_ok)
        self.assertEqual(self._resultado(res_ok, "POL-TESTS-PASS")["status"], "PASSOU")

    def test_pol_tsunami_tests_shadow_e_ausencia_venv(self):
        cat = self._catalogo_somente("POL-TSUNAMI-TESTS")
        ts_dir = self.raiz / "simulador-tsunami"
        ts_dir.mkdir()
        arq = ts_dir / "model.py"
        arq.write_text("def step():\n    return 1\n", encoding="utf-8")
        estado = {
            "id": "demanda-teste",
            "fase": "construcao",
            "alvo": ".",
            "candidato": {"seq": 3, "arquivos": {"simulador-tsunami/model.py": politicas._sha256_bytes(arq.read_bytes())}},
            "eventos": [],
        }

        res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.raiz, cat)
        r = self._resultado(res, "POL-TSUNAMI-TESTS")
        self.assertEqual(r["status"], "AVISO")
        self.assertIn(".venv", r["evidencia"])
        self.assertEqual(res["resumo"]["avisos_shadow"], 1)
        self.assertEqual(res["resumo"]["reprovadas_enforced"], 0)

        # Shadow em falha nunca conta em reprovadas_enforced
        cat_shadow = self._catalogo_somente(
            "POL-TSUNAMI-TESTS",
            parametros={"comando": ["{python}", "-c", "raise SystemExit(1)"], "timeout": 10},
        )
        res_sh = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.raiz, cat_shadow)
        r_sh = self._resultado(res_sh, "POL-TSUNAMI-TESTS")
        self.assertEqual(r_sh["status"], "AVISO")
        self.assertEqual(res_sh["resumo"]["avisos_shadow"], 1)
        self.assertEqual(res_sh["resumo"]["reprovadas_enforced"], 0)

    def test_politicas_escolhem_projeto_pelo_caminho_relativo_a_raiz(self):
        for projeto, arquivo, esperadas in (
            ("gerenciador-skills", "src/Village.tsx",
             {"POL-TYPECHECK", "POL-DEAD-CODE", "POL-INTEGRATION", "POL-E2E"}),
            ("simulador-tsunami", "tests/test_propriedades.py",
             {"POL-TSUNAMI-TESTS", "POL-PROPERTY-TESTS", "POL-MUTATION"}),
            ("fabrica/verificacao", "Fluxo.tla", {"POL-TLA"}),
            ("fabrica/verificacao", "provar_z3.py", {"POL-Z3"}),
            ("fabrica/verificacao", "fuzz_fluxo.py", {"POL-FUZZ"}),
            ("fabrica/verificacao", "verificar.py", {"POL-TLA", "POL-Z3", "POL-FUZZ"}),
        ):
            with self.subTest(projeto=projeto):
                self.alvo = self.raiz / projeto
                estado = self._estado_base({arquivo: "# módulo"})
                estado["alvo"] = projeto
                regras = [copy.deepcopy(p) for p in self.catalogo_base["politicas"]
                          if p["tipo"] == "command" and p["parametros"].get("diretorio")]
                for regra in regras:
                    # Falha se o diretório de trabalho estiver errado.
                    regra["parametros"]["comando"] = [
                        "{python}", "-c", f"from pathlib import Path; raise SystemExit(int(not Path({arquivo!r}).is_file()))"
                    ]
                self.catalogo_path.write_text(json.dumps({"politicas": regras}), encoding="utf-8")
                res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, self.catalogo_path)
                self.assertEqual({p["id"] for p in res["resultados"] if p["status"] == "PASSOU"}, esperadas)
                self.assertEqual(res["resumo"]["avisos_shadow"], 0)
                self.assertEqual(res["resumo"]["fora_de_escopo"], len(regras) - len(esperadas))

    def test_diretorio_invalido_ou_comando_ausente_nunca_conta_como_sucesso(self):
        estado = self._estado_base({"modulo.ts": "export {}"})
        for modo, status in (("shadow", "AVISO"), ("enforced", "REPROVADO")):
            for pasta in ("..", "nao-existe", "projeto"):
                cat = self._catalogo_somente("POL-TYPECHECK", modo=modo, escopo=["projeto/*.ts"],
                                             parametros={"diretorio": pasta, "comando": ["ferramenta-ausente-123"]})
                res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
                self.assertEqual(self._resultado(res, "POL-TYPECHECK")["status"], status)
                self.assertEqual(res["resumo"]["reprovadas_enforced"], int(modo == "enforced"))

    def test_tipo_obrigatorio_bloqueia_falha_do_compilador(self):
        self.alvo = self.raiz / "gerenciador-skills"
        cat = self._catalogo_somente("POL-TYPECHECK", parametros={
            "diretorio": "gerenciador-skills",
            "comando": ["{python}", "-c", "raise SystemExit(1)"], "timeout": 10,
        })
        for extensao in ("ts", "tsx", "mts", "cts"):
            with self.subTest(extensao=extensao):
                estado = self._estado_base({f"src/item.{extensao}": "const id: number = 'x';"})
                estado["alvo"] = "gerenciador-skills"
                res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
                resultado = self._resultado(res, "POL-TYPECHECK")
                self.assertEqual(resultado["status"], "REPROVADO")
                self.assertIn("exit=1", resultado["evidencia"])
                self.assertFalse(resultado["dispensavel"])

    def test_arquitetura_respeita_direcao_e_imports_relativos(self):
        self.alvo = self.raiz
        cat = self._catalogo_somente("POL-ARCHITECTURE")
        for linha in ("from . import fluxo as f", "import fabrica.fluxo", "from fluxo import Execucao",
                      "from fabrica import revisao_pr", "from .revisao_pr import renderizar_visao_pr"):
            with self.subTest(linha=linha):
                estado = self._estado_base({"fabrica/politicas.py": "# regra\n" + linha})
                res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
                r = self._resultado(res, "POL-ARCHITECTURE")
                self.assertEqual(r["status"], "REPROVADO")
                self.assertEqual(res["resumo"]["reprovadas_enforced"], 1)
                self.assertIn("fabrica/politicas.py:2:", r["violacoes"][0])
        estado = self._estado_base({"fabrica/revisao_pr.py": "from . import politicas\n# import fluxo"})
        res = politicas.avaliar_politicas(estado, self.execucao, self.raiz, self.alvo, cat)
        self.assertEqual(self._resultado(res, "POL-ARCHITECTURE")["status"], "PASSOU")

    def test_dispensa_ativa_expirada_e_evidencia_json(self):
        cat = self._catalogo_somente("POL-PATH-HYGIENE")
        estado = self._estado_base({"rascunho.tmp": "x"})
        dispensa = [{
            "politica": "POL-PATH-HYGIENE",
            "motivo": "Arquivo temporário intencional de teste",
            "autor": "qa",
            "candidato": 3,
            "candidato_arquivos": estado["candidato"]["arquivos"],
        }]
        res_disp = politicas.avaliar_politicas(
            estado, self.execucao, self.raiz, self.alvo, cat,
            dispensas_ativas=dispensa, seq_evento=10,
        )
        self.assertEqual(self._resultado(res_disp, "POL-PATH-HYGIENE")["status"], "DISPENSADO")
        self.assertEqual(res_disp["resumo"]["dispensadas"], 1)
        self.assertEqual(res_disp["resumo"]["reprovadas_enforced"], 0)
        self.assertEqual(res_disp["politicas_reprovadas"], [{"id": "POL-PATH-HYGIENE", "dispensavel": True}])

        # Verifica arquivo de evidência gravado e hash
        ev_file = self.execucao / res_disp["evidencia_arquivo"]
        self.assertTrue(ev_file.is_file())
        self.assertEqual(ev_file.name, "politicas-10.json")
        self.assertEqual(politicas._sha256_bytes(ev_file.read_bytes()), res_disp["evidencia_hash"])
        ev_json = json.loads(ev_file.read_text(encoding="utf-8"))
        self.assertEqual(ev_json["seq"], 10)
        self.assertEqual(ev_json["resumo"]["dispensadas"], 1)

        # Mudou seq do candidato -> dispensa não se aplica
        estado_novo = copy.deepcopy(estado)
        estado_novo["candidato"]["seq"] = 4
        res_exp = politicas.avaliar_politicas(
            estado_novo, self.execucao, self.raiz, self.alvo, cat,
            dispensas_ativas=dispensa, seq_evento=11,
        )
        self.assertEqual(self._resultado(res_exp, "POL-PATH-HYGIENE")["status"], "REPROVADO")
        self.assertEqual(res_exp["resumo"]["reprovadas_enforced"], 1)


if __name__ == "__main__":
    unittest.main()
