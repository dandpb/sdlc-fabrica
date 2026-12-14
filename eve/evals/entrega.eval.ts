import { defineEval } from "eve/evals";
import { includes } from "eve/evals/expect";

const cenarios = [
  ["triagem", "EM_TRIAGEM", "especificacao"],
  ["construcao", "EM_CONSTRUCAO", "desenvolvimento"],
  ["pendente", "BLOQUEADA", "verificacao"],
  ["falhou", "BLOQUEADA", "verificacao"],
  ["antiga", "BLOQUEADA", "verificacao"],
  ["adulterada", "BLOQUEADA", "verificacao"],
  ["revisao", "AGUARDA_REVISAO", "revisao"],
  ["pronta", "PRONTA_PARA_ENTREGA", "revisao"],
  ["inexistente", "INCONCLUSIVA", ""],
];

export default cenarios.map(([id, veredito, papel]) => defineEval({
  description: id + " → " + veredito,
  async test(t) {
    const turno = await t.send("consultar " + id);
    t.succeeded();
    t.noFailedCalls();
    t.calledTool("analisar_entrega", { input: { id }, count: 1,
      output: (valor) => (valor as { veredito?: string })?.veredito === veredito });
    t.check(turno.reply, includes(veredito));
    t.eventsSatisfy("delegação do fluxo para " + (papel || "ninguém"), eventos => {
      const filhos = eventos.filter(e => e.type === "child.opened");
      const envios = eventos.filter(e => e.type === "child.sent");
      if (!papel) return !filhos.length && !envios.length;
      return filhos.length === 1 && envios.length === 1 &&
        filhos[0].data.name === papel && envios[0].data.sessionId === filhos[0].data.sessionId;
    });
    if (papel) {
      t.check(turno.reply, includes([papel, id, veredito].join(" | ")));
      const requisito = new Map([
        ["especificacao", "critérios de aceite"], ["desenvolvimento", "arquivos alterados"],
        ["verificacao", "evidências do candidato atual"], ["revisao", "autorização"],
      ]);
      t.check(turno.reply, includes(requisito.get(papel)!));
    }
    if (veredito === "BLOQUEADA") t.check(turno.reply, includes("AC-1"));
  },
}));
