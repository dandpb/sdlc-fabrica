import { spawn } from 'node:child_process';
import { readdir } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import type { Workspace } from '../shared/model.ts';

interface NativeCodexSkill {
  path: string;
  name: string;
  description: string;
  enabled: boolean;
  scope: string;
  workspace?: string;
  pluginId?: string;
}

interface ProbeResult {
  skills: NativeCodexSkill[];
  available: boolean;
  message: string;
}

type ChildResult = { kind: 'missing' } | { kind: 'completed'; probe: ProbeResult };

const timeoutMs = 8_000;
const maxOutput = 8 * 1024 * 1024;

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function unavailable(message: string): ProbeResult {
  return { available: false, skills: [], message };
}

function parseSkills(result: unknown): ProbeResult {
  if (!record(result) || !Array.isArray(result.data)) {
    return unavailable('O Codex retornou uma listagem em formato desconhecido.');
  }
  const skills: NativeCodexSkill[] = [];
  let errors = 0;
  for (const entry of result.data) {
    if (!record(entry) || !Array.isArray(entry.skills)) {
      errors++;
      continue;
    }
    errors += Array.isArray(entry.errors) ? entry.errors.length : 0;
    const workspace = typeof entry.cwd === 'string' && isAbsolute(entry.cwd) ? entry.cwd : undefined;
    for (const skill of entry.skills) {
      if (!record(skill) || typeof skill.path !== 'string' || !isAbsolute(skill.path)
        || typeof skill.name !== 'string' || typeof skill.description !== 'string'
        || typeof skill.enabled !== 'boolean' || typeof skill.scope !== 'string') {
        errors++;
        continue;
      }
      skills.push({
        path: skill.path,
        name: skill.name,
        description: skill.description,
        enabled: skill.enabled,
        scope: skill.scope,
        ...(workspace ? { workspace } : {}),
        ...(typeof skill.pluginId === 'string' ? { pluginId: skill.pluginId } : {}),
      });
    }
  }
  return {
    available: true,
    skills,
    message: errors > 0
      ? `Descoberta nativa do Codex por projeto, com ${errors} entrada(s) indisponível(is).`
      : 'Descoberta nativa do Codex confirmada por projeto.',
  };
}

function runCodex(file: string, cwds: string[], codexHome: string): Promise<ChildResult> {
  return new Promise(resolve => {
    const child = spawn(file, ['app-server'], {
      env: { ...process.env, CODEX_HOME: codexHome },
      stdio: ['pipe', 'pipe', 'ignore'],
      windowsHide: true,
    });
    let outcome: ChildResult | undefined;
    let initialized = false;
    let pending = '';
    let totalBytes = 0;
    let shutdownTimer: NodeJS.Timeout | undefined;
    const timer = setTimeout(() => fail('A listagem nativa do Codex excedeu o tempo limite.'), timeoutMs);

    function finish(result: ChildResult) {
      if (outcome) return;
      outcome = result;
      clearTimeout(timer);
      child.stdin.end();
      shutdownTimer = setTimeout(() => child.kill(), 400);
    }

    function fail(message: string) {
      finish({ kind: 'completed', probe: unavailable(message) });
    }

    function send(message: object) {
      child.stdin.write(JSON.stringify(message) + '\n');
    }

    function receive(line: string) {
      let message: unknown;
      try {
        message = JSON.parse(line);
      } catch {
        return;
      }
      if (!record(message)) return;
      if (message.id === 1 && !initialized) {
        if (!('result' in message)) {
          fail('O Codex recusou iniciar a consulta nativa.');
          return;
        }
        initialized = true;
        send({ method: 'initialized' });
        send({ id: 2, method: 'skills/list', params: { cwds, forceReload: true } });
      } else if (message.id === 2 && initialized) {
        finish({ kind: 'completed', probe: parseSkills(message.result) });
      }
    }

    child.on('error', (error: NodeJS.ErrnoException) => {
      if (error.code === 'ENOENT') finish({ kind: 'missing' });
      else fail('O executável do Codex não pôde ser iniciado.');
    });
    child.on('close', () => {
      clearTimeout(timer);
      clearTimeout(shutdownTimer);
      resolve(outcome ?? {
        kind: 'completed',
        probe: unavailable('O Codex encerrou antes de responder à consulta nativa.'),
      });
    });
    child.stdin.on('error', () => fail('Não foi possível completar a consulta nativa do Codex.'));
    child.stdout.setEncoding('utf8');
    child.stdout.on('data', (chunk: string) => {
      if (outcome) return;
      totalBytes += Buffer.byteLength(chunk);
      if (totalBytes > maxOutput) {
        fail('A listagem nativa excedeu o tamanho máximo. Consulte menos projetos por vez.');
        return;
      }
      pending += chunk;
      let newline = pending.indexOf('\n');
      while (!outcome && newline >= 0) {
        const line = pending.slice(0, newline);
        pending = pending.slice(newline + 1);
        receive(line);
        newline = pending.indexOf('\n');
      }
    });
    send({
      id: 1,
      method: 'initialize',
      params: { clientInfo: { name: 'biblioteca_de_skills', title: 'Biblioteca de skills', version: '1.0.0' } },
    });
  });
}

async function windowsExecutables(): Promise<string[]> {
  if (process.platform !== 'win32') return [];
  const candidates = [];
  if (process.env.LOCALAPPDATA) {
    candidates.push(join(process.env.LOCALAPPDATA, 'Microsoft', 'WindowsApps', 'codex.exe'));
  }
  if (process.env.ProgramFiles) {
    const root = join(process.env.ProgramFiles, 'WindowsApps');
    const packages = await readdir(root, { withFileTypes: true }).catch(() => []);
    for (const item of packages) {
      if (item.isDirectory() && /^OpenAI\.Codex_[0-9]/i.test(item.name)) {
        candidates.push(join(root, item.name, 'app', 'resources', 'codex.exe'));
      }
    }
  }
  return candidates;
}

export async function probeCodex(workspaces: readonly Workspace[], codexHome: string): Promise<ProbeResult> {
  const cwds = [...new Set(workspaces.map(workspace => workspace.path))];
  const discovered = await runCodex('codex', cwds, codexHome);
  if (discovered.kind === 'completed') return discovered.probe;
  for (const file of await windowsExecutables()) {
    const candidate = await runCodex(file, cwds, codexHome);
    if (candidate.kind === 'completed') return candidate.probe;
  }
  return unavailable('O executável do Codex não foi encontrado para confirmar a descoberta.');
}
