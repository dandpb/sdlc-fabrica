import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { ChevronLeft } from 'lucide-react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { clientLabels, type Annotation, type Client, type ClientInfo, type Exposure, type InstallTarget, type SkillCard, type SkillCopy, type SkillDetail } from '../shared/model';
import { clients, CopyButton, dateLabel, ExposureBadge, exposureLabels, FavoriteButton, OutLink, pathFor, safeHttp } from './ui';

const tabs = [
  { id: 'overview', label: 'Visão geral' },
  { id: 'examples', label: 'Exemplos' },
  { id: 'install', label: 'Instalação' },
  { id: 'usage', label: 'Uso' },
] as const;
type Tab = (typeof tabs)[number]['id'];

function invocation(name: string, source: Exposure | undefined): string {
  const manual = source?.state !== 'disabled' && source?.state !== 'cache' ? source?.invocationName : null;
  if (source?.client === 'codex' && manual) {
    return name === 'fabrica-guia' ? `$${manual} Em que fase está <id> e qual é o próximo passo?` : `$${manual} <objetivo>`;
  }
  if (source?.client === 'claude' && manual) return `/${manual} <objetivo>`;
  return `Use a skill ${name} para ${name === 'fabrica-guia' ? 'explicar em que fase está <id> e qual é o próximo passo' : '<objetivo>'}.`;
}

function MarkdownText({ value }: { value: string }) {
  return (
    <div className="markdown">
      <Markdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={['img']}
        components={{ a: ({ href, children }) => {
          const safe = safeHttp(href);
          return safe ? <OutLink href={safe}>{children}</OutLink> : <>{children}</>;
        } }}>
        {value}
      </Markdown>
    </div>
  );
}

function manifestSteps(markdown: string): string[] {
  const prose = markdown.split(/^ {0,3}(?:`{3,}|~{3,}).*$/m).filter((_, index) => index % 2 === 0).join('\n');
  return [...prose.matchAll(/^\d+[.)][ \t]+(.+)$/gm)].slice(0, 3).map(([, step = '']) => {
    const text = step.trim();
    return text.match(/^.*?[.!?](?=\s|$)/)?.[0] ?? text;
  });
}

export function InstallForm({ copy, targets, busy, review }: {
  copy: SkillCopy; targets: InstallTarget[]; busy: boolean; review: (copy: SkillCopy, target: InstallTarget) => void;
}) {
  const [targetId, setTargetId] = useState('');
  const target = targets.find((item) => item.id === targetId);
  function requestReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (target) review(copy, target);
  }
  return (
    <form onSubmit={requestReview} className="meta-form">
      <label className="field">
        <span>Destino</span>
        <select value={target?.id ?? ''} onChange={(event) => setTargetId(event.currentTarget.value)} required>
          <option value="" disabled>Escolha o agente e o escopo</option>
          {targets.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      {target && <div><p>Caminho de instalação</p><code className="code-block">{pathFor(target, copy.name)}</code></div>}
      <div className="form-actions">
        <button type="submit" className="button button-primary" disabled={busy || !target}>Revisar instalação</button>
      </div>
    </form>
  );
}

function UsageForm({ allowed, busy, onUse }: {
  allowed: Client[]; busy: boolean; onUse: (client: Client, note: string) => Promise<boolean>;
}) {
  const [client, setClient] = useState<Client>(allowed[0] ?? 'codex');
  const [note, setNote] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (await onUse(client, note.trim())) setNote('');
  }
  return (
    <form className="meta-form" onSubmit={(event) => void submit(event)}>
      <div className="field-row">
        <label className="field"><span>Agente</span>
          <select value={client} onChange={(event) => {
            const next = clients.find((option) => option === event.currentTarget.value);
            if (next) setClient(next);
          }}>
            {clients.map((option) => <option key={option} value={option}>{clientLabels[option]}</option>)}
          </select>
        </label>
        <label className="field"><span>Observação (opcional)</span>
          <input value={note} maxLength={500} placeholder="Contexto ou resultado" onChange={(event) => setNote(event.currentTarget.value)} />
        </label>
      </div>
      <div className="form-actions"><button type="submit" className="button button-outline" disabled={busy}>Registrar uso</button></div>
    </form>
  );
}

function AnnotationForm({ annotation, busy, update }: {
  annotation: Annotation; busy: boolean; update: (patch: Partial<Annotation>) => Promise<boolean>;
}) {
  const [notes, setNotes] = useState(annotation.notes);
  const [tags, setTags] = useState(annotation.tags.join(', '));
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const uniqueTags = [...new Set(tags.split(',').map((tag) => tag.trim()).filter(Boolean))];
    if (await update({ notes: notes.trim(), tags: uniqueTags })) setTags(uniqueTags.join(', '));
  }
  return (
    <form className="meta-form" onSubmit={(event) => void submit(event)}>
      <label className="field"><span>Anotações</span>
        <textarea rows={3} maxLength={4000} value={notes} onChange={(event) => setNotes(event.currentTarget.value)} />
      </label>
      <label className="field"><span>Tags separadas por vírgula</span>
        <input value={tags} maxLength={280} placeholder="fábrica, verificação" onChange={(event) => setTags(event.currentTarget.value)} />
      </label>
      <div className="form-actions">
        <button type="submit" className="button button-outline" disabled={busy || (annotation.notes === notes && annotation.tags.join(', ') === tags)}>Salvar anotações</button>
      </div>
    </form>
  );
}

function Related({ title, names, onRelated }: { title: string; names: string[]; onRelated: (name: string) => void }) {
  if (!names.length) return null;
  return (
    <section className="content-section">
      <h3 className="section-title">{title}</h3>
      <div className="related-list">
        {names.map((name) => <button className="button button-outline button-small" type="button" key={name} onClick={() => onRelated(name)}>{name}</button>)}
      </div>
    </section>
  );
}

interface DetailProps {
  card: SkillCard;
  active: SkillCopy;
  copies: SkillCopy[];
  detail: SkillDetail | null;
  problem: string | null;
  busy: boolean;
  targets: InstallTarget[];
  clientInfo: ClientInfo[];
  preferred: Client | null;
  onBack: () => void;
  onCopyChange: (id: string) => void;
  onRelated: (name: string) => void;
  onCopy: (value: string) => void;
  onFavorite: () => void;
  onUpdate: (patch: Partial<Annotation>) => Promise<boolean>;
  onUse: (client: Client, note: string) => Promise<boolean>;
  onReview: (copy: SkillCopy, target: InstallTarget) => void;
  onReload: () => void;
}

export function Detail(props: DetailProps) {
  const { card, active, copies, detail, problem, busy, targets, clientInfo, preferred, onBack, onCopyChange, onRelated,
    onCopy, onFavorite, onUpdate, onUse, onReview, onReload } = props;
  const [tab, setTab] = useState<Tab>('overview');
  const [selectedClient, setSelectedClient] = useState<Client | null>(null);
  const available = [...new Set(active.exposures.map((exposure) => exposure.client))];
  const automatic = preferred && available.includes(preferred) ? preferred : available[0] ?? 'codex';
  const client = selectedClient && available.includes(selectedClient) ? selectedClient : automatic;
  const uniqueExposures = active.exposures.filter((exposure, index, entries) => entries.findIndex((other) =>
    other.client === exposure.client && other.scope === exposure.scope) === index);
  const source = active.exposures.find((exposure) => exposure.client === client && exposure.state === 'confirmed')
    ?? active.exposures.find((exposure) => exposure.client === client);
  const prompt = invocation(active.name, source);

  function handleTabs(event: KeyboardEvent<HTMLDivElement>) {
    const position = tabs.findIndex((item) => item.id === tab);
    const navigate = { ArrowRight: (position + 1) % tabs.length, ArrowLeft: (position + tabs.length - 1) % tabs.length,
      Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(navigate, event.key)) return;
    event.preventDefault();
    const next = Object.entries(navigate).find(([key]) => key === event.key)?.[1];
    if (next === undefined || !tabs[next]) return;
    setTab(tabs[next].id);
    event.currentTarget.querySelectorAll('button').item(next)?.focus();
  }

  function content(): ReactNode {
    if (problem) return <div className="notice" data-kind="error" role="alert"><p>{problem}</p>
      <button type="button" className="button button-outline" onClick={onReload}>Tentar novamente</button></div>;
    if (!detail) {
      return <p className="empty-state" role="status">Abrindo a skill…</p>;
    }
    const curated = detail.curated;
    const steps = manifestSteps(detail.markdown);

    if (tab === 'examples') return (
      <>
        {curated && <section className="content-section">
          <h3 className="section-title">Exemplos da Vila pstack</h3>
          <div className="example-list">
            {curated.examples.map((example) => (
              <article className="example-card" key={example.title}>
                <h4>{example.title}</h4>
                <p>{example.context}</p>
                {example.steps.length > 0 && <ol>{example.steps.map((step, index) => <li key={index}>{step}</li>)}</ol>}
                {example.result && <p><strong>Resultado esperado</strong> {example.result}</p>}
              </article>
            ))}
          </div>
          {curated.triggers.length > 0 && <div className="content-section">
            <h3 className="section-title">Gatilhos documentados</h3>
            <ul className="related-list">{curated.triggers.map((trigger) => <li key={trigger}><code>{trigger}</code></li>)}</ul>
          </div>}
          <Related title="Usa ou chama" names={curated.calls} onRelated={onRelated} />
          <Related title="É usada por" names={curated.calledBy} onRelated={onRelated} />
        </section>}
        {detail.examples.length > 0 && <section className="content-section">
          <h3 className="section-title">Exemplos do manifesto</h3>
          <div className="example-list">{detail.examples.map((example, index) => <article key={index} className="example-card">
            <h4>{example.title}</h4><MarkdownText value={example.content} />
          </article>)}</div>
        </section>}
        {!curated?.examples.length && !detail.examples.length && <section className="content-section">
          <h3 className="section-title">Sugestão para experimentar</h3>
          <p>Preencha o objetivo e execute o pedido no agente escolhido.</p>
          <code className="code-block">{prompt}</code>
          <CopyButton label="Copiar exemplo" value={prompt} copy={onCopy} />
        </section>}
      </>
    );

    if (tab === 'install') return (
      <>
        <section className="content-section">
          <h3 className="section-title">Onde foi encontrada</h3>
          <ul className="origin-list">{active.exposures.map((exposure, index) => <li className="origin-row" key={index}>
            <div><strong>{clientLabels[exposure.client]}</strong><p>{exposure.label}</p>
              {exposure.workspace && <p className="path-text">Projeto consultado: {exposure.workspace}</p>}</div>
            <div><span className="badge" data-state={exposure.state}>{exposureLabels[exposure.state]}</span>
              <p className="path-text">{exposure.path}</p></div>
          </li>)}</ul>
        </section>
        <section className="content-section">
          <h3 className="section-title">Instalar uma cópia</h3>
          <InstallForm key={active.id} copy={active} targets={targets} busy={busy} review={onReview} />
        </section>
        <section className="content-section">
          <h3 className="section-title">Documentação dos agentes</h3>
          <ul className="origin-list">{clientInfo.map((info) => <li key={info.client}><OutLink href={info.docs}>{clientLabels[info.client]}</OutLink></li>)}</ul>
        </section>
      </>
    );

    if (tab === 'usage') return (
      <>
        <section className="content-section">
          <h3 className="section-title">Histórico de uso</h3>
          <p>Registros manuais feitos depois de experimentar a skill em um agente.</p>
          {detail.usage.length === 0 ? <p className="empty-state">Nenhum uso registrado.</p> : <ul className="origin-list">
            {detail.usage.map((entry) => <li className="origin-row" key={entry.id}>
              <div><strong>{clientLabels[entry.client]}</strong>{entry.note && <p>{entry.note}</p>}</div>
              <time dateTime={entry.at}>{dateLabel(entry.at)}</time>
            </li>)}
          </ul>}
          <UsageForm allowed={available} busy={busy} onUse={onUse} />
        </section>
        <section className="content-section">
          <h3 className="section-title">Anotações e tags</h3>
          <AnnotationForm key={card.key} annotation={card.annotation} busy={busy} update={onUpdate} />
        </section>
      </>
    );

    return (
      <>
        <section className="content-section">
          <h3 className="section-title">{steps.length || curated ? 'Como funciona' : 'Experimente no agente'}</h3>
          {steps.length > 0 && <MarkdownText value={steps.map((step, index) => `${index + 1}. ${step}`).join('\n')} />}
          {curated && <>
            {curated.compatibility && <p><strong>Curadoria da Vila pstack</strong> · Compatibilidade com MiniMax: {curated.compatibility}.</p>}
            {curated.limitations.length > 0 && <ul>{curated.limitations.map((limit, index) => <li key={index}>{limit}</li>)}</ul>}
          </>}
          {(available.length > 1 || preferred) && <label className="field invocation-client">
            <span>Agente para invocação</span>
            <select value={client} onChange={(event) => {
              const next = available.find((option) => option === event.currentTarget.value);
              if (next) setSelectedClient(next);
            }}>
              {available.map((option) => <option key={option} value={option}>{clientLabels[option]}</option>)}
            </select>
          </label>}
          {source?.state === 'cache' && <p className="notice">Esta cópia está em cache. Confira a disponibilidade no agente antes de usá-la.</p>}
          {source?.state === 'disabled' && <p className="notice">Esta origem está desativada no agente.</p>}
          <code className="code-block">{prompt}</code>
          <CopyButton label="Copiar invocação" value={prompt} copy={onCopy} primary />
        </section>
        <section className="content-section">
          <h3 className="section-title">Arquivo da skill</h3>
          <code className="code-block" title={active.path}>{active.path}</code>
          {detail.markdown && <details className="source-details">
            <summary>Ler manifesto completo</summary><MarkdownText value={detail.markdown} />
          </details>}
          {detail.resources.length > 0 && <details className="source-details">
            <summary>Arquivos de apoio ({detail.resources.length})</summary>
            <ul>{detail.resources.map((resource) => <li key={resource.path} title={resource.path}>
              <code>{resource.name}</code>{' '}
              <button className="button button-outline button-small" type="button" aria-label={`Copiar caminho de ${resource.name}`}
                onClick={() => onCopy(resource.path)}>Copiar caminho</button>
            </li>)}</ul>
          </details>}
          {detail.links.length > 0 && <details className="source-details">
            <summary>Links do manifesto ({detail.links.length})</summary>
            <ul>{detail.links.map((link, index) => <li key={index}><OutLink href={link.url}>{link.title}</OutLink></li>)}</ul>
          </details>}
        </section>
      </>
    );
  }

  return (
    <article className="detail-pane" aria-label={`Detalhe de ${card.name}`}>
      <header className="detail-head">
        <button type="button" className="button button-outline mobile-back" onClick={onBack}><ChevronLeft size={16} aria-hidden="true" /> Voltar</button>
        <div className="detail-title-row">
          <h2 className="detail-title" tabIndex={-1}>{card.name}</h2>
          <FavoriteButton name={card.name} favorite={card.annotation.favorite} busy={busy} toggle={onFavorite} />
        </div>
        <div className="badge-list">
          {uniqueExposures.slice(0, 5).map((exposure) => <ExposureBadge key={`${exposure.client}/${exposure.scope}`} exposure={exposure} />)}
          {card.annotation.tags.map((tag) => <span className="badge" key={tag}>{tag}</span>)}
        </div>
        {card.description && <p className="detail-description">{card.description}</p>}
        {active.warning && <p className="notice">{active.warning}</p>}
        {copies.length > 1 && <label className="field copy-picker"><span>Cópia do arquivo</span>
          <select value={active.id} onChange={(event) => onCopyChange(event.currentTarget.value)}>
            {copies.map((copy) => <option value={copy.id} key={copy.id}>{copy.path}</option>)}
          </select>
        </label>}
      </header>
      <div className="detail-tabs" role="tablist" aria-label="Informações da skill" onKeyDown={handleTabs}>
        {tabs.map((item) => <button className="tab-button" key={item.id} type="button" role="tab"
          aria-selected={tab === item.id} aria-controls="skill-panel" id={`tab-${item.id}`}
          tabIndex={tab === item.id ? 0 : -1} onClick={() => setTab(item.id)}>{item.label}</button>)}
      </div>
      <div className="detail-body" id="skill-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
        {content()}
      </div>
    </article>
  );
}
