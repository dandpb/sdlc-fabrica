"""Testes E2E (caixa-preta via CLI) do fluxo enxuto de revisão baseada em evidências."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from . import revisao_pr
except ImportError:
    import revisao_pr


REPO_RAIZ = Path(__file__).resolve().parents[1]
CLI = Path(__file__).with_name("fluxo.py").resolve()
CATALOGO_REAL = Path(__file__).with_name("politicas.json").resolve()


class FluxoEnxutoE2ETest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.execucao_id = "demanda-e2e"
        self.execucao = self.raiz / "fabrica" / "execucoes" / self.execucao_id
        self.catalogo = self.raiz / "fabrica" / "politicas.json"
        self.catalogo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CATALOGO_REAL, self.catalogo)

    def cli(self, *args, execucao_id=None, raiz=None, esperado=0, env_extra=None):
        eid = execucao_id or self.execucao_id
        raiz_dir = raiz or self.raiz
        acao = args[0]
        resto = args[1:]
        comando = [sys.executable, "-B", "-X", "utf8", str(CLI), "--raiz", str(raiz_dir), acao, eid, *resto]
        env = os.environ.copy()
        env["FABRICA_SKIP_RECURSIVE_TESTS"] = "1"
        if env_extra:
            env.update(env_extra)
        resultado = subprocess.run(
            comando,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
        )
        if esperado is not None:
            self.assertEqual(
                resultado.returncode,
                esperado,
                f"Comando {comando!r} retornou {resultado.returncode}:\nSTDOUT:\n{resultado.stdout}\nSTDERR:\n{resultado.stderr}",
            )
        return resultado

    def _estado(self, execucao_id=None, raiz=None):
        res = self.cli("status", "--json", execucao_id=execucao_id, raiz=raiz, esperado=0)
        return json.loads(res.stdout)

    def _preparar_demanda_base(self, criterios=None, com_plan=True):
        self.cli("iniciar", "--alvo", ".", "--pedido", "Entrega enxuta E2E")
        (self.execucao / "intent.md").write_text(
            "# Intenção\n\n## Pedido\n\nValidar fluxo enxuto.\n\n## Escopo\n\nLocal.\n",
            encoding="utf-8",
        )
        criterios_txt = criterios or "- [AC-1] Módulo retorna soma esperada.\n- [AC-2] CLI executa verificação real.\n"
        (self.execucao / "spec.md").write_text(
            f"# Especificação\n\n## Critérios de aceite\n\n{criterios_txt}",
            encoding="utf-8",
        )
        if com_plan:
            (self.execucao / "plan.md").write_text(
                "# Plano\n\n## Próximos Passos\n\n1. Implementar módulo stdlib.\n2. Verificar critérios e políticas.\n",
                encoding="utf-8",
            )

    def _criar_modulo_e_verificador_validos(self):
        mod = self.raiz / "fabrica" / "modulo_demo.py"
        mod.write_text("def somar(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        verif = self.raiz / "scripts" / "verificar_demo.py"
        verif.parent.mkdir(parents=True, exist_ok=True)
        verif.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, str(Path('fabrica').resolve()))\n"
            "import modulo_demo\n"
            "criterio = sys.argv[1]\n"
            "if criterio == 'AC-1':\n"
            "    assert modulo_demo.somar(2, 3) == 5\n"
            "    print('AC1_VERIFICADO')\n"
            "elif criterio == 'AC-2':\n"
            "    assert modulo_demo.somar(0, 0) == 0\n"
            "    print('AC2_VERIFICADO')\n"
            "else:\n"
            "    raise SystemExit(2)\n",
            encoding="utf-8",
        )
        return "fabrica/modulo_demo.py", "scripts/verificar_demo.py"

    def test_fluxo_completo_quatro_etapas_caminho_feliz(self):
        # Etapa 1: Captura de intenção
        self._preparar_demanda_base()
        arq_mod, arq_verif = self._criar_modulo_e_verificador_validos()

        # Etapa 2: Próximos passos, decisões (last-wins) e candidato
        self.cli("planejar", "--risco", "moderado")
        self.cli(
            "decidir",
            "--decisao-id", "DEC-1",
            "--tipo", "escolha",
            "--resumo", "Rascunho inicial",
            "--racional", "Texto provisório",
            "--status", "aberta",
            "--autor", "dev",
        )
        self.cli(
            "decidir",
            "--decisao-id", "DEC-1",
            "--tipo", "escolha",
            "--resumo", "Manter apenas stdlib",
            "--racional", "Portabilidade sem .venv",
            "--status", "decidida",
            "--autor", "arq",
        )
        self.cli("candidatar", arq_mod, arq_verif)

        # Etapa 3: Coleta de evidências vinculadas por SHA-256
        self.cli("checar", "AC-1", "--", sys.executable, arq_verif, "AC-1", esperado=0)
        self.cli("checar", "AC-2", "--", sys.executable, arq_verif, "AC-2", esperado=0)

        estado_pos_checar = self._estado()
        checagens = [e for e in estado_pos_checar["eventos"] if e["evento"] == "checagem"]
        self.assertEqual(len(checagens), 2)
        ev1 = self.execucao / checagens[0]["evidencia_arquivo"]
        self.assertTrue(ev1.is_file())
        ev1_json = json.loads(ev1.read_text(encoding="utf-8"))
        self.assertEqual(ev1_json["codigo"], 0)
        self.assertEqual(checagens[0]["timeout_s"], 120)
        self.assertEqual(ev1_json["timeout_s"], 120)
        self.assertIn("AC1_VERIFICADO", ev1_json["stdout_trecho"])
        self.assertIn("plan.md", ev1_json["documentos"])
        self.assertIsInstance(ev1_json["comando_argv"], list)
        self.assertTrue(ev1_json["comando_texto"])

        # A única rodada de políticas inclui a prévia da revisão e todas as checagens.
        self.cli("visao-pr")
        pr_review = self.execucao / "pr-review.md"
        res_pol = self.cli("verificar-politicas")
        self.assertIn("0 reprovada(s) enforced", res_pol.stdout)
        ev_pol_rel = self._estado()["eventos"][-1]["evidencia_arquivo"]
        ev_pol_json = json.loads((self.execucao / ev_pol_rel).read_text(encoding="utf-8"))
        pol_md = next(r for r in ev_pol_json["resultados"] if r["id"] == "POL-MARKDOWN-AGNOSTIC")
        self.assertEqual(pol_md["status"], "PASSOU")
        self.assertIn(pr_review.relative_to(self.raiz).as_posix(), pol_md["arquivos_avaliados"])
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "AC-1, AC-2 e políticas aprovados", esperado=0)

        # Etapa 4: Visão aprovada, entrega local e fechamento
        self.cli("visao-pr", esperado=0)
        self.assertTrue(pr_review.is_file())
        pr_texto = pr_review.read_text(encoding="utf-8")
        self.assertIn("| Fase atual | `pronta` |", pr_texto)
        self.assertIn(ev_pol_rel, pr_texto)
        self.assertIn("| POL-MARKDOWN-AGNOSTIC | enforced | PASSOU |", pr_texto)
        for secao in (
            "# Visão de Revisão de PR — demanda-e2e",
            "## 1. Intenção e Contexto (Humano)",
            "## 2. Próximos Passos e Escopo Implementado (Humano)",
            "## 3. Decisões, Trade-offs e Dispensas (Humano)",
            "## 4. Critérios de Aceite Verificados (Evidências)",
            "## 5. Políticas e Invariantes Determinísticas do Repositório (Evidências)",
            "## 6. Integridade e Auditoria",
        ):
            self.assertIn(secao, pr_texto)
        self.assertIn("Manter apenas stdlib", pr_texto)
        self.assertNotIn("Rascunho inicial", pr_texto)
        self.assertEqual(revisao_pr.validar_markdown_agnostico(pr_texto), [])

        self.cli("entregar", "--referencia", arq_mod, "--prova", "pr-review.md validado", esperado=0)
        self.cli("fechar", "--sinal", "Fluxo concluído e monitorado", esperado=0)
        estado = self._estado()
        self.assertEqual(estado["fase"], "fechada")
        self.assertEqual(sum(e["evento"] == "verificacao-politicas" for e in estado["eventos"]), 1)

    def test_checar_timeout_e_erro_comando_persistem_evidencia(self):
        self._preparar_demanda_base("- [AC-1] Testa timeout e comando ausente.\n")
        arq_mod, _ = self._criar_modulo_e_verificador_validos()
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", arq_mod)

        # Timeout (124)
        falha = self.cli(
            "checar",
            "--timeout", "1",
            "AC-1",
            "--",
            sys.executable, "-c", "import time, sys; print('PARCIAL_OUT'); sys.stdout.flush(); time.sleep(5)",
            esperado=1,
        )
        ev_timeout = self._estado()["eventos"][-1]
        self.assertEqual(ev_timeout["codigo"], 124)
        self.assertEqual(ev_timeout["motivo"], "tempo excedido")
        self.assertIn("limite 1 s", falha.stdout)
        self.assertIn(ev_timeout["motivo"], falha.stdout)
        self.assertIn(ev_timeout["evidencia_arquivo"], falha.stdout)
        ev_timeout_json = json.loads((self.execucao / ev_timeout["evidencia_arquivo"]).read_text(encoding="utf-8"))
        self.assertEqual(ev_timeout_json["codigo"], 124)
        self.assertIn("PARCIAL_OUT", ev_timeout_json["stdout_trecho"])
        ultimo = json.loads(self.cli("orientar", "--json").stdout)["ultimo_evento"]
        self.assertGreater(ev_timeout["duracao_ms"], 0)
        for registro in (ev_timeout, ev_timeout_json, ultimo):
            self.assertEqual(registro["timeout_s"], 1)
            self.assertEqual(registro["duracao_ms"], ev_timeout["duracao_ms"])

        # OSError / comando indisponível (125)
        self.cli("checar", "AC-1", "--", "comando_inexistente_e2e_xyz_999", esperado=1)
        ev_os = self._estado()["eventos"][-1]
        self.assertEqual(ev_os["codigo"], 125)
        self.assertEqual(ev_os["motivo"], "comando indisponível")
        ev_os_json = json.loads((self.execucao / ev_os["evidencia_arquivo"]).read_text(encoding="utf-8"))
        self.assertEqual(ev_os_json["codigo"], 125)

    def test_candidatos_da_fabrica_sem_diretorio_de_verificacao_sao_bloqueados(self):
        # Faltam as ferramentas, embora os módulos do produto sejam válidos.
        for nome in ("fluxo.py", "politicas.py", "revisao_pr.py"):
            shutil.copy2(REPO_RAIZ / "fabrica" / nome, self.raiz / "fabrica" / nome)

        self._preparar_demanda_base("- [AC-1] A CLI consegue listar as ações da fábrica.\n")
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", "fabrica/fluxo.py", "fabrica/politicas.py", "fabrica/revisao_pr.py")
        self.cli("checar", "AC-1", "--", sys.executable, "-B", "fabrica/fluxo.py", "--help")
        res = self.cli("verificar-politicas", esperado=1)
        self.assertIn("3 reprovada(s) enforced", res.stdout)
        bloqueio = self.cli("revisar", "--decisao", "aprovar", "--evidencias", "CLI disponível", esperado=2)
        for regra in ("POL-TLA", "POL-Z3", "POL-FUZZ"):
            self.assertIn(f"REPROVADO · {regra}", res.stdout)
            self.assertIn(regra, bloqueio.stderr)
            rejeicao = self.cli("dispensar", "--politica", regra, "--motivo", "Sem ferramentas", esperado=2)
            self.assertIn(f"Política não dispensável: {regra}", rejeicao.stderr)
        self.assertEqual(self._estado()["fase"], "verificacao")

    def test_rejeicoes_negativas_objetivas_politicas_reais(self):
        # 1. POL-STDLIB-PYTHON: import externo em fabrica/*.py
        self._preparar_demanda_base("- [AC-1] Critério válido.\n")
        ruim_stdlib = self.raiz / "fabrica" / "ruim.py"
        ruim_stdlib.write_text("import json\nimport requests\n", encoding="utf-8")
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", "fabrica/ruim.py")
        self.cli("checar", "AC-1", "--", sys.executable, "-c", "assert 1 == 1", esperado=0)
        res_std = self.cli("verificar-politicas", esperado=1)
        self.assertIn("POL-STDLIB-PYTHON", res_std.stdout)
        self.assertIn("fabrica/ruim.py:2", res_std.stdout)

        ev_pol = json.loads((self.execucao / self._estado()["eventos"][-1]["evidencia_arquivo"]).read_text(encoding="utf-8"))
        r_std = next(r for r in ev_pol["resultados"] if r["id"] == "POL-STDLIB-PYTHON")
        self.assertEqual(r_std["status"], "REPROVADO")
        self.assertTrue(any("fabrica/ruim.py:2:" in v for v in r_std["violacoes"]))
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Tentativa com stdlib violada", esperado=2)

        # 2. POL-NO-NOOP-VERIFIER: checagem python -c "pass" bloqueia aprovação
        ruim_stdlib.unlink()
        arq_mod, _ = self._criar_modulo_e_verificador_validos()
        self.cli("candidatar", arq_mod)
        self.cli("checar", "AC-1", "--", sys.executable, "-c", "pass", esperado=0)
        self.cli("verificar-politicas", esperado=1)
        ev_noop = json.loads((self.execucao / self._estado()["eventos"][-1]["evidencia_arquivo"]).read_text(encoding="utf-8"))
        r_noop = next(r for r in ev_noop["resultados"] if r["id"] == "POL-NO-NOOP-VERIFIER")
        self.assertEqual(r_noop["status"], "REPROVADO")
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Tentativa no-op", esperado=2)

        # 3. POL-NO-HARDCODED-SECRETS: segredo construído dinamicamente é detectado e mascarado
        segredo_dinamico = "ghp_" + "z" * 24
        arq_sec = self.raiz / "cfg_segredo.py"
        arq_sec.write_text(f'TOKEN = "{segredo_dinamico}"\n', encoding="utf-8")
        self.cli("candidatar", arq_mod, "cfg_segredo.py")
        self.cli("checar", "AC-1", "--", sys.executable, "-c", "assert 1 == 1", esperado=0)
        res_sec = self.cli("verificar-politicas", esperado=1)
        self.assertIn("POL-NO-HARDCODED-SECRETS", res_sec.stdout)
        self.assertIn("cfg_segredo.py:1", res_sec.stdout)
        self.assertNotIn(segredo_dinamico, res_sec.stdout + res_sec.stderr)
        ev_sec_txt = (self.execucao / self._estado()["eventos"][-1]["evidencia_arquivo"]).read_text(encoding="utf-8")
        self.assertNotIn(segredo_dinamico, ev_sec_txt)
        self.assertIn("ghp_****", ev_sec_txt)

        # 4. POL-MARKDOWN-AGNOSTIC: pr-review.md adulterado reprova + visao-pr bloqueia path traversal
        arq_sec.unlink()
        self.cli("candidatar", arq_mod)
        self.cli("checar", "AC-1", "--", sys.executable, "-c", "assert 1 == 1", esperado=0)
        (self.execucao / "pr-review.md").write_text("# PR\n\n> [!NOTE]\n/approve\n", encoding="utf-8")
        self.cli("verificar-politicas", esperado=1)
        ev_md = json.loads((self.execucao / self._estado()["eventos"][-1]["evidencia_arquivo"]).read_text(encoding="utf-8"))
        r_md = next(r for r in ev_md["resultados"] if r["id"] == "POL-MARKDOWN-AGNOSTIC")
        self.assertEqual(r_md["status"], "REPROVADO")
        self.cli("visao-pr", "--saida", "../fora.md", esperado=2)

    def test_invalidacao_por_mutacao_e_ciclo_de_dispensa(self):
        self._preparar_demanda_base("- [AC-1] Critério real.\n")
        arq_mod, arq_verif = self._criar_modulo_e_verificador_validos()
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", arq_mod, arq_verif)
        self.cli("checar", "AC-1", "--", sys.executable, arq_verif, "AC-1", esperado=0)
        self.cli("verificar-politicas", esperado=0)
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "OK", esperado=0)
        self.cli("prontidao", esperado=0)

        # Mutação de plan.md invalida prontidao; restaurar volta a validar
        plan_path = self.execucao / "plan.md"
        plan_orig = plan_path.read_bytes()
        plan_path.write_text("# Plano alterado\n\n## Próximos Passos\n\n1. Outro.\n", encoding="utf-8")
        self.cli("prontidao", esperado=2)
        plan_path.unlink()
        self.cli("prontidao", esperado=2)
        plan_path.write_bytes(plan_orig)
        self.cli("prontidao", esperado=0)

        # Mutação de spec.md invalida prontidao
        spec_path = self.execucao / "spec.md"
        spec_orig = spec_path.read_bytes()
        spec_path.write_text("# Spec\n\n- [AC-1] Alterado.\n", encoding="utf-8")
        self.cli("prontidao", esperado=2)
        spec_path.write_bytes(spec_orig)
        self.cli("prontidao", esperado=0)

        # Mutação de politicas.json invalida prontidao
        cat_orig = self.catalogo.read_bytes()
        cat_edit = json.loads(cat_orig.decode("utf-8"))
        cat_edit["politicas"][0]["titulo"] = "Título editado"
        self.catalogo.write_text(json.dumps(cat_edit, ensure_ascii=False, indent=2), encoding="utf-8")
        self.cli("prontidao", esperado=2)
        self.catalogo.write_bytes(cat_orig)
        self.cli("prontidao", esperado=0)

        # Mutação do candidato invalida prontidao
        mod_path = self.raiz / arq_mod
        mod_orig = mod_path.read_bytes()
        mod_path.write_text("def somar(a, b):\n    return a + b + 1\n", encoding="utf-8")
        self.cli("prontidao", esperado=2)
        mod_path.write_bytes(mod_orig)
        self.cli("prontidao", esperado=0)

        # Ciclo de dispensa: POL-PATH-HYGIENE é dispensável, POL-STDLIB-PYTHON não é
        tmp_cand = self.raiz / "rascunho.tmp"
        tmp_cand.write_text("temporario\n", encoding="utf-8")
        self.cli("candidatar", arq_mod, arq_verif, "rascunho.tmp")
        self.cli("checar", "AC-1", "--", sys.executable, arq_verif, "AC-1", esperado=0)
        self.cli("verificar-politicas", esperado=1)

        # Não dispensável -> falha
        self.cli("dispensar", "--politica", "POL-STDLIB-PYTHON", "--motivo", "Proibido", esperado=2)
        # Sem dispensa -> revisar aprovar falha
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Sem dispensa", esperado=2)

        # Concede dispensa -> desbloqueia revisar e prontidao SEM re-executar verificar-politicas
        self.cli("dispensar", "--politica", "POL-PATH-HYGIENE", "--motivo", "Arquivo temporário validado", "--autor", "qa", esperado=0)
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Com dispensa ativa", esperado=0)
        self.cli("prontidao", esperado=0)

        # Atualizar candidato expira a dispensa automaticamente
        extra = self.raiz / "extra.txt"
        extra.write_text("novo arquivo\n", encoding="utf-8")
        self.cli("candidatar", arq_mod, arq_verif, "rascunho.tmp", "extra.txt")
        self.cli("checar", "AC-1", "--", sys.executable, arq_verif, "AC-1", esperado=0)
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Dispensa expirada", esperado=2)

    def test_compatibilidade_legada_piloto_guia_e_sem_catalogo(self):
        # Exemplo de execução legada permanece legível
        res = self.cli("status", execucao_id="piloto-guia", raiz=REPO_RAIZ, esperado=0)
        self.assertIn("piloto-guia", res.stdout)
        self.assertIn("fechada", res.stdout)

        # Fluxo sem politicas.json e sem plan.md continua compatível
        self.catalogo.unlink()
        self._preparar_demanda_base("- [AC-1] Compatível legado.\n", com_plan=False)
        arq_mod, arq_verif = self._criar_modulo_e_verificador_validos()
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", arq_mod, arq_verif)
        self.cli("checar", "AC-1", "--", sys.executable, arq_verif, "AC-1", esperado=0)
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Legado ok", esperado=0)
        self.cli("prontidao", esperado=0)
        self.cli("entregar", "--referencia", arq_mod, "--prova", "Legado ok", esperado=0)
        self.cli("fechar", "--sinal", "Fechado legado", esperado=0)

    def test_bloqueia_bypass_checagem_posterior_a_verificacao_politicas(self):
        # Etapa 2: verificar-politicas com 0 checagens passa inicialmente
        self._preparar_demanda_base("- [AC-1] Critério real protegido contra bypass.\n")
        arq_mod, _ = self._criar_modulo_e_verificador_validos()
        self.cli("planejar", "--risco", "baixo")
        self.cli("candidatar", arq_mod)
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Prematuro", esperado=1)
        self.cli("verificar-politicas", esperado=0)

        # Etapa 3: checagem no-op posterior ao verificar-politicas não pode passar pelo gate
        self.cli("checar", "AC-1", "--", sys.executable, "-c", "pass", esperado=0)
        res_rev = self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Tentativa bypass", esperado=2)
        self.assertIn("checagens posteriores", res_rev.stderr)
        self.cli("prontidao", esperado=2)

        # Re-executar verificar-politicas após a checagem no-op reprova objetivamente em POL-NO-NOOP-VERIFIER
        self.cli("verificar-politicas", esperado=1)
        ev_pol = json.loads((self.execucao / self._estado()["eventos"][-1]["evidencia_arquivo"]).read_text(encoding="utf-8"))
        r_noop = next(r for r in ev_pol["resultados"] if r["id"] == "POL-NO-NOOP-VERIFIER")
        self.assertEqual(r_noop["status"], "REPROVADO")
        self.cli("revisar", "--decisao", "aprovar", "--evidencias", "Ainda reprovado", esperado=2)


if __name__ == "__main__":
    unittest.main()
