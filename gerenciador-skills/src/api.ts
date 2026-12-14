import type { Annotation, Catalog, SkillDetail, UsageEntry } from '../shared/model';

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function isCatalog(value: unknown): value is Catalog {
  return object(value) && typeof value.scannedAt === 'string'
    && ['skills', 'sources', 'clients', 'workspaces', 'targets', 'installations'].every((key) => Array.isArray(value[key]));
}

export function isDetail(value: unknown): value is SkillDetail {
  return object(value) && typeof value.markdown === 'string' && object(value.copy) && 'curated' in value
    && ['usage', 'examples', 'resources', 'links'].every((key) => Array.isArray(value[key]));
}

export function isAnnotation(value: unknown): value is Annotation {
  return object(value) && typeof value.favorite === 'boolean' && typeof value.notes === 'string'
    && Array.isArray(value.tags) && value.tags.every((tag: unknown) => typeof tag === 'string');
}

export function isUsage(value: unknown): value is UsageEntry {
  return object(value) && typeof value.id === 'string' && typeof value.at === 'string'
    && typeof value.note === 'string' && value.kind === 'manual'
    && (value.client === 'codex' || value.client === 'claude' || value.client === 'gemini' || value.client === 'minimax');
}

export async function request<T>(
  path: string,
  isValid: (value: unknown) => value is T,
  options?: { method?: string; data?: unknown; signal?: AbortSignal },
): Promise<T> {
  const response = await fetch(path, {
    method: options?.method,
    signal: options?.signal,
    headers: options?.data === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: options?.data === undefined ? undefined : JSON.stringify(options.data),
  });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(object(data) && typeof data.error === 'string' ? data.error : `O servidor retornou ${response.status}.`);
  }
  if (!isValid(data)) throw new Error('A biblioteca recebeu uma resposta inesperada do servidor.');
  return data;
}

export function skillUrl(id: string): string {
  return `/api/skills/${encodeURIComponent(id)}`;
}
