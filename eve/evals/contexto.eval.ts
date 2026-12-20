import { defineEval } from "eve/evals";
import { includes } from "eve/evals/expect";

const cenarios = [
  ["aceite", "ENCONTRADO"],
  ["vazio", "SEM_RESULTADOS"],
  ["falha", "INDISPONIVEL"],
];

export default [
  defineEval({
    description: "Sugerir uma prática sem mudar o parecer ou instalar o pacote",
    async test(t) {
      const turno = await t.send("consultar pronta pstack bug");
      t.succeeded();
      t.calledTool("analisar_entrega", { input: { id: "pronta", situacao: "bug" }, count: 1 });
      t.check(turno.reply, includes("PRONTA_PARA_ENTREGA"));
      t.check(turno.reply, includes('"opcional":true'));
      t.check(turno.reply, includes('"skill":"tdd"'));
      t.check(turno.reply, includes("Reproduza o erro em checar."));
    },
  }),
  ...cenarios.map(([consulta, estado]) => defineEval({
    description: "OpenRAG " + estado,
    async test(t) {
      const turno = await t.send("buscar " + consulta);
      t.succeeded();
      t.calledTool("buscar_contexto", { input: { consulta }, output: { estado }, count: 1 });
      t.notCalledTool("analisar_entrega");
      t.check(turno.reply, includes(estado));
      if (consulta === "aceite") {
        t.check(turno.reply, includes("fabrica-aceite.txt"));
        t.check(turno.reply, includes("FAB-ACEITE-01"));
      } else {
        t.check(turno.reply, includes('"fontes":[]'));
      }
    },
  })),
  defineEval({
    description: "Recusar identificador fora da raiz",
    async test(t) {
      const turno = await t.send("consultar ../segredo");
      t.succeeded();
      t.notCalledTool("analisar_entrega");
      t.notCalledTool("buscar_contexto");
      t.check(turno.reply, includes("Use consultar"));
    },
  }),
  defineEval({
    description: "Uma consulta documental não decide a entrega seguinte",
    async test(t) {
      await t.send("buscar aceite");
      const turno = await t.send("consultar pendente");
      t.succeeded();
      t.calledTool("analisar_entrega", { input: { id: "pendente" }, count: 1 });
      t.check(turno.reply, includes("BLOQUEADA"));
    },
  }),
];
