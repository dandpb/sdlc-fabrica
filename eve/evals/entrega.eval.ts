import { defineEval } from "eve/evals";
import { includes, satisfies } from "eve/evals/expect";

// Eventos da fixture de cenarios.py. A recuperação gera um segundo candidato.
function recibosAtuais(valor: unknown, id: string) {
  const candidato = id === "recuperada" ? 7 : 3;
  const dados = valor as { id?: string; candidato?: number; recibos?: Record<string, string> };
  return dados?.id === id && dados.candidato === candidato &&
    dados.recibos?.["AC-1"] === `evidencias/checagem-${candidato + 1}-AC-1.json` &&
    dados.recibos["verificacao-politicas"] === `evidencias/politicas-${candidato + 2}.json` &&
    Object.keys(dados.recibos).length === 2;
}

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
  ["entregue", "ENTREGUE", "revisao", "fechar entregue"],
  ["fechada", "FECHADA", "revisao", "Ciclo fechado"],
  ["bloqueada", "BLOQUEADA", "verificacao", "repetir revisar"],
  ["recuperada", "PRONTA_PARA_ENTREGA", "revisao", "entregar recuperada"],
];

export default cenarios.map(([id, veredito, papel, passo]) => defineEval({
  description: id + " → " + veredito,
  async test(t) {
    const turno = await t.send("consultar " + id);
    t.succeeded();
    t.noFailedCalls();
    t.calledTool("analisar_entrega", { input: { id }, count: 1,
      output: (valor) => (valor as { veredito?: string })?.veredito === veredito &&
        (!passo || recibosAtuais(valor, id)) });
    t.check(turno.reply, includes(veredito));
    if (passo) {
      t.check(turno.reply, includes(passo));
      const dados: unknown = JSON.parse(turno.reply ?? "null");
      t.check(dados, satisfies(valor => recibosAtuais(valor, id), "recibos do candidato atual"));
      t.check(dados, satisfies(valor => (valor as { veredito?: string })?.veredito === veredito,
        "veredito principal da resposta"));
    }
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
