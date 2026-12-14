import { createHash, randomUUID } from 'node:crypto';
import { constants, type Stats } from 'node:fs';
import { lstat, mkdir, open, readdir, realpath, rename, rmdir, unlink } from 'node:fs/promises';
import { basename, dirname, isAbsolute, join, parse, relative, resolve, sep } from 'node:path';
import type { Installation, InstallTarget, SkillCopy } from '../shared/model.ts';

const archiveDirectory = '.skills-manager-archive';
const ownerFile = '.skills-manager-owner';
const manifestFile = 'SKILL.md';
const installationId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/u;
const maxEntries = 1024;
const maxBytes = 64 * 1024 * 1024;
const maxDepth = 16;
const windowsDevice = /^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/iu;

export class InstallError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'InstallError';
    this.status = status;
  }
}

type Entry =
  | { kind: 'directory'; path: string }
  | { kind: 'file'; path: string; data: Buffer; mode: number };

interface PreparedInstallation {
  installation: Installation;
  fingerprint: string;
}

type InstallInspection = 'missing' | 'complete' | 'foreign' | 'incomplete';

function hasCode(error: unknown, code: string): boolean {
  return typeof error === 'object' && error !== null && 'code' in error && error.code === code;
}

function pathKey(path: string): string {
  const key = resolve(path);
  return process.platform === 'win32' ? key.toLowerCase() : key;
}

async function existing(path: string): Promise<Stats | undefined> {
  try {
    return await lstat(path);
  } catch (error) {
    if (hasCode(error, 'ENOENT')) return undefined;
    throw error;
  }
}

async function safeDirectory(path: string, create = false): Promise<string> {
  if (!isAbsolute(path)) throw new InstallError(400, 'O diretório registrado precisa de um caminho absoluto.');
  const directory = resolve(path);
  let cursor = parse(directory).root;
  for (const segment of relative(cursor, directory).split(sep).filter(Boolean)) {
    cursor = join(cursor, segment);
    let info = await existing(cursor);
    if (!info && create) {
      try {
        await mkdir(cursor);
      } catch (error) {
        if (!hasCode(error, 'EEXIST')) throw error;
      }
      info = await existing(cursor);
    }
    if (!info) throw new InstallError(404, `O diretório ${cursor} não está disponível.`);
    if (info.isSymbolicLink() || !info.isDirectory()) {
      throw new InstallError(409, `O caminho ${cursor} precisa ser um diretório sem links.`);
    }
  }
  if (pathKey(await realpath(directory)) !== pathKey(directory)) {
    throw new InstallError(409, 'O diretório registrado aponta para outro local.');
  }
  return directory;
}

async function targetExists(path: string): Promise<boolean> {
  try {
    await safeDirectory(path);
    return true;
  } catch (error) {
    if (error instanceof InstallError && error.status === 404) return false;
    throw error;
  }
}

function portableName(name: string): boolean {
  return name !== '' && name !== '.' && name !== '..' && !/[\u0000-\u001f<>:"/\\|?*]/u.test(name)
    && !/[. ]$/u.test(name) && !windowsDevice.test(name);
}

async function readUnlinked(path: string, before: Stats): Promise<Buffer> {
  const handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  try {
    const current = await handle.stat();
    if (!current.isFile() || current.ino !== before.ino || current.dev !== before.dev || current.size !== before.size) {
      throw new InstallError(409, 'O pacote mudou durante a leitura. Atualize a origem e tente novamente.');
    }
    const bytes = Buffer.alloc(before.size);
    let offset = 0;
    while (offset < bytes.length) {
      const { bytesRead } = await handle.read(bytes, offset, bytes.length - offset, offset);
      if (!bytesRead) break;
      offset += bytesRead;
    }
    const after = await handle.stat();
    if (offset !== bytes.length || after.size !== before.size || after.mtimeMs !== before.mtimeMs) {
      throw new InstallError(409, 'O pacote mudou durante a leitura. Atualize a origem e tente novamente.');
    }
    return bytes;
  } finally {
    await handle.close();
  }
}

async function readOwner(path: string, info: Stats): Promise<string> {
  if (info.isFile() && !info.isSymbolicLink() && info.size <= 80) {
    const id = (await readUnlinked(path, info)).toString('utf8').trim();
    if (installationId.test(id)) return id;
  }
  throw new InstallError(409, 'A marca de propriedade da instalação está inválida.');
}

async function readTree(root: string) {
  await safeDirectory(root);
  const entries: Entry[] = [];
  const hash = createHash('sha256');
  let bytes = 0;
  let manifestHash: string | undefined;
  let owner: string | undefined;

  async function readBranch(branch: string, depth: number) {
    if (depth > maxDepth) throw new InstallError(413, 'O pacote tem diretórios aninhados demais.');
    const folder = join(root, branch);
    if (pathKey(await realpath(folder)) !== pathKey(folder)) {
      throw new InstallError(409, `O pacote contém um diretório que aponta para outro local em ${branch || '.'}.`);
    }
    const names = (await readdir(folder)).map(name => ({
      name, canonical: branch === '' && name.toLowerCase() === manifestFile.toLowerCase() ? manifestFile : name,
    })).sort((a, b) => a.canonical < b.canonical ? -1 : Number(a.canonical > b.canonical));
    const seen = new Set<string>();
    for (const { name, canonical } of names) {
      if (entries.length >= maxEntries) throw new InstallError(413, 'O pacote tem mais de 1.024 arquivos e pastas.');
      if (!portableName(name) || seen.has(name.toLowerCase())) {
        throw new InstallError(409, `O nome ${name} é inválido ou colide no destino.`);
      }
      seen.add(name.toLowerCase());
      const isManifest = branch === '' && canonical === manifestFile;
      const path = join(branch, canonical);
      const fullPath = join(folder, name);
      const info = await lstat(fullPath);
      if (branch === '' && name.toLowerCase() === ownerFile) {
        owner = await readOwner(fullPath, info);
        continue;
      }
      if (info.isSymbolicLink() || (!info.isFile() && !info.isDirectory())) {
        throw new InstallError(409, `O pacote contém um link ou arquivo especial em ${path}.`);
      }
      if (isManifest && !info.isFile()) throw new InstallError(409, 'O manifesto da skill precisa ser um arquivo.');
      if (info.isDirectory()) {
        entries.push({ kind: 'directory', path });
        hash.update(JSON.stringify(['directory', path]));
        await readBranch(path, depth + 1);
        continue;
      }
      bytes += info.size;
      if (bytes > maxBytes) throw new InstallError(413, 'O pacote ultrapassa 64 MiB.');
      const data = await readUnlinked(fullPath, info);
      const mode = info.mode & 0o777;
      const digest = createHash('sha256').update(data).digest('hex');
      hash.update(JSON.stringify(['file', path, digest]));
      if (isManifest) manifestHash = digest;
      entries.push({ kind: 'file', path, data, mode });
    }
  }

  await readBranch('', 0);
  if (!manifestHash) throw new InstallError(409, 'A pasta do pacote precisa conter SKILL.md.');
  return { entries, fingerprint: hash.digest('hex'), manifestHash, owner };
}

function skillDestination(target: string, name: string): string {
  if (!/^[a-z0-9][a-z0-9._-]{0,63}$/iu.test(name) || !portableName(name)) {
    throw new InstallError(400, 'O nome do manifesto não pode ser usado como pasta de destino.');
  }
  return join(target, name);
}

function inside(directory: string, path: string): boolean {
  const difference = relative(pathKey(directory), pathKey(path));
  return difference !== '..' && !difference.startsWith(`..${sep}`) && !isAbsolute(difference);
}

async function publish(staging: string, destination: string, entries: Entry[], id: string) {
  await mkdir(staging);
  const folders = [staging];
  const files: string[] = [];
  try {
    const marker = join(staging, ownerFile);
    const owner = await open(marker, 'wx', 0o600);
    files.push(marker);
    try {
      await owner.writeFile(`${id}\n`, 'utf8');
      await owner.sync();
    } finally {
      await owner.close();
    }
    const manifest = entries.find(entry => entry.path === manifestFile);
    const ordered = entries.filter(entry => entry !== manifest);
    if (manifest) ordered.push(manifest);
    for (const entry of ordered) {
      const path = join(staging, entry.path);
      if (entry.kind === 'directory') {
        await mkdir(path);
        folders.push(path);
      } else {
        const handle = await open(path, 'wx', entry.mode);
        files.push(path);
        try {
          await handle.writeFile(entry.data);
        } finally {
          await handle.close();
        }
      }
    }
    // A cópia só entra nas origens descobertas pelos agentes depois que a árvore está pronta.
    await safeDirectory(dirname(destination));
    if (await existing(destination)) throw new InstallError(409, 'Já existe uma cópia da skill nesse destino.');
    try {
      await rename(staging, destination);
    } catch (error) {
      if (await existing(destination)) throw new InstallError(409, 'Já existe uma cópia da skill nesse destino.');
      throw error;
    }
  } catch (error) {
    for (const file of files.reverse()) await unlink(file).catch(() => undefined);
    for (const folder of folders.reverse()) await rmdir(folder).catch(() => undefined);
    throw error;
  }
}

async function checkedTree(root: string, fingerprint: string, owner: string) {
  const tree = await readTree(root);
  if (tree.owner !== undefined && tree.owner !== owner) {
    throw new InstallError(409, 'A pasta pertence a outra instalação.');
  }
  if (tree.fingerprint !== fingerprint) {
    throw new InstallError(409, 'Os arquivos da cópia gerenciada mudaram no disco. Revise a pasta antes de movê-la.');
  }
  return tree;
}

function registeredDestination(installation: Installation, target: InstallTarget): string {
  const destination = skillDestination(resolve(target.path), installation.name);
  if (!isAbsolute(target.path) || !isAbsolute(installation.path) || pathKey(destination) !== pathKey(installation.path)
    || installation.client !== target.client || !installationId.test(installation.id)) {
    throw new InstallError(409, 'A cópia gerenciada não corresponde ao destino registrado.');
  }
  return destination;
}

async function operationPaths(installation: Installation, target: InstallTarget, createArchive: boolean) {
  const destination = registeredDestination(installation, target);
  const directory = await safeDirectory(target.path);
  const archive = await safeDirectory(join(dirname(directory), archiveDirectory), createArchive);
  return { destination, backup: join(archive, installation.id) };
}

export async function installCopy(
  copy: SkillCopy,
  target: InstallTarget,
  beforePublish?: (prepared: PreparedInstallation) => void,
): Promise<PreparedInstallation> {
  if (!isAbsolute(copy.path) || basename(copy.path).toLowerCase() !== manifestFile.toLowerCase()) {
    throw new InstallError(400, 'Selecione uma skill com manifesto local.');
  }
  const destination = skillDestination(resolve(target.path), copy.name);
  const origin = dirname(copy.path);
  if (inside(origin, destination)) {
    throw new InstallError(409, 'Escolha um destino fora da pasta da skill de origem.');
  }
  const tree = await readTree(origin);
  if (tree.manifestHash !== copy.hash) {
    throw new InstallError(409, 'O manifesto mudou. Atualize o inventário antes de instalar.');
  }
  if (await targetExists(target.path) && await existing(destination)) {
    throw new InstallError(409, 'Já existe uma cópia da skill nesse destino.');
  }
  const installation: Installation = {
    id: randomUUID(), name: copy.name, client: target.client, path: destination,
    at: new Date().toISOString(), status: 'installed',
  };
  const prepared = { installation, fingerprint: tree.fingerprint };
  beforePublish?.(prepared);
  const directory = await safeDirectory(target.path, true);
  const stagingRoot = await safeDirectory(join(dirname(directory), archiveDirectory, 'staging'), true);
  await publish(join(stagingRoot, installation.id), destination, tree.entries, installation.id);
  return prepared;
}

export async function inspectInstall(
  installation: Installation,
  target: InstallTarget,
  fingerprint: string,
): Promise<InstallInspection> {
  const destination = registeredDestination(installation, target);
  if (!await targetExists(target.path)) return 'missing';
  const folder = await existing(destination);
  if (!folder) return 'missing';
  if (!folder.isDirectory() || folder.isSymbolicLink()) return 'foreign';

  const marker = join(destination, ownerFile);
  const info = await existing(marker);
  if (!info) return 'foreign';
  try {
    if (await readOwner(marker, info) !== installation.id) return 'foreign';
  } catch (error) {
    if (error instanceof InstallError) return 'foreign';
    throw error;
  }

  try {
    const tree = await readTree(destination);
    if (tree.owner !== installation.id) return 'foreign';
    return tree.fingerprint === fingerprint ? 'complete' : 'incomplete';
  } catch {
    return 'incomplete';
  }
}

export async function removeCopy(installation: Installation, target: InstallTarget, fingerprint: string): Promise<void> {
  const { destination, backup } = await operationPaths(installation, target, true);
  if (await existing(backup)) {
    if (await existing(destination)) throw new InstallError(409, 'Já existe uma cópia arquivada para esta instalação.');
    await checkedTree(backup, fingerprint, installation.id);
    return;
  }
  await checkedTree(destination, fingerprint, installation.id);
  await rename(destination, backup);
}

export async function restoreCopy(installation: Installation, target: InstallTarget, fingerprint: string): Promise<void> {
  const { destination, backup } = await operationPaths(installation, target, false);
  if (await existing(destination)) {
    if (await existing(backup)) throw new InstallError(409, 'Já existe uma cópia da skill nesse destino.');
    await checkedTree(destination, fingerprint, installation.id);
    return;
  }
  await checkedTree(backup, fingerprint, installation.id);
  if (await existing(destination)) throw new InstallError(409, 'Já existe uma cópia da skill nesse destino.');
  await rename(backup, destination);
}
