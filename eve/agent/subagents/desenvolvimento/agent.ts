import { defineAgent } from "eve";
import { modelo } from "../../lib/modelo.ts";

export default defineAgent({
  description: "Planeja as mudanças e os testes para o candidato.",
  model: modelo("desenvolvimento"),
  defaultTools: false,
  tool: false,
});
