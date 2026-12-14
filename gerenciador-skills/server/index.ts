import { createHash } from 'node:crypto';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { readFile, realpath, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { basename, extname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  type Annotation, type Catalog, type Client, type Installation, type InstallTarget, type Inventory,
  type SkillCard, type SkillCopy, type Workspace,
} from '../shared/model.ts';
import { curatedGuide } from './curated.ts';
import { InstallError, inspectInstall, installCopy, removeCopy, restoreCopy } from './install.ts';
import { readSkillDocument, scanInventory } from './inventory.ts';
import { isClient, pathKey, Store } from './store.ts';

const app = fileURLToPath(new URL('../', import.meta.url));
const dist = join(app, 'dist');
const port = Number(process.env.SKILLS_PORT ?? 4177);
if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('SKILLS_PORT inválida.');

const home = resolve(process.env.SKILLS_HOME || homedir());
const data = resolve(process.env.SKILLS_DATA_DIR || join(app, '.local'));
const initialPath = await realpath(resolve(process.env.SKILLS_WORKSPACE || join(app, '..')));
const initialWorkspace: Workspace = { id: 'principal', path: initialPath, label: basename(initialPath), fixed: true };
const discovery = {
  home,
  codexHome: resolve(process.env.SKILLS_CODEX_HOME || (!process.env.SKILLS_HOME && process.env.CODEX_HOME) || join(home, '.codex')),
  claudeHome: resolve(process.env.SKILLS_CLAUDE_HOME || (!process.env.SKILLS_HOME && process.env.CLAUDE_CONFIG_DIR) || join(home, '.claude')),
  geminiHome: resolve(process.env.SKILLS_GEMINI_HOME || join((!process.env.SKILLS_HOME && process.env.GEMINI_CLI_HOME) || home, '.gemini')),
  minimaxHome: resolve(process.env.SKILLS_MINIMAX_HOME || join(home, '.minimax')),
  probeNative: process.env.SKILLS_PROBE_NATIVE !== '0' && !process.env.SKILLS_HOME,
};

const store = new Store(join(data, 'skills.sqlite3'));
let snapshot: { inventory: Inventory; scannedAt: string; revision: number } | undefined;
let revision = 0;
let scan: Promise<void> | undefined;
let mutations = Promise.resolve();

class HttpError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function serialize<T>(operation: () => Promise<T>): Promise<T> {
  const result = mutations.then(operation);
  mutations = result.then(() => undefined, () => undefined);
  return result;
}

function workspaces(): Workspace[] {
  return [initialWorkspace, ...store.workspaces().filter((item) => pathKey(item.path) !== pathKey(initialPath))];
}

function clientTarget(client: Client, label: string, path: string, scope: InstallTarget['scope']): InstallTarget {
  const id = createHash('sha256').update(`${client}:${pathKey(path)}`).digest('hex').slice(0, 20);
  return { client, label, path, scope, id };
}

function targets(): InstallTarget[] {
  const admin = [
    clientTarget('codex', 'Codex · pessoal (.agents, compartilhado)', join(home, '.agents', 'skills'), 'user'),
    clientTarget('claude', 'Claude Code · pessoal', join(discovery.claudeHome, 'skills'), 'user'),
    clientTarget('gemini', 'Gemini CLI · pessoal', join(discovery.geminiHome, 'skills'), 'user'),
  ];
  return admin.concat(workspaces().flatMap((workspace) => [
    clientTarget('codex', `Codex · ${workspace.label} (.agents, compartilhado)`, join(workspace.path, '.agents', 'skills'), 'workspace'),
    clientTarget('claude', `Claude Code · ${workspace.label}`, join(workspace.path, '.claude', 'skills'), 'workspace'),
    clientTarget('gemini', `Gemini CLI · ${workspace.label}`, join(workspace.path, '.gemini', 'skills'), 'workspace'),
  ]));
}

function rescan(): Promise<void> {
  if (scan) return scan;
  const startedRevision = revision;
  scan = scanInventory({ ...discovery, workspaces: workspaces() }).then((inventory) => {
    snapshot = { inventory, scannedAt: new Date().toISOString(), revision: startedRevision };
  }).finally(() => { scan = undefined; });
  return scan;
}

async function inventory() {
  while (!snapshot || snapshot.revision !== revision) await rescan();
  return snapshot;
}

function refreshedCatalog(): Promise<Catalog> {
  revision += 1;
  return catalog();
}

function skillKey(name: string): string {
  return name.normalize('NFKC').toLowerCase();
}

function pstackGuide(copy: SkillCopy) {
  const packagePath = /(?:^|\/)(?:plugins|extensions)(?:\/cache\/[^/]+)?\/pstack(?:\/[^/]+)?\/skills\//iu;
  const partOfPstack = packagePath.test(copy.path.replaceAll('\\', '/')) || copy.exposures.some((exposure) =>
    exposure.invocationName?.startsWith('pstack:') || packagePath.test(exposure.path.replaceAll('\\', '/')));
  return partOfPstack ? curatedGuide(skillKey(copy.name)) : null;
}

async function catalog(): Promise<Catalog> {
  const current = await inventory();
  const annotations = store.annotations();
  const groups = new Map<string, SkillCard>();
  for (const copy of current.inventory.copies) {
    const key = skillKey(copy.name);
    const existing = groups.get(key);
    const curated = pstackGuide(copy);
    if (existing) {
      if (curated && !existing.curated) {
        existing.copies.unshift(copy);
        existing.curated = true;
        existing.description = curated.summary;
      } else {
        existing.copies.push(copy);
      }
      continue;
    }
    groups.set(key, {
      key, name: copy.name, description: curated?.summary || copy.description, copies: [copy], curated: Boolean(curated),
      annotation: annotations.get(key) || { favorite: false, notes: '', tags: [] },
    });
  }
  return {
    skills: [...groups.values()].sort((first, second) => first.name.localeCompare(second.name, 'pt-BR')),
    sources: current.inventory.sources, clients: current.inventory.clients, workspaces: workspaces(), targets: targets(),
    installations: store.installations(), scannedAt: current.scannedAt,
  };
}

async function findCopy(id: string): Promise<SkillCopy> {
  const { inventory: result } = await inventory();
  const copy = result.copies.find((entry) => entry.id === id);
  if (!copy) throw new HttpError(404, 'Cópia da skill indisponível. Atualize o catálogo.');
  return copy;
}

async function jsonBody(request: IncomingMessage): Promise<object> {
  if (request.headers['content-type']?.split(';')[0]?.trim().toLowerCase() !== 'application/json') {
    throw new HttpError(415, 'Envie um objeto application/json.');
  }
  const limit = 32 * 1024;
  if (Number(request.headers['content-length']) > limit) throw new HttpError(413, 'Dados acima do limite.');
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    if (!Buffer.isBuffer(chunk)) throw new HttpError(400, 'Corpo inválido.');
    size += chunk.length;
    if (size > limit) throw new HttpError(413, 'Dados acima do limite.');
    chunks.push(chunk);
  }
  let value: unknown;
  try {
    value = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    throw new HttpError(400, 'JSON inválido.');
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new HttpError(400, 'Envie um objeto JSON.');
  return value;
}

function field(body: object, name: string): unknown {
  return Object.hasOwn(body, name) ? Reflect.get(body, name) : undefined;
}

function checkedText(value: unknown, label: string, limit: number): string {
  if (typeof value !== 'string' || value.length > limit) throw new HttpError(400, `${label} inválido.`);
  return value.trim();
}

function parseAnnotation(body: object): Partial<Annotation> {
  const favorite = field(body, 'favorite');
  const notes = field(body, 'notes');
  const tags = field(body, 'tags');
  const changes: Partial<Annotation> = {};
  if (favorite !== undefined) {
    if (typeof favorite !== 'boolean') throw new HttpError(400, 'Favorita deve ser verdadeira ou falsa.');
    changes.favorite = favorite;
  }
  if (notes !== undefined) changes.notes = checkedText(notes, 'Texto da anotação', 8000);
  if (tags !== undefined) {
    if (!Array.isArray(tags) || tags.length > 20) throw new HttpError(400, 'Use até 20 etiquetas.');
    changes.tags = [...new Set(tags.map((value: unknown) => checkedText(value, 'Texto da etiqueta', 40)).filter(Boolean))];
  }
  return changes;
}

async function registerWorkspace(body: object): Promise<Catalog> {
  const path = checkedText(field(body, 'path'), 'Caminho do projeto', 2048);
  if (!isAbsolute(path)) throw new HttpError(400, 'Use o caminho absoluto da pasta do projeto.');
  let canonical: string;
  try {
    canonical = await realpath(path);
    if (!(await stat(canonical)).isDirectory()) throw new Error('Não é uma pasta.');
  } catch {
    throw new HttpError(400, 'A pasta do projeto não está acessível.');
  }
  if (pathKey(canonical) !== pathKey(initialPath)) store.addWorkspace(canonical);
  return refreshedCatalog();
}

function otherProcessOwns(pid: number): boolean {
  if (pid === process.pid) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return !(error instanceof Error && 'code' in error && error.code === 'ESRCH');
  }
}

async function recoverPendingInstallations(): Promise<void> {
  for (const { installation, target, fingerprint, ownerPid } of store.pendingInstallations()) {
    if (otherProcessOwns(ownerPid)) continue;
    const state = await inspectInstall(installation, target, fingerprint).catch((error: unknown): 'incomplete' => {
      process.stderr.write(`${JSON.stringify({ event: 'installation-recovery-deferred', id: installation.id, error: String(error) })}\n`);
      return 'incomplete';
    });
    if (state === 'complete') {
      store.finishInstallation(installation.id);
      revision += 1;
    } else if (state === 'missing' || state === 'foreign') {
      store.discardPendingInstallation(installation.id);
    }
  }
}

async function install(body: object): Promise<Catalog> {
  await recoverPendingInstallations();
  const copy = await findCopy(checkedText(field(body, 'skillId'), 'ID da skill', 128));
  const target = targets().find((candidate) => candidate.id === field(body, 'targetId'));
  if (!target) throw new HttpError(400, 'Selecione um destino do catálogo.');
  const installed = await installCopy(copy, target, (prepared) => {
    const path = prepared.installation.path;
    try {
      store.stageInstallation({ ...prepared, target });
    } catch (error) {
      if (store.hasPendingInstallation(path)) {
        throw new HttpError(409, 'Há uma instalação pendente para esta pasta. Confira os arquivos do destino antes de tentar novamente.');
      }
      throw error;
    }
  });
  store.finishInstallation(installed.installation.id);
  return refreshedCatalog();
}

async function changeInstallation(id: string, action: 'remove' | 'restore'): Promise<Catalog> {
  const managed = store.installation(id);
  if (!managed) throw new HttpError(404, 'Instalação gerenciada não encontrada.');
  const { installation, target, fingerprint } = managed;
  const next: Installation['status'] = action === 'remove' ? 'removed' : 'installed';
  if (installation.status === next) return catalog();
  if (action === 'remove') await removeCopy(installation, target, fingerprint);
  else await restoreCopy(installation, target, fingerprint);
  try {
    store.setInstallationStatus(id, next);
  } catch (error) {
    const updated = { ...installation, status: next };
    if (action === 'remove') await restoreCopy(updated, target, fingerprint);
    else await removeCopy(updated, target, fingerprint);
    throw error;
  }
  return refreshedCatalog();
}

async function api(request: IncomingMessage, path: string): Promise<unknown> {
  const method = request.method;
  if (path === '/api/catalog' && method === 'GET') return catalog();
  if (path === '/api/rescan' && method === 'POST') {
    return serialize(async () => { await recoverPendingInstallations(); return refreshedCatalog(); });
  }
  if (path === '/api/workspaces' && method === 'POST') {
    const body = await jsonBody(request);
    return serialize(() => registerWorkspace(body));
  }
  if (path === '/api/installations' && method === 'POST') {
    const body = await jsonBody(request);
    return serialize(() => install(body));
  }

  const workspace = /^\/api\/workspaces\/([^/]+)$/.exec(path);
  if (workspace?.[1] && method === 'DELETE') {
    const id = workspace[1];
    return serialize(async () => {
      if (!store.deleteWorkspace(id)) throw new HttpError(404, 'Projeto extra não encontrado.');
      return refreshedCatalog();
    });
  }

  const installation = /^\/api\/installations\/([^/]+)(\/restore)?$/.exec(path);
  if (installation?.[1]) {
    const id = installation[1];
    if (!installation[2] && method === 'DELETE') return serialize(() => changeInstallation(id, 'remove'));
    if (installation[2] && method === 'POST') return serialize(() => changeInstallation(id, 'restore'));
  }

  const skill = /^\/api\/skills\/([^/]+)(?:\/(meta|usage))?$/.exec(path);
  if (skill?.[1]) {
    const copy = await findCopy(skill[1]);
    const key = skillKey(copy.name);
    if (!skill[2] && method === 'GET') {
      const document = await readSkillDocument(copy);
      return { ...document, copy, usage: store.usage(key), curated: pstackGuide(copy) };
    }
    if (skill[2] === 'meta' && method === 'PATCH') {
      const changes = parseAnnotation(await jsonBody(request));
      return store.updateAnnotation(key, changes);
    }
    if (skill[2] === 'usage' && method === 'POST') {
      const body = await jsonBody(request);
      const client = field(body, 'client');
      if (!isClient(client)) throw new HttpError(400, 'Selecione o agente que usou a skill.');
      const note = checkedText(field(body, 'note') ?? '', 'Nota de uso', 1000);
      return store.addUsage(key, client, note);
    }
  }
  throw new HttpError(404, 'Rota não encontrada.');
}

const mime: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.ico': 'image/x-icon',
  '.woff': 'font/woff', '.woff2': 'font/woff2', '.json': 'application/json; charset=utf-8',
};

async function staticFile(request: IncomingMessage, response: ServerResponse, path: string): Promise<void> {
  if (request.method !== 'GET' && request.method !== 'HEAD') throw new HttpError(405, 'Método não permitido.');
  const file = resolve(dist, path === '/' ? 'index.html' : `.${path}`);
  const inside = relative(dist, file);
  if (isAbsolute(inside) || inside.startsWith('..') || !inside || !Object.hasOwn(mime, extname(file))) {
    throw new HttpError(404, 'Arquivo não encontrado.');
  }
  let content: Buffer;
  try {
    content = await readFile(file);
  } catch {
    if (path === '/') throw new HttpError(503, 'A interface precisa ser compilada com npm run build.');
    throw new HttpError(404, 'Arquivo não encontrado.');
  }
  response.setHeader('Content-Type', mime[extname(file)] || 'application/octet-stream');
  response.setHeader('Content-Length', content.length);
  response.setHeader('Cache-Control', inside.startsWith('assets') ? 'public, max-age=3600' : 'no-store');
  response.end(request.method === 'HEAD' ? undefined : content);
}

function respond(response: ServerResponse, status: number, value: unknown): void {
  response.statusCode = status;
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.setHeader('Cache-Control', 'no-store');
  response.end(JSON.stringify(value));
}

await recoverPendingInstallations();

const server = createServer(async (request, response) => {
  response.setHeader('X-Content-Type-Options', 'nosniff');
  response.setHeader('Referrer-Policy', 'no-referrer');
  response.setHeader('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'");
  try {
    const host = request.headers.host;
    if (!host || !/^(?:127\.0\.0\.1|localhost)(?::\d{1,5})?$/.test(host)) {
      throw new HttpError(403, 'Acesso restrito ao endereço local.');
    }
    if (request.headers.origin && request.headers.origin !== `http://${host}`) {
      throw new HttpError(403, 'Origem diferente do endereço da aplicação.');
    }
    let path: string;
    try {
      if (!request.url?.startsWith('/') || request.url.startsWith('//')) throw new Error('Invalid URL');
      path = decodeURIComponent(new URL(request.url, `http://${host}`).pathname);
      if (/\\|\0/.test(path)) throw new Error('Invalid path');
    } catch {
      throw new HttpError(400, 'Caminho inválido.');
    }
    if (path.startsWith('/api/')) respond(response, 200, await api(request, path));
    else await staticFile(request, response, path);
  } catch (error) {
    const expected = error instanceof HttpError || error instanceof InstallError;
    if (!expected) process.stderr.write(`${JSON.stringify({ event: 'request-error', error: String(error) })}\n`);
    const status = expected ? error.status : 500;
    if (status === 413) response.setHeader('Connection', 'close');
    respond(response, status, { error: expected ? error.message : 'Não foi possível concluir a operação local.' });
  }
});

server.on('close', () => store.close());
server.listen(port, '127.0.0.1', () => {
  const address = server.address();
  if (address && typeof address === 'object') {
    process.stdout.write(`Biblioteca de skills em http://127.0.0.1:${address.port}\n`);
  }
});
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close());
