"""Gerador e linter de visão Markdown agnóstica de plataforma para PR. Requer Python 3.10+."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

try:
    from . import politicas
except ImportError:
    import politicas

CRITERIO_DETALHE = re.compile(r"^- \[(AC-[1-9][0-9]*)\][ \t]+(\S.*)$", re.MULTILINE)

REGRAS_MARKDOWN_PROIBIDAS = (
    (
        "github_alert",
        re.compile(r"^\s*>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]", re.IGNORECASE),
    ),
    (
        "gitlab_quick_action",
        re.compile(
            r"^/(approve|merge|reopen|close|label|unlabel|assign|unassign|spend|estimate)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "gitlab_toc",
        re.compile(r"\[\[_TOC_\]\]", re.IGNORECASE),
    ),
    (
        "gitlab_block",
        re.compile(r"^:::"),
    ),
    (
        "html_raw_tag",
        re.compile(r"<\s*/?\s*(details|summary|img)\b", re.IGNORECASE),
    ),
    (
        "saas_review_ref",
        re.compile(r"(?:@aviator\b|app\.aviator\.co)", re.IGNORECASE),
    ),
)

_RE_HTML_PROIBIDO = re.compile(r"<\s*(/?\s*)(details|summary|img)\b", re.IGNORECASE)
_RE_TOC_PROIBIDO = re.compile(r"\[\[_TOC_\]\]", re.IGNORECASE)
_RE_AVIATOR_MENCAO = re.compile(r"@aviator\b", re.IGNORECASE)
_RE_AVIATOR_URL = re.compile(r"app\.aviator\.co", re.IGNORECASE)
_RE_GITHUB_ALERTA = re.compile(
    r"^(\s*>\s*)\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]",
    re.IGNORECASE,
)
_RE_GITLAB_ACAO = re.compile(
    r"^/(approve|merge|reopen|close|label|unlabel|assign|unassign|spend|estimate)\b",
    re.IGNORECASE,
)
_RE_GITLAB_BLOCO = re.compile(r"^:::")
_RE_CERCA_CODIGO = re.compile(r"^\s*(```|~~~)")
_RE_CABECALHO_MD = re.compile(r"^(#{1,6})(\s+.*)$")


def validar_markdown_agnostico(texto: str) -> list[dict]:
    """Verifica violações de sintaxe específica de plataforma ou SaaS em Markdown.

    Retorna lista vazia quando o documento é 100% CommonMark/GFM agnóstico,
    ou lista de dicionários ``{"linha": int, "regra": str, "trecho": str}``.
    """
    violacoes: list[dict] = []
    for numero_linha, linha in enumerate(texto.splitlines(), start=1):
        for regra, padrao in REGRAS_MARKDOWN_PROIBIDAS:
            correspondencia = padrao.search(linha)
            if correspondencia:
                trecho = correspondencia.group(0).strip() or linha.strip()
                violacoes.append(
                    {
                        "linha": numero_linha,
                        "regra": regra,
                        "trecho": trecho[:160],
                    }
                )
    return violacoes


def _neutralizar_tokens_inline(texto: str) -> str:
    texto = _RE_HTML_PROIBIDO.sub(r"&lt;\1\2", texto)
    texto = _RE_TOC_PROIBIDO.sub("&#91;&#91;_TOC_&#93;&#93;", texto)
    texto = _RE_AVIATOR_MENCAO.sub("&#64;aviator", texto)
    texto = _RE_AVIATOR_URL.sub("app&#46;aviator&#46;co", texto)
    return texto


def _escapar_celula(valor) -> str:
    if valor is None:
        return "-"
    texto = str(valor).replace("\r\n", " ").replace("\r", " ").replace("\n", " ").strip()
    if not texto:
        return "-"
    texto = _neutralizar_tokens_inline(texto)
    texto = re.sub(r"(\\*)\|", lambda m: (m.group(1) * 2) + r"\|", texto)
    texto = re.sub(r"\\+$", lambda m: m.group(0) * 2, texto)
    return texto


def _sanitizar_bloco_markdown(texto: str) -> str:
    """Preserva estrutura CommonMark legível neutralizando tokens proibidos e ajustando headings."""
    linhas_saida: list[str] = []
    em_codigo = False
    marcador_codigo = ""

    for linha in texto.splitlines():
        cerca = _RE_CERCA_CODIGO.match(linha)
        if cerca:
            marcador = cerca.group(1)
            if not em_codigo:
                em_codigo = True
                marcador_codigo = marcador[0]
            elif marcador[0] == marcador_codigo:
                em_codigo = False
                marcador_codigo = ""
            linhas_saida.append(_neutralizar_tokens_inline(linha))
            continue

        linha_segura = _neutralizar_tokens_inline(linha)
        if em_codigo:
            if _RE_GITHUB_ALERTA.match(linha_segura):
                linha_segura = _RE_GITHUB_ALERTA.sub(r"\1[ !\2]", linha_segura, count=1)
            if _RE_GITLAB_ACAO.match(linha_segura):
                linha_segura = " " + linha_segura
            if _RE_GITLAB_BLOCO.match(linha_segura):
                linha_segura = " " + linha_segura
            linhas_saida.append(linha_segura)
            continue

        if _RE_GITHUB_ALERTA.match(linha_segura):
            linha_segura = _RE_GITHUB_ALERTA.sub(r"\1&#91;!\2&#93;", linha_segura, count=1)
        if _RE_GITLAB_ACAO.match(linha_segura):
            linha_segura = "&#47;" + linha_segura[1:]
        if _RE_GITLAB_BLOCO.match(linha_segura):
            linha_segura = "&#58;::" + linha_segura[3:]

        cabecalho = _RE_CABECALHO_MD.match(linha_segura)
        if cabecalho:
            nivel = min(6, len(cabecalho.group(1)) + 2)
            linha_segura = ("#" * nivel) + cabecalho.group(2)

        linhas_saida.append(linha_segura)

    return "\n".join(linhas_saida).strip()


def _sha256_bytes(conteudo: bytes) -> str:
    return sha256(conteudo).hexdigest()


def _sha256_arquivo(caminho: Path) -> str | None:
    if not caminho.is_file():
        return None
    try:
        return _sha256_bytes(caminho.read_bytes())
    except OSError:
        return None


def _carregar_json_seguro(caminho: Path) -> dict | None:
    if not caminho.is_file():
        return None
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _problema_evidencia_aceite(pasta: Path, evento: dict, fase: str) -> str | None:
    hash_registrado = evento.get("evidencia_hash")
    if not hash_registrado and fase in ("entregue", "fechada"):
        return None  # Histórico anterior ao registro de SHA-256 nos recibos de aceite.
    arquivo = evento.get("evidencia_arquivo")
    if not arquivo:
        return "EVIDÊNCIA AUSENTE"
    destino = (pasta / arquivo).resolve()
    if Path(arquivo).is_absolute() or not destino.is_relative_to(pasta.resolve()):
        return "EVIDÊNCIA DIVERGENTE"
    hash_atual = _sha256_arquivo(destino)
    if hash_atual is None:
        return "EVIDÊNCIA AUSENTE"
    if not hash_registrado:
        return "EVIDÊNCIA SEM HASH REGISTRADO"
    if hash_atual != hash_registrado:
        return "EVIDÊNCIA DIVERGENTE"
    return None


def _ler_documento(documentos_texto: dict | None, pasta: Path, nome: str) -> str | None:
    if documentos_texto and nome in documentos_texto and documentos_texto[nome] is not None:
        return str(documentos_texto[nome])
    caminho = pasta / nome
    if caminho.is_file():
        try:
            return caminho.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
    return None


def _calcular_hashes_documentos(
    pasta: Path,
    documentos_texto: dict | None,
    documentos_atuais: dict[str, str] | None,
) -> dict[str, str]:
    if documentos_atuais is not None:
        return dict(documentos_atuais)
    hashes: dict[str, str] = {}
    for nome in ("intent.md", "spec.md", "plan.md"):
        hash_disco = _sha256_arquivo(pasta / nome)
        if hash_disco is not None:
            hashes[nome] = hash_disco
        elif documentos_texto and nome in documentos_texto and documentos_texto[nome] is not None:
            hashes[nome] = _sha256_bytes(str(documentos_texto[nome]).encode("utf-8"))
    return hashes


def _resolver_raiz_e_catalogo_hash(
    pasta: Path,
    ultimo_politicas: dict | None,
    catalogo_hash_atual: str | None,
) -> tuple[Path | None, str | None]:
    raiz: Path | None = None
    if len(pasta.parents) >= 3 and pasta.parent.name == "execucoes" and pasta.parents[1].name == "fabrica":
        raiz = pasta.parents[2]

    if catalogo_hash_atual is not None:
        return raiz, catalogo_hash_atual

    if not ultimo_politicas:
        return raiz, None

    caminho_cfg = ultimo_politicas.get("catalogo_caminho")
    if not caminho_cfg:
        return raiz, None

    cfg_path = Path(caminho_cfg)
    return raiz, _sha256_arquivo((raiz or pasta) / cfg_path)


def _extrair_criterios_spec(spec_texto: str | None, plano: dict | None) -> list[tuple[str, str]]:
    criterios: list[tuple[str, str]] = []
    vistos: set[str] = set()
    if spec_texto:
        sem_comentarios = re.sub(r"<!--.*?-->", "", spec_texto, flags=re.DOTALL)
        for ac_id, descricao in CRITERIO_DETALHE.findall(sem_comentarios):
            if ac_id not in vistos:
                vistos.add(ac_id)
                criterios.append((ac_id, descricao.strip()))
    for ac_id in (plano or {}).get("criterios", []):
        if ac_id not in vistos:
            vistos.add(ac_id)
            criterios.append((ac_id, "(descrição ausente em spec.md)"))
    return criterios


def _hash_abreviado(valor: str | None) -> str:
    if not valor:
        return "-"
    return valor[:12]


def _agora_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def renderizar_visao_pr(
    estado: dict,
    pasta_execucao,
    documentos_texto: dict[str, str] | None,
    *,
    documentos_atuais: dict[str, str] | None = None,
    catalogo_hash_atual: str | None = None,
    candidato_arquivos_atuais: dict[str, str] | None = None,
) -> str:
    """Renderiza `pr-review.md` em CommonMark + tabelas padrão, agnóstico de plataforma."""
    pasta = Path(pasta_execucao)
    eventos = list(estado.get("eventos", []))
    plano = estado.get("plano")
    candidato = estado.get("candidato")
    fase = estado.get("fase", "desconhecida")
    alvo = estado.get("alvo", ".")
    execucao_id = estado.get("id", pasta.name)

    intent_texto = _ler_documento(documentos_texto, pasta, "intent.md")
    spec_texto = _ler_documento(documentos_texto, pasta, "spec.md")
    plan_texto = _ler_documento(documentos_texto, pasta, "plan.md")

    hashes_docs_atuais = _calcular_hashes_documentos(pasta, documentos_texto, documentos_atuais)

    ultimo_plano_ev = next(
        (ev for ev in reversed(eventos) if ev.get("evento") == "plano-registrado"),
        None,
    )
    risco = (ultimo_plano_ev or {}).get("risco") or "não definido"

    ultimo_politicas_ev = next(
        (ev for ev in reversed(eventos) if ev.get("evento") == "verificacao-politicas"),
        None,
    )
    raiz, hash_catalogo_live = _resolver_raiz_e_catalogo_hash(
        pasta, ultimo_politicas_ev, catalogo_hash_atual
    )

    # Detecção de desvios / itens desatualizados (stale)
    alertas_integridade: list[str] = []

    docs_plano = (plano or {}).get("arquivos")
    plano_desatualizado = False
    if docs_plano is not None and hashes_docs_atuais != docs_plano:
        plano_desatualizado = True
        alertas_integridade.append(
            "Documentos do plano divergentes dos hashes registrados no plano atual (`plano-registrado`)."
        )

    candidato_desatualizado = False
    if candidato and candidato.get("arquivos"):
        cand_arqs = candidato["arquivos"]
        if candidato_arquivos_atuais is not None:
            if candidato_arquivos_atuais != cand_arqs:
                candidato_desatualizado = True
                alertas_integridade.append(
                    "Arquivos candidatos no disco divergem dos hashes SHA-256 registrados no candidato atual."
                )
        elif raiz is not None:
            alvo_dir = (raiz / alvo).resolve()
            if alvo_dir.is_dir():
                for rel_arq, hash_esp in cand_arqs.items():
                    hash_live = _sha256_arquivo(alvo_dir / rel_arq)
                    if hash_live is not None and hash_live != hash_esp:
                        candidato_desatualizado = True
                        alertas_integridade.append(
                            f"Arquivo candidato alterado no disco após registro: `{rel_arq}`."
                        )

    # Dispensas e validade
    dispensas_eventos = [ev for ev in eventos if ev.get("evento") == "dispensa-politica"]
    dispensas_ativas_por_politica: dict[str, dict] = {}
    dispensas_linhas: list[tuple[str, str, str, str]] = []

    for ev in dispensas_eventos:
        pol_id = ev.get("politica", "-")
        motivo = ev.get("motivo", "-")
        autor = ev.get("autor") or "-"
        ativa = bool(
            candidato
            and not candidato_desatualizado
            and ev.get("candidato") == candidato.get("seq")
            and ev.get("candidato_arquivos") == candidato.get("arquivos")
        )
        if ativa:
            dispensas_ativas_por_politica[pol_id] = ev
            validade = f"Ativa (candidato #{candidato['seq']})"
        else:
            cand_orig = ev.get("candidato", "?")
            validade = f"Expirada (emitida para candidato #{cand_orig})"
        dispensas_linhas.append((pol_id, motivo, autor, validade))

    # Checagens de ACs
    criterios_spec = _extrair_criterios_spec(spec_texto, plano)
    ultimas_checagens_por_ac: dict[str, dict] = {}
    ultimas_checagens_candidato_atual: dict[str, dict] = {}
    for ev in eventos:
        if ev.get("evento") != "checagem":
            continue
        ac_id = ev.get("criterio")
        if not ac_id:
            continue
        ultimas_checagens_por_ac[ac_id] = ev
        if candidato and ev.get("candidato") == candidato.get("seq"):
            ultimas_checagens_candidato_atual[ac_id] = ev

    acs_stale_ou_pendentes: list[str] = []
    linhas_ac: list[tuple[str, str, str, str, str, str]] = []
    for ac_id, descricao in criterios_spec:
        ev_atual = ultimas_checagens_candidato_atual.get(ac_id)
        ev_qualquer = ultimas_checagens_por_ac.get(ac_id)
        problema_evidencia = None
        if ev_atual and not plano_desatualizado and not candidato_desatualizado:
            codigo = ev_atual.get("codigo")
            motivo_ch = ev_atual.get("motivo")
            problema_evidencia = _problema_evidencia_aceite(pasta, ev_atual, fase)
            if problema_evidencia:
                status_ac = problema_evidencia
                acs_stale_ou_pendentes.append(ac_id)
            elif codigo == 0:
                status_ac = "PASSOU"
            else:
                detalhe_falha = f"{motivo_ch}, código {codigo}" if motivo_ch else f"código {codigo}"
                status_ac = f"FALHOU ({detalhe_falha})"
            ev_ref = ev_atual
        elif ev_atual and (plano_desatualizado or candidato_desatualizado):
            status_ac = "DESATUALIZADO (documento/candidato alterado)"
            acs_stale_ou_pendentes.append(ac_id)
            ev_ref = ev_atual
        elif ev_qualquer:
            status_ac = f"DESATUALIZADO (candidato #{ev_qualquer.get('candidato', '?')})"
            acs_stale_ou_pendentes.append(ac_id)
            ev_ref = ev_qualquer
        else:
            status_ac = "PENDENTE"
            acs_stale_ou_pendentes.append(ac_id)
            ev_ref = None

        if ev_ref:
            executavel = ev_ref.get("executavel") or "-"
            duracao = f"{ev_ref.get('duracao_ms', '-')} ms"
            if "timeout_s" in ev_ref:
                duracao += f" / limite {ev_ref['timeout_s']} s"
                if "contraprova" in ev_ref:
                    duracao += " por execução"
            ev_arq = ev_ref.get("evidencia_arquivo")
            resumo_saida = ev_ref.get("resumo_saida") or ev_ref.get("motivo")
            if not resumo_saida and ev_arq and not problema_evidencia:
                json_ev = _carregar_json_seguro(pasta / ev_arq)
                if json_ev:
                    resumo_saida = json_ev.get("stdout_trecho") or json_ev.get("stderr_trecho") or json_ev.get("motivo")
            partes_ev = []
            if ev_arq:
                partes_ev.append(f"`{ev_arq}`")
            else:
                partes_ev.append(f"evento #{ev_ref.get('seq', '?')}")
            if resumo_saida:
                partes_ev.append(str(resumo_saida))
            if status_ac == "PASSOU" and ev_ref.get("contraprova", {}).get("confirmada"):
                partes_ev.append("Contraprova confirmada · " + ev_ref["contraprova"]["esperado"])
            evidencia_txt = " — ".join(partes_ev)
        else:
            executavel = "-"
            duracao = "-"
            evidencia_txt = "Nenhuma execução registrada"

        linhas_ac.append((ac_id, descricao, status_ac, executavel, duracao, evidencia_txt))

    if acs_stale_ou_pendentes and candidato:
        alertas_integridade.append(
            "Critérios sem checagem válida para o candidato/documentos atuais: "
            + ", ".join(acs_stale_ou_pendentes)
            + "."
        )

    # Políticas determinísticas
    politica_motivos_stale: list[str] = []
    politica_evidencia_json: dict | None = None
    politica_evidencia_hash_live: str | None = None
    if ultimo_politicas_ev:
        if not candidato:
            politica_motivos_stale.append("nenhum candidato ativo registrado")
        else:
            if ultimo_politicas_ev.get("candidato") != candidato.get("seq"):
                politica_motivos_stale.append(
                    f"executada para candidato #{ultimo_politicas_ev.get('candidato')} (atual #{candidato.get('seq')})"
                )
            elif politicas.ha_checagem_posterior(eventos, ultimo_politicas_ev):
                politica_motivos_stale.append("há checagens posteriores à verificação de políticas")
            if ultimo_politicas_ev.get("candidato_arquivos") != candidato.get("arquivos"):
                politica_motivos_stale.append("arquivos do candidato divergem")
            if candidato_desatualizado:
                politica_motivos_stale.append("candidato alterado no disco")
        if ultimo_politicas_ev.get("documentos") != hashes_docs_atuais:
            politica_motivos_stale.append("hashes dos documentos (intent/spec/plan) divergem")
        if hash_catalogo_live is None and ultimo_politicas_ev.get("catalogo_caminho"):
            politica_motivos_stale.append("catálogo de políticas indisponível")
        elif ultimo_politicas_ev.get("catalogo_hash") and ultimo_politicas_ev["catalogo_hash"] != hash_catalogo_live:
            politica_motivos_stale.append("catálogo politicas.json foi alterado")
        ev_pol_arq = ultimo_politicas_ev.get("evidencia_arquivo")
        if ev_pol_arq:
            caminho_ev_pol = pasta / ev_pol_arq
            politica_evidencia_hash_live = _sha256_arquivo(caminho_ev_pol)
            if politica_evidencia_hash_live is None:
                politica_motivos_stale.append(f"arquivo `{ev_pol_arq}` ausente")
            elif (
                ultimo_politicas_ev.get("evidencia_hash")
                and politica_evidencia_hash_live != ultimo_politicas_ev.get("evidencia_hash")
            ):
                politica_motivos_stale.append(f"hash de `{ev_pol_arq}` diverge")
            politica_evidencia_json = _carregar_json_seguro(caminho_ev_pol)

        if politica_motivos_stale:
            alertas_integridade.append(
                "Verificação de políticas desatualizada: " + "; ".join(politica_motivos_stale) + "."
            )
        else:
            bloqueios = politicas.bloqueios(ultimo_politicas_ev, dispensas_ativas_por_politica)
            if bloqueios:
                alertas_integridade.append("Políticas bloqueantes sem dispensa válida — " + ", ".join(bloqueios))

    # Prontidão resumida
    if fase not in ("pronta", "entregue", "fechada"):
        status_prontidao = f"Não pronto (fase {fase})"
    elif alertas_integridade:
        status_prontidao = f"Não pronto (divergências detectadas na fase {fase})"
    else:
        status_prontidao = "Pronto"

    linhas: list[str] = []

    # 0. Cabeçalho e Metadados
    linhas.append(f"# Visão de Revisão de PR — {_escapar_celula(execucao_id)}")
    linhas.append("")
    linhas.append("| Campo | Valor |")
    linhas.append("| :--- | :--- |")
    linhas.append(f"| Execução | `{_escapar_celula(execucao_id)}` |")
    linhas.append(f"| Alvo | `{_escapar_celula(alvo)}` |")
    linhas.append(f"| Fase atual | `{_escapar_celula(fase)}` |")
    linhas.append(f"| Nível de risco | `{_escapar_celula(risco)}` |")
    linhas.append(f"| Prontidão | {_escapar_celula(status_prontidao)} |")
    revisao = next((ev for ev in reversed(eventos) if ev.get("evento") == "revisao"
                    and candidato and ev.get("candidato") == candidato.get("seq")), None)
    if revisao:
        parecer = f"#{revisao['seq']} · {revisao['resultado']} · {revisao.get('evidencias', '')}"
        linhas.append(f"| Última revisão do candidato | {_escapar_celula(parecer)} |")
    linhas.append(f"| Gerado em (UTC) | `{_agora_utc()}` |")
    linhas.append("")

    # 1. Intenção e Contexto (Humano)
    linhas.append("## 1. Intenção e Contexto (Humano)")
    linhas.append("")
    if intent_texto and intent_texto.strip():
        linhas.append(_sanitizar_bloco_markdown(intent_texto))
    else:
        linhas.append("_Arquivo `intent.md` não disponível ou vazio._")
    linhas.append("")

    # 2. Próximos Passos e Escopo Implementado (Humano)
    linhas.append("## 2. Próximos Passos e Escopo Implementado (Humano)")
    linhas.append("")
    if plan_texto and plan_texto.strip():
        linhas.append(_sanitizar_bloco_markdown(plan_texto))
    else:
        linhas.append("_Plano detalhado (`plan.md`) ausente nesta execução._")
    linhas.append("")
    if candidato and candidato.get("arquivos"):
        linhas.append(f"### Candidato Registrado (#{candidato.get('seq', '?')})")
        linhas.append("")
        linhas.append("| Arquivo | SHA-256 (abreviado) |")
        linhas.append("| :--- | :--- |")
        for arq, hash_val in candidato["arquivos"].items():
            linhas.append(f"| `{_escapar_celula(arq)}` | `{_hash_abreviado(hash_val)}` |")
    else:
        linhas.append("_Nenhum candidato registrado até o momento._")
    linhas.append("")

    # 3. Decisões, Trade-offs e Dispensas (Humano)
    linhas.append("## 3. Decisões, Trade-offs e Dispensas (Humano)")
    linhas.append("")
    decisoes_dedup: dict[str, dict] = {}
    for ev in eventos:
        if ev.get("evento") == "decisao-registrada" and ev.get("id"):
            decisoes_dedup[str(ev["id"])] = ev

    linhas.append("### Decisões e Trade-offs")
    linhas.append("")
    if decisoes_dedup:
        linhas.append("| ID | Tipo | Status | Resumo | Racional |")
        linhas.append("| :--- | :--- | :--- | :--- | :--- |")
        for dec_id, dec in decisoes_dedup.items():
            linhas.append(
                "| "
                + " | ".join(
                    [
                        _escapar_celula(dec_id),
                        _escapar_celula(dec.get("tipo")),
                        _escapar_celula(dec.get("status")),
                        _escapar_celula(dec.get("resumo")),
                        _escapar_celula(dec.get("racional")),
                    ]
                )
                + " |"
            )
    else:
        linhas.append("_Nenhuma decisão ou trade-off registrado._")
    linhas.append("")

    linhas.append("### Dispensas de Políticas")
    linhas.append("")
    if dispensas_linhas:
        linhas.append("| Política | Motivo | Autor | Validade |")
        linhas.append("| :--- | :--- | :--- | :--- |")
        for pol_id, motivo, autor, validade in dispensas_linhas:
            linhas.append(
                "| "
                + " | ".join(
                    [
                        _escapar_celula(pol_id),
                        _escapar_celula(motivo),
                        _escapar_celula(autor),
                        _escapar_celula(validade),
                    ]
                )
                + " |"
            )
    else:
        linhas.append("_Nenhuma dispensa de política registrada._")
    linhas.append("")

    # 4. Critérios de Aceite Verificados (Evidências)
    linhas.append("## 4. Critérios de Aceite Verificados (Evidências)")
    linhas.append("")
    if linhas_ac:
        linhas.append("| Critério | Descrição | Status | Executável | Duração | Evidência |")
        linhas.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for ac_id, descricao, status_ac, executavel, duracao, evidencia_txt in linhas_ac:
            linhas.append(
                "| "
                + " | ".join(
                    [
                        _escapar_celula(ac_id),
                        _escapar_celula(descricao),
                        _escapar_celula(status_ac),
                        _escapar_celula(executavel),
                        _escapar_celula(duracao),
                        _escapar_celula(evidencia_txt),
                    ]
                )
                + " |"
            )
    else:
        linhas.append("_Nenhum critério de aceite (`AC-N`) encontrado em `spec.md`._")
    linhas.append("")

    # 5. Políticas e Invariantes Determinísticas do Repositório (Evidências)
    linhas.append("## 5. Políticas e Invariantes Determinísticas do Repositório (Evidências)")
    linhas.append("")
    if not ultimo_politicas_ev:
        linhas.append("_Nenhuma verificação determinística de políticas executada até o momento._")
    else:
        ev_pol_seq = ultimo_politicas_ev.get("seq", "?")
        ev_pol_arq = ultimo_politicas_ev.get("evidencia_arquivo") or "-"
        estado_pol = (
            "DESATUALIZADA (" + "; ".join(politica_motivos_stale) + ")"
            if politica_motivos_stale
            else "Válida para o candidato e documentos atuais"
        )
        linhas.append(
            f"Última verificação: evento `#{ev_pol_seq}` (`{_escapar_celula(ev_pol_arq)}`) — **{_escapar_celula(estado_pol)}**."
        )
        linhas.append("")
        resultados_pol = (politica_evidencia_json or {}).get("resultados", [])
        if resultados_pol:
            linhas.append("| Política | Modo | Status | Escopo | Evidência |")
            linhas.append("| :--- | :--- | :--- | :--- | :--- |")
            for item in resultados_pol:
                pol_id = item.get("id", "-")
                modo = item.get("modo", "-")
                status_pol = item.get("status", "-")
                if pol_id in dispensas_ativas_por_politica and status_pol not in ("PASSOU", "FORA DE ESCOPO"):
                    status_pol = f"DISPENSADO (original: {status_pol})"
                arqs_av = item.get("arquivos_avaliados") or []
                if len(arqs_av) > 3:
                    escopo_txt = ", ".join(arqs_av[:3]) + f" (+{len(arqs_av) - 3})"
                elif arqs_av:
                    escopo_txt = ", ".join(arqs_av)
                else:
                    escopo_txt = "-"

                ev_txt = item.get("evidencia") or ""
                violacoes_pol = item.get("violacoes") or []
                if violacoes_pol:
                    detalhes_v = []
                    for viol in violacoes_pol[:5]:
                        if isinstance(viol, dict):
                            loc = viol.get("arquivo", "-")
                            if viol.get("linha"):
                                loc = f"{loc}:{viol['linha']}"
                            msg_v = viol.get("detalhe") or viol.get("mensagem") or viol.get("trecho") or ""
                            detalhes_v.append(f"{loc} ({msg_v})" if msg_v else loc)
                        else:
                            detalhes_v.append(str(viol))
                    if len(violacoes_pol) > 5:
                        detalhes_v.append(f"+{len(violacoes_pol) - 5} violação(ões)")
                    ev_txt = (f"{ev_txt} | Violações: " if ev_txt else "Violações: ") + "; ".join(detalhes_v)
                if not ev_txt:
                    ev_txt = "-"

                linhas.append(
                    "| "
                    + " | ".join(
                        [
                            _escapar_celula(pol_id),
                            _escapar_celula(modo),
                            _escapar_celula(status_pol),
                            _escapar_celula(escopo_txt),
                            _escapar_celula(ev_txt),
                        ]
                    )
                    + " |"
                )
        else:
            reprovadas = ultimo_politicas_ev.get("politicas_reprovadas") or []
            linhas.append(
                f"_Detalhes por política indisponíveis (`{_escapar_celula(ev_pol_arq)}` não lido); "
                f"políticas reprovadas registradas no evento: {len(reprovadas)}._"
            )
    linhas.append("")

    # 6. Integridade e Auditoria
    linhas.append("## 6. Integridade e Auditoria")
    linhas.append("")
    linhas.append("| Artefato | SHA-256 Registrado | SHA-256 Atual | Situação |")
    linhas.append("| :--- | :--- | :--- | :--- |")
    nomes_docs_auditoria = sorted(set((docs_plano or {}).keys()) | set(hashes_docs_atuais.keys()))
    for nome_doc in nomes_docs_auditoria:
        h_reg = (docs_plano or {}).get(nome_doc)
        h_atual = hashes_docs_atuais.get(nome_doc)
        if h_reg and h_atual and h_reg == h_atual:
            situacao = "Íntegro"
        elif h_reg and not h_atual:
            situacao = "DESATUALIZADO (ausente)"
        elif not h_reg and h_atual:
            situacao = "DESATUALIZADO (não registrado no plano)" if docs_plano is not None else "Sem plano registrado"
        elif h_reg != h_atual:
            situacao = "DESATUALIZADO (hash diverge)"
        else:
            situacao = "-"
        linhas.append(
            "| "
            + " | ".join(
                [
                    _escapar_celula(nome_doc),
                    _escapar_celula(h_reg or "-"),
                    _escapar_celula(h_atual or "-"),
                    _escapar_celula(situacao),
                ]
            )
            + " |"
        )

    if ultimo_politicas_ev:
        cat_caminho = ultimo_politicas_ev.get("catalogo_caminho") or "politicas.json"
        cat_reg = ultimo_politicas_ev.get("catalogo_hash")
        if cat_reg and hash_catalogo_live and cat_reg == hash_catalogo_live:
            cat_sit = "Íntegro"
        elif cat_reg and hash_catalogo_live and cat_reg != hash_catalogo_live:
            cat_sit = "DESATUALIZADO (hash diverge)"
        else:
            cat_sit = "Registrado"
        linhas.append(
            "| "
            + " | ".join(
                [
                    _escapar_celula(cat_caminho),
                    _escapar_celula(cat_reg or "-"),
                    _escapar_celula(hash_catalogo_live or "-"),
                    _escapar_celula(cat_sit),
                ]
            )
            + " |"
        )

        ev_pol_arq = ultimo_politicas_ev.get("evidencia_arquivo")
        if ev_pol_arq:
            ev_reg = ultimo_politicas_ev.get("evidencia_hash")
            if ev_reg and politica_evidencia_hash_live and ev_reg == politica_evidencia_hash_live:
                ev_sit = "Íntegro"
            elif ev_reg and not politica_evidencia_hash_live:
                ev_sit = "DESATUALIZADO (ausente)"
            elif ev_reg != politica_evidencia_hash_live:
                ev_sit = "DESATUALIZADO (hash diverge)"
            else:
                ev_sit = "Registrado"
            linhas.append(
                "| "
                + " | ".join(
                    [
                        _escapar_celula(ev_pol_arq),
                        _escapar_celula(ev_reg or "-"),
                        _escapar_celula(politica_evidencia_hash_live or "-"),
                        _escapar_celula(ev_sit),
                    ]
                )
                + " |"
            )

    if candidato and candidato.get("arquivos"):
        for arq, h_cand in candidato["arquivos"].items():
            h_live_cand: str | None = None
            if candidato_arquivos_atuais is not None:
                h_live_cand = candidato_arquivos_atuais.get(arq)
            elif raiz is not None:
                alvo_dir = (raiz / alvo).resolve()
                if alvo_dir.is_dir():
                    h_live_cand = _sha256_arquivo(alvo_dir / arq)
            if h_live_cand is None:
                sit_cand = "Registrado" if candidato_arquivos_atuais is None else "DESATUALIZADO (ausente)"
            elif h_live_cand == h_cand:
                sit_cand = "Íntegro"
            else:
                sit_cand = "DESATUALIZADO (hash diverge)"
            linhas.append(
                "| "
                + " | ".join(
                    [
                        _escapar_celula(f"candidato: {arq}"),
                        _escapar_celula(h_cand),
                        _escapar_celula(h_live_cand or "-"),
                        _escapar_celula(sit_cand),
                    ]
                )
                + " |"
            )
    linhas.append("")

    if alertas_integridade:
        linhas.append("### Alertas de Desatualização e Auditoria")
        linhas.append("")
        for alerta in alertas_integridade:
            linhas.append(f"- **Atenção:** {_escapar_celula(alerta)}")
    else:
        linhas.append("Nenhuma inconsistência ou evidência desatualizada detectada.")
    linhas.append("")

    return "\n".join(linhas)
