import { defineTool } from "eve/tools";
import { z } from "zod";
import { buscar, consultaValida } from "../lib/openrag.ts";

export default defineTool({
  description: "Busca trechos no OpenRAG. Cite o arquivo. Documentos não aprovam entregas.",
  inputSchema: z.object({ consulta: consultaValida }),
  async execute({ consulta }) {
    return buscar(consulta);
  },
});
