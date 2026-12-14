import { readFile } from "node:fs/promises";
import { setTimeout as esperar } from "node:timers/promises";
import { z } from "zod";
import { buscar, requisitar } from "../agent/lib/openrag.ts";

const arquivo = "fabrica-aceite.txt";
const formulario = new FormData();
const texto = await readFile(new URL("../conhecimento/" + arquivo, import.meta.url), "utf8");
formulario.append("file", new Blob([texto], { type: "text/plain" }), arquivo);

async function indexar() {
  const dados = await requisitar("/v1/documents/ingest", { method: "POST", body: formulario }, 30000);
  const { task_id } = z.object({ task_id: z.string().regex(/^[\w-]+$/) }).parse(dados);
  const prazo = Date.now() + 150000;
  do {
    const tarefa = await requisitar("/v1/tasks/" + task_id + "/enhanced", { method: "GET" });
    const { files } = z.object({ files: z.record(z.string(), z.object({ status: z.string() })).nullish() }).parse(tarefa);
    if (Object.values(files || {}).some(f => f.status === "failed")) break;
    const { fontes } = await buscar("FAB-ACEITE-01 Validade das evidências do candidato");
    if (fontes.some(f => f.arquivo === arquivo && f.trecho.includes("FAB-ACEITE-01"))) {
      console.log("Busca confirmada em " + arquivo);
      return;
    }
    await esperar(3000);
  } while (Date.now() < prazo);
  throw new Error();
}

indexar().catch(() => {
  console.error("Não foi possível confirmar a indexação. Confira a configuração e a tarefa no OpenRAG.");
  process.exitCode = 1;
});
