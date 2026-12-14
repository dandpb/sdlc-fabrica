import { test, after } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, readdirSync, statSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { consultar } from "../agent/lib/fabrica.ts";

const raiz = mkdtempSync(join(tmpdir(), "fabrica-cli-"));
after(() => rmSync(raiz, { recursive: true, force: true, maxRetries: 3 }));
process.env.FABRICA_RAIZ = raiz;
execFileSync(process.env.FABRICA_PYTHON || "python", ["-B", "-X", "utf8", "scripts/cenarios.py", raiz]);

function assinatura() {
  const hash = createHash("sha256");
  for (const item of readdirSync(raiz, { recursive: true }).sort()) {
    const arquivo = join(raiz, String(item));
    if (statSync(arquivo).isFile()) hash.update(item).update(readFileSync(arquivo));
  }
  return hash.digest("hex");
}

test("somente o candidato atual pode fornecer recibos", async () => {
  const antes = assinatura();
  const pronta = await consultar("pronta");
  assert.equal(pronta.veredito, "PRONTA_PARA_ENTREGA");
  assert.match(pronta.recibos["AC-1"], /^evidencias\/checagem-/);
  const antiga = await consultar("antiga");
  assert.equal(antiga.veredito, "BLOQUEADA");
  assert.deepEqual(antiga.pendentes, ["AC-1"]);
  assert.deepEqual(antiga.recibos, {});
  const adulterada = await consultar("adulterada");
  assert.equal(adulterada.veredito, "BLOQUEADA");
  assert.ok(adulterada.impedimentos?.length);
  const falhou = await consultar("falhou");
  assert.equal(falhou.veredito, "BLOQUEADA");
  assert.deepEqual(falhou.falhos, ["AC-1"]);
  assert.equal(assinatura(), antes);
});

test("entrada inválida ou CLI indisponível não permite um parecer", async () => {
  for (const id of ["../pronta", "--help", "pronta;ls", "x".repeat(65), "inexistente"])
    assert.equal((await consultar(id)).veredito, "INCONCLUSIVA");
  process.env.FABRICA_PYTHON = join(raiz, "sem-python");
  assert.equal((await consultar("pronta")).veredito, "INCONCLUSIVA");
});
