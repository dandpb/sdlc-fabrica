"""Motor determinístico de avaliação de políticas da fábrica de software. Requer Python 3.10+."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import fnmatch
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
from time import monotonic
from typing import Any


CRITERIO = re.compile(r"^- \[(AC-[1-9][0-9]*)\][ \t]+\S.*$", re.MULTILINE)
HEADING_PROXIMOS_PASSOS = re.compile(r"^#{1,6}\s+Pr[oó]ximos\s+Passos\b", re.MULTILINE | re.IGNORECASE)
LISTA_PASSOS = re.compile(r"^(?:[-*]|\d+\.)\s+\S+", re.MULTILINE)

DIRETORIOS_INFRA = frozenset({".venv", "__pycache__", ".git"})
EXTENSOES_BINARIAS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".pdf", ".pyc",
    ".sqlite", ".db", ".woff2", ".exe", ".zip", ".ico", ".bmp", ".ttf", ".woff",
})

PADROES_MARKDOWN_PROIBIDOS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Alerta proprietário do GitHub", re.compile(r"(?im)^\s*>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]")),
    ("Quick action proprietária do GitLab", re.compile(r"(?im)^/(approve|merge|reopen|close|label|unlabel|assign|unassign|spend|estimate)\b")),
    ("TOC proprietário do GitLab", re.compile(r"(?im)\[\[_TOC_\]\]")),
    ("Bloco proprietário do GitLab (:::)", re.compile(r"(?im)^:::")),
    ("Tag HTML bruta (<details>/<summary>/<img>)", re.compile(r"(?i)<\s*/?\s*(details|summary|img)\b")),
    ("Referência acoplada a SaaS de review", re.compile(r"(?i)(?:@aviator\b|app\.aviator\.co)")),
)

MODULOS_PYTHON_TRIVIAIS_PADRAO = frozenset({"this", "antigravity", "time", "calendar"})
FLAGS_PYTHON_SEM_ARG = frozenset({
    "-b", "-bb", "-B", "-d", "-E", "-i", "-I", "-O", "-OO", "-q", "-s", "-S", "-u", "-v", "-x",
})
CHARS_FLAG_PYTHON_SEM_ARG = frozenset("bBdEiIOqsSuvx")
FLAGS_PYTHON_COM_ARG = ("-W", "-X", "--check-hash-based-pycs")
CHAMADAS_SAIDA_TRIVIAIS = frozenset({"print", "exit", "quit"})
SHELL_NOOPS = frozenset({"true", ":", "exit", "echo"})


class ErroPolitica(Exception):
    """Erro estrutural ao carregar catálogo ou avaliar políticas."""


def ha_checagem_posterior(eventos, verificacao):
    """Uma rodada abrange apenas os verificadores já executados nesse candidato."""
    return any(
        ev.get("evento") == "checagem" and ev.get("candidato") == verificacao.get("candidato")
        and ev.get("seq", 0) > verificacao.get("seq", 0)
        for ev in eventos
    )


def bloqueios(verificacao, dispensas):
    return [
        str(item.get("id") or "desconhecida")
        for item in verificacao.get("politicas_reprovadas") or []
        if not (item.get("dispensavel") and item.get("id") in dispensas)
    ]


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(dados: bytes) -> str:
    return sha256(dados).hexdigest()


def _normalizar_posix(caminho: str | PurePosixPath | Path) -> str:
    texto = str(caminho).replace("\\", "/").strip()
    while texto.startswith("./"):
        texto = texto[2:]
    texto = texto.lstrip("/")
    if not texto:
        return ""
    partes = [p for p in PurePosixPath(texto).parts if p not in ("", ".")]
    return "/".join(partes)


def _casa_glob(caminho_posix: str, padrao: str) -> bool:
    """Casa caminho POSIX relativo contra glob segmentado.

    - `*` casa apenas dentro de um único segmento (nunca cruza `/`).
    - `**` casa `0..N` segmentos.
    - Quando o padrão usa wildcards (`*`, `?`, `[`), exclui `.venv/**`,
      `__pycache__/**` e `.git/**`, salvo menção explícita no padrão.
    """
    caminho_norm = _normalizar_posix(caminho_posix)
    padrao_norm = _normalizar_posix(padrao)
    if not caminho_norm or not padrao_norm:
        return False

    partes_caminho = tuple(caminho_norm.split("/"))
    partes_padrao = tuple(padrao_norm.split("/"))
    if ".." in partes_caminho:
        return False

    usa_wildcard = any("*" in seg or "?" in seg or "[" in seg for seg in partes_padrao)
    if usa_wildcard:
        for infra in DIRETORIOS_INFRA:
            if infra in partes_caminho and infra not in partes_padrao:
                return False

    @lru_cache(maxsize=None)
    def _casar(pi: int, pj: int) -> bool:
        if pi == len(partes_caminho) and pj == len(partes_padrao):
            return True
        if pj < len(partes_padrao) and partes_padrao[pj] == "**":
            while pj + 1 < len(partes_padrao) and partes_padrao[pj + 1] == "**":
                pj += 1
            if _casar(pi, pj + 1):
                return True
            if pi < len(partes_caminho) and _casar(pi + 1, pj):
                return True
            return False
        if pi == len(partes_caminho) or pj == len(partes_padrao):
            return False
        if fnmatch.fnmatchcase(partes_caminho[pi], partes_padrao[pj]):
            return _casar(pi + 1, pj + 1)
        return False

    return _casar(0, 0)


def _eh_binario(caminho: Path, raw: bytes | None = None) -> bool:
    if caminho.suffix.lower() in EXTENSOES_BINARIAS:
        return True
    if raw is None:
        try:
            with caminho.open("rb") as fh:
                amostra = fh.read(8192)
        except OSError:
            return False
    else:
        amostra = raw[:8192]
    return b"\x00" in amostra


def _mascarar_segredo(valor: str) -> str:
    if len(valor) <= 4:
        return (valor[:2] if len(valor) >= 2 else valor) + "****"
    return valor[:4] + "****"


def _corresponde_lista_globs(caminho_posix: str, padroes: list[str]) -> bool:
    return any(_casa_glob(caminho_posix, p) for p in padroes)


def _ignorado(caminho_posix: str, ignorar: list[str]) -> bool:
    if not ignorar:
        return False
    nome = PurePosixPath(caminho_posix).name
    for padrao in ignorar:
        padrao_norm = _normalizar_posix(padrao)
        if _casa_glob(caminho_posix, padrao_norm):
            return True
        if "/" not in padrao_norm and fnmatch.fnmatchcase(nome, padrao_norm):
            return True
    return False


def carregar_catalogo(caminho: Path) -> tuple[dict[str, Any], str]:
    """Carrega e valida minimamente o catálogo JSON e retorna `(catalogo, sha256)`."""
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ErroPolitica(f"Catálogo de políticas indisponível: {caminho}")
    raw = caminho.read_bytes()
    digest = _sha256_bytes(raw)
    try:
        dados = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise ErroPolitica(f"Catálogo de políticas inválido ({caminho}): {erro}") from erro
    if not isinstance(dados, dict) or not isinstance(dados.get("politicas"), list):
        raise ErroPolitica(f"Catálogo de políticas deve conter objeto com lista 'politicas': {caminho}")
    for idx, pol in enumerate(dados["politicas"]):
        if not isinstance(pol, dict) or not pol.get("id") or not pol.get("tipo"):
            raise ErroPolitica(f"Política inválida no índice {idx} de {caminho}.")
    return dados, digest


def resolver_catalogo(raiz: Path, alvo: Path | None = None, catalogo_path: Path | None = None) -> Path | None:
    """Resolve o catálogo padrão `<raiz>/fabrica/politicas.json` (fallback `<alvo>/fabrica/politicas.json`)."""
    if catalogo_path is not None:
        return Path(catalogo_path)
    candidatos = [Path(raiz) / "fabrica" / "politicas.json"]
    if alvo is not None:
        candidatos.append(Path(alvo) / "fabrica" / "politicas.json")
    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    return None


def _relativo_raiz(caminho: Path, raiz: Path, fallback: str) -> str:
    try:
        return caminho.resolve().relative_to(raiz.resolve()).as_posix()
    except ValueError:
        return _normalizar_posix(fallback)


def _selecionar_arquivos(
    candidatos_mapa: list[tuple[str, str, Path]],
    escopo: list[str],
    ignorar: list[str] | None = None,
) -> list[tuple[str, Path]]:
    """Seleciona `(rel_posix, abs_path)` cujo caminho casa com `escopo` e não está em `ignorar`."""
    ignorar = ignorar or []
    selecionados: list[tuple[str, Path]] = []
    vistos: set[str] = set()
    for rel_raiz, _rel_alvo, abs_path in candidatos_mapa:
        if rel_raiz in vistos:
            continue
        if _ignorado(rel_raiz, ignorar):
            continue
        if _corresponde_lista_globs(rel_raiz, escopo):
            vistos.add(rel_raiz)
            selecionados.append((rel_raiz, abs_path))
    return selecionados


def _avaliar_artifact_contract(
    politica: dict[str, Any],
    pasta_execucao: Path,
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    obrigatorios = list(parametros.get("obrigatorios") or ["intent.md", "spec.md", "plan.md"])
    exigir_passos = bool(parametros.get("exigir_proximos_passos", True))

    violacoes: list[str] = []
    inspecionados: list[str] = []
    criterios_contagem = 0

    for nome in obrigatorios:
        arquivo = pasta_execucao / nome
        inspecionados.append(nome)
        if not arquivo.is_file():
            violacoes.append(f"{nome}:1: arquivo obrigatório ausente")
            continue
        raw = arquivo.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            violacoes.append(f"{nome}:1: arquivo contém UTF-8 BOM proibido")
            continue
        try:
            texto = raw.decode("utf-8")
        except UnicodeDecodeError as erro:
            violacoes.append(f"{nome}:1: encoding UTF-8 inválido ({erro})")
            continue
        if not texto.strip():
            violacoes.append(f"{nome}:1: arquivo vazio")
            continue

        if nome == "spec.md":
            sem_comentarios = re.sub(r"<!--.*?-->", "", texto, flags=re.DOTALL)
            criterios = CRITERIO.findall(sem_comentarios)
            criterios_contagem = len(criterios)
            if not criterios:
                violacoes.append("spec.md:1: nenhum critério no formato '- [AC-N] Resultado observável.'")
            elif len(set(criterios)) != len(criterios):
                violacoes.append("spec.md:1: critérios AC-N duplicados")

        if nome == "plan.md" and exigir_passos:
            tem_secao = bool(HEADING_PROXIMOS_PASSOS.search(texto))
            tem_lista = bool(LISTA_PASSOS.search(texto))
            if not (tem_secao or tem_lista):
                violacoes.append("plan.md:1: seção '## Próximos Passos' ou lista de passos ausente")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        evidencia = f"Contrato documental reprovado ({len(violacoes)} falha(s)): {violacoes[0]}"
        return status, inspecionados, violacoes, evidencia

    return (
        "PASSOU",
        inspecionados,
        [],
        f"{len(inspecionados)} artefatos válidos ({', '.join(inspecionados)}); {criterios_contagem} critério(s) AC-N único(s).",
    )


def _coletar_aliases_saida(tree: ast.Module) -> tuple[set[str], set[str], set[str]]:
    sys_aliases: set[str] = {"sys"}
    os_aliases: set[str] = {"os"}
    exit_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                asname = alias.asname or alias.name.split(".")[0]
                if alias.name == "sys":
                    sys_aliases.add(asname)
                elif alias.name == "os":
                    os_aliases.add(asname)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "sys":
                for alias in node.names:
                    if alias.name == "exit":
                        exit_aliases.add(alias.asname or "exit")
            elif node.module == "os":
                for alias in node.names:
                    if alias.name == "_exit":
                        exit_aliases.add(alias.asname or "_exit")
    return sys_aliases, os_aliases, exit_aliases


def _eh_arg_saida_zero(args: list[ast.expr]) -> bool:
    return not args or (isinstance(args[0], ast.Constant) and args[0].value in (0, None))


def _eh_chamada_saida_trivial(
    node: ast.AST,
    sys_aliases: set[str],
    os_aliases: set[str],
    exit_aliases: set[str],
) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        if node.func.id == "print":
            return True
        if node.func.id in ("exit", "quit", "SystemExit") or node.func.id in exit_aliases:
            return _eh_arg_saida_zero(node.args)
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        alvo_nome = node.func.value.id
        if node.func.attr == "exit" and alvo_nome in sys_aliases:
            return _eh_arg_saida_zero(node.args)
        if node.func.attr == "_exit" and alvo_nome in os_aliases:
            return _eh_arg_saida_zero(node.args)
    return False


def _eh_raise_systemexit_trivial(node: ast.Raise) -> bool:
    exc = node.exc
    if exc is None:
        return True
    if isinstance(exc, ast.Name) and exc.id == "SystemExit":
        return True
    if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) and exc.func.id == "SystemExit":
        return _eh_arg_saida_zero(exc.args)
    return False


def _ast_e_noop(tree: ast.Module) -> tuple[bool, str]:
    """Determina se um módulo AST Python representa apenas no-op/saída trivial."""
    if not tree.body:
        return True, "código Python vazio"

    sys_aliases, os_aliases, exit_aliases = _coletar_aliases_saida(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            return False, ""
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)):
            return False, ""
        if isinstance(node, ast.Raise):
            if not _eh_raise_systemexit_trivial(node):
                return False, ""
            continue
        if isinstance(node, ast.Call):
            if _eh_chamada_saida_trivial(node, sys_aliases, os_aliases, exit_aliases):
                continue
            return False, ""

    return True, "código sem asserção, controle de fluxo ou chamada de verificação"


def _extrair_argv_checagem(evento: dict[str, Any]) -> list[str]:
    argv = evento.get("comando_argv")
    if isinstance(argv, list) and argv:
        return [str(item) for item in argv]
    texto_cmd = evento.get("comando_texto")
    if isinstance(texto_cmd, str) and texto_cmd.strip():
        try:
            return shlex.split(texto_cmd, posix=True)
        except ValueError:
            return texto_cmd.split()
    executavel = evento.get("executavel")
    if isinstance(executavel, str) and executavel.strip():
        return [executavel.strip()]
    return []


def _eh_executavel_python(cmd0: str) -> bool:
    nome = Path(cmd0).name.lower()
    if nome.endswith(".exe"):
        nome = nome[:-4]
    return nome == "py" or nome.startswith("python")


def _inspecionar_comando_substantivo(
    argv: list[str],
    alvo: Path,
    raiz: Path,
    modulos_triviais: frozenset[str],
) -> tuple[bool, str]:
    """Retorna `(eh_substantivo, motivo_se_rejeitado)`."""
    if not argv:
        return False, "comando ausente"

    exe_raw = argv[0]
    exe_nome = Path(exe_raw).name.lower()
    if exe_nome.endswith(".exe"):
        exe_nome = exe_nome[:-4]

    # Wrappers de shell explícitos (cmd /c ..., sh -c ..., powershell -Command ...)
    if exe_nome == "cmd" and len(argv) >= 2:
        rest = argv[1:]
        if rest[0].lower() in ("/c", "/k"):
            sub = rest[1:]
            if len(sub) == 1 and " " in sub[0]:
                sub = shlex.split(sub[0], posix=False)
            if not sub:
                return False, "cmd /c vazio"
            sub0 = sub[0].lower()
            if sub0 in ("exit", "true", ":", "rem", "echo"):
                if sub0 == "exit" and len(sub) >= 2 and sub[1] not in ("0", "/b"):
                    return True, ""
                return False, f"shell no-op detectado: {' '.join(argv)}"
            return _inspecionar_comando_substantivo(sub, alvo, raiz, modulos_triviais)

    if exe_nome in ("sh", "bash", "zsh", "dash") and len(argv) >= 3 and argv[1] in ("-c", "-lc"):
        sub = shlex.split(argv[2], posix=True)
        return _inspecionar_comando_substantivo(sub, alvo, raiz, modulos_triviais)

    if exe_nome in ("powershell", "pwsh"):
        ps_idx = 1
        while ps_idx < len(argv):
            tok = argv[ps_idx].lower()
            if tok in ("-c", "-command"):
                rest_ps = argv[ps_idx + 1:]
                if len(rest_ps) == 1:
                    sub = shlex.split(rest_ps[0], posix=False)
                else:
                    sub = list(rest_ps)
                sub = [
                    s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"') else s
                    for s in sub
                ]
                if not sub:
                    return False, f"shell no-op detectado: {' '.join(argv)}"
                sub0 = sub[0].lower()
                if sub0 in ("exit", "echo", "write-output", ":", "rem", "true"):
                    if sub0 == "exit" and len(sub) >= 2 and sub[1] != "0":
                        return True, ""
                    return False, f"shell no-op detectado: {' '.join(argv)}"
                return _inspecionar_comando_substantivo(sub, alvo, raiz, modulos_triviais)
            ps_idx += 1
        if len(argv) == 1:
            return False, f"shell no-op detectado: {' '.join(argv)}"

    if exe_nome in SHELL_NOOPS:
        if exe_nome == "exit" and len(argv) >= 2 and argv[1] != "0":
            return True, ""
        return False, f"comando shell no-op: {' '.join(argv)}"

    if not _eh_executavel_python(exe_raw):
        return True, ""

    # Remove flags do interpretador Python
    args = list(argv[1:])
    idx = 0
    if exe_nome == "py" and idx < len(args) and re.fullmatch(r"-3(?:\.\d+)?", args[idx]):
        idx += 1

    while idx < len(args):
        arg = args[idx]
        if arg == "--":
            idx += 1
            break
        if arg in FLAGS_PYTHON_SEM_ARG:
            idx += 1
            continue
        if (
            arg.startswith("-")
            and len(arg) > 2
            and not arg.startswith("--")
            and set(arg[1:]).issubset(CHARS_FLAG_PYTHON_SEM_ARG)
        ):
            idx += 1
            continue
        consumido_arg = False
        for flag_arg in FLAGS_PYTHON_COM_ARG:
            if arg == flag_arg:
                idx += 2
                consumido_arg = True
                break
            if arg.startswith(flag_arg) and len(arg) > len(flag_arg):
                idx += 1
                consumido_arg = True
                break
        if consumido_arg:
            continue
        break

    rest = args[idx:]
    if not rest:
        return False, "invocação Python sem script, -m ou -c"

    primeiro = rest[0]
    if primeiro == "-c" or (primeiro.startswith("-c") and len(primeiro) > 2):
        codigo = rest[1] if primeiro == "-c" and len(rest) > 1 else primeiro[2:] if len(primeiro) > 2 else ""
        if not codigo.strip():
            return False, "python -c com código vazio"
        try:
            tree = ast.parse(codigo)
        except SyntaxError as erro:
            return False, f"python -c com erro de sintaxe ({erro.msg})"
        noop, motivo = _ast_e_noop(tree)
        if noop:
            return False, f"python -c no-op: {motivo}"
        return True, ""

    if primeiro == "-m" or (primeiro.startswith("-m") and len(primeiro) > 2):
        modulo = rest[1] if primeiro == "-m" and len(rest) > 1 else primeiro[2:] if len(primeiro) > 2 else ""
        raiz_mod = modulo.split(".")[0]
        if not raiz_mod or raiz_mod in modulos_triviais:
            return False, f"python -m módulo trivial '{modulo}'"
        return True, ""

    # Caso script <caminho.py>
    script_arg = primeiro
    if script_arg == "-":
        return False, "execução Python via stdin sem arquivo versionado"

    script_path = Path(script_arg)
    if not script_path.is_absolute():
        candidato_alvo = (alvo / script_path).resolve()
        if candidato_alvo.is_file():
            script_path = candidato_alvo
        else:
            candidato_raiz = (raiz / script_path).resolve()
            script_path = candidato_raiz if candidato_raiz.is_file() else candidato_alvo

    try:
        em_alvo = script_path.resolve().is_relative_to(alvo.resolve())
        em_raiz = script_path.resolve().is_relative_to(raiz.resolve())
    except OSError:
        em_alvo = False
        em_raiz = False

    if not (em_alvo or em_raiz) or not script_path.is_file():
        return False, f"script de verificação ausente em alvo: {script_arg}"

    try:
        conteudo = script_path.read_text(encoding="utf-8")
        tree = ast.parse(conteudo, filename=str(script_path))
    except (OSError, UnicodeDecodeError, SyntaxError) as erro:
        return False, f"script inválido ({script_arg}): {erro}"

    noop, motivo = _ast_e_noop(tree)
    if noop:
        return False, f"script no-op ({script_arg}): {motivo}"
    return True, ""


def _avaliar_no_noop_verifier(
    politica: dict[str, Any],
    estado: dict[str, Any],
    alvo: Path,
    raiz: Path,
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    triviais = frozenset(parametros.get("modulos_triviais") or MODULOS_PYTHON_TRIVIAIS_PADRAO)
    candidato = estado.get("candidato") or {}
    candidato_seq = candidato.get("seq")

    eventos = estado.get("eventos") or []
    checagens = [
        e for e in eventos
        if e.get("evento") == "checagem" and (candidato_seq is None or e.get("candidato") == candidato_seq)
    ]

    if not checagens:
        return (
            "PASSOU",
            [],
            [],
            "0 checagens registradas para o candidato atual; verificação substantiva exigida em revisar/prontidao.",
        )

    # Usa a última checagem por critério para o candidato atual (alinhado à semântica de revisar).
    ultimas_por_criterio: dict[str, dict[str, Any]] = {}
    for ev in checagens:
        crit = str(ev.get("criterio") or f"seq-{ev.get('seq', '')}")
        ultimas_por_criterio[crit] = ev

    violacoes: list[str] = []
    avaliados: list[str] = []
    for crit, ev in ultimas_por_criterio.items():
        argv = _extrair_argv_checagem(ev)
        avaliados.append(f"{crit}: {' '.join(argv) if argv else '(sem comando)'}")
        ok, motivo = _inspecionar_comando_substantivo(argv, alvo, raiz, triviais)
        if not ok:
            violacoes.append(f"{crit}: {motivo} (comando={argv!r})")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} checagem(ns) no-op detectada(s): {violacoes[0]}"

    return (
        "PASSOU",
        avaliados,
        [],
        f"{len(ultimas_por_criterio)} checagem(ns) substantiva(s) verificada(s).",
    )


def _avaliar_ast_stdlib(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    escopo = list(politica.get("escopo") or [])
    ignorar = list(parametros.get("ignorar") or [])
    modulos_locais = set(parametros.get("modulos_locais") or ["fabrica", "fluxo", "politicas", "revisao_pr"])

    arquivos = _selecionar_arquivos(candidatos_mapa, escopo, ignorar)
    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhum arquivo candidato no escopo desta política."

    avaliados = [rel for rel, _ in arquivos]
    violacoes: list[str] = []
    stdlib = sys.stdlib_module_names

    for rel, caminho in arquivos:
        try:
            codigo = caminho.read_text(encoding="utf-8")
            tree = ast.parse(codigo, filename=rel)
        except SyntaxError as erro:
            violacoes.append(f"{rel}:{erro.lineno or 1}: erro de sintaxe Python: {erro.msg}")
            continue
        except (OSError, UnicodeDecodeError) as erro:
            violacoes.append(f"{rel}:1: falha ao ler arquivo Python: {erro}")
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    raiz_mod = alias.name.split(".")[0]
                    if raiz_mod not in stdlib and raiz_mod not in modulos_locais:
                        violacoes.append(f"{rel}:{node.lineno}: importação não-stdlib '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                if node.module:
                    raiz_mod = node.module.split(".")[0]
                    if raiz_mod not in stdlib and raiz_mod not in modulos_locais:
                        violacoes.append(f"{rel}:{node.lineno}: importação não-stdlib '{node.module}'")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} importação(ões) não-stdlib: {violacoes[0]}"

    return (
        "PASSOU",
        avaliados,
        [],
        f"{len(avaliados)} arquivo(s) analisado(s) por AST; 0 importações externas.",
    )


def _avaliar_arquitetura(politica, candidatos_mapa):
    """Confere imports estáticos entre as camadas da fábrica, inclusive imports relativos."""
    arquivos = _selecionar_arquivos(candidatos_mapa, politica["escopo"])
    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhum módulo candidato no escopo."
    proibidos = politica["parametros"]["proibir_imports"]
    violacoes = []
    for rel, caminho in arquivos:
        try:
            arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=rel)
        except (ValueError, OSError, SyntaxError) as erro:
            violacoes.append(f"{rel}:{getattr(erro, 'lineno', None) or 1}: {erro}")
            continue
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                nomes = [alias.name for alias in no.names]
            elif isinstance(no, ast.ImportFrom):
                if no.module in (None, "fabrica"):
                    nomes = [alias.name for alias in no.names]
                else:
                    nomes = [no.module]
            else:
                continue
            for nome in nomes:
                modulo = nome.removeprefix("fabrica.").split(".")[0]
                if modulo in proibidos.get(caminho.stem, []):
                    violacoes.append(f"{rel}:{no.lineno}: {caminho.stem} não pode importar {modulo}")
    avaliados = [rel for rel, _ in arquivos]
    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, violacoes[0]
    return "PASSOU", avaliados, [], f"Fronteiras conferidas em {len(arquivos)} módulo(s)."


def _avaliar_regex_forbid(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    escopo = list(politica.get("escopo") or [])
    ignorar = list(parametros.get("ignorar") or [])
    padroes_cfg = list(parametros.get("padroes") or [])

    arquivos = _selecionar_arquivos(candidatos_mapa, escopo, ignorar)
    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhum arquivo candidato no escopo desta política."

    compilados: list[tuple[str, re.Pattern[str]]] = []
    for item in padroes_cfg:
        if isinstance(item, dict) and item.get("regex"):
            compilados.append((str(item.get("nome") or item["regex"]), re.compile(item["regex"])))
        elif isinstance(item, str):
            compilados.append((item, re.compile(item)))

    avaliados: list[str] = []
    violacoes: list[str] = []
    binarios_ignorados = 0

    for rel, caminho in arquivos:
        try:
            raw = caminho.read_bytes()
        except OSError as erro:
            violacoes.append(f"{rel}:1: falha ao ler arquivo: {erro}")
            continue
        if _eh_binario(caminho, raw):
            binarios_ignorados += 1
            continue
        avaliados.append(rel)
        texto = raw.decode("utf-8", errors="replace")
        for num_linha, linha in enumerate(texto.splitlines(), start=1):
            for nome_padrao, regex in compilados:
                for match in regex.finditer(linha):
                    mascarado = _mascarar_segredo(match.group(0))
                    violacoes.append(f"{rel}:{num_linha}: possível segredo ({nome_padrao}): {mascarado}")

    if not avaliados and binarios_ignorados > 0:
        return "FORA DE ESCOPO", [], [], f"{binarios_ignorados} arquivo(s) binário(s) ignorado(s)."

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} padrão(ões) proibido(s) detectado(s): {violacoes[0]}"

    return (
        "PASSOU",
        avaliados,
        [],
        f"{len(avaliados)} arquivo(s) textual(is) verificado(s); 0 segredos detectados.",
    )


def _avaliar_path_hygiene(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
) -> tuple[str, list[str], list[str], str]:
    if not candidatos_mapa:
        return "FORA DE ESCOPO", [], [], "Nenhum arquivo candidato registrado."

    parametros = politica.get("parametros") or {}
    permitir_agents_em = list(parametros.get("permitir_agents_em") or [".agents/**"])

    avaliados: list[str] = []
    violacoes: list[str] = []

    for rel_raiz, _rel_alvo, caminho in candidatos_mapa:
        avaliados.append(rel_raiz)
        p = PurePosixPath(rel_raiz)
        nome = p.name
        partes = p.parts

        eh_infra = any(d in partes for d in DIRETORIOS_INFRA)
        eh_temp = (
            nome.endswith(".tmp")
            or nome.endswith(".pyc")
            or nome == ".em-uso"
            or (nome.startswith(".estado-") and nome.endswith(".tmp"))
        )
        if eh_infra or eh_temp:
            violacoes.append(f"{rel_raiz}:1: caminho temporário ou residual proibido")

        if nome in ("AGENTS.md", "GEMINI.md") and not _corresponde_lista_globs(rel_raiz, permitir_agents_em):
            violacoes.append(f"{rel_raiz}:1: {nome} proibido fora de .agents/**")

        if caminho.is_file():
            try:
                raw = caminho.read_bytes()
            except OSError as erro:
                violacoes.append(f"{rel_raiz}:1: falha ao ler arquivo: {erro}")
                continue
            if not _eh_binario(caminho, raw):
                if raw.startswith(b"\xef\xbb\xbf"):
                    violacoes.append(f"{rel_raiz}:1: UTF-8 BOM proibido")
                else:
                    try:
                        raw.decode("utf-8")
                    except UnicodeDecodeError as erro:
                        violacoes.append(f"{rel_raiz}:1: encoding UTF-8 inválido ({erro})")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} violação(ões) de higiene: {violacoes[0]}"

    return "PASSOU", avaliados, [], f"{len(avaliados)} arquivo(s) íntegro(s) em higiene e UTF-8 sem BOM."


def _avaliar_skill_format(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    escopo = list(politica.get("escopo") or [])
    ignorar = list(parametros.get("ignorar") or [])
    campos_obrigatorios = list(parametros.get("campos_obrigatorios") or ["name", "description"])

    arquivos = _selecionar_arquivos(candidatos_mapa, escopo, ignorar)
    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhuma SKILL.md candidata no escopo."

    avaliados = [rel for rel, _ in arquivos]
    violacoes: list[str] = []

    for rel, caminho in arquivos:
        try:
            texto = caminho.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as erro:
            violacoes.append(f"{rel}:1: falha ao ler SKILL.md: {erro}")
            continue
        linhas = texto.splitlines()
        if not linhas or linhas[0].strip() != "---":
            violacoes.append(f"{rel}:1: frontmatter YAML '---' ausente no início")
            continue
        fim_idx = None
        for i in range(1, len(linhas)):
            if linhas[i].strip() == "---":
                fim_idx = i
                break
        if fim_idx is None:
            violacoes.append(f"{rel}:1: delimitador de fechamento '---' do frontmatter ausente")
            continue

        fm_linhas = linhas[1:fim_idx]
        campos: dict[str, str] = {}
        for linha in fm_linhas:
            m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", linha)
            if m:
                campos[m.group(1)] = m.group(2).strip().strip("'\"")

        for campo in campos_obrigatorios:
            if not campos.get(campo):
                violacoes.append(f"{rel}:1: campo obrigatório '{campo}:' ausente ou vazio no frontmatter")

        corpo = "\n".join(linhas[fim_idx + 1:]).strip()
        if not corpo:
            violacoes.append(f"{rel}:{fim_idx + 1}: corpo operacional da skill vazio")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} erro(s) de formato em SKILL.md: {violacoes[0]}"

    return "PASSOU", avaliados, [], f"{len(avaliados)} SKILL.md válida(s)."


def _avaliar_markdown_agnostic(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
    pasta_execucao: Path,
    raiz: Path,
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    escopo = list(politica.get("escopo") or [])
    ignorar = list(parametros.get("ignorar") or [])

    arquivos = _selecionar_arquivos(candidatos_mapa, escopo, ignorar)
    vistos = {rel for rel, _ in arquivos}

    if parametros.get("incluir_pr_review_execucao"):
        pr_review = pasta_execucao / "pr-review.md"
        if pr_review.is_file():
            rel_pr = _relativo_raiz(pr_review, raiz, "pr-review.md")
            if rel_pr not in vistos:
                arquivos.append((rel_pr, pr_review))
                vistos.add(rel_pr)

    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhum arquivo Markdown no escopo (nem pr-review.md gerado)."

    avaliados = [rel for rel, _ in arquivos]
    violacoes: list[str] = []

    for rel, caminho in arquivos:
        try:
            texto = caminho.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as erro:
            violacoes.append(f"{rel}:1: falha ao ler Markdown: {erro}")
            continue
        for num_linha, linha in enumerate(texto.splitlines(), start=1):
            for desc, padrao in PADROES_MARKDOWN_PROIBIDOS:
                if padrao.search(linha):
                    violacoes.append(f"{rel}:{num_linha}: {desc}")

    if violacoes:
        status = "AVISO" if politica.get("modo") == "shadow" else "REPROVADO"
        return status, avaliados, violacoes, f"{len(violacoes)} violação(ões) de agnosticismo Markdown: {violacoes[0]}"

    return "PASSOU", avaliados, [], f"{len(avaliados)} arquivo(s) Markdown agnóstico(s) validado(s)."


def _avaliar_command(
    politica: dict[str, Any],
    candidatos_mapa: list[tuple[str, str, Path]],
    raiz: Path,
    alvo: Path,
) -> tuple[str, list[str], list[str], str]:
    parametros = politica.get("parametros") or {}
    escopo = list(politica.get("escopo") or [])
    ignorar = list(parametros.get("ignorar") or [])

    arquivos = _selecionar_arquivos(candidatos_mapa, escopo, ignorar)
    if not arquivos:
        return "FORA DE ESCOPO", [], [], "Nenhum arquivo candidato no escopo desta política."

    avaliados = [rel for rel, _ in arquivos]
    timeout = int(parametros.get("timeout") or 120)
    modo = politica.get("modo", "enforced")

    status_falha = "AVISO" if modo == "shadow" else "REPROVADO"
    diretorio = parametros.get("diretorio")
    raw_cmd = parametros.get("comando")
    if parametros.get("tipo_comando") == "tsunami_pytest":  # catálogos anteriores
        diretorio = "simulador-tsunami"
        raw_cmd = ["{venv_python}", "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    cwd = alvo if (alvo / "fabrica").is_dir() else raiz
    if diretorio is not None:
        cwd = (raiz / diretorio).resolve()
        if Path(diretorio).anchor or not cwd.is_relative_to(raiz) or not cwd.is_dir():
            msg = f"Diretório de verificação inválido ou ausente: {diretorio}"
            return status_falha, avaliados, [msg], msg
    if not isinstance(raw_cmd, list) or not raw_cmd or not all(isinstance(arg, str) for arg in raw_cmd):
        raise ErroPolitica(f"{politica['id']}: informe o comando como uma lista de argumentos.")
    comando = raw_cmd.copy()
    if comando[0] in ("{python}", "python"):
        comando[0] = sys.executable
    elif comando[0] == "{venv_python}":
        python = cwd / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not python.is_file():
            msg = f"Ambiente .venv ausente em {diretorio or cwd.name}. Prepare as dependências e repita."
            return status_falha, avaliados, [msg], msg
        comando[0] = str(python)
    env = os.environ.copy()
    env.pop("FABRICA_CONTRAPROVA", None)
    guarda_env = str(parametros.get("guarda_recursao_env") or "").strip()
    if guarda_env and env.get(guarda_env) == "1":
        return "PASSOU", avaliados, [], f"Execução recursiva ignorada ({guarda_env}=1 ativo no processo atual)."
    if guarda_env:
        env[guarda_env] = "1"

    try:
        proc = subprocess.run(
            comando,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        status = "AVISO" if modo == "shadow" else "REPROVADO"
        msg = f"comando excedeu timeout de {timeout}s: {' '.join(comando)}"
        return status, avaliados, [msg], msg
    except OSError as erro:
        status = "AVISO" if modo == "shadow" else "REPROVADO"
        msg = f"falha ao executar comando ({erro}): {' '.join(comando)}"
        return status, avaliados, [msg], msg

    resumo_saida = (proc.stdout or proc.stderr or "").strip().splitlines()
    ultima_linha = resumo_saida[-1] if resumo_saida else ""
    if proc.returncode == 0:
        return (
            "PASSOU",
            avaliados,
            [],
            f"Comando aprovado (exit=0): {ultima_linha}" if ultima_linha else "Comando aprovado (exit=0).",
        )

    status = "AVISO" if modo == "shadow" else "REPROVADO"
    detalhe = f"exit={proc.returncode}" + (f" ({ultima_linha})" if ultima_linha else "")
    return status, avaliados, [f"comando falhou: {detalhe}"], f"Comando falhou: {detalhe}"


def _normalizar_dispensas(
    dispensas_ativas: Any,
    candidato_seq: Any,
    candidato_arquivos: dict[str, str],
) -> dict[str, dict[str, Any]]:
    """Normaliza dispensas válidas apenas para o candidato atual (`seq` + `arquivos`)."""
    if not dispensas_ativas:
        return {}
    mapa: dict[str, dict[str, Any]] = {}
    if isinstance(dispensas_ativas, dict):
        for k, v in dispensas_ativas.items():
            if isinstance(v, dict):
                if "candidato" in v and v["candidato"] != candidato_seq:
                    continue
                if "candidato_arquivos" in v and v["candidato_arquivos"] != candidato_arquivos:
                    continue
                mapa[str(k)] = v
            else:
                mapa[str(k)] = {"politica": str(k)}
        return mapa

    for item in dispensas_ativas:
        if isinstance(item, str):
            mapa[item] = {"politica": item}
        elif isinstance(item, dict):
            pol_id = item.get("politica")
            if not pol_id:
                continue
            if "candidato" in item and item["candidato"] != candidato_seq:
                continue
            if "candidato_arquivos" in item and item["candidato_arquivos"] != candidato_arquivos:
                continue
            mapa[str(pol_id)] = item
    return mapa


def _hashes_documentos_execucao(pasta_execucao: Path) -> dict[str, str]:
    docs: dict[str, str] = {}
    for nome in ("intent.md", "spec.md"):
        arq = pasta_execucao / nome
        if arq.is_file():
            docs[nome] = _sha256_bytes(arq.read_bytes())
    plan = pasta_execucao / "plan.md"
    if plan.is_file():
        docs["plan.md"] = _sha256_bytes(plan.read_bytes())
    return docs


def avaliar_politicas(
    estado: dict[str, Any],
    pasta_execucao: Path,
    raiz: Path,
    alvo: Path,
    catalogo_path: Path,
    dispensas_ativas: Any = None,
    salvar_evidencia: bool = True,
    seq_evento: int | None = None,
) -> dict[str, Any]:
    """Avalia todas as políticas do catálogo contra a execução e candidato atual."""
    raiz = Path(raiz).resolve()
    alvo = Path(alvo).resolve()
    pasta_execucao = Path(pasta_execucao).resolve()
    catalogo_path = Path(catalogo_path)

    catalogo, catalogo_hash = carregar_catalogo(catalogo_path)
    candidato = estado.get("candidato") or {}
    candidato_seq = candidato.get("seq")
    candidato_arquivos = dict(candidato.get("arquivos") or {})
    candidato_assinatura = _sha256_bytes(
        json.dumps(candidato_arquivos, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )

    dispensas_map = _normalizar_dispensas(dispensas_ativas, candidato_seq, candidato_arquivos)

    candidatos_mapa: list[tuple[str, str, Path]] = []
    for rel_alvo in sorted(candidato_arquivos):
        abs_path = (alvo / rel_alvo).resolve()
        rel_raiz = _relativo_raiz(abs_path, raiz, rel_alvo)
        candidatos_mapa.append((rel_raiz, _normalizar_posix(rel_alvo), abs_path))

    resultados: list[dict[str, Any]] = []
    politicas_reprovadas: list[dict[str, Any]] = []
    resumo = {
        "aprovadas": 0,
        "reprovadas_enforced": 0,
        "avisos_shadow": 0,
        "dispensadas": 0,
        "fora_de_escopo": 0,
    }

    for pol in catalogo["politicas"]:
        pol_id = str(pol["id"])
        titulo = str(pol.get("titulo") or pol_id)
        tipo = str(pol["tipo"])
        modo = str(pol.get("modo") or "enforced")
        dispensavel = bool(pol.get("dispensavel", False))

        inicio = monotonic()
        if tipo == "artifact_contract":
            status, avaliados, violacoes, evidencia = _avaliar_artifact_contract(pol, pasta_execucao)
        elif tipo == "no_noop_verifier":
            status, avaliados, violacoes, evidencia = _avaliar_no_noop_verifier(pol, estado, alvo, raiz)
        elif tipo == "ast_stdlib":
            status, avaliados, violacoes, evidencia = _avaliar_ast_stdlib(pol, candidatos_mapa)
        elif tipo == "ast_arquitetura":
            status, avaliados, violacoes, evidencia = _avaliar_arquitetura(pol, candidatos_mapa)
        elif tipo == "regex_forbid":
            status, avaliados, violacoes, evidencia = _avaliar_regex_forbid(pol, candidatos_mapa)
        elif tipo == "path_hygiene":
            status, avaliados, violacoes, evidencia = _avaliar_path_hygiene(pol, candidatos_mapa)
        elif tipo == "skill_format":
            status, avaliados, violacoes, evidencia = _avaliar_skill_format(pol, candidatos_mapa)
        elif tipo == "markdown_agnostic":
            status, avaliados, violacoes, evidencia = _avaliar_markdown_agnostic(pol, candidatos_mapa, pasta_execucao, raiz)
        elif tipo == "command":
            status, avaliados, violacoes, evidencia = _avaliar_command(pol, candidatos_mapa, raiz, alvo)
        else:
            status = "AVISO" if modo == "shadow" else "REPROVADO"
            avaliados = []
            violacoes = [f"{pol_id}: tipo de avaliador desconhecido '{tipo}'"]
            evidencia = violacoes[0]

        duracao_ms = round((monotonic() - inicio) * 1000)

        if status == "REPROVADO" and modo == "enforced":
            politicas_reprovadas.append({"id": pol_id, "dispensavel": dispensavel})
            if dispensavel and pol_id in dispensas_map:
                status = "DISPENSADO"
                motivo_disp = dispensas_map[pol_id].get("motivo")
                if motivo_disp:
                    evidencia = f"{evidencia} [DISPENSADO: {motivo_disp}]"
                else:
                    evidencia = f"{evidencia} [DISPENSADO]"

        if status == "PASSOU":
            resumo["aprovadas"] += 1
        elif status == "REPROVADO":
            resumo["reprovadas_enforced"] += 1
        elif status == "AVISO":
            resumo["avisos_shadow"] += 1
        elif status == "DISPENSADO":
            resumo["dispensadas"] += 1
        elif status == "FORA DE ESCOPO":
            resumo["fora_de_escopo"] += 1

        resultados.append({
            "id": pol_id,
            "titulo": titulo,
            "modo": modo,
            "dispensavel": dispensavel,
            "status": status,
            "arquivos_avaliados": avaliados,
            "duracao_ms": duracao_ms,
            "violacoes": violacoes,
            "evidencia": evidencia,
        })

    seq = seq_evento if seq_evento is not None else len(estado.get("eventos") or []) + 1
    catalogo_rel = _relativo_raiz(catalogo_path, raiz, str(catalogo_path))
    docs_hashes = _hashes_documentos_execucao(pasta_execucao)

    payload_evidencia: dict[str, Any] = {
        "seq": seq,
        "em": _agora(),
        "execucao_id": estado.get("id") or pasta_execucao.name,
        "candidato": candidato_seq,
        "candidato_arquivos": candidato_arquivos,
        "catalogo_caminho": catalogo_rel,
        "catalogo_hash": catalogo_hash,
        "documentos": docs_hashes,
        "resumo": resumo,
        "resultados": resultados,
    }

    evidencia_arquivo: str | None = None
    evidencia_hash: str | None = None
    if salvar_evidencia:
        pasta_evidencias = pasta_execucao / "evidencias"
        pasta_evidencias.mkdir(parents=True, exist_ok=True)
        evidencia_arquivo = f"evidencias/politicas-{seq}.json"
        destino = pasta_execucao / evidencia_arquivo
        conteudo_bytes = (json.dumps(payload_evidencia, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        destino.write_bytes(conteudo_bytes)
        evidencia_hash = _sha256_bytes(conteudo_bytes)

    return {
        **payload_evidencia,
        "candidato_assinatura": candidato_assinatura,
        "politicas_reprovadas": politicas_reprovadas,
        "evidencia_arquivo": evidencia_arquivo,
        "evidencia_hash": evidencia_hash,
    }
