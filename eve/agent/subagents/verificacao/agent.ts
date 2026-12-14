import { defineAgent } from "eve";
import { modelo } from "../../lib/modelo.ts";

export default defineAgent({
  description: "Diagnostica bloqueios e evidências ausentes ou inválidas.",
  model: modelo("verificacao"),
  defaultTools: false,
  tool: false,
});
