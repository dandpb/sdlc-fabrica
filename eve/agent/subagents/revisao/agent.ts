import { defineAgent } from "eve";
import { modelo } from "../../lib/modelo.ts";

export default defineAgent({
  description: "Resume evidências e riscos para revisão humana.",
  model: modelo("revisao"),
  defaultTools: false,
  tool: false,
});
