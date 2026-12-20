import { ambienteIsolado } from './ambiente.ts';
import assert from 'node:assert/strict';
import { spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, readdir, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test, beforeEach, type TestContext } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';

const app = fileURLToPath(new URL('..', import.meta.url));

function object(value: unknown): Record<string, unknown> {
  assert.ok(typeof value === 'object' && value !== null && !Array.isArray(value));
  return Object.fromEntries(Object.entries(value));
}

function items(value: unknown): Record<string, unknown>[] {
  assert.ok(Array.isArray(value));
  return value.map(object);
}

function text(value: unknown): string {
  assert.ok(typeof value === 'string');
  return value;
}

function select(list: unknown, field: string, expected: string): Record<string, unknown> {
  const item = items(list).find(row => row[field] === expected);
  assert.ok(item, `Não encontrado ${field} = ${expected}`);
  return item;
}

function skill(catalog: Record<string, unknown>, name: string): Record<string, unknown> {
  return select(catalog.skills, 'name', name);
}

function firstCopy(catalog: Record<string, unknown>, name: string) {
  const [copy] = items(skill(catalog, name).copies);
  assert.ok(copy, `Nenhuma cópia encontrada para ${name}`);
  return copy;
}

function copyId(catalog: Record<string, unknown>, name: string): string {
  return text(firstCopy(catalog, name).id);
}

async function port(): Promise<number> {
  const reservation = createServer().listen(0, '127.0.0.1');
  await once(reservation, 'listening');
  const address = reservation.address();
  assert.ok(address && typeof address === 'object');
  await new Promise<void>((close, reject) => reservation.close(error => error ? reject(error) : close()));
  return address.port;
}

const manifests = {
  shared: 'poteto-mode',
  claude: 'sonda-claude',
  gemini: 'sonda-gemini',
  geminiInvocation: 'sonda-gemini-comando',
  codex: 'sonda-codex',
  minimax: 'sonda-minimax',
  install: 'copiar-playbook',
};

async function writeSkill(directory: string, name: string, description: string, body = '', folder = name, manifest = 'SKILL.md'): Promise<string> {
  const origin = join(directory, folder);
  await mkdir(origin, { recursive: true });
  await writeFile(join(origin, manifest), `---\nname: ${name}\ndescription: ${description}\n---\n\n# ${name}\n\n${body}`);
  return origin;
}

async function fixture() {
  const tempBase = await realpath(resolve(tmpdir()));
  const root = await mkdtemp(join(tempBase, 'biblioteca-e2e-'));
  const home = join(root, 'home');
  const workspace = join(root, 'projeto');
  const data = join(root, 'sqlite');
  const shared = await writeSkill(join(home, '.agents', 'skills'), manifests.shared, 'Descrição da cópia pessoal',
    'Orienta o diagnóstico local.\n\n## Exemplos\n\nVerifique as evidências do problema antes de corrigir.\n\n[Guia oficial](https://example.com/guia)\n');
  const subject = await writeSkill(join(workspace, '.agents', 'skills'), manifests.shared, 'Descrição da cópia do projeto');
  const hostCodex = await writeSkill(join(home, '.codex', 'skills'), manifests.codex, 'Origem Codex');
  const hostClaude = await writeSkill(join(home, '.claude', 'skills'), manifests.claude, 'Origem Claude', '', 'atalho-da-claude');
  const hostGemini = await writeSkill(join(home, '.gemini', 'skills'), manifests.gemini, 'Origem Gemini');
  await writeSkill(join(home, '.gemini', 'skills'), manifests.geminiInvocation, 'Permissão por projeto', '', 'pasta-gemini');
  const hostMiniMax = await writeSkill(join(home, '.minimax', 'skills'), manifests.minimax, 'Origem MiniMax');
  await writeSkill(join(home, '.codex', 'plugins', 'cache', 'catalogo-teste', 'pacote-teste', '1.0.0', 'skills'),
    'em-cache', 'Skill de um pacote armazenado em cache');
  await writeFile(join(home, '.gemini', 'settings.json'), JSON.stringify({ skills: { disabled: [manifests.gemini.toUpperCase()] } }));
  await mkdir(join(workspace, '.gemini'));
  await writeFile(join(workspace, '.gemini', 'settings.json'), JSON.stringify({ skills: { disabled: [manifests.geminiInvocation] } }));
  const sourcePackage = await writeSkill(join(workspace, '.agents', 'skills'), manifests.install, 'Pacote de teste', '', manifests.install, 'skill.md');
  await writeFile(join(sourcePackage, 'notes.md'), 'Documento da raiz da skill.\n');
  await mkdir(join(sourcePackage, 'references'));
  await writeFile(join(sourcePackage, 'references', 'roteiro.md'), '# Referência\n\nConteúdo incluído na cópia.\n');
  const listening = await port();
  const origin = `http://127.0.0.1:${listening}`;
  let server: ChildProcess | undefined;
  let logs = '';

  async function stop() {
    if (!server || server.exitCode !== null || server.signalCode !== null) return;
    const stopped = once(server, 'exit');
    server.kill();
    await stopped;
  }

  async function start() {
    server = spawn(process.execPath, [join(app, 'server', 'index.ts')], {
      cwd: app,
      env: { ...ambienteIsolado(home), SKILLS_DATA_DIR: data,
        SKILLS_WORKSPACE: workspace, SKILLS_PORT: String(listening) },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const report = (chunk: Buffer) => { logs = `${logs}${chunk.toString('utf8')}`.slice(-6000); };
    server.stdout?.on('data', report);
    server.stderr?.on('data', report);
    const deadline = Date.now() + 15_000;
    while (Date.now() < deadline && server.exitCode === null) {
      const response = await fetch(`${origin}/api/catalog`).catch(() => undefined);
      if (response?.ok) return;
      await delay(75);
    }
    throw new Error(`Servidor local não iniciou em ${origin}\n${logs}`);
  }

  async function request(path: string, options: { method?: string; body?: object; origin?: string } = {}) {
    const headers = new Headers({ Accept: 'application/json' });
    if (options.method) headers.set('Origin', options.origin ?? origin);
    if (options.body !== undefined) headers.set('Content-Type', 'application/json');
    const response = await fetch(`${origin}${path}`, {
      method: options.method, headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    const payload: unknown = await response.json();
    return { ok: response.ok, status: response.status, data: object(payload) };
  }

  async function api(path: string, method?: string, body?: object) {
    const response = await request(path, { method, body });
    assert.ok(response.ok, `${method ?? 'GET'} ${path} retornou ${response.status}: ${JSON.stringify(response.data)}`);
    return response.data;
  }

  async function cleanup() {
    await stop();
    const testDirectory = relative(tempBase, root);
    assert.ok(testDirectory.startsWith('biblioteca-e2e-') && !isAbsolute(testDirectory) && !/[\\/]/u.test(testDirectory));
    await rm(root, { recursive: true, force: true });
  }

  return { root, home, workspace, data, shared, subject, hostCodex, hostClaude, hostGemini, hostMiniMax,
    sourcePackage, request, api, start, stop, cleanup };
}

test('AC-1 inventaria os quatro agentes, une versões pelo nome e mantém exposições', { timeout: 30_000 }, async t => {
  const f = await fixture();
  t.after(f.cleanup);
  await f.start();
  const catalog = await f.api('/api/catalog');
  const endpointNames = [
    { name: manifests.codex, client: 'codex', file: f.hostCodex },
    { name: manifests.claude, client: 'claude', file: f.hostClaude },
    { name: manifests.gemini, client: 'gemini', file: f.hostGemini },
    { name: manifests.minimax, client: 'minimax', file: f.hostMiniMax },
  ];
  for (const { name, client, file } of endpointNames) {
    const copy = select(skill(catalog, name).copies, 'path', join(file, 'SKILL.md'));
    const exposure = select(copy.exposures, 'client', client);
    assert.equal(exposure.scope, 'user');
    assert.notEqual(exposure.state, 'confirmed', 'a fixture não ativa uma consulta nativa');
  }
  const copies = items(skill(catalog, manifests.shared).copies);
  assert.equal(copies.length, 2);
  for (const origin of [f.subject, f.shared]) {
    const copy = select(copies, 'path', join(origin, 'SKILL.md'));
    for (const client of ['codex', 'gemini']) assert.equal(select(copy.exposures, 'client', client).state, 'on-disk');
  }
  const cached = firstCopy(catalog, 'em-cache');
  assert.equal(select(cached.exposures, 'client', 'codex').state, 'cache');
  const disabled = firstCopy(catalog, manifests.gemini);
  assert.equal(select(disabled.exposures, 'client', 'gemini').state, 'disabled');
  const claude = firstCopy(catalog, manifests.claude);
  assert.equal(select(claude.exposures, 'client', 'claude').invocationName, 'atalho-da-claude');
  const gemini = firstCopy(catalog, manifests.geminiInvocation);
  assert.equal(select(gemini.exposures, 'state', 'on-disk').invocationName, manifests.geminiInvocation);
  const workspaceGemini = select(gemini.exposures, 'workspace', f.workspace);
  assert.equal(workspaceGemini.state, 'disabled');
  assert.equal(workspaceGemini.invocationName, null);
  assert.equal(new Set(copies.map(copy => copy.hash)).size, 2);
  assert.equal(items(catalog.clients).length, 4);
  assert.ok(items(catalog.sources).some(source => source.state === 'read' && Number(source.count) > 0));
});

test('Vínculo real deduplica a cópia compartilhada da Claude', { timeout: 30_000 }, async t => {
  const f = await fixture();
  t.after(f.cleanup);
  const alias = join(f.home, '.claude', 'skills', manifests.shared);
  try {
    await symlink(f.shared, alias, 'junction');
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (process.env.SKILLS_REQUIRE_LINK === '1' || !['EPERM', 'EACCES', 'ENOTSUP'].includes(code ?? '')) throw error;
    return t.skip('Vínculo indisponível neste ambiente (' + code + ')');
  }
  assert.equal(await realpath(alias), await realpath(f.shared));
  await f.start();
  const copies = items(skill(await f.api('/api/catalog'), manifests.shared).copies);
  assert.equal(copies.length, 2);
  const shared = select(copies, 'path', join(f.shared, 'SKILL.md'));
  assert.equal(select(shared.exposures, 'client', 'claude').path, join(f.home, '.claude', 'skills', manifests.shared, 'SKILL.md'));
});

test('AC-2 lê a documentação local e reutiliza os dois exemplos curados do MiniMax', { timeout: 30_000 }, async t => {
  const f = await fixture();
  t.after(f.cleanup);
  const origin = await writeSkill(join(f.home, '.minimax', 'plugins', 'pstack', 'skills'), manifests.shared,
    'Manifesto do pacote pstack', 'Documento da cópia do pacote.\n');
  await f.start();
  const catalog = await f.api('/api/catalog');
  const card = skill(catalog, manifests.shared);
  assert.equal(card.curated, true);
  const copy = select(card.copies, 'path', join(f.shared, 'SKILL.md'));
  const detail = await f.api(`/api/skills/${text(copy.id)}`);
  assert.match(text(detail.markdown), /Orienta o diagnóstico local/u);
  assert.match(text(detail.markdown), /Verifique as evidências do problema/u);
  assert.match(text(select(detail.examples, 'title', 'Exemplos').content), /Verifique as evidências do problema/u);
  assert.equal(select(detail.links, 'title', 'Guia oficial').url, 'https://example.com/guia');
  assert.equal(detail.curated, null, 'a cópia particular homônima não é um manifesto do pstack');
  const pstack = select(card.copies, 'path', join(origin, 'SKILL.md'));
  const pstackDetail = await f.api(`/api/skills/${text(pstack.id)}`);
  assert.match(text(pstackDetail.markdown), /Documento da cópia do pacote/u);
  const curated = object(pstackDetail.curated);
  const examples = items(curated.examples);
  assert.equal(examples.length, 2);
  assert.ok(examples.some(example => text(example.title).includes('Deploy quebrou o login')));
  assert.ok(examples.every(example => text(example.result) && Array.isArray(example.steps) && example.steps.length > 0));
  assert.ok(Array.isArray(curated.triggers) && curated.triggers.length > 0);
  assert.deepEqual(detail.usage, []);
});

// O plano fica fora do corpo para detectar até um cenário totalmente vazio.
beforeEach(t => {
  if ('plan' in t && t.name.startsWith('AC-3 ')) t.plan(12);
});

test('AC-3 preserva anotações, registros manuais e projetos após reinício SQLite', { timeout: 45_000 }, async (t: TestContext) => {
  const f = await fixture();
  t.after(f.cleanup);
  await f.start();
  let catalog = await f.api('/api/catalog');
  const id = copyId(catalog, manifests.codex);
  const skillRoute = `/api/skills/${id}`;
  const annotations = { favorite: true, notes: 'Sonda de persistência', tags: ['fábrica', 'teste'] };
  t.assert.deepStrictEqual(await f.api(`${skillRoute}/meta`, 'PATCH', annotations), annotations);
  const entry = await f.api(`${skillRoute}/usage`, 'POST', { client: 'codex', note: 'Executado na fixture' });
  t.assert.strictEqual(entry.client, 'codex');
  t.assert.strictEqual(entry.kind, 'manual');
  const project = join(f.root, 'projeto-adicional');
  await writeSkill(join(project, '.claude', 'skills'), 'projeto-habilitado', 'Origem do projeto adicional');
  catalog = await f.api('/api/workspaces', 'POST', { path: project });
  const added = select(catalog.workspaces, 'path', project);
  t.assert.ok(skill(catalog, 'projeto-habilitado'));

  await f.stop();
  await f.start();
  catalog = await f.api('/api/catalog');
  const restored = skill(catalog, manifests.codex);
  t.assert.deepStrictEqual(restored.annotation, annotations);
  t.assert.strictEqual(copyId(catalog, manifests.codex), id);
  t.assert.deepStrictEqual((await f.api(skillRoute)).usage, [entry]);
  t.assert.strictEqual(select(catalog.workspaces, 'path', project).id, added.id);
  t.assert.ok((await readdir(f.data)).some(filename => /\.(sqlite3?|db)$/u.test(filename)), 'arquivo SQLite foi persistido');

  await writeSkill(join(project, '.gemini', 'skills'), 'projeto-sincronizado', 'Surgiu depois da inicialização');
  catalog = await f.api('/api/rescan', 'POST', {});
  t.assert.ok(skill(catalog, 'projeto-sincronizado'));
  catalog = await f.api(`/api/workspaces/${text(added.id)}`, 'DELETE');
  t.assert.ok(!items(catalog.skills).some(row => row.name === 'projeto-habilitado' || row.name === 'projeto-sincronizado'));
  t.assert.match(await readFile(join(project, '.claude', 'skills', 'projeto-habilitado', 'SKILL.md'), 'utf8'), /Origem do projeto adicional/u);
});

test('AC-4 copia a pasta, recusa colisão e oferece retirada reversível', { timeout: 35_000 }, async t => {
  const f = await fixture();
  t.after(f.cleanup);
  await f.start();
  let catalog = await f.api('/api/catalog');
  const target = items(catalog.targets).find(item => item.client === 'claude' && item.scope === 'workspace');
  assert.ok(target);
  const targetRoot = text(target.path);
  assert.equal(targetRoot, join(f.workspace, '.claude', 'skills'));
  const packageRoot = join(targetRoot, manifests.install);
  const options = { skillId: copyId(catalog, manifests.install), targetId: text(target.id) };
  const source = await readFile(join(f.sourcePackage, 'skill.md'), 'utf8');

  catalog = await f.api('/api/installations', 'POST', options);
  const install = select(catalog.installations, 'path', packageRoot);
  assert.equal(install.status, 'installed');
  assert.ok((await readdir(packageRoot)).includes('SKILL.md'));
  assert.equal(await readFile(join(packageRoot, 'SKILL.md'), 'utf8'), source);
  assert.equal(await readFile(join(packageRoot, 'notes.md'), 'utf8'), 'Documento da raiz da skill.\n');
  assert.equal(await readFile(join(packageRoot, 'references', 'roteiro.md'), 'utf8'), '# Referência\n\nConteúdo incluído na cópia.\n');
  const duplicate = await f.request('/api/installations', { method: 'POST', body: options });
  assert.ok(!duplicate.ok && text(duplicate.data.error));
  assert.equal(await readFile(join(packageRoot, 'SKILL.md'), 'utf8'), source);

  const route = `/api/installations/${text(install.id)}`;
  catalog = await f.api(route, 'DELETE');
  assert.equal(select(catalog.installations, 'id', text(install.id)).status, 'removed');
  await assert.rejects(readFile(join(packageRoot, 'SKILL.md')), { code: 'ENOENT' });
  catalog = await f.api(`${route}/restore`, 'POST', {});
  assert.equal(select(catalog.installations, 'id', text(install.id)).status, 'installed');
  assert.equal(await readFile(join(packageRoot, 'SKILL.md'), 'utf8'), source);
  assert.equal(await readFile(join(f.sourcePackage, 'skill.md'), 'utf8'), source);
});

test('AC-4 recusa mutação com Origin externo antes de gravar o banco', { timeout: 30_000 }, async t => {
  const f = await fixture();
  t.after(f.cleanup);
  await f.start();
  const catalog = await f.api('/api/catalog');
  const id = copyId(catalog, manifests.codex);
  const result = await f.request(`/api/skills/${id}/meta`, {
    method: 'PATCH', origin: 'https://example.com', body: { favorite: true },
  });
  assert.ok(!result.ok);
  assert.equal(object(skill(await f.api('/api/catalog'), manifests.codex).annotation).favorite, false);
});
