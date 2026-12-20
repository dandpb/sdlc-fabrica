"""Registro e verificações da fábrica de software. Requer Python 3.10+."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from time import monotonic
from uuid import uuid4

try:
    from . import politicas, revisao_pr
except ImportError:
    import politicas
    import revisao_pr


ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FASES_VALIDAS = ("triagem", "construcao", "verificacao", "pronta", "entregue", "fechada")
LIMITE_TRECHO_SAIDA = 2000
TIMEOUT_PADRAO_S = 120
# O solicitante explicita a situação. Nenhuma sugestão participa do aceite.
# Cada entrada define identificador, motivo, evidência e alternativa sem plugin.
SUGESTOES = {
    "bug": ("tdd", "Evitar regressão", "Teste falhando antes e passando depois", "Reproduza o erro em checar."),
    "formal": ("create-formal-verification-skill", "Validar uma regra crítica", "Propriedade, limites e contraexemplo",
               "Use o modelo TLC ou Z3 e reproduza a violação na CLI."),
    "compartilhado": ("blast-radius", "Localizar consumidores", "Lista de consumidores e regressões verificadas",
                      "Pesquise referências e rode os testes de cada consumidor."),
    "desempenho": ("benchmark-checklist", "Medir o ganho", "Linha de base e resultado com a mesma carga",
                    "Repita o benchmark com entradas fixas e registre as durações."),
    "requisito": ("sharpen", "Remover ambiguidade", "Entrada, saída e limites", "Escreva um exemplo em spec.md."),
    "contrato": ("architect", "Avaliar impacto de contrato", "Alternativas e riscos", "Registre a escolha com decidir."),
    "interface": ("create-verification-skill", "Repetir a interação", "Ações e resultados em navegador",
                  "Automatize o cenário com Playwright."),
    "estado": ("statechart", "Entender uma transição", "Caminho da violação", "Repita a trilha do TLC."),
    "refatoracao": ("maintain-verification-skill", "Manter a cobertura", "Roteiro atualizado e executado",
                    "Revise testes e repita checar."),
    "recorrencia": ("correct", "Prevenir repetição", "Caso permanente de regressão", "Adicione um teste à suíte."),
}


def sugestao_pstack(raiz, situacao):
    nome, motivo, prova, alternativa = SUGESTOES[situacao]
    info = {"situacao": situacao, "opcional": True, "motivo": motivo,
            "evidencia": prova, "alternativa": alternativa, "skill": None, "catalogo": "indisponivel"}
    caminho = raiz / "gerenciador-skills/data/pstack.json"
    try:
        dados = json.loads(caminho.read_text(encoding="utf8"))
        if (dados["version"] == 1 and dados["source"]["plugin"]["version"] == "0.15.51"
                and isinstance(dados["guides"][nome]["summary"], str)):
            info.update(skill=nome, catalogo="validado")
        else:
            info.update(catalogo="incompativel")
    except OSError:
        pass
    except (KeyError, ValueError, TypeError, RecursionError):
        info.update(catalogo="incompativel")
    return info
CRITICO = re.compile(r"^- \[(AC-[1-9][0-9]*)\][ \t]+\[(?i:cr[ií]tico)\](?=\s|$)", re.MULTILINE)


def _decodificar_saida(valor, encoding="utf-8", errors="replace"):
    if valor is None:
        return ""
    if isinstance(valor, bytes):
        return valor.decode(encoding, errors=errors)
    return str(valor)


def _resumir_saida(stdout_txt, stderr_txt, motivo):
    for fonte in (stdout_txt, stderr_txt):
        linhas = [linha.strip() for linha in fonte.splitlines() if linha.strip()]
        if linhas:
            return linhas[-1][:240]
    return motivo


def _resultado_checagem(evento):
    codigo = evento["codigo"]
    detalhes = ["passou" if codigo == 0 else f"falhou com código {codigo}"]
    if evento.get("motivo"):
        detalhes.append(evento["motivo"])
    if evento.get("contraprova", {}).get("confirmada"):
        detalhes.append("contraprova confirmada")
    if "duracao_ms" in evento:
        detalhes.append(f"{evento['duracao_ms']} ms")
    if "timeout_s" in evento:
        sufixo = " por execução" if "contraprova" in evento else ""
        detalhes.append(f"limite {evento['timeout_s']} s{sufixo}")
    if codigo and evento.get("evidencia_arquivo"):
        detalhes.append(evento["evidencia_arquivo"])
    return f"{evento['criterio']}: " + " · ".join(detalhes)


def _dispensas_ativas_candidato(estado):
    candidato = estado.get("candidato") or {}
    cand_seq = candidato.get("seq")
    cand_arquivos = candidato.get("arquivos")
    if cand_seq is None or not isinstance(cand_arquivos, dict):
        return []
    return [
        ev for ev in estado.get("eventos", [])
        if ev.get("evento") == "dispensa-politica"
        and ev.get("candidato") == cand_seq
        and ev.get("candidato_arquivos") == cand_arquivos
    ]


class ErroFluxo(Exception):
    pass


class ErroPoliticasReprovadas(ErroFluxo):
    pass


def exigir(condicao, mensagem):
    if not condicao:
        raise ErroFluxo(mensagem)


def caminho_interno(raiz, nome):
    relativo = Path(nome)
    destino = (raiz / relativo).resolve()
    exigir(not relativo.anchor and destino.is_relative_to(raiz),
           f"Use um caminho relativo dentro de {raiz}: {nome}")
    return destino


def resumo_arquivo(caminho):
    exigir(caminho.is_file(), f"Arquivo indisponível: {caminho}")
    return sha256(caminho.read_bytes()).hexdigest()


def agora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Execucao:
    def __init__(self, raiz, identificador):
        exigir(len(identificador) <= 64 and ID.fullmatch(identificador),
               "Use um ID de até 64 caracteres com letras minúsculas, números e hífens.")
        self.raiz = raiz.resolve()
        self.id = identificador
        self.pasta = caminho_interno(self.raiz, f"fabrica/execucoes/{identificador}")
        self.arquivo = self.pasta / "estado.json"

    def carregar(self):
        exigir(self.arquivo.is_file(), f"Execução indisponível: {self.id}")
        return json.loads(self.arquivo.read_text(encoding="utf-8"))

    @contextmanager
    def editar(self, criando=False):
        if criando:
            self.pasta.mkdir(parents=True, exist_ok=True)
        exigir(self.pasta.is_dir(), f"Execução indisponível: {self.id}")
        bloqueio = self.pasta / ".em-uso"
        try:
            bloqueio.mkdir()
        except FileExistsError as erro:
            raise ErroFluxo("Execução ocupada; verifique o processo antes de remover .em-uso.") from erro
        temporario = self.pasta / f".estado-{uuid4().hex}.tmp"
        try:
            if criando:
                exigir(not self.arquivo.exists(), f"Execução já existe: {self.id}")
                estado = {"id": self.id, "fase": "triagem", "eventos": []}
            else:
                estado = self.carregar()
            yield estado
            temporario.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporario.replace(self.arquivo)
        finally:
            temporario.unlink(missing_ok=True)
            bloqueio.rmdir()

    def fase(self, estado, *fases):
        exigir(estado["fase"] in fases, f"Operação indisponível na fase {estado['fase']}.")

    def registrar(self, estado, evento, **dados):
        numero = len(estado["eventos"]) + 1
        estado["eventos"].append({"seq": numero, "em": agora(), "evento": evento, **dados})
        return numero

    def documentos(self):
        docs = {nome: resumo_arquivo(self.pasta / nome) for nome in ("intent.md", "spec.md")}
        plano_md = self.pasta / "plan.md"
        if plano_md.exists():
            docs["plan.md"] = resumo_arquivo(plano_md)
        return docs

    def _verificar_plan_md_nao_removido(self, estado, docs_atuais):
        eventos = estado.get("eventos", [])
        cand_seq = (estado.get("candidato") or {}).get("seq")
        ultimo_plano = next((e for e in reversed(eventos) if e.get("evento") == "plano-registrado"), None)
        ultima_checagem = next(
            (
                e for e in reversed(eventos)
                if e.get("evento") == "checagem" and (cand_seq is None or e.get("candidato") == cand_seq)
            ),
            None,
        )
        ultimo_pol = next((e for e in reversed(eventos) if e.get("evento") == "verificacao-politicas"), None)
        mapas = [
            (ultimo_plano or {}).get("arquivos"),
            (ultima_checagem or {}).get("documentos"),
            (ultimo_pol or {}).get("documentos"),
        ]
        if any(isinstance(m, dict) and "plan.md" in m for m in mapas) and "plan.md" not in docs_atuais:
            raise ErroFluxo("O arquivo plan.md foi removido após o registro ou verificação.")

    def _resolver_catalogo_execucao(self, estado, catalogo_arg=None, preferir_ultimo_evento=False):
        if catalogo_arg is not None:
            return (self.raiz / catalogo_arg).resolve()
        if preferir_ultimo_evento:
            ultimo_pol = next(
                (e for e in reversed(estado.get("eventos", [])) if e.get("evento") == "verificacao-politicas"),
                None,
            )
            if ultimo_pol and ultimo_pol.get("catalogo_caminho"):
                cfg = Path(ultimo_pol["catalogo_caminho"])
                return cfg if cfg.is_absolute() else (self.raiz / cfg).resolve()
        alvo = caminho_interno(self.raiz, estado["alvo"])
        return politicas.resolver_catalogo(self.raiz, alvo)

    def _validar_gate_politicas(self, estado):
        ultimo_pol = next(
            (e for e in reversed(estado.get("eventos", [])) if e.get("evento") == "verificacao-politicas"),
            None,
        )
        catalogo_path = self._resolver_catalogo_execucao(estado, preferir_ultimo_evento=True)
        if catalogo_path is None and ultimo_pol is None:
            return
        exigir(ultimo_pol is not None,
               "Execute 'verificar-politicas' antes de aprovar ou confirmar prontidão.")
        candidato = estado.get("candidato") or {}
        exigir(
            ultimo_pol.get("candidato") == candidato.get("seq")
            and ultimo_pol.get("candidato_arquivos") == candidato.get("arquivos"),
            "A verificação de políticas está desatualizada em relação ao candidato atual. "
            "Execute 'verificar-politicas' novamente.",
        )
        exigir(
            not politicas.ha_checagem_posterior(estado["eventos"], ultimo_pol),
            "Há checagens posteriores à última verificação de políticas; execute verificar-politicas novamente.",
        )
        docs_atuais = self.documentos()
        exigir(
            ultimo_pol.get("documentos") == docs_atuais,
            "Os documentos da execução divergem da última verificação de políticas. "
            "Execute 'verificar-politicas' novamente.",
        )
        exigir(
            catalogo_path is not None and catalogo_path.is_file(),
            f"Catálogo de políticas indisponível para revalidação: {catalogo_path}",
        )
        exigir(
            ultimo_pol.get("catalogo_hash") == resumo_arquivo(catalogo_path),
            f"O catálogo {catalogo_path.name} foi alterado após a verificação. "
            "Execute 'verificar-politicas' novamente.",
        )
        ev_arq = ultimo_pol.get("evidencia_arquivo")
        exigir(bool(ev_arq), "Evento verificacao-politicas sem arquivo de evidência.")
        caminho_ev = caminho_interno(self.pasta, ev_arq)
        exigir(caminho_ev.is_file(), f"Evidência de políticas ausente: {ev_arq}")
        exigir(
            resumo_arquivo(caminho_ev) == ultimo_pol.get("evidencia_hash"),
            f"Evidência de políticas divergente ou adulterada: {ev_arq}",
        )
        dispensas = {ev["politica"] for ev in _dispensas_ativas_candidato(estado) if ev.get("politica")}
        bloqueios = politicas.bloqueios(ultimo_pol, dispensas)
        if bloqueios:
            raise ErroPoliticasReprovadas(f"Políticas enforced reprovadas sem dispensa ativa: {', '.join(bloqueios)}.")

    def assinatura(self, estado, caminhos):
        alvo = caminho_interno(self.raiz, estado["alvo"])
        execucoes = self.pasta.parent
        arquivos = {}
        for caminho in caminhos:
            arquivo = caminho_interno(alvo, caminho)
            exigir(not arquivo.is_relative_to(execucoes), "Use arquivos da entrega fora de fabrica/execucoes.")
            arquivos[arquivo.relative_to(alvo).as_posix()] = resumo_arquivo(arquivo)
        return arquivos

    def verificar_plano(self, estado):
        docs_atuais = self.documentos()
        self._verificar_plan_md_nao_removido(estado, docs_atuais)
        exigir(docs_atuais == estado["plano"]["arquivos"],
               "A intenção, especificação ou plano mudou. Registre o plano novamente.")

    def verificar_candidato(self, estado):
        self.verificar_plano(estado)
        self._verificar_arquivos_candidato(estado)

    def _verificar_arquivos_candidato(self, estado):
        arquivos = estado["candidato"]["arquivos"]
        exigir(self.assinatura(estado, arquivos) == arquivos,
               "O candidato mudou. Registre a versão atual e repita as verificações.")

    def checagens_atuais(self, estado):
        candidato = estado["candidato"]["seq"]
        return {evento["criterio"]: evento for evento in estado["eventos"]
                if evento["evento"] == "checagem" and evento["candidato"] == candidato}

    def validar_gates(self, estado, checagens):
        for criterio in estado["plano"]["criterios"]:
            self._validar_evidencia_criterio(criterio, checagens.get(criterio, {}), estado["plano"])
        self._validar_gate_politicas(estado)

    def _validar_evidencia_criterio(self, criterio, evento, plano):
        repetir = f"Execute checar para {criterio} novamente."
        exigir(evento.get("codigo") == 0, f"Critério pendente: {criterio}.")
        arquivo = evento.get("evidencia_arquivo")
        exigir(arquivo, f"Evidência de {criterio} ausente. {repetir}")
        evidencia = caminho_interno(self.pasta, arquivo)
        exigir(evidencia.is_file(), f"Evidência de {criterio} ausente: {arquivo}. {repetir}")
        assinatura = evento.get("evidencia_hash")
        exigir(assinatura, f"Evidência de {criterio} sem hash registrado. {repetir}")
        exigir(resumo_arquivo(evidencia) == assinatura,
               f"Evidência de {criterio} divergente: {arquivo}. {repetir}")
        if criterio in plano.get("criticos", []):
            recibo = json.loads(evidencia.read_text(encoding="utf-8"))
            prova = recibo.get("contraprova") or {}
            exigir(prova.get("confirmada") and prova.get("codigo") == 1
                   and recibo.get("codigo_original") == 0 and prova == evento.get("contraprova"),
                   f"Contraprova de {criterio} ausente ou divergente. {repetir}")

    def iniciar(self, args):
        alvo = caminho_interno(self.raiz, args.alvo)
        exigir(alvo.is_dir(), f"Diretório-alvo indisponível: {alvo}")
        with self.editar(criando=True) as estado:
            estado["alvo"] = alvo.relative_to(self.raiz).as_posix()
            artefatos = {
                "intent.md": f"# Intenção\n\n## Pedido\n\n{args.pedido}\n\n"
                             "## Resultado e público\n\n## Escopo e limites\n\n## Decisões abertas\n",
                "spec.md": "# Especificação\n\n## Comportamento e plano\n\n## Critérios de aceite\n\n"
                           "<!-- Exemplo no formato exigido\n- [AC-1] Resultado observável.\n-->\n",
            }
            for nome, conteudo in artefatos.items():
                arquivo = self.pasta / nome
                if not arquivo.exists():
                    arquivo.write_text(conteudo, encoding="utf-8")
            self.registrar(estado, "intencao-aberta", alvo=estado["alvo"])
        print(self.pasta)

    def planejar(self, args):
        with self.editar() as estado:
            self.fase(estado, "triagem", "construcao", "verificacao", "pronta")
            exigir(args.risco != "alto" or args.decisao, "Registre a decisão humana de escopo com --decisao.")
            arquivos = self.documentos()
            spec = (self.pasta / "spec.md").read_text(encoding="utf-8")
            spec = re.sub(r"<!--.*?-->", "", spec, flags=re.DOTALL)
            criterios = politicas.CRITERIO.findall(spec)
            criticos = CRITICO.findall(spec)
            exigir(criterios and len(set(criterios)) == len(criterios),
                   "Inclua critérios únicos na spec. Formato: - [AC-1] Resultado observável.")
            plano = {"arquivos": arquivos, "criterios": criterios, "criticos": criticos}
            seq = self.registrar(estado, "plano-registrado", risco=args.risco, decisao=args.decisao, **plano)
            estado.update(fase="construcao", plano={"seq": seq, **plano})
            estado.pop("candidato", None)
        print("Plano registrado.")

    def decidir(self, args):
        with self.editar() as estado:
            self.fase(estado, "triagem", "construcao", "verificacao")
            self.registrar(
                estado,
                "decisao-registrada",
                id=args.decisao_id,
                tipo=args.tipo,
                resumo=args.resumo,
                racional=args.racional,
                status=args.status,
                autor=args.autor,
            )
        print(f"Decisão {args.decisao_id} registrada ({args.status}).")

    def candidatar(self, args):
        with self.editar() as estado:
            self.fase(estado, "construcao", "verificacao", "pronta")
            self.verificar_plano(estado)
            arquivos = self.assinatura(estado, args.arquivos)
            candidato = estado.get("candidato")
            if candidato and arquivos == candidato["arquivos"]:
                print("O candidato já corresponde a esses arquivos.")
                return
            seq = self.registrar(estado, "candidato-registrado", arquivos=arquivos)
            estado.update(fase="verificacao", candidato={"seq": seq, "arquivos": arquivos})
        print("Candidato registrado. Execute as verificações.")

    def _rodar_verificador(self, estado, comando, timeout, variante):
        ambiente = os.environ.copy()
        ambiente.pop("FABRICA_CONTRAPROVA", None)
        if variante is not None:
            ambiente["FABRICA_CONTRAPROVA"] = variante
        inicio = monotonic()
        try:
            proc = subprocess.run(
                comando, cwd=caminho_interno(self.raiz, estado["alvo"]), env=ambiente,
                timeout=timeout, check=False, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
            codigo, motivo = proc.returncode, None
            stdout, stderr = _decodificar_saida(proc.stdout), _decodificar_saida(proc.stderr)
        except subprocess.TimeoutExpired as erro:
            stdout, stderr = _decodificar_saida(erro.stdout), _decodificar_saida(erro.stderr)
            codigo, motivo = 124, "tempo excedido"
        except OSError as erro:
            stdout, stderr = "", str(erro)
            codigo, motivo = 125, "comando indisponível"
        try:
            self.verificar_candidato(estado)
        except (ErroFluxo, OSError):
            codigo, motivo = 125, "arquivos do plano ou candidato alterados durante a checagem"
        return codigo, motivo, stdout, stderr, round((monotonic() - inicio) * 1000)

    def checar(self, args):
        comando = args.comando
        if comando and comando[0] == "--":
            comando = comando[1:]
        exigir(comando, "Informe o comando de verificação após --.")
        exigir(args.timeout > 0, "O limite de tempo precisa ser positivo.")
        with self.editar() as estado:
            self.fase(estado, "verificacao", "pronta")
            self.verificar_candidato(estado)
            exigir(args.criterio in estado["plano"]["criterios"], f"Critério desconhecido: {args.criterio}")
            esperado = getattr(args, "contraprova", None)
            exigir(esperado or args.criterio not in estado["plano"].get("criticos", []),
                   f"Critério crítico {args.criterio}. Informe --contraprova antes do critério.")
            exigir(not esperado or (len(esperado) <= 240 and len(esperado.splitlines()) == 1),
                   "Informe o diagnóstico da contraprova em uma linha de até 240 caracteres.")
            comando_argv = [str(item) for item in comando]
            comando_texto = shlex.join(comando_argv)
            executavel = Path(comando_argv[0]).name
            codigo, motivo, stdout_txt, stderr_txt, duracao_ms = self._rodar_verificador(
                estado, comando_argv, args.timeout, "0" if esperado else None)
            adicional = {}
            if esperado and codigo == 0:
                erro, causa, saida, detalhe, tempo = self._rodar_verificador(estado, comando_argv, args.timeout, "1")
                confirmada = erro == 1 and detalhe.strip().splitlines()[-1:] == [esperado]
                adicional = {
                    "codigo_original": codigo, "duracao_original_ms": duracao_ms,
                    "contraprova": {"codigo": erro, "esperado": esperado, "confirmada": confirmada,
                                    "duracao_ms": tempo, "motivo": causa,
                                    "stdout_trecho": saida[:LIMITE_TRECHO_SAIDA],
                                    "stderr_trecho": detalhe[-LIMITE_TRECHO_SAIDA:]},
                }
                duracao_ms += tempo
                if not confirmada:
                    codigo = erro if erro in (124, 125) else 1
                    motivo = causa or ("contraprova não detectou o erro" if erro == 0
                                       else "contraprova falhou por motivo inesperado")
            seq_evento = len(estado["eventos"]) + 1
            evidencia_arquivo = f"evidencias/checagem-{seq_evento}-{args.criterio}.json"
            try:
                docs_atuais = self.documentos()
            except (ErroFluxo, OSError):
                docs_atuais = {}
            pasta_evidencias = self.pasta / "evidencias"
            pasta_evidencias.mkdir(parents=True, exist_ok=True)
            checagem = {
                "candidato": estado["candidato"]["seq"],
                "criterio": args.criterio,
                "executavel": executavel,
                "comando_argv": comando_argv,
                "comando_texto": comando_texto,
                "codigo": codigo,
                "duracao_ms": duracao_ms,
                "timeout_s": args.timeout,
                "motivo": motivo,
                "documentos": docs_atuais,
                "resumo_saida": motivo or _resumir_saida(stdout_txt, stderr_txt, motivo),
                **adicional,
            }
            payload_evidencia = {
                "seq": seq_evento,
                "em": agora(),
                "execucao_id": self.id,
                **checagem,
                "stdout_trecho": stdout_txt[:LIMITE_TRECHO_SAIDA],
                "stderr_trecho": stderr_txt[:LIMITE_TRECHO_SAIDA],
                "stdout_truncado": len(stdout_txt) > LIMITE_TRECHO_SAIDA,
                "stderr_truncado": len(stderr_txt) > LIMITE_TRECHO_SAIDA,
            }
            caminho_evidencia = self.pasta / evidencia_arquivo
            caminho_evidencia.write_text(
                json.dumps(payload_evidencia, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            estado["fase"] = "verificacao"
            self.registrar(estado, "checagem", **checagem, evidencia_arquivo=evidencia_arquivo,
                           evidencia_hash=resumo_arquivo(caminho_evidencia))
        print(_resultado_checagem(estado["eventos"][-1]))
        return int(codigo != 0)

    def verificar_politicas(self, args):
        with self.editar() as estado:
            self.fase(estado, "construcao", "verificacao", "pronta")
            exigir(bool(estado.get("candidato")), "Registre um candidato antes de verificar políticas.")
            self.verificar_candidato(estado)
            alvo = caminho_interno(self.raiz, estado["alvo"])
            catalogo_path = self._resolver_catalogo_execucao(estado, args.politicas, preferir_ultimo_evento=True)
            exigir(
                catalogo_path is not None and catalogo_path.is_file(),
                "Catálogo de políticas (politicas.json) não encontrado.",
            )
            dispensas = _dispensas_ativas_candidato(estado)
            seq_previsto = len(estado["eventos"]) + 1
            try:
                resultado = politicas.avaliar_politicas(
                    estado,
                    self.pasta,
                    self.raiz,
                    alvo,
                    catalogo_path,
                    dispensas_ativas=dispensas,
                    salvar_evidencia=True,
                    seq_evento=seq_previsto,
                )
            except politicas.ErroPolitica as erro:
                raise ErroFluxo(str(erro)) from erro
            self.registrar(
                estado,
                "verificacao-politicas",
                candidato=resultado["candidato"],
                candidato_arquivos=resultado["candidato_arquivos"],
                candidato_assinatura=resultado["candidato_assinatura"],
                documentos=resultado["documentos"],
                catalogo_caminho=resultado["catalogo_caminho"],
                catalogo_hash=resultado["catalogo_hash"],
                evidencia_arquivo=resultado["evidencia_arquivo"],
                evidencia_hash=resultado["evidencia_hash"],
                politicas_reprovadas=resultado["politicas_reprovadas"],
                resumo=resultado["resumo"],
            )
        resumo = resultado["resumo"]
        print(
            f"Políticas: {resumo['aprovadas']} aprovada(s), "
            f"{resumo['reprovadas_enforced']} reprovada(s) enforced, "
            f"{resumo['avisos_shadow']} aviso(s) shadow, "
            f"{resumo['dispensadas']} dispensada(s), "
            f"{resumo['fora_de_escopo']} fora de escopo "
            f"({resultado['evidencia_arquivo']})."
        )
        for item in resultado["resultados"]:
            if item["status"] in ("REPROVADO", "AVISO"):
                # A violação completa pode conter argumentos do comando ou conteúdo do arquivo.
                primeira = next(iter(item["violacoes"]), "")
                local = re.match(r"(AC-\d+|[^:\r\n]+:\d+):", primeira)
                onde = f" · {local[1]}" if local else ""
                print(f"{item['status']} · {item['id']}{onde} · {item['titulo']}")
        return 0 if resumo["reprovadas_enforced"] == 0 else 1

    def dispensar(self, args):
        with self.editar() as estado:
            self.fase(estado, "construcao", "verificacao")
            exigir(bool(estado.get("candidato")), "Registre um candidato antes de conceder dispensa.")
            self.verificar_candidato(estado)
            catalogo_path = self._resolver_catalogo_execucao(
                estado,
                args.politicas,
                preferir_ultimo_evento=(args.politicas is None),
            )
            exigir(
                catalogo_path is not None and catalogo_path.is_file(),
                "Catálogo de políticas (politicas.json) não encontrado.",
            )
            try:
                catalogo, _ = politicas.carregar_catalogo(catalogo_path)
            except politicas.ErroPolitica as erro:
                raise ErroFluxo(str(erro)) from erro
            politica = next((p for p in catalogo["politicas"] if p.get("id") == args.politica), None)
            exigir(politica is not None, f"Política desconhecida: {args.politica}")
            exigir(bool(politica.get("dispensavel", False)),
                   f"Política não dispensável: {args.politica}")
            self.registrar(
                estado,
                "dispensa-politica",
                politica=args.politica,
                motivo=args.motivo,
                autor=args.autor,
                candidato=estado["candidato"]["seq"],
                candidato_arquivos=dict(estado["candidato"]["arquivos"]),
            )
        print(f"Dispensa registrada para {args.politica} (candidato {estado['candidato']['seq']}).")

    def visao_pr(self, args):
        estado = self.carregar()
        self.fase(estado, *FASES_VALIDAS)
        documentos_texto = {}
        docs_atuais = {}
        for nome in ("intent.md", "spec.md", "plan.md"):
            arq = self.pasta / nome
            if arq.is_file():
                documentos_texto[nome] = arq.read_text(encoding="utf-8")
                docs_atuais[nome] = resumo_arquivo(arq)

        catalogo_hash_atual = None
        catalogo_path = self._resolver_catalogo_execucao(estado, preferir_ultimo_evento=True)
        if catalogo_path is not None and catalogo_path.is_file():
            catalogo_hash_atual = resumo_arquivo(catalogo_path)

        candidato_arquivos_atuais = None
        candidato = estado.get("candidato")
        if candidato and isinstance(candidato.get("arquivos"), dict):
            alvo = caminho_interno(self.raiz, estado["alvo"])
            candidato_arquivos_atuais = {}
            for rel_arq in candidato["arquivos"]:
                arq_path = caminho_interno(alvo, rel_arq)
                if arq_path.is_file():
                    candidato_arquivos_atuais[rel_arq] = resumo_arquivo(arq_path)

        md = revisao_pr.renderizar_visao_pr(
            estado,
            self.pasta,
            documentos_texto,
            documentos_atuais=docs_atuais,
            catalogo_hash_atual=catalogo_hash_atual,
            candidato_arquivos_atuais=candidato_arquivos_atuais,
        )
        violacoes = revisao_pr.validar_markdown_agnostico(md)
        if violacoes:
            primeira = violacoes[0]
            raise ErroFluxo(
                f"Markdown gerado violou agnosticismo de plataforma na linha {primeira['linha']} "
                f"({primeira['regra']}): {primeira['trecho']}"
            )
        destino = caminho_interno(self.raiz, args.saida) if args.saida else (self.pasta / "pr-review.md")
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(md, encoding="utf-8")
        print(destino)

    def revisar(self, args):
        with self.editar() as estado:
            self.fase(estado, "verificacao", "pronta")
            self.verificar_candidato(estado)
            candidato = estado["candidato"]["seq"]
            checagens = self.checagens_atuais(estado)
            pendentes = [c for c in estado["plano"]["criterios"] if checagens.get(c, {}).get("codigo") != 0]
            if args.decisao == "aprovar" and not pendentes:
                self.validar_gates(estado, checagens)
            aprovado = args.decisao == "aprovar" and not pendentes
            self.registrar(estado, "revisao", candidato=candidato, resultado="pronta" if aprovado else "bloqueada",
                           pendentes=pendentes, evidencias=args.evidencias)
            estado["fase"] = "pronta" if aprovado else "verificacao"
        if aprovado:
            print("Candidato pronto para entrega.")
            return 0
        print("Revisão bloqueada." + (f" Critérios pendentes: {', '.join(pendentes)}." if pendentes else ""))
        return 1

    def entregar(self, args):
        with self.editar() as estado:
            self.fase(estado, "pronta")
            self.verificar_candidato(estado)
            self.validar_gates(estado, self.checagens_atuais(estado))
            exigir(args.ambiente != "externo" or args.autorizacao,
                   "Registre a referência da autorização para entrega externa.")
            self.registrar(estado, "entrega", candidato=estado["candidato"]["seq"], ambiente=args.ambiente,
                           referencia=args.referencia, prova=args.prova, autorizacao=args.autorizacao)
            estado["fase"] = "entregue"
        print("Entrega registrada.")

    def prontidao(self, args):
        # A leitura não adquire o marcador nem regrava o estado. A entrega
        # continua obrigada a revalidar o candidato sob exclusão mútua.
        exigir(not (self.pasta / ".em-uso").exists(), "Execução ocupada.")
        estado = self.carregar()
        self.fase(estado, "pronta")
        self.verificar_candidato(estado)
        self.validar_gates(estado, self.checagens_atuais(estado))
        exigir(estado == self.carregar(), "Execução mudou durante a consulta.")
        exigir(not (self.pasta / ".em-uso").exists(), "Execução ocupada.")
        print(f"Candidato {estado['candidato']['seq']} pronto para entrega.")

    def fechar(self, args):
        with self.editar() as estado:
            self.fase(estado, "entregue")
            self.registrar(estado, "fechamento", sinal=args.sinal, retorno=args.retorno)
            estado["fase"] = "fechada"
        print("Ciclo fechado.")

    def status(self, args):
        estado = self.carregar()
        if args.json:
            print(json.dumps(estado, indent=2, ensure_ascii=False))
            return
        print(f"{self.id} · {estado['fase']} · alvo {estado['alvo']}")
        for evento in estado["eventos"]:
            print(f"  {evento['seq']:>2} {evento['em']} {evento['evento']}", end="")
            if evento["evento"] == "checagem":
                print(f" {evento['criterio']} código {evento['codigo']} ({evento['duracao_ms']} ms)", end="")
            elif evento["evento"] == "revisao":
                print(f" {evento['resultado']}", end="")
            elif evento["evento"] == "decisao-registrada":
                print(f" {evento['id']} [{evento['status']}]", end="")
            elif evento["evento"] == "verificacao-politicas":
                res = evento.get("resumo") or {}
                print(
                    f" aprovadas={res.get('aprovadas', 0)}"
                    f" reprovadas={res.get('reprovadas_enforced', 0)}"
                    f" dispensadas={res.get('dispensadas', 0)}",
                    end="",
                )
            elif evento["evento"] == "dispensa-politica":
                print(f" {evento['politica']} (candidato {evento['candidato']})", end="")
            print()

    def _proximo_passo(self, estado, orientacao):
        fase = estado["fase"]
        impedimentos = orientacao["impedimentos"]
        if fase == "fechada":
            return "Ciclo fechado. Consulte o sinal de manutenção se houver retorno."
        if (self.pasta / ".em-uso").exists():
            impedimentos.append("A execução tem um marcador de gravação .em-uso.")
            return "Aguarde a operação. Se o marcador persistir, confirme se o processo terminou."
        if fase == "entregue":
            return f"Registre o sinal de manutenção com fechar {self.id}."

        instruir_plano = f"Revise intent.md, spec.md e plan.md e use planejar {self.id} com o risco aplicável."
        if fase == "triagem" or not estado.get("plano"):
            return instruir_plano
        criterios = estado["plano"]["criterios"]
        orientacao["criterios_pendentes"] = list(criterios)
        try:
            self.verificar_plano(estado)
        except (ErroFluxo, OSError) as erro:
            impedimentos.append(str(erro))
            return instruir_plano

        if not estado.get("candidato"):
            return f"Implemente o escopo do plano e registre os arquivos materiais com candidatar {self.id}."
        try:
            self._verificar_arquivos_candidato(estado)
        except (ErroFluxo, OSError) as erro:
            impedimentos.append(str(erro))
            return f"Confira os arquivos da entrega e use candidatar {self.id} antes de repetir as checagens."

        pendentes = []
        checagens = self.checagens_atuais(estado)
        for criterio in criterios:
            evento = checagens.get(criterio, {})
            codigo = evento.get("codigo")
            if codigo is not None and codigo != 0:
                orientacao["criterios_falhos"].append(criterio)
                impedimentos.append(_resultado_checagem(evento))
                pendentes.append(criterio)
                continue
            try:
                self._validar_evidencia_criterio(criterio, evento, estado["plano"])
            except (ErroFluxo, OSError) as erro:
                impedimentos.append(str(erro))
                pendentes.append(criterio)
        orientacao["criterios_pendentes"] = pendentes
        if pendentes:
            criticos = [c for c in pendentes if c in estado["plano"].get("criticos", [])]
            aviso = f" Exigem --contraprova antes do critério: {', '.join(criticos)}." if criticos else ""
            return (f"Use checar {self.id} [--timeout segundos] para {', '.join(pendentes)} "
                    f"(limite padrão de {TIMEOUT_PADRAO_S} s por comando).{aviso}")

        try:
            self._validar_gate_politicas(estado)
        except (ErroFluxo, OSError) as erro:
            impedimentos.append(str(erro))
            catalogo = self._resolver_catalogo_execucao(estado, preferir_ultimo_evento=True)
            if catalogo is not None:
                nome = catalogo.relative_to(self.raiz) if catalogo.is_relative_to(self.raiz) else catalogo
                if isinstance(erro, ErroPoliticasReprovadas):
                    return (f"Corrija as violações do catálogo {nome.as_posix()}. Se o candidato mudar, use "
                            f"candidatar {self.id} e repita as checagens. Depois revalide as políticas. "
                            "Use dispensa só quando a política permitir.")
                if not catalogo.is_file():
                    return f"Restaure {nome.as_posix()} ou indique o catálogo em verificar-politicas {self.id} --politicas."
                previa = f"Se a prévia não estiver atual, use visao-pr {self.id}. " if fase == "verificacao" else ""
                return f"{previa}Atualize o recibo de {nome.as_posix()} com verificar-politicas {self.id}."
            return f"Resolva a pendência e use verificar-politicas {self.id} com o catálogo aplicável."
        if fase == "pronta":
            orientacao["pronta_para_entrega"] = True
            return (f"Após o teste no destino, registre a entrega com entregar {self.id}. "
                    f"Antes de publicar externamente, confirme a autorização e use prontidao {self.id}.")

        revisao = next((evento for evento in reversed(estado["eventos"])
                        if evento["evento"] == "revisao" and evento["candidato"] == estado["candidato"]["seq"]), None)
        if revisao and revisao["resultado"] == "bloqueada" and not revisao.get("pendentes"):
            motivo = revisao.get("evidencias") or "Consulte o histórico."
            impedimentos.append(f"Revisão #{revisao['seq']} bloqueada. {motivo}")
            return f"Resolva o motivo registrado antes de repetir revisar {self.id}."
        return f"Confirme a decisão de revisão e registre com revisar {self.id}."

    def orientar(self, args):
        estado = self.carregar()
        self.fase(estado, *FASES_VALIDAS)
        eventos = estado["eventos"]
        campos = ("seq", "em", "evento", "criterio", "codigo", "motivo", "duracao_ms", "timeout_s",
                  "evidencia_arquivo", "resultado")
        evento = eventos[-1] if eventos else {}
        ultimo = {campo: evento[campo] for campo in campos if campo in evento} or None
        entrega = next((e for e in reversed(eventos) if e["evento"] == "entrega"), {})
        fechamento = next((e for e in reversed(eventos) if e["evento"] == "fechamento"), {})
        orientacao = {
            "id": self.id,
            "alvo": estado["alvo"],
            "fase": estado["fase"],
            "ultimo_evento": ultimo,
            "entrega": {campo: entrega[campo] for campo in ("seq", "ambiente", "referencia", "prova") if campo in entrega} or None,
            "fechamento": {campo: fechamento[campo] for campo in ("seq", "sinal", "retorno") if campo in fechamento} or None,
            "criterios_pendentes": [],
            "criterios_falhos": [],
            "impedimentos": [],
            "pronta_para_entrega": False,
        }
        orientacao["proximo_passo"] = self._proximo_passo(estado, orientacao)
        if args.situacao:
            orientacao["sugestao_pstack"] = sugestao_pstack(self.raiz, args.situacao)
        if args.json:
            print(json.dumps(orientacao, indent=2, ensure_ascii=False))
            return

        print(f"{self.id} · fase registrada {estado['fase']} · alvo {estado['alvo']}")
        if ultimo:
            detalhe = f" · {ultimo['criterio']} · código {ultimo['codigo']}" if "criterio" in ultimo else ""
            print(f"Último evento · #{ultimo['seq']} {ultimo['evento']} em {ultimo['em']}{detalhe}")
        if entrega.get("referencia"):
            print(f"Entrega · {entrega['referencia']}")
        if fechamento.get("sinal"):
            print(f"Sinal de manutenção · {fechamento['sinal']}")
        if estado["fase"] == "pronta":
            situacao = "válida" if orientacao["pronta_para_entrega"] else "bloqueada"
            print(f"Prontidão atual · {situacao}")
        if orientacao["criterios_pendentes"]:
            print(f"Critérios pendentes · {', '.join(orientacao['criterios_pendentes'])}")
        for impedimento in orientacao["impedimentos"]:
            print(f"- {impedimento}")
        print(f"Próximo passo · {orientacao['proximo_passo']}")
        if args.situacao:
            dica = orientacao["sugestao_pstack"]
            if dica["skill"]:
                print(f"pstack opcional, se disponível · {dica['skill']} · {dica['motivo']}")
            print(f"Evidência · {dica['evidencia']} · Sem pacote · {dica['alternativa']}")


def texto(valor):
    valor = valor.strip()
    if not valor:
        raise argparse.ArgumentTypeError("Informe um texto não vazio.")
    return valor


def argumentos():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, default=Path(__file__).resolve().parents[1],
                        help="raiz dos projetos e das execuções")
    sub = parser.add_subparsers(dest="acao", required=True)
    descricoes = {
        "iniciar": "abrir uma demanda",
        "planejar": "registrar o plano e os critérios",
        "decidir": "registrar decisão, risco, escolha ou questão",
        "candidatar": "registrar os arquivos da entrega",
        "checar": "executar um teste de aceite",
        "verificar-politicas": "executar políticas determinísticas do repositório",
        "dispensar": "registrar dispensa de política dispensável",
        "visao-pr": "gerar visão Markdown agnóstica de revisão de PR",
        "revisar": "registrar a decisão sobre o candidato",
        "prontidao": "confirmar o candidato aprovado no disco",
        "entregar": "registrar uma entrega realizada",
        "fechar": "registrar o sinal de manutenção",
        "status": "consultar a execução",
        "orientar": "consultar a fase, os impedimentos e o próximo passo",
    }
    acoes = {nome: sub.add_parser(nome, help=descricao) for nome, descricao in descricoes.items()}
    for acao in acoes.values():
        acao.add_argument("id")
    acoes["iniciar"].add_argument("--alvo", default=".", help="diretório do projeto relativo à raiz")
    acoes["iniciar"].add_argument("--pedido", type=texto, required=True)
    acoes["planejar"].add_argument("--risco", choices=("baixo", "moderado", "alto"), required=True)
    acoes["planejar"].add_argument("--decisao", type=texto)
    acoes["decidir"].add_argument("--decisao-id", type=texto, required=True)
    acoes["decidir"].add_argument("--tipo", choices=("decisao", "risco", "escolha", "questao"), required=True)
    acoes["decidir"].add_argument("--resumo", type=texto, required=True)
    acoes["decidir"].add_argument("--racional", type=texto, required=True)
    acoes["decidir"].add_argument("--status", choices=("aberta", "decidida", "aceita", "retirada"), default="decidida")
    acoes["decidir"].add_argument("--autor", type=texto)
    acoes["candidatar"].add_argument("arquivos", nargs="+")
    acoes["checar"].add_argument("--timeout", type=int, default=TIMEOUT_PADRAO_S,
                                 help="limite em segundos (padrão %(default)s). Informe antes do critério")
    acoes["checar"].add_argument("--contraprova", type=texto, metavar="DIAGNÓSTICO",
                                 help="repete o teste com FABRICA_CONTRAPROVA=1 e exige código 1 e a última linha de stderr indicada")
    acoes["checar"].add_argument("criterio")
    acoes["checar"].add_argument("comando", nargs=argparse.REMAINDER)
    acoes["verificar-politicas"].add_argument("--politicas", type=Path)
    acoes["dispensar"].add_argument("--politica", type=texto, required=True)
    acoes["dispensar"].add_argument("--motivo", type=texto, required=True)
    acoes["dispensar"].add_argument("--autor", type=texto)
    acoes["dispensar"].add_argument("--politicas", type=Path)
    acoes["visao-pr"].add_argument("--saida", type=Path)
    acoes["revisar"].add_argument("--decisao", choices=("aprovar", "bloquear"), required=True)
    acoes["revisar"].add_argument("--evidencias", type=texto, required=True)
    acoes["entregar"].add_argument("--ambiente", choices=("local", "externo"), default="local")
    acoes["entregar"].add_argument("--referencia", type=texto, required=True)
    acoes["entregar"].add_argument("--prova", type=texto, required=True)
    acoes["entregar"].add_argument("--autorizacao", type=texto)
    acoes["fechar"].add_argument("--sinal", type=texto, required=True)
    acoes["fechar"].add_argument("--retorno", type=texto)
    acoes["status"].add_argument("--json", action="store_true")
    acoes["orientar"].add_argument("--json", action="store_true")
    acoes["orientar"].add_argument("--situacao", choices=SUGESTOES, help="sugerir uma prática opcional do pstack")
    return parser.parse_args()


def main():
    args = argumentos()
    try:
        execucao = Execucao(args.raiz, args.id)
        return getattr(execucao, args.acao.replace("-", "_"))(args) or 0
    except (ErroFluxo, OSError, ValueError) as erro:
        print(erro, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
