import { defineAgent } from "eve";
import { modelo } from "../../lib/modelo.ts";

export default defineAgent({
  description: "Transforma uma demanda em critérios observáveis de aceite.",
  model: modelo("especificacao"),
  defaultTools: false,
  tool: false,
});
