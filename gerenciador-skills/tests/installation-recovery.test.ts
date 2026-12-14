import assert from 'node:assert/strict';
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, readdir, realpath, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { isAbsolute, join, relative } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { Store } from '../server/store.ts';
import { ambienteIsolado } from './ambiente.ts';

const app = fileURLToPath(new URL('..', import.meta.url));

function object(value: unknown): Record<string, unknown> {
  assert.ok(value && typeof value === 'object' && !Array.isArray(value));
  return Object.fromEntries(Object.entries(value));
}

function list(value: unknown): Record<string, unknown>[] {
  assert.ok(Array.isArray(value));
  return value.map(object);
}

test('AC-4 recupera instalação publicada antes da confirmação SQLite depois de interrupção', { timeout: 30_000 }, async (context) => {
  const base = await realpath(tmpdir());
  const root = await mkdtemp(join(base, 'skills-recovery-'));
  const workspace = join(root, 'projeto');
  const home = join(root, 'home');
  const data = join(root, 'dados');
  const database = join(data, 'skills.sqlite3');
  const target = join(home, '.claude', 'skills');
  const kinds = ['publicada', 'ausente', 'alheia', 'incompleta', 'em-preparo'];
  let running: ChildProcess | undefined;
  const env = { ...ambienteIsolado(home), SKILLS_DATA_DIR: data, SKILLS_WORKSPACE: workspace,
    SKILLS_PORT: '0', SKILLS_FIXTURE_TARGET: target };
  context.after(async () => {
    if (running && running.exitCode === null && running.signalCode === null) {
      const stopped = once(running, 'exit');
      running.kill();
      await stopped;
    }
    const name = relative(base, root);
    assert.ok(!isAbsolute(name) && /^skills-recovery-[^/\\]+$/u.test(name));
    await rm(root, { recursive: true, force: true });
  });

  for (const name of kinds) {
    const origin = join(workspace, '.agents', 'skills', name);
    await mkdir(origin, { recursive: true });
    await writeFile(join(origin, 'SKILL.md'), `---\nname: ${name}\ndescription: Teste de recuperação.\n---\n# ${name}\n`);
    await writeFile(join(origin, 'recurso.md'), 'Recurso original.');
  }

  const sabotage = `
    import { createHash } from 'node:crypto';
    import { cpSync, readFileSync, writeFileSync } from 'node:fs';
    import filesystem from 'node:fs/promises';
    import { syncBuiltinESMExports } from 'node:module';
    import { dirname, join } from 'node:path';
    import { Store } from './server/store.ts';
    const name = process.argv[1];
    if (name === 'em-preparo') {
      const rename = filesystem.rename;
      filesystem.rename = (...args) => {
        if (String(args[0]).includes('.skills-manager-archive')) process.exit(73);
        return rename(...args);
      };
      syncBuiltinESMExports();
    }
    const { installCopy, InstallError } = await import('./server/install.ts');
    const path = join(process.env.SKILLS_WORKSPACE, '.agents', 'skills', name, 'SKILL.md');
    const copy = { name, path, hash: createHash('sha256').update(readFileSync(path)).digest('hex') };
    const target = { id: 'fixture', client: 'claude', label: 'Claude Code · pessoal', scope: 'user', path: process.env.SKILLS_FIXTURE_TARGET };
    const store = new Store(join(process.env.SKILLS_DATA_DIR, 'skills.sqlite3'));
    try {
      const complete = await installCopy(copy, target, (pending) => {
        store.stageInstallation({ ...pending, target });
        if (name === 'ausente') process.exit(73);
        if (name === 'alheia') cpSync(dirname(path), pending.installation.path, { recursive: true });
      });
      if (name === 'incompleta') writeFileSync(join(complete.installation.path, 'recurso.md'), 'Conteúdo que exige revisão.');
    } catch (error) {
      if (name !== 'alheia' || !(error instanceof InstallError) || error.status !== 409) throw error;
    }
    process.exit(73);
  `;
  for (const kind of kinds) {
    const processResult = spawnSync(process.execPath, ['--input-type=module', '--eval', sabotage, kind], { cwd: app, env, encoding: 'utf8' });
    assert.equal(processResult.status, 73, processResult.stderr);
  }

  const server = spawn(process.execPath, [join(app, 'server', 'index.ts')], { cwd: app, env, stdio: ['ignore', 'pipe', 'pipe'] });
  running = server;
  const origin = await new Promise<string>((done, reject) => {
    const timeout = setTimeout(() => reject(new Error('Servidor de teste não iniciou.')), 10_000);
    let output = '';
    server.once('exit', (code) => { clearTimeout(timeout); reject(new Error(`Servidor terminou com ${code}.`)); });
    server.stdout.on('data', (chunk: Buffer) => {
      output += chunk.toString('utf8');
      const address = /http:\/\/127\.0\.0\.1:\d+/u.exec(output)?.[0];
      if (address) { clearTimeout(timeout); done(address); }
    });
  });
  const catalog = await fetch(`${origin}/api/catalog`);
  assert.ok(catalog.ok);
  const payload = object(await catalog.json());
  const installations = list(payload.installations);
  assert.equal(installations.length, 1);
  const saved = installations[0];
  assert.ok(saved && typeof saved === 'object' && 'name' in saved && 'status' in saved && 'id' in saved);
  assert.equal(saved.name, 'publicada');
  assert.equal(saved.status, 'installed');
  assert.equal(typeof saved.id, 'string');
  assert.equal(await readFile(join(target, 'alheia', 'recurso.md'), 'utf8'), 'Recurso original.');
  assert.equal(await readFile(join(target, 'incompleta', 'recurso.md'), 'utf8'), 'Conteúdo que exige revisão.');
  await assert.rejects(stat(join(target, 'ausente')), { code: 'ENOENT' });
  await assert.rejects(stat(join(target, 'em-preparo')), { code: 'ENOENT' });
  const staging = join(home, '.claude', '.skills-manager-archive', 'staging');
  assert.equal((await readdir(staging)).length, 1);

  const store = new Store(database);
  try {
    assert.deepEqual(store.pendingInstallations().map((item) => item.installation.name), ['incompleta']);
  } finally {
    store.close();
  }
  const retired = await fetch(`${origin}/api/installations/${saved.id}`, { method: 'DELETE', headers: { Origin: origin } });
  assert.ok(retired.ok, await retired.text());
  await assert.rejects(stat(join(target, 'publicada')), { code: 'ENOENT' });

  const prepara = list(payload.skills).find((entry) => entry.name === 'em-preparo');
  const destination = list(payload.targets).find((entry) => entry.path === target);
  assert.ok(prepara && destination);
  const retry = await fetch(`${origin}/api/installations`, {
    method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json' },
    body: JSON.stringify({ skillId: list(prepara.copies)[0]?.id, targetId: destination.id }),
  });
  assert.ok(retry.ok, await retry.text());
  assert.equal(await readFile(join(target, 'em-preparo', 'recurso.md'), 'utf8'), 'Recurso original.');
});
