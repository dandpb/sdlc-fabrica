import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { test, before, beforeEach, after } from 'node:test';
import { cp, mkdir, mkdtemp, realpath, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { build } from 'vite';
import { ambienteIsolado } from './ambiente.ts';

const app = fileURLToPath(new URL('../', import.meta.url));
const tests = await realpath(join(app, 'tests'));

async function manifest(parent, name) {
  const folder = join(parent, 'skills', name);
  await mkdir(folder, { recursive: true });
  await writeFile(join(folder, 'SKILL.md'), `---\nname: ${name}\ndescription: Teste de ${name}\n---\n\n# ${name}\n`);
}

async function prepare(root) {
  // O servidor original resolve dist/ pela localização do próprio módulo.
  for (const folder of ['server', 'shared', 'data']) {
    await cp(join(app, folder), join(root, folder), { recursive: true });
  }
  await build({ root: app, logLevel: 'error', build: { outDir: join(root, 'dist') } });
  const workspace = join(root, 'projeto');
  const home = join(root, 'home');
  await manifest(join(workspace, '.agents'), 'fabrica-guia');
  await manifest(join(workspace, '.agents'), 'how');
  for (const skill of ['poteto-mode', 'how']) {
    await manifest(join(home, '.minimax', 'plugins', 'pstack'), skill);
  }
  return { ...ambienteIsolado(home), SKILLS_WORKSPACE: workspace, SKILLS_DATA_DIR: join(root, 'db'),
    SKILLS_PORT: '0' };
}

function address(server) {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('O servidor de teste não iniciou em 15 s.')), 15_000);
    server.once('error', error => { clearTimeout(timeout); reject(error); });
    server.once('exit', code => { clearTimeout(timeout); reject(new Error(`Servidor encerrou com código ${code}.`)); });
    let output = '';
    server.stdout.on('data', chunk => {
      output += chunk;
      const url = /http:\/\/127\.0\.0\.1:\d+(?=\s)/u.exec(output)?.[0];
      if (url) { clearTimeout(timeout); resolve(url); }
    });
  });
}

const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const title = (page, name) => page.getByRole('heading', { name, exact: true }).waitFor();

async function catalog(page, t) {
  await title(page, 'fabrica-guia');
  await page.getByText('$fabrica-guia Em que fase está <id> e qual é o próximo passo?', { exact: true }).waitFor();
  const list = page.getByRole('region', { name: 'Lista de skills' });
  await button(list, 'Codex').click();
  await page.getByRole('searchbox').fill('poteto-mode');
  await list.getByText('Nenhuma skill corresponde à busca e aos filtros.').waitFor();
  await button(list, 'MiniMax').click();
  await list.getByText('poteto-mode', { exact: true }).click();
  await page.getByRole('tab', { name: 'Exemplos' }).click();
  await title(page, 'Exemplos da Vila pstack');
  const examples = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Exemplos da Vila pstack' }) });
  t.assert.strictEqual(await examples.getByRole('article').count(), 2);
  await button(page, 'Origens').click();
  await title(page, 'Pastas verificadas');
  t.assert.strictEqual(await page.getByRole('region', { name: 'Agentes' }).getByRole('listitem').count(), 4);
  await button(page, 'Instalações').click();
  await page.getByText('Nenhuma cópia instalada pela biblioteca.').waitFor();
  console.log('Catálogo aprovado com filtros de agente, exemplos, origens e instalações.');
}

async function village(page, t) {
  await button(page, 'Vila').click();
  await title(page, 'poteto-mode');
  const districts = page.getByRole('region', { name: 'Vila de skills' }).getByRole('region');
  const card = page.getByRole('complementary', { name: 'poteto-mode' });
  t.assert.strictEqual(await districts.getByRole('button').count(), 60);
  t.assert.strictEqual(await card.locator('details').count(), 2);
  await button(card, 'architect').click();
  await title(page, 'architect');
  await page.getByText('Referência da Vila pstack').waitFor();
  t.assert.strictEqual(await button(page, 'Abrir no catálogo').count(), 0);
  await button(districts, 'how').click();
  await button(page, 'Abrir no catálogo').click();
  await title(page, 'how');
  await page.locator('code').filter({ hasText: /[\\/]plugins[\\/]pstack[\\/]skills[\\/]how[\\/]SKILL\.md$/u }).waitFor();
  await button(page, 'Vila').click();
  await page.getByRole('combobox', { name: 'Pacote' }).selectOption({ label: 'Fábrica SDLC' });
  await button(page, 'Lista').click();
  await districts.getByText('fabrica-guia', { exact: true }).click();
  await button(page, 'Abrir no catálogo').click();
  await title(page, 'fabrica-guia');
  await page.setViewportSize({ width: 390, height: 844 });
  await button(page, 'Voltar').waitFor();
  t.assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await button(page, 'Voltar').click();
  await page.getByRole('searchbox').waitFor();
  console.log('Vila aprovada com relações, referência sem instalação, troca de pacote, cópia correta e retorno móvel.');
}

const root = await mkdtemp(join(tests, '.e2e-'));
let server, browser, page;
const errors = [];
before(async () => {
  const env = await prepare(root);
  server = spawn(process.execPath, ['server/index.ts'], { cwd: root, env, stdio: ['ignore', 'pipe', 'inherit'] });
  const url = await address(server);
  browser = await chromium.launch({ headless: true });
  page = await browser.newPage({ viewport: { width: 1536, height: 1024 } });
  page.setDefaultTimeout(10_000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => { if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`); });
  await page.goto(url);
});

// Cada plano exige as asserções feitas sobre a página real, mesmo se a função for esvaziada.
beforeEach(t => t.plan(t.name === 'Catálogo' ? 2 : 4));
test('Catálogo', async t => catalog(page, t));
test('Vila', async t => village(page, t));

after(async () => {
  await browser?.close();
  if (server?.pid && server.exitCode === null && server.signalCode === null) {
    const exited = once(server, 'exit');
    server.kill();
    await exited;
  }
  const target = await realpath(root);
  assert.equal(dirname(target), tests);
  assert.match(basename(target), /^\.e2e-[\w-]+$/u);
  await rm(target, { recursive: true, force: true, maxRetries: 3 });
  assert.deepEqual(errors, []);
});
