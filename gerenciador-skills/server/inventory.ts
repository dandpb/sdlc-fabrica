import { createHash } from 'node:crypto';
import type { Dirent } from 'node:fs';
import { open, readdir, realpath, stat } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join, normalize, relative, sep } from 'node:path';
import { parse as parseYaml } from 'yaml';
import { parse as parseToml } from 'smol-toml';
import type { Client, ClientInfo, Exposure, ExposureState, Inventory, Scope, SkillCopy, SkillDocument, Source, Workspace } from '../shared/model.ts';
import { probeCodex } from './codex.ts';

interface ScanOptions {
  home: string;
  workspaces: readonly Workspace[];
  codexHome?: string;
  claudeHome?: string;
  geminiHome?: string;
  minimaxHome?: string;
  probeNative?: boolean;
}

interface ScanRoot {
  path: string;
  label: string;
  clients: Client[];
  scope: Scope;
  state: ExposureState;
  workspace?: string;
  bundleLevels?: number;
}

interface ManifestLocation {
  path: string;
  real: string;
}

interface FoundCopy {
  real: string;
  exposures: Exposure[];
  name?: string;
  description?: string;
}

const MANIFEST_LIMIT = 512 * 1024;
const CONFIG_LIMIT = 512 * 1024;
const WALK_LIMIT = 2_000;
const MAX_DEPTH = 6;
const skipped = new Set(['node_modules', 'vendor', 'assets', 'scripts', 'references', 'examples', 'dist', 'build']);
const clientDocs: Record<Client, string> = {
  codex: 'https://learn.chatgpt.com/docs/build-skills',
  claude: 'https://code.claude.com/docs/en/skills',
  gemini: 'https://geminicli.com/docs/cli/skills/',
  minimax: 'https://agent.minimax.io/',
};

function hash(value: string | Buffer) {
  return createHash('sha256').update(value).digest('hex');
}

function pathKey(path: string) {
  const normalized = normalize(path);
  return process.platform === 'win32' ? normalized.toLowerCase() : normalized;
}

function matchesCode(error: unknown, code: string) {
  return error instanceof Error && 'code' in error && error.code === code;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function text(value: unknown, maxLength: number) {
  return typeof value === 'string' ? value.trim().slice(0, maxLength) : '';
}

async function readBounded(path: string, limit: number) {
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > limit) throw new Error('Arquivo excede o limite de leitura.');
    const bytes = Buffer.alloc(Math.min(limit + 1, info.size + 1));
    let offset = 0;
    while (offset < bytes.length) {
      const { bytesRead } = await file.read(bytes, offset, bytes.length - offset, offset);
      if (!bytesRead) break;
      offset += bytesRead;
    }
    if (offset > info.size) throw new Error('Arquivo alterado durante a leitura.');
    return { bytes: bytes.subarray(0, offset), updatedAt: info.mtime.toISOString() };
  } finally {
    await file.close();
  }
}

function manifest(value: string) {
  const content = value.replace(/^\uFEFF/, '');
  const match = /^---[ \t]*\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/.exec(content);
  if (match?.[1] === undefined) return { markdown: content.trim(), name: '', description: '', warning: 'Frontmatter ausente.' };
  const markdown = content.slice(match[0].length).trim();
  try {
    const metadata: unknown = parseYaml(match[1], { maxAliasCount: 0, logLevel: 'silent' });
    const name = isObject(metadata) ? text(metadata.name, 200) : '';
    const description = isObject(metadata) ? text(metadata.description, 4_000) : '';
    return { markdown, name, description, userInvocable: !isObject(metadata) || metadata['user-invocable'] !== false,
      warning: name && description ? undefined : 'Nome ou descrição ausente no frontmatter.' };
  } catch {
    return { markdown, name: '', description: '', warning: 'Frontmatter YAML inválido.' };
  }
}

function planRoots(options: ScanOptions, homes: { codex: string; claude: string; gemini: string; minimax: string }) {
  const roots: ScanRoot[] = [];
  function add(path: string, label: string, clients: Client[], scope: Scope, extra: Partial<ScanRoot> = {}) {
    roots.push({ path, label, clients, scope, state: 'on-disk', ...extra });
  }
  add(join(options.home, '.agents', 'skills'), 'Compartilhadas · pessoal', ['codex', 'gemini'], 'user');
  add(join(homes.codex, 'skills'), 'Codex · pessoal', ['codex'], 'user');
  add(join(homes.codex, 'skills', '.system'), 'Codex · sistema', ['codex'], 'system');
  add(join(homes.codex, 'plugins', 'cache'), 'Codex · cache de plugins', ['codex'], 'plugin', { state: 'cache', bundleLevels: 3 });
  add(join(homes.claude, 'skills'), 'Claude Code · pessoal', ['claude'], 'user');
  add(join(homes.claude, 'skills', 'synced'), 'Claude Code · sincronizadas locais', ['claude'], 'user');
  add(join(homes.claude, 'plugins', 'cache'), 'Claude Code · cache de plugins', ['claude'], 'plugin', { state: 'cache', bundleLevels: 3 });
  add(join(homes.gemini, 'skills'), 'Gemini CLI · pessoal', ['gemini'], 'user');
  add(join(homes.gemini, 'extensions'), 'Gemini CLI · extensões', ['gemini'], 'plugin', { bundleLevels: 1 });
  add(join(homes.minimax, 'skills'), 'MiniMax · pessoal', ['minimax'], 'user');
  add(join(homes.minimax, '.builtin-skills'), 'MiniMax · sistema', ['minimax'], 'system');
  add(join(homes.minimax, 'plugins'), 'MiniMax · plugins locais', ['minimax'], 'plugin', { bundleLevels: 1 });
  for (const workspace of options.workspaces) {
    const extra = { workspace: workspace.path };
    add(join(workspace.path, '.agents', 'skills'), `${workspace.label} · compartilhadas`, ['codex', 'gemini'], 'workspace', extra);
    add(join(workspace.path, '.claude', 'skills'), `${workspace.label} · Claude Code`, ['claude'], 'workspace', extra);
    add(join(workspace.path, '.gemini', 'skills'), `${workspace.label} · Gemini CLI`, ['gemini'], 'workspace', extra);
    add(join(workspace.path, '.minimax', 'skills'), `${workspace.label} · MiniMax`, ['minimax'], 'workspace', extra);
  }
  return roots;
}

async function discover(root: ScanRoot) {
  const source: Source = {
    id: hash(`${pathKey(root.path)}:${root.clients.join(',')}`).slice(0, 24),
    label: root.label, path: root.path, clients: root.clients, scope: root.scope, state: 'read', count: 0,
  };
  const locations: ManifestLocation[] = [];
  let scannedFolders = 0;
  let inaccessibleFolders = 0;

  async function walk(path: string, levels: number, depth: number, ancestors: ReadonlySet<string>) {
    if (depth > MAX_DEPTH || scannedFolders >= WALK_LIMIT) return;
    scannedFolders += 1;
    try {
      const canonical = await realpath(path);
      const key = pathKey(canonical);
      if (ancestors.has(key)) return;
      const children = await readdir(path, { withFileTypes: true });
      const entry = levels === 0 && children.find((child) => child.name.toLowerCase() === 'skill.md');
      if (entry && entry.isFile()) {
        locations.push({ path: join(path, entry.name), real: join(canonical, entry.name) });
        return;
      }
      const nextAncestors = new Set(ancestors).add(key);
      if (levels === 1) {
        for (const child of children) {
          if (child.isDirectory() && !child.name.startsWith('.')) {
            await walk(join(path, child.name, 'skills'), 0, depth + 1, nextAncestors);
          }
        }
        return;
      }
      for (const child of children) {
        if (!(child.isDirectory() || (levels === 0 && child.isSymbolicLink()))) continue;
        if (child.name.startsWith('.') || skipped.has(child.name) || (root.path.endsWith(`${sep}.claude${sep}skills`) && child.name === 'synced')) continue;
        const childPath = join(path, child.name);
        if (child.isSymbolicLink()) {
          try {
            if (!(await stat(childPath)).isDirectory()) continue;
          } catch {
            inaccessibleFolders += 1;
            continue;
          }
        }
        await walk(childPath, Math.max(0, levels - 1), depth + 1, nextAncestors);
      }
    } catch (error) {
      if (depth === 0) {
        source.state = matchesCode(error, 'ENOENT') ? 'missing' : 'error';
      } else if (!matchesCode(error, 'ENOENT')) {
        inaccessibleFolders += 1;
      }
    }
  }

  await walk(root.path, root.bundleLevels ?? 0, 0, new Set());
  source.count = locations.length;
  if (scannedFolders >= WALK_LIMIT) source.message = 'Limite de pastas atingido nesta origem.';
  if (inaccessibleFolders) source.message = `${inaccessibleFolders} pasta(s) não puderam ser lidas.`;
  return { root, source, locations };
}

async function selectedConfig(path: string, format: 'json' | 'toml' = 'json'): Promise<Record<string, unknown>> {
  try {
    const { bytes } = await readBounded(path, CONFIG_LIMIT);
    const content = bytes.toString('utf8').replace(/^\uFEFF/, '');
    const data: unknown = format === 'json' ? JSON.parse(content) : parseToml(content);
    return isObject(data) ? data : {};
  } catch {
    return {};
  }
}

async function disabledChecker(homes: { codex: string; claude: string; gemini: string }, workspaces: readonly Workspace[]) {
  const [codex, claude, gemini, local] = await Promise.all([
    selectedConfig(join(homes.codex, 'config.toml'), 'toml'),
    selectedConfig(join(homes.claude, 'settings.json')),
    selectedConfig(join(homes.gemini, 'settings.json')),
    Promise.all(workspaces.map(async ({ path }) => ({ path,
      claude: await selectedConfig(join(path, '.claude', 'settings.json')),
      claudeLocal: await selectedConfig(join(path, '.claude', 'settings.local.json')),
      gemini: await selectedConfig(join(path, '.gemini', 'settings.json')),
    }))),
  ]);

  const disabledPaths = new Set<string>();
  if (isObject(codex.skills) && Array.isArray(codex.skills.config)) {
    for (const entry of codex.skills.config) {
      if (isObject(entry) && entry.enabled === false && typeof entry.path === 'string') {
        disabledPaths.add(pathKey(entry.path.replaceAll('/', sep)));
      }
    }
  }
  function claudeOverride(config: Record<string, unknown>, name: string) {
    return isObject(config.skillOverrides) ? text(config.skillOverrides[name], 64) : '';
  }
  function geminiSkills(config: Record<string, unknown>) {
    return isObject(config.skills) ? config.skills : {};
  }
  const geminiUser = geminiSkills(gemini);
  return (exposure: Exposure, name: string) => {
    const workspace = exposure.workspace ? pathKey(exposure.workspace) : undefined;
    const project = workspace ? local.find(({ path }) => pathKey(path) === workspace) : undefined;
    if (exposure.client === 'codex') return disabledPaths.has(pathKey(exposure.path));
    if (exposure.client === 'claude') {
      const folderName = basename(dirname(exposure.path));
      return [project?.claudeLocal ?? {}, project?.claude ?? {}, claude]
        .map((settings) => claudeOverride(settings, name) || claudeOverride(settings, folderName))
        .find(Boolean) === 'off';
    }
    if (exposure.client === 'gemini') {
      const geminiProject = geminiSkills(project?.gemini ?? {});
      const enabled = typeof geminiProject.enabled === 'boolean' ? geminiProject.enabled : geminiUser.enabled;
      return enabled === false || [geminiUser.disabled, geminiProject.disabled]
        .some((list) => Array.isArray(list) && list.some(item => typeof item === 'string' && item.toLowerCase() === name.toLowerCase()));
    }
    return false;
  };
}

export async function scanInventory(options: ScanOptions): Promise<Inventory> {
  const homes = {
    codex: options.codexHome ?? join(options.home, '.codex'),
    claude: options.claudeHome ?? join(options.home, '.claude'),
    gemini: options.geminiHome ?? join(options.home, '.gemini'),
    minimax: options.minimaxHome ?? join(options.home, '.minimax'),
  };
  const [scanned, native, isDisabled] = await Promise.all([
    Promise.all(planRoots(options, homes).map(discover)),
    options.probeNative ? probeCodex(options.workspaces, homes.codex) : null,
    disabledChecker(homes, options.workspaces),
  ]);
  const found = new Map<string, FoundCopy>();
  function remember(location: ManifestLocation) {
    const key = pathKey(location.real);
    const existing = found.get(key);
    if (existing) return existing;
    const copy: FoundCopy = { real: location.real, exposures: [] };
    found.set(key, copy);
    return copy;
  }
  for (const { root, locations } of scanned) {
    for (const location of locations) {
      const copy = remember(location);
      for (const client of root.clients) {
        copy.exposures.push({ client, scope: root.scope, state: root.state, path: location.path,
          label: root.label, workspace: root.workspace });
      }
    }
  }
  for (const skill of native?.skills ?? []) {
    try {
      const original = basename(skill.path).toLowerCase() === 'skill.md' ? skill.path : join(skill.path, 'SKILL.md');
      const canonical = await realpath(original);
      if (basename(canonical).toLowerCase() !== 'skill.md') continue;
      const copy = remember({ path: original, real: canonical });
      copy.name ??= skill.name;
      copy.description ??= skill.description;
      const state = skill.enabled ? 'confirmed' : 'disabled';
      const same = copy.exposures.filter((exposure) => exposure.client === 'codex' && pathKey(exposure.path) === pathKey(original)
        && (!skill.workspace || (exposure.workspace ? pathKey(exposure.workspace) === pathKey(skill.workspace) : options.workspaces.length <= 1)));
      if (same.length) {
        for (const exposure of same) {
          if (exposure.state !== 'confirmed') exposure.state = state;
          if (skill.enabled) exposure.invocationName = skill.name;
          exposure.workspace ??= skill.workspace;
        }
      } else {
        const scope = skill.pluginId ? 'plugin' : skill.scope === 'repo' ? 'workspace'
          : ['system', 'admin'].includes(skill.scope) ? 'system' : 'user';
        copy.exposures.push({ client: 'codex', scope, state, path: original,
          label: 'Codex · descoberta nativa', workspace: skill.workspace,
          invocationName: skill.enabled ? skill.name : null });
      }
    } catch {
      // A listagem pode apontar para uma origem removida entre a consulta e a leitura.
    }
  }

  const copies: SkillCopy[] = [];
  const entries = Array.from(found.values());
  for (let index = 0; index < entries.length; index += 24) {
    const batch = await Promise.all(entries.slice(index, index + 24).map(async (entry): Promise<SkillCopy | null> => {
      try {
        const { bytes, updatedAt } = await readBounded(entry.real, MANIFEST_LIMIT);
        const metadata = manifest(bytes.toString('utf8'));
        const name = metadata.name || entry.name || basename(dirname(entry.real));
        const workspaceExposures: Exposure[] = [];
        for (const exposure of entry.exposures) {
          const disabled = exposure.state === 'on-disk' && isDisabled(exposure, name);
          if (exposure.client === 'gemini' && !exposure.workspace && exposure.state === 'on-disk') {
            for (const workspace of options.workspaces) {
              const variant = { ...exposure, workspace: workspace.path,
                label: `${exposure.label} · ${workspace.label}` };
              const projectDisabled = isDisabled(variant, name);
              if (projectDisabled === disabled) continue;
              workspaceExposures.push({ ...variant, state: projectDisabled ? 'disabled' : 'on-disk',
                invocationName: projectDisabled ? null : metadata.name || undefined });
            }
          }
          if (disabled) exposure.state = 'disabled';
          if (exposure.state === 'disabled' || (exposure.client === 'claude' && metadata.userInvocable === false)) {
            exposure.invocationName = null;
          } else if (exposure.state !== 'cache' && !exposure.invocationName) {
            if (exposure.client === 'claude' && exposure.scope !== 'plugin') {
              const synced = relative(join(homes.claude, 'skills', 'synced'), exposure.path);
              const fromSynced = Boolean(synced) && synced !== '..' && !synced.startsWith(`..${sep}`) && !isAbsolute(synced);
              const folderName = basename(dirname(exposure.path));
              exposure.invocationName = fromSynced ? `anthropic-skills:${metadata.name || folderName}` : folderName;
            } else if (exposure.client !== 'claude' && metadata.name) {
              exposure.invocationName = metadata.name;
            }
          }
        }
        entry.exposures.push(...workspaceExposures);
        return { id: hash(pathKey(entry.real)).slice(0, 24), name,
          description: metadata.description || entry.description || 'Descrição ausente no manifesto.',
          path: entry.real, hash: hash(bytes), updatedAt, exposures: entry.exposures, warning: metadata.warning };
      } catch {
        return null;
      }
    }));
    for (const copy of batch) if (copy) copies.push(copy);
  }
  copies.sort((left, right) => left.name.localeCompare(right.name, 'pt-BR') || left.path.localeCompare(right.path));
  const clients: ClientInfo[] = (['codex', 'claude', 'gemini', 'minimax'] satisfies Client[]).map((client) => {
    const present = copies.some((copy) => copy.exposures.some((exposure) => exposure.client === client));
    if (client === 'codex' && native?.available) return { client, state: 'confirmed', docs: clientDocs[client], message: native.message };
    return { client, state: present ? 'disk' : 'unavailable', docs: clientDocs[client],
      message: client === 'codex' && native ? native.message : present ? 'Origens locais inventariadas.' : 'Nenhuma origem local com skills encontrada.' };
  });
  return { copies, sources: scanned.map(({ source }) => source), clients };
}

function documentExamples(markdown: string): SkillDocument['examples'] {
  const sections = Array.from(markdown.matchAll(/^(#{1,6})[ \t]+(.+)\r?$/gm));
  const result: SkillDocument['examples'] = [];
  for (const [index, section] of sections.entries()) {
    if (result.length >= 12) break;
    const [, hashes, rawTitle] = section;
    if (!hashes || !rawTitle) continue;
    const title = rawTitle.trim();
    if (!/\b(exemplos?|examples?|recipes?|receitas?|sample|quick start|uso rápido)\b/i.test(title)) continue;
    const next = sections.slice(index + 1).find(([, marks]) => marks && marks.length <= hashes.length);
    const content = markdown.slice(section.index + section[0].length, next?.index).trim().slice(0, 8_000);
    if (content) result.push({ title, content });
  }
  return result;
}

function documentLinks(markdown: string): SkillDocument['links'] {
  const links: SkillDocument['links'] = [];
  const seen = new Set<string>();
  for (const [, title, url] of markdown.matchAll(/\[([^\]\n]{1,180})\]\((https?:\/\/[^\s)]+)\)/gi)) {
    if (links.length >= 30) break;
    if (!title || !url || seen.has(url)) continue;
    try {
      const parsed = new URL(url);
      if (parsed.username || parsed.password) continue;
      seen.add(url);
      links.push({ title, url: parsed.href });
    } catch {
      // Links com URL inválida permanecem apenas no texto da skill.
    }
  }
  return links;
}

async function documentResources(root: string): Promise<SkillDocument['resources']> {
  const resources: SkillDocument['resources'] = [];
  async function walk(path: string, depth: number) {
    if (depth > 3 || resources.length >= 80) return;
    let entries: Dirent[];
    try {
      entries = (await readdir(path, { withFileTypes: true })).sort((a, b) => a.name.localeCompare(b.name));
    } catch {
      return;
    }
    for (const entry of entries) {
      if (resources.length >= 80 || entry.name.startsWith('.') || ['node_modules', 'dist', 'build'].includes(entry.name)) continue;
      const file = join(path, entry.name);
      if (entry.isDirectory()) await walk(file, depth + 1);
      else if (entry.isFile() && entry.name.toLowerCase() !== 'skill.md') {
        resources.push({ name: entry.name, path: relative(root, file).split(sep).join('/') });
      }
    }
  }
  await walk(root, 0);
  return resources;
}

export async function readSkillDocument(copy: SkillCopy): Promise<SkillDocument> {
  const { bytes } = await readBounded(copy.path, MANIFEST_LIMIT);
  const { markdown } = manifest(bytes.toString('utf8'));
  return { markdown, examples: documentExamples(markdown), links: documentLinks(markdown),
    resources: await documentResources(dirname(copy.path)) };
}
