import { defineAgent } from "eve";
import { modelo } from "./lib/modelo.ts";

export default defineAgent({ defaultTools: false, model: modelo() });
