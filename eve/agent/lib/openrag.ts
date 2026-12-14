import { z } from "zod";

export const consultaValida = z.string().trim().min(1).max(300);
const resposta = z.object({ results: z.array(z.object({
  filename: z.string().trim().min(1), text: z.string().trim().min(1),
})) });

export async function requisitar(rota: string, opcoes: RequestInit, timeout = 8000) {
  const base = new URL(process.env.OPENRAG_URL || "");
  const chave = process.env.OPENRAG_API_KEY?.trim();
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(base.hostname);
  if (!chave || base.username || base.password || base.search || base.hash || base.pathname !== "/" ||
      !(base.protocol === "https:" || (local && base.protocol === "http:"))) {
    throw new Error("Configuração OpenRAG inválida.");
  }
  const headers = new Headers(opcoes.headers);
  headers.set("X-API-Key", chave);
  const r = await fetch(base.origin + rota, {
    ...opcoes, headers, redirect: "error", signal: AbortSignal.timeout(timeout),
  });
  if (!r.ok) throw new Error("OpenRAG HTTP " + r.status);
  const dados: unknown = await r.json();
  if (JSON.stringify(dados).includes(chave)) throw new Error("Resposta OpenRAG recusada.");
  return dados;
}

export async function buscar(consulta: string) {
  if (!process.env.OPENRAG_URL && !process.env.OPENRAG_API_KEY)
    return { estado: "DESATIVADO", fontes: [] };
  try {
    const dados = await requisitar("/v1/search", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: consultaValida.parse(consulta), limit: 3 }),
    });
    const fontes = resposta.parse(dados).results.slice(0, 3).map(item => ({
      arquivo: item.filename.split(/[\\/]/).pop()!.slice(0, 150),
      trecho: item.text.slice(0, 600),
    }));
    return { estado: fontes.length ? "ENCONTRADO" : "SEM_RESULTADOS", fontes };
  } catch {
    return { estado: "INDISPONIVEL", fontes: [] };
  }
}
