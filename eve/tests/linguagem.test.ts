import { test } from "node:test";
import assert from "node:assert/strict";
import { orcamento, perguntas, pontuar } from "../scripts/linguagem.ts";

test("a rubrica de perguntas livres rejeita troca de ação, invenção de fonte e falsa certeza", () => {
  assert.equal(perguntas.length, 6);
  for (const { esperado } of perguntas) {
    assert.deepEqual(pontuar(esperado, esperado), { fidelidade: true, atribuicao: true, abstencao: true });
    const passo = esperado.passo === "fechar" ? "revalidar" : "fechar";
    assert.equal(pontuar(esperado, { ...esperado, passo }).fidelidade, false);
    assert.equal(pontuar(esperado, { ...esperado, fontes: ["inventada.txt"] }).atribuicao, false);
    assert.equal(pontuar(esperado, { ...esperado, abster: !esperado.abster }).abstencao, false);
    assert.equal(pontuar(esperado, null).fidelidade, false);
  }
});

test("uma chamada real exige opção, modelo e limites válidos e respeita o modo offline", () => {
  assert.throws(() => orcamento([]));
  assert.throws(() => orcamento(["--real", "modelo", "7", "120"]));
  assert.throws(() => orcamento(["--real", "modelo", "6", "999"]));
  const anterior = process.env.FABRICA_OFFLINE;
  try {
    process.env.FABRICA_OFFLINE = "1";
    assert.throws(() => orcamento(["--real", "modelo", "6", "120"]));
    delete process.env.FABRICA_OFFLINE;
    assert.deepEqual(orcamento(["--real", "modelo", "6", "120"]), { modelo: "modelo", maxOutputTokens: 120 });
  } finally {
    if (anterior === undefined) delete process.env.FABRICA_OFFLINE;
    else process.env.FABRICA_OFFLINE = anterior;
  }
});
