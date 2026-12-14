export const clientLabels = {
  codex: 'Codex',
  claude: 'Claude Code',
  gemini: 'Gemini CLI',
  minimax: 'MiniMax',
} as const;

export type Client = keyof typeof clientLabels;
export type Scope = 'workspace' | 'user' | 'plugin' | 'system';
export type ExposureState = 'confirmed' | 'on-disk' | 'disabled' | 'cache';

export interface Workspace {
  id: string;
  path: string;
  label: string;
  fixed: boolean;
}

export interface Exposure {
  client: Client;
  scope: Scope;
  state: ExposureState;
  path: string;
  label: string;
  workspace?: string;
  invocationName?: string | null;
}

export interface SkillCopy {
  id: string;
  name: string;
  description: string;
  path: string;
  hash: string;
  updatedAt: string;
  exposures: Exposure[];
  warning?: string;
}

export interface Source {
  id: string;
  label: string;
  path: string;
  clients: Client[];
  scope: Scope;
  state: 'read' | 'missing' | 'error';
  count: number;
  message?: string;
}

export interface ClientInfo {
  client: Client;
  state: 'confirmed' | 'disk' | 'unavailable';
  message: string;
  docs: string;
}

export interface Inventory {
  copies: SkillCopy[];
  sources: Source[];
  clients: ClientInfo[];
}

export interface Example {
  title: string;
  context: string;
  steps: string[];
  result: string;
}

export interface CuratedGuide {
  summary: string;
  group: string;
  compatibility: string;
  limitations: string[];
  triggers: string[];
  calls: string[];
  calledBy: string[];
  examples: Example[];
}

export interface Annotation {
  favorite: boolean;
  notes: string;
  tags: string[];
}

export interface SkillCard {
  key: string;
  name: string;
  description: string;
  copies: SkillCopy[];
  annotation: Annotation;
  curated: boolean;
}

export interface UsageEntry {
  id: string;
  client: Client;
  at: string;
  note: string;
  kind: 'manual';
}

export interface SkillDocument {
  markdown: string;
  examples: { title: string; content: string }[];
  resources: { name: string; path: string }[];
  links: { title: string; url: string }[];
}

export interface SkillDetail extends SkillDocument {
  copy: SkillCopy;
  usage: UsageEntry[];
  curated: CuratedGuide | null;
}

export interface InstallTarget {
  id: string;
  client: Client;
  label: string;
  path: string;
  scope: 'workspace' | 'user';
}

export interface Installation {
  id: string;
  name: string;
  client: Client;
  path: string;
  at: string;
  status: 'installed' | 'removed';
}

export interface Catalog {
  skills: SkillCard[];
  sources: Source[];
  clients: ClientInfo[];
  workspaces: Workspace[];
  targets: InstallTarget[];
  installations: Installation[];
  scannedAt: string;
}
