import { mkdtempSync, rmSync, mkdirSync, readdirSync, readFileSync, statSync } from "node:fs";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { servidor } from "../tests/servidor.ts";

const modo = process.argv.includes("--contraprova") ? "contraprova" : "avaliacao";
rmSync(join(".eve", modo + ".json"), { force: true });
const temporario = mkdtempSync(join(tmpdir(), "fabrica-eval-"));
const raiz = join(temporario, "dados");
const api = await servidor();
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
  !/^(OPENRAG_|OPENAI_|ANTHROPIC_|AI_GATEWAY_|VERCEL_|EVE_|FABRICA_)/i.test(k)));
Object.assign(env, api.env, { FABRICA_RAIZ: raiz, FABRICA_OFFLINE: "1",
  FABRICA_PYTHON: process.env.FABRICA_PYTHON || "python" });
function assinatura() {
  const hash = createHash("sha256");
  for (const path of readdirSync(raiz, { recursive: true }).sort()) {
    const arquivo = join(raiz, path);
    const info = statSync(arquivo, { bigint: true });
    hash.update(JSON.stringify([path, String(info.mtimeNs), String(info.size)]));
    if (info.isFile()) hash.update(readFileSync(arquivo));
  }
  return hash.digest("hex");
}
if (modo === "contraprova") Object.assign(env, {
  FABRICA_CONTROLE_FECHADA: "1", FABRICA_CONTROLE_RECIBO: "1", FABRICA_CONTROLE_VEREDITO: "1",
});
try {
  mkdirSync(raiz);
  mkdirSync(".eve", { recursive: true });
  const xml = join(temporario, "resultado.xml");
  execFileSync(env.FABRICA_PYTHON, ["-B", "-X", "utf8", "scripts/cenarios.py", raiz, modo], { env, stdio: "inherit" });
  const antes = assinatura();
  const eve = spawn(process.execPath, ["node_modules/eve/bin/eve.js", "eval", "--strict",
    "--max-concurrency", "2", "--timeout", "60000", "--junit", xml],
    { env, stdio: "inherit", timeout: 300000 });
  const [codigo] = await once(eve, "close");
  if (assinatura() !== antes) throw new Error("Consulta alterou arquivos de uma demanda.");
  execFileSync(env.FABRICA_PYTHON, ["-B", "-X", "utf8", "scripts/conferir.py", xml, String(codigo), modo],
    { env, stdio: "inherit" });
} finally {
  api.http.close();
  rmSync(temporario, { recursive: true, force: true, maxRetries: 3 });
}
