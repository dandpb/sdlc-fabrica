import { randomUUID } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { basename, dirname } from 'node:path';
import { DatabaseSync, type SQLOutputValue } from 'node:sqlite';
import { clientLabels, type Annotation, type Client, type InstallTarget, type Installation, type UsageEntry, type Workspace } from '../shared/model.ts';

interface ManagedInstallation {
  installation: Installation;
  target: InstallTarget;
  fingerprint: string;
}

interface PendingInstallation extends ManagedInstallation {
  ownerPid: number;
}

const installationSchema = `
  id TEXT PRIMARY KEY, name TEXT NOT NULL, client TEXT NOT NULL, path TEXT NOT NULL, at TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('installed', 'removed')), fingerprint TEXT NOT NULL,
  target_id TEXT NOT NULL, target_path TEXT NOT NULL, target_label TEXT NOT NULL, target_scope TEXT NOT NULL
`;
const installationColumns = 'id, name, client, path, at, status, fingerprint, target_id, target_path, target_label, target_scope';

type Row = Record<string, SQLOutputValue>;

function stringColumn(row: Row, key: string): string {
  const value = row[key];
  if (typeof value !== 'string') throw new Error(`Coluna inválida: ${key}.`);
  return value;
}

function stringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item: unknown) => typeof item === 'string');
}

export function isClient(value: unknown): value is Client {
  return typeof value === 'string' && Object.hasOwn(clientLabels, value);
}

function clientColumn(row: Row, key: string): Client {
  const value = row[key];
  if (!isClient(value)) throw new Error(`Cliente inválido: ${key}.`);
  return value;
}

export function pathKey(path: string): string {
  return process.platform === 'win32' ? path.toLowerCase() : path;
}

function annotation(row?: Row): Annotation {
  if (!row) return { favorite: false, notes: '', tags: [] };
  const tags: unknown = JSON.parse(stringColumn(row, 'tags'));
  if (!stringList(tags)) throw new Error('Etiquetas inválidas no SQLite.');
  return { favorite: row.favorite === 1, notes: stringColumn(row, 'notes'), tags };
}

function workspace(row: Row): Workspace {
  return { id: stringColumn(row, 'id'), path: stringColumn(row, 'path'), label: stringColumn(row, 'label'), fixed: false };
}

function managedInstallation(row: Row): ManagedInstallation {
  const client = clientColumn(row, 'client');
  const status = row.status;
  const scope = row.target_scope;
  if (status !== 'installed' && status !== 'removed') throw new Error('Estado de instalação inválido.');
  if (scope !== 'user' && scope !== 'workspace') throw new Error('Escopo de instalação inválido.');
  return {
    installation: {
      id: stringColumn(row, 'id'),
      name: stringColumn(row, 'name'),
      path: stringColumn(row, 'path'),
      at: stringColumn(row, 'at'),
      client,
      status,
    },
    target: {
      id: stringColumn(row, 'target_id'),
      path: stringColumn(row, 'target_path'),
      label: stringColumn(row, 'target_label'),
      scope,
      client,
    },
    fingerprint: stringColumn(row, 'fingerprint'),
  };
}

export class Store {
  private readonly db: DatabaseSync;

  constructor(file: string) {
    mkdirSync(dirname(file), { recursive: true });
    this.db = new DatabaseSync(file);
    this.db.exec(`
      PRAGMA busy_timeout = 5000;
      PRAGMA journal_mode = WAL;
      CREATE TABLE IF NOT EXISTS annotations (
        skill_key TEXT PRIMARY KEY, favorite INTEGER NOT NULL, notes TEXT NOT NULL, tags TEXT NOT NULL
      ) STRICT;
      CREATE TABLE IF NOT EXISTS workspaces (
        id TEXT PRIMARY KEY, path TEXT NOT NULL, path_key TEXT NOT NULL UNIQUE, label TEXT NOT NULL
      ) STRICT;
      CREATE TABLE IF NOT EXISTS usage (
        id TEXT PRIMARY KEY, skill_key TEXT NOT NULL, client TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL
      ) STRICT;
      CREATE INDEX IF NOT EXISTS usage_skill ON usage (skill_key, at);
      CREATE TABLE IF NOT EXISTS installations (${installationSchema}) STRICT;
      CREATE TABLE IF NOT EXISTS pending_installations (
        ${installationSchema}, path_key TEXT NOT NULL UNIQUE, owner_pid INTEGER NOT NULL
      ) STRICT;
    `);
  }

  close(): void {
    this.db.close();
  }

  annotations(): Map<string, Annotation> {
    return new Map(this.db.prepare('SELECT * FROM annotations').all()
      .map((record) => [stringColumn(record, 'skill_key'), annotation(record)]));
  }

  updateAnnotation(key: string, changes: Partial<Annotation>): Annotation {
    const saved = this.db.prepare(`
      INSERT INTO annotations (skill_key, favorite, notes, tags)
      VALUES ($key, COALESCE($favorite, 0), COALESCE($notes, ''), COALESCE($tags, '[]'))
      ON CONFLICT(skill_key) DO UPDATE SET favorite=COALESCE($favorite, annotations.favorite),
        notes=COALESCE($notes, annotations.notes), tags=COALESCE($tags, annotations.tags)
      RETURNING favorite, notes, tags
    `).get({
      $key: key,
      $favorite: changes.favorite === undefined ? null : Number(changes.favorite),
      $notes: changes.notes ?? null,
      $tags: changes.tags === undefined ? null : JSON.stringify(changes.tags),
    });
    if (!saved) throw new Error('Não foi possível salvar a anotação.');
    return annotation(saved);
  }

  workspaces(): Workspace[] {
    return this.db.prepare('SELECT * FROM workspaces ORDER BY label, path').all().map(workspace);
  }

  addWorkspace(path: string): Workspace {
    const id = randomUUID();
    this.db.prepare(`
      INSERT INTO workspaces (id, path, path_key, label) VALUES (?, ?, ?, ?)
      ON CONFLICT(path_key) DO NOTHING
    `).run(id, path, pathKey(path), basename(path) || path);
    const row = this.db.prepare('SELECT * FROM workspaces WHERE path_key = ?').get(pathKey(path));
    if (!row) throw new Error('Não foi possível salvar o projeto.');
    return workspace(row);
  }

  deleteWorkspace(id: string): boolean {
    return Number(this.db.prepare('DELETE FROM workspaces WHERE id = ?').run(id).changes) > 0;
  }

  usage(key: string): UsageEntry[] {
    return this.db.prepare('SELECT * FROM usage WHERE skill_key = ? ORDER BY at DESC, rowid DESC LIMIT 100').all(key)
      .map((row) => ({
        id: stringColumn(row, 'id'), client: clientColumn(row, 'client'), at: stringColumn(row, 'at'),
        note: stringColumn(row, 'note'), kind: 'manual',
      }));
  }

  addUsage(key: string, client: Client, note: string): UsageEntry {
    const usage: UsageEntry = { id: randomUUID(), client, note, at: new Date().toISOString(), kind: 'manual' };
    this.db.prepare('INSERT INTO usage (id, skill_key, client, at, note) VALUES (?, ?, ?, ?, ?)')
      .run(usage.id, key, client, usage.at, note);
    return usage;
  }

  installations(): Installation[] {
    return this.db.prepare('SELECT * FROM installations ORDER BY at DESC, rowid DESC').all()
      .map((row) => managedInstallation(row).installation);
  }

  installation(id: string): ManagedInstallation | null {
    const row = this.db.prepare('SELECT * FROM installations WHERE id = ?').get(id);
    return row ? managedInstallation(row) : null;
  }

  stageInstallation({ installation, target, fingerprint }: ManagedInstallation): void {
    this.db.prepare(`
      INSERT INTO pending_installations (${installationColumns}, path_key, owner_pid)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(installation.id, installation.name, installation.client, installation.path, installation.at,
      installation.status, fingerprint, target.id, target.path, target.label, target.scope,
      pathKey(installation.path), process.pid);
  }

  pendingInstallations(): PendingInstallation[] {
    return this.db.prepare('SELECT * FROM pending_installations').all().map((row) => {
      if (typeof row.owner_pid !== 'number') throw new Error('Proprietário da operação inválido.');
      return { ...managedInstallation(row), ownerPid: row.owner_pid };
    });
  }

  hasPendingInstallation(path: string): boolean {
    return Boolean(this.db.prepare('SELECT id FROM pending_installations WHERE path_key = ?').get(pathKey(path)));
  }

  discardPendingInstallation(id: string): void {
    this.db.prepare('DELETE FROM pending_installations WHERE id = ?').run(id);
  }

  finishInstallation(id: string): void {
    this.db.exec('BEGIN IMMEDIATE');
    try {
      this.db.prepare(`
        INSERT INTO installations (${installationColumns})
        SELECT ${installationColumns} FROM pending_installations WHERE id = ? ON CONFLICT(id) DO NOTHING
      `).run(id);
      this.discardPendingInstallation(id);
      this.db.exec('COMMIT');
    } catch (error) {
      this.db.exec('ROLLBACK');
      throw error;
    }
  }

  setInstallationStatus(id: string, status: Installation['status']): void {
    this.db.prepare('UPDATE installations SET status = ? WHERE id = ?').run(status, id);
  }
}
