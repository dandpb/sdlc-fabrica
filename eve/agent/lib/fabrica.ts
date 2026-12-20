import { execFile } from "node:child_process";
import { resolve } from "node:path";
import { promisify } from "node:util";
import { z } from "zod";

const executar = promisify(execFile);
export const identificador = z.string().max(64).regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);
export const situacoes = z.enum(["bug", "formal", "compartilhado", "desempenho", "requisito",
  "contrato", "interface", "estado", "refatoracao", "recorrencia"]);
const orientacao = z.object({
  sugestao_pstack: z.object({
    situacao: situacoes, opcional: z.literal(true), skill: identificador.nullable(),
    motivo: z.string(), evidencia: z.string(), alternativa: z.string(),
    catalogo: z.enum(["validado", "indisponivel", "incompativel"]),
  }).optional(),
  id: identificador,
  fase: z.enum(["triagem", "construcao", "verificacao", "pronta", "entregue", "fechada"]),
  criterios_pendentes: z.array(z.string()),
  criterios_falhos: z.array(z.string()),
  impedimentos: z.array(z.string()),
  proximo_passo: z.string(),
  pronta_para_entrega: z.boolean(),
  ultimo_evento: z.object({ seq: z.number() }).nullable(),
});
const historico = z.object({
  id: identificador,
  fase: z.string(),
  candidato: z.object({ seq: z.number() }).nullish(),
  eventos: z.array(z.object({
    seq: z.number(), evento: z.string(), candidato: z.unknown().optional(),
    criterio: z.string().optional(), evidencia_arquivo: z.string().optional(),
  })),
});

function classificar(x: z.infer<typeof orientacao>) {
  if (x.impedimentos.length || x.criterios_falhos.length) return "BLOQUEADA";
  if (x.fase === "fechada") return "FECHADA";
  if (x.fase === "entregue") return "ENTREGUE";
  if (x.fase === "triagem") return "EM_TRIAGEM";
  if (x.fase === "construcao") return "EM_CONSTRUCAO";
  if (x.criterios_pendentes.length) return "BLOQUEADA";
  if (x.fase === "pronta") return x.pronta_para_entrega ? "PRONTA_PARA_ENTREGA" : "BLOQUEADA";
  return "AGUARDA_REVISAO";
}

export async function consultar(id: string, situacao?: z.infer<typeof situacoes>) {
  const inconclusiva = { id, veredito: "INCONCLUSIVA", especialista: null,
    proximo_passo: "Confira o identificador, a raiz e a disponibilidade da CLI." } as const;
  if (!identificador.safeParse(id).success) return inconclusiva;
  // A raiz dos dados é configurada pelo operador. O programa é sempre o da cópia local.
  const raiz = resolve(process.env.FABRICA_RAIZ || "..");
  const fluxo = resolve("../fabrica/fluxo.py");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
    /^(PATH|PATHEXT|SystemRoot|WINDIR|HOME|USERPROFILE|TMP|TEMP|TMPDIR|LANG|LC_ALL)$/i.test(k)));
  async function ler(acao: "orientar" | "status") {
    const opcoes = acao === "orientar" && situacao && situacoes.safeParse(situacao).success
      ? ["--situacao", situacao] : [];
    const { stdout } = await executar(process.env.FABRICA_PYTHON || "python",
      ["-Es", "-B", "-X", "utf8", fluxo, "--raiz", raiz, acao, id, "--json", ...opcoes],
      { env, timeout: 15000, maxBuffer: 4 * 1024 * 1024, windowsHide: true });
    return JSON.parse(stdout) as unknown;
  }
  try {
    const x = orientacao.parse(await ler("orientar"));
    const estado = historico.parse(await ler("status"));
    if (x.id !== id || estado.id !== id || x.fase !== estado.fase ||
        x.ultimo_evento?.seq !== estado.eventos.at(-1)?.seq) return inconclusiva;
    const veredito = classificar(x);
    const especialista = x.fase === "triagem" ? "especificacao"
      : x.fase === "construcao" ? "desenvolvimento"
      : veredito === "BLOQUEADA" ? "verificacao" : "revisao";
    const candidato = estado.candidato?.seq ?? null;
    const recibos = new Map<string, string>();
    for (const e of estado.eventos) {
      if (candidato && e.candidato === candidato && e.evidencia_arquivo &&
          /^evidencias\/[\w.-]+\.json$/.test(e.evidencia_arquivo)) {
        recibos.set(e.criterio ?? e.evento, e.evidencia_arquivo);
      }
    }
    return { id, fase: x.fase, veredito, especialista, candidato,
      ...(x.sugestao_pstack ? { sugestao_pstack: x.sugestao_pstack } : {}),
      pendentes: x.criterios_pendentes, falhos: x.criterios_falhos,
      impedimentos: x.impedimentos.slice(0, 8).map(item => item.slice(0, 300)),
      recibos: Object.fromEntries(recibos), proximo_passo: x.proximo_passo };
  } catch {
    return inconclusiva;
  }
}
