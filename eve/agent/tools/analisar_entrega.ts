import { defineWorkflowTool } from "eve/tools";
import { consultar, identificador, situacoes } from "../lib/fabrica.ts";
import { z } from "zod";

async function lerEntrega(id: string, situacao?: z.infer<typeof situacoes>) {
  "use step";
  return consultar(id, situacao);
}

export default defineWorkflowTool({
  description: "Consulta a CLI da fábrica e solicita orientação ao especialista da fase, sem alterar a entrega.",
  inputSchema: z.object({ id: identificador, pedido: z.string().max(1500).optional(), situacao: situacoes.optional() }),
  async execute({ id, pedido, situacao }, ctx) {
    "use workflow";
    const parecer = await lerEntrega(id, situacao);
    if (!parecer.especialista) return parecer;
    const especialista = ctx.agent(parecer.especialista);
    const tarefa = "Analise os seguintes dados da CLI.\n" + JSON.stringify({ parecer, pedido }) + "\n";
    const resposta = await especialista.send(tarefa, { signal: ctx.abortSignal });
    const resultado = await resposta.result();
    return { ...parecer, orientacao: resultado.status === "completed" ? resultado.reply : "Especialista indisponível." };
  },
});
