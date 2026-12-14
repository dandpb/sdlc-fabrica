import { mkdtempSync, rmSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { servidor } from "../tests/servidor.ts";

const modo = process.argv.includes("--contraprova") ? "contraprova" : "avaliacao";
const raiz = mkdtempSync(join(tmpdir(), "fabrica-eval-"));
const api = await servidor();
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
  !/^(OPENRAG_|OPENAI_|ANTHROPIC_|AI_GATEWAY_|VERCEL_|EVE_|FABRICA_)/i.test(k)));
Object.assign(env, api.env, { FABRICA_RAIZ: raiz, FABRICA_OFFLINE: "1",
  FABRICA_PYTHON: process.env.FABRICA_PYTHON || "python" });
try {
  mkdirSync(".eve", { recursive: true });
  const xml = join(raiz, "resultado.xml");
  execFileSync(env.FABRICA_PYTHON, ["-B", "-X", "utf8", "scripts/cenarios.py", raiz, modo], { env, stdio: "inherit" });
  const eve = spawn(process.execPath, ["node_modules/eve/bin/eve.js", "eval", "--strict",
    "--max-concurrency", "2", "--timeout", "60000", "--junit", xml],
    { env, stdio: "inherit", timeout: 300000 });
  const [codigo] = await once(eve, "close");
  execFileSync(env.FABRICA_PYTHON, ["-B", "-X", "utf8", "scripts/conferir.py", xml, String(codigo), modo],
    { env, stdio: "inherit" });
} finally {
  api.http.close();
  rmSync(raiz, { recursive: true, force: true, maxRetries: 3 });
}
