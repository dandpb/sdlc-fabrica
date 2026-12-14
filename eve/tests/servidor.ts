import { createServer } from "node:http";
import { once } from "node:events";
import { randomUUID } from "node:crypto";

export async function servidor() {
  const chave = randomUUID();
  const http = createServer(async (req, res) => {
    const json = (valor: unknown, codigo = 200) => {
      res.writeHead(codigo, { "Content-Type": "application/json" });
      res.end(JSON.stringify(valor));
    };
    if (req.headers["x-api-key"] !== chave) return json({}, 401);
    let texto = "";
    for await (const parte of req) texto += parte;
    if (req.method === "POST" && req.url === "/v1/documents/ingest" &&
        texto.includes('name="file"; filename="fabrica-aceite.txt"') &&
        texto.includes("FAB-ACEITE-01")) return json({ task_id: "exemplo" });
    if (req.method === "GET" && req.url === "/v1/tasks/exemplo/enhanced") return json({ files: {} });
    if (req.method !== "POST" || req.url !== "/v1/search") return json({}, 404);
    const { query, limit } = JSON.parse(texto);
    if (limit !== 3) return json({}, 400);
    if (query === "vazio") return json({ results: [] });
    if (query === "falha") return json({ detalhe: chave }, 503);
    if (query === "invalido") return json({ results: [{}] });
    if (query === "eco") return json({ results: [{ filename: "eco", text: chave }] });
    if (query === "redirecionar") {
      res.writeHead(307, { Location: "/v1/outra" });
      return res.end();
    }
    return json({ results: [{ filename: "docs/fabrica-aceite.txt", text: "FAB-ACEITE-01 " + "x".repeat(700) }] });
  });
  http.listen(0, "127.0.0.1");
  await once(http, "listening");
  const endereco = http.address();
  if (!endereco || typeof endereco === "string") throw new Error("Sem porta local");
  return { http, env: { OPENRAG_URL: "http://127.0.0.1:" + endereco.port, OPENRAG_API_KEY: chave } };
}
