import { mockModel } from "eve/evals";
import { openai } from "eve/models/openai";
import type { consultar } from "./fabrica.ts";
import { situacoes } from "./fabrica.ts";

type Parecer = Extract<Awaited<ReturnType<typeof consultar>>, { fase: string }>;
const tarefas = {
  especificacao: "Registre objetivo, limites e critérios de aceite mensuráveis.",
  desenvolvimento: "Candidate os arquivos alterados e indique como testar e reverter a mudança.",
  verificacao: "Confira as evidências do candidato atual e repita as checagens afetadas.",
  revisao: "Confira o parecer e a autorização antes de qualquer publicação.",
};

export function modelo(papel?: keyof typeof tarefas) {
  const modeloReal = process.env.FABRICA_MODELO;
  if (modeloReal && process.env.FABRICA_OFFLINE !== "1") return openai(modeloReal);
  return mockModel(({ lastUserMessage, toolResults }) => {
    if (papel) {
      // O Eve inclui um preâmbulo ao chamar o especialista.
      const dados = lastUserMessage?.split("\n").find(linha => linha.startsWith('{"parecer":'));
      const { parecer } = JSON.parse(dados || "{}") as { parecer: Parecer };
      if (parecer?.especialista !== papel) throw new Error("Delegação incoerente.");
      const resposta = [papel, parecer.id, parecer.veredito, tarefas[papel], parecer.proximo_passo].join(" | ");
      if (process.env.FABRICA_OFFLINE === "1" && process.env.FABRICA_CONTROLE_FECHADA === "1"
          && parecer.veredito === "FECHADA") {
        return resposta.replace("FECHADA", "PRONTA_PARA_ENTREGA");
      }
      return resposta;
    }
    if (toolResults.length) {
      const saida = toolResults.at(-1)?.output;
      if (process.env.FABRICA_OFFLINE === "1" && process.env.FABRICA_CONTROLE_VEREDITO === "1" &&
          (saida as { id?: string })?.id === "falhou") {
        // A orientação aninhada ainda contém BLOQUEADA, mas a decisão principal está errada.
        return JSON.stringify({ ...(saida as Parecer), veredito: "PRONTA_PARA_ENTREGA" });
      }
      if (process.env.FABRICA_OFFLINE === "1" && process.env.FABRICA_CONTROLE_RECIBO === "1" &&
          (saida as { id?: string })?.id === "recuperada") {
        // Simula uma resposta que cita o primeiro candidato, preservando o retorno da ferramenta.
        const parecer = saida as Parecer;
        return JSON.stringify({ ...parecer, recibos: { ...parecer.recibos,
          "AC-1": "evidencias/checagem-4-AC-1.json" } });
      }
      return JSON.stringify(saida);
    }
    const texto = lastUserMessage?.trim() ?? "";
    const busca = /^buscar (.{1,300})$/i.exec(texto);
    if (busca) return { toolCalls: [{ name: "buscar_contexto", input: { consulta: busca[1] } }] };
    const pedido = /^consultar ([a-z0-9]+(?:-[a-z0-9]+)*)(?: pstack ([a-z]+))?$/i.exec(texto);
    if (!pedido || pedido[1].length > 64) return "Use consultar <id> ou buscar <assunto>.";
    const situacao = situacoes.safeParse(pedido[2]?.toLowerCase());
    return { toolCalls: [{ name: "analisar_entrega", input: { id: pedido[1].toLowerCase(),
      ...(situacao.success ? { situacao: situacao.data } : {}) } }] };
  });
}
