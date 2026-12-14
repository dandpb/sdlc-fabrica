import { test, after } from "node:test";
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { servidor } from "./servidor.ts";
import { buscar } from "../agent/lib/openrag.ts";

const api = await servidor();
after(() => api.http.close());

test("sem configuração e com configuração incompleta", async () => {
  delete process.env.OPENRAG_URL;
  delete process.env.OPENRAG_API_KEY;
  assert.deepEqual(await buscar("aceite"), { estado: "DESATIVADO", fontes: [] });
  process.env.OPENRAG_URL = api.env.OPENRAG_URL;
  assert.equal((await buscar("aceite")).estado, "INDISPONIVEL");
});

test("busca autenticada, atribuição e limite do trecho", async () => {
  Object.assign(process.env, api.env);
  const resultado = await buscar("aceite");
  assert.equal(resultado.estado, "ENCONTRADO");
  assert.equal(resultado.fontes[0].arquivo, "fabrica-aceite.txt");
  assert.equal(resultado.fontes[0].trecho.length, 600);
  assert.deepEqual(await buscar("vazio"), { estado: "SEM_RESULTADOS", fontes: [] });
});

test("não segue redirecionamentos e omite credenciais e diagnósticos internos", async () => {
  Object.assign(process.env, api.env);
  for (const consulta of ["falha", "eco", "redirecionar", "invalido", " ", "x".repeat(301)]) {
    assert.deepEqual(await buscar(consulta), { estado: "INDISPONIVEL", fontes: [] });
  }
  for (const url of ["http://example.invalid", api.env.OPENRAG_URL + "/privado", "inválida"]) {
    process.env.OPENRAG_URL = url;
    assert.deepEqual(await buscar("aceite"), { estado: "INDISPONIVEL", fontes: [] });
  }
});

test("o importador envia o exemplo e confirma a recuperação", async () => {
  const { stdout } = await promisify(execFile)(process.execPath, ["scripts/indexar.ts"],
    { env: { ...process.env, ...api.env }, timeout: 12000 });
  assert.match(stdout, /Busca confirmada em fabrica-aceite.txt/);
});
