import { useEffect, useRef, type ReactNode } from 'react';
import { Check, Copy, ExternalLink, Star, X } from 'lucide-react';
import { clientLabels, type Client, type Exposure, type InstallTarget, type Scope } from '../shared/model';

export const clients: Client[] = ['codex', 'claude', 'gemini', 'minimax'];

const scopeLabels: Record<Scope, string> = {
  workspace: 'projeto', user: 'usuário', plugin: 'plugin', system: 'sistema',
};

export const exposureLabels: Record<Exposure['state'], string> = {
  confirmed: 'Confirmada pelo cliente',
  'on-disk': 'Encontrada em disco',
  disabled: 'Desativada',
  cache: 'Em cache',
};

const formatter = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

export function dateLabel(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : formatter.format(date);
}

export function pathFor(target: InstallTarget, name: string): string {
  const separator = target.path.includes('\\') ? '\\' : '/';
  return `${target.path.replace(/[\\/]$/, '')}${separator}${name}`;
}

export function ExposureBadge({ exposure }: { exposure: Exposure }) {
  return (
    <span className="badge" data-state={exposure.state} title={exposureLabels[exposure.state]}>
      {clientLabels[exposure.client]} · {scopeLabels[exposure.scope]}
    </span>
  );
}

export function FavoriteButton({ name, favorite, busy, toggle }: {
  name: string; favorite: boolean; busy: boolean; toggle: () => void;
}) {
  const label = favorite ? `Remover ${name} das favoritas` : `Favoritar ${name}`;
  return (
    <button className="icon-button favorite-button" type="button" aria-label={label} title={label}
      aria-pressed={favorite} disabled={busy} onClick={toggle}>
      <Star size={21} aria-hidden="true" fill={favorite ? 'currentColor' : 'none'} />
    </button>
  );
}

export function CopyButton({ label, value, copy, primary = false }: {
  label: string; value: string; copy: (value: string) => void; primary?: boolean;
}) {
  return (
    <button className={`button ${primary ? 'button-primary' : 'button-outline'}`} type="button" onClick={() => copy(value)}>
      <Copy size={16} aria-hidden="true" /> {label}
    </button>
  );
}

export function safeHttp(url: string | undefined): string | undefined {
  if (!url) return undefined;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}

export function OutLink({ href, children }: { href: string; children: ReactNode }) {
  const safe = safeHttp(href);
  if (!safe) return <>{children}</>;
  return <a href={safe} target="_blank" rel="noreferrer noopener">{children} <ExternalLink size={13} aria-hidden="true" /></a>;
}

export interface Confirmation {
  title: string;
  detail: string;
  path?: string;
  label: string;
  action: () => Promise<void>;
}

export function ConfirmationDialog({ confirmation, busy, close }: {
  confirmation: Confirmation; busy: boolean; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (!element.open) element.showModal();
    return () => element.close();
  }, []);

  return (
    <dialog className="dialog-card" ref={dialog} aria-labelledby="dialog-heading" onCancel={(event) => {
      event.preventDefault();
      if (!busy) close();
    }}>
      <div className="detail-title-row">
        <h2 id="dialog-heading" className="section-title">{confirmation.title}</h2>
        <button className="icon-button" aria-label="Fechar confirmação" disabled={busy} onClick={close}><X size={20} /></button>
      </div>
      <p>{confirmation.detail}</p>
      {confirmation.path && <code className="code-block">{confirmation.path}</code>}
      <div className="form-actions">
        <button className="button button-outline" type="button" disabled={busy} onClick={close} autoFocus>Cancelar</button>
        <button className="button button-primary" type="button" disabled={busy} onClick={() => void confirmation.action()}>
          <Check size={16} aria-hidden="true" /> {confirmation.label}
        </button>
      </div>
    </dialog>
  );
}
