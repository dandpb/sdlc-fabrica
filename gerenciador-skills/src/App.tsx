import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { BookOpen, Download, FolderOpen, Layers3, LibraryBig, Map, RefreshCw, Search, Star, X } from 'lucide-react';
import { clientLabels, type Annotation, type Catalog, type Client, type Installation, type InstallTarget, type SkillCard,
  type SkillCopy, type SkillDetail, type Workspace } from '../shared/model';
import { isAnnotation, isCatalog, isDetail, isUsage, request, skillUrl } from './api';
import { Detail, InstallForm } from './Detail';
import { clients, ConfirmationDialog, dateLabel, FavoriteButton, OutLink, pathFor, type Confirmation } from './ui';

const Village = lazy(() => import('./Village').then(({ Village: component }) => ({ default: component })));

const pages = [
  { id: 'catalog', label: 'Catálogo', description: 'Encontre, entenda e gerencie as skills da sua máquina.', icon: BookOpen },
  { id: 'village', label: 'Vila', description: 'Explore os pacotes e veja como as skills se relacionam.', icon: Map },
  { id: 'favorites', label: 'Favoritas', description: 'Acesse as skills que você marcou para consultar de novo.', icon: Star },
  { id: 'sources', label: 'Origens', description: 'Pastas e clientes descobertos nesta máquina.', icon: Layers3 },
  { id: 'installations', label: 'Instalações', description: 'Cópias gerenciadas por esta biblioteca.', icon: Download },
] as const;
type Page = (typeof pages)[number]['id'];
type Notice = { kind: 'success' | 'error'; text: string };

const firstSkill = 'fabrica-guia';
const clientState = { confirmed: 'Consulta nativa', disk: 'Inventário em disco', unavailable: 'Disponibilidade não confirmada' } as const;
const sourceState = { read: 'Localizada', missing: 'Não localizada', error: 'Erro na leitura' } as const;

function matchText(value: string): string {
  return value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('pt-BR');
}

function listClients(card: SkillCard): Client[] {
  return [...new Set(card.copies.flatMap((copy) => copy.exposures.map((exposure) => exposure.client)))];
}

function keyMatches(card: SkillCard, name: string) {
  const expected = matchText(name);
  const key = matchText(card.key);
  const label = matchText(card.name);
  return [key, label].some((value) => value === expected || value === `pstack:${expected}` || value === `pstack-${expected}`);
}

function eligibleCopies(card: SkillCard | undefined, client: Client | null): SkillCopy[] {
  if (!card) return [];
  return client ? card.copies.filter((copy) => copy.exposures.some((exposure) => exposure.client === client)) : card.copies;
}

function Description({ card }: { card: SkillCard }) {
  return <>{card.description || 'Manifesto sem descrição.'}</>;
}

function Sources({ catalog, busy, add, remove }: {
  catalog: Catalog; busy: boolean; add: (path: string) => Promise<boolean>; remove: (workspace: Workspace) => void;
}) {
  const [path, setPath] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (path.trim() && await add(path.trim())) setPath('');
  }
  return (
    <div className="content-page">
      <section className="content-section" aria-label="Agentes">
        <ul className="origin-list">{catalog.clients.map((info) => (
          <li key={info.client} className="origin-row">
            <div><strong>{clientLabels[info.client]}</strong><p>{info.message}</p></div>
            <div><span className="badge" data-state={info.state}>{clientState[info.state]}</span><p><OutLink href={info.docs}>Documentação</OutLink></p></div>
          </li>
        ))}</ul>
      </section>
      <section className="content-section">
        <h2 className="section-title">Pastas de projetos</h2>
        <p>Adicione pastas para descobrir as skills usadas em cada projeto.</p>
        <form className="field-row" onSubmit={(event) => void submit(event)}>
          <label className="field"><span>Caminho do projeto</span>
            <input value={path} onChange={(event) => setPath(event.currentTarget.value)} placeholder="C:\Projetos\Exemplo" required />
          </label>
          <button className="button button-outline" type="submit" disabled={busy || !path.trim()}>Adicionar pasta</button>
        </form>
        <ul className="workspace-list">{catalog.workspaces.map((workspace) => (
          <li className="workspace-row" key={workspace.id}>
            <FolderOpen size={21} aria-hidden="true" />
            <div><strong>{workspace.label}</strong><p className="path-text">{workspace.path}</p></div>
            {workspace.fixed ? <span className="badge">Principal</span> : <button className="button button-outline button-small" type="button"
              aria-label={`Retirar ${workspace.label} do inventário`} onClick={() => remove(workspace)} disabled={busy}>Retirar do inventário</button>}
          </li>
        ))}</ul>
      </section>
      <section className="content-section">
        <h2 className="section-title">Pastas verificadas</h2>
        <ul className="origin-list">{catalog.sources.map((source) => (
          <li key={source.id} className="origin-row">
            <div><strong>{source.label}</strong><p className="path-text">{source.path}</p>{source.message && <p>{source.message}</p>}</div>
            <span className="badge" data-state={source.state}>{source.state === 'read' ? `${source.count} · ${sourceState.read}` : sourceState[source.state]}</span>
          </li>
        ))}</ul>
      </section>
    </div>
  );
}

function Installations({ catalog, busy, reviewInstall, change }: {
  catalog: Catalog; busy: boolean; reviewInstall: (copy: SkillCopy, target: InstallTarget) => void;
  change: (installation: Installation) => void;
}) {
  const [id, setId] = useState('');
  const copies = catalog.skills.flatMap((skill) => skill.copies);
  const copy = copies.find((item) => item.id === id);
  return (
    <div className="content-page">
      <section className="content-section" aria-label="Cópias gerenciadas">
        {catalog.installations.length === 0 ? <p className="empty-state">Nenhuma cópia instalada pela biblioteca.</p> :
          <div className="table-overflow">
            <table className="install-table">
              <thead><tr><th scope="col">Skill</th><th scope="col">Destino</th><th scope="col">Estado</th><th scope="col">Ações</th></tr></thead>
              <tbody>
                {catalog.installations.map((installation) => <tr key={installation.id}>
                  <th scope="row">{installation.name}</th>
                  <td><strong>{clientLabels[installation.client]}</strong><div className="path-text">{installation.path}</div></td>
                  <td><span className="badge" data-state={installation.status}>{installation.status === 'installed' ? 'Instalada' : 'Arquivada'}</span></td>
                  <td><button className="button button-outline button-small" type="button" disabled={busy}
                    onClick={() => change(installation)}>{installation.status === 'installed' ? 'Retirar cópia' : 'Restaurar cópia'}</button></td>
                </tr>)}
              </tbody>
            </table>
          </div>}
      </section>
      <section className="content-section">
        <h2 className="section-title">Instalar uma cópia</h2>
        <label className="field"><span>Skill</span>
          <select value={copy?.id ?? ''} onChange={(event) => setId(event.currentTarget.value)}>
            <option value="" disabled>Escolha uma skill do catálogo</option>
            {copies.map((item) => <option value={item.id} key={item.id}>{item.name} · {item.path}</option>)}
          </select>
        </label>
        {copy && <InstallForm key={copy.id} copy={copy} targets={catalog.targets} busy={busy} review={reviewInstall} />}
      </section>
    </div>
  );
}

export function App() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [page, setPage] = useState<Page>('catalog');
  const [query, setQuery] = useState('');
  const [client, setClient] = useState<Client | null>(null);
  const [key, setKey] = useState<string | null>(null);
  const [copyId, setCopyId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [detailProblem, setDetailProblem] = useState<{ id: string; message: string } | null>(null);
  const [detailRefresh, setDetailRefresh] = useState(0);
  const [visibleOnMobile, setVisibleOnMobile] = useState(false);
  const [busy, setBusy] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const lastRow = useRef<HTMLButtonElement | null>(null);
  const currentPage = pages.find((item) => item.id === page) ?? pages[0];
  const terms = matchText(query).split(/\s+/).filter(Boolean);
  const all = catalog?.skills ?? [];
  const cards = all.filter((card) => {
    if (page === 'favorites' && !card.annotation.favorite) return false;
    if (client && !listClients(card).includes(client)) return false;
    const text = matchText([card.key, card.name, card.description, ...card.annotation.tags, ...listClients(card).map((item) => clientLabels[item])].join(' '));
    return terms.every((part) => text.includes(part));
  }).sort((a, b) => Number(a.key !== firstSkill) - Number(b.key !== firstSkill) || a.name.localeCompare(b.name, 'pt-BR'));
  const card = cards.find((item) => item.key === key) ?? cards[0];
  const copies = eligibleCopies(card, client);
  const copy = page === 'catalog' || page === 'favorites' ? copies.find((item) => item.id === copyId) ?? copies[0] : undefined;
  const activeDetail = detail?.copy.id === copy?.id ? detail : null;
  const problem = detailProblem?.id === copy?.id ? detailProblem?.message ?? null : null;
  const copyToLoad = copy?.id;

  useEffect(() => {
    const controller = new AbortController();
    request('/api/catalog', isCatalog, { signal: controller.signal }).then(setCatalog).catch((error: unknown) => {
      if (!controller.signal.aborted) setLoadError(error instanceof Error ? error.message : 'Falha ao abrir a biblioteca.');
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!copyToLoad) return;
    const controller = new AbortController();
    request(skillUrl(copyToLoad), isDetail, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) {
        setDetail(data);
        setDetailProblem(null);
      }
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setDetailProblem({ id: copyToLoad, message: error instanceof Error ? error.message : 'Falha ao ler a skill.' });
    });
    return () => controller.abort();
  }, [copyToLoad, copy?.hash, detailRefresh]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), notice.kind === 'error' ? 9500 : 4200);
    return () => clearTimeout(timer);
  }, [notice]);

  function reportError(error: unknown) {
    setNotice({ kind: 'error', text: error instanceof Error ? error.message : 'Não foi possível concluir a operação.' });
  }

  async function mutate<T>(operation: () => Promise<T>, success: (data: T) => void, message: string): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    try {
      success(await operation());
      if (message) setNotice({ kind: 'success', text: message });
      return true;
    } catch (error) {
      reportError(error);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function rescan() {
    setScanning(true);
    await mutate(() => request('/api/rescan', isCatalog, { method: 'POST' }), (data) => {
      setCatalog(data);
      setLoadError(null);
      setDetailRefresh((current) => current + 1);
    }, 'Inventário atualizado.');
    setScanning(false);
  }

  function go(next: Page) {
    setPage(next);
    setVisibleOnMobile(false);
    setQuery('');
    setClient(null);
  }

  function openCard(current: SkillCard, row?: HTMLButtonElement) {
    setKey(current.key);
    setCopyId(null);
    setVisibleOnMobile(true);
    if (row) lastRow.current = row;
    if (window.matchMedia('(max-width: 900px)').matches) window.requestAnimationFrame(() => {
      document.querySelector<HTMLHeadingElement>('.detail-title')?.focus();
    });
  }

  function openRelated(name: string, copyId?: string) {
    const related = all.find((item) => item.key === name) ?? all.find((item) => keyMatches(item, name));
    if (!related) {
      setNotice({ kind: 'error', text: `O catálogo ainda não tem uma cópia de ${name}.` });
      return;
    }
    setPage('catalog');
    setClient(null);
    setQuery('');
    openCard(related);
    if (copyId && related.copies.some((copy) => copy.id === copyId)) setCopyId(copyId);
    window.requestAnimationFrame(() => document.querySelector<HTMLHeadingElement>('.detail-title')?.focus());
  }

  async function copyText(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice({ kind: 'success', text: 'Copiado.' });
    } catch (error) {
      reportError(error);
    }
  }

  function updateAnnotation(item: SkillCard, currentCopy: SkillCopy, patch: Partial<Annotation>, message: string) {
    return mutate(() => request(`${skillUrl(currentCopy.id)}/meta`, isAnnotation, { method: 'PATCH', data: patch }), (annotation) => {
      setCatalog((current) => current && { ...current, skills: current.skills.map((skill) => skill.key === item.key ? { ...skill, annotation } : skill) });
    }, message);
  }

  function favorite(item: SkillCard) {
    const currentCopy = item.copies[0];
    if (currentCopy) void updateAnnotation(item, currentCopy, { favorite: !item.annotation.favorite },
      item.annotation.favorite ? 'Removida das favoritas.' : 'Skill adicionada às favoritas.');
  }

  function useSkill(currentCopy: SkillCopy, selected: Client, note: string) {
    return mutate(() => request(`${skillUrl(currentCopy.id)}/usage`, isUsage, { method: 'POST', data: { client: selected, note } }), (entry) => {
      setDetail((current) => current?.copy.id === currentCopy.id ? { ...current, usage: [entry, ...current.usage] } : current);
    }, 'Uso registrado.');
  }

  function catalogChange(path: string, method: string, message: string, data?: unknown) {
    return mutate(() => request(path, isCatalog, { method, data }), (result) => {
      setCatalog(result);
      setDetailRefresh((version) => version + 1);
    }, message);
  }

  function reviewInstall(currentCopy: SkillCopy, target: InstallTarget) {
    setConfirmation({ title: 'Instalar uma cópia?', detail: `A cópia de ${currentCopy.name} ficará em ${target.label}. Confira a descoberta no agente na próxima sessão.`,
      path: pathFor(target, currentCopy.name), label: 'Instalar cópia', action: async () => {
        const ok = await catalogChange('/api/installations', 'POST', 'Cópia instalada.', { skillId: currentCopy.id, targetId: target.id });
        setConfirmation(null);
        if (ok) go('installations');
      } });
  }

  function changeInstallation(installation: Installation) {
    const removing = installation.status === 'installed';
    const url = `/api/installations/${encodeURIComponent(installation.id)}`;
    setConfirmation({ title: removing ? 'Retirar esta cópia?' : 'Restaurar esta cópia?',
      detail: removing ? 'A biblioteca arquivará a cópia e você poderá restaurá-la por aqui.' : 'A cópia retornará ao destino original se o caminho estiver livre.',
      path: installation.path, label: removing ? 'Retirar cópia' : 'Restaurar cópia', action: async () => {
        await catalogChange(removing ? url : `${url}/restore`, removing ? 'DELETE' : 'POST', removing ? 'Cópia arquivada.' : 'Cópia restaurada.');
        setConfirmation(null);
      } });
  }

  function removeSource(workspace: Workspace) {
    setConfirmation({ title: 'Retirar projeto do inventário?', detail: 'A biblioteca deixará de buscar skills neste projeto e preservará os arquivos da pasta.',
      path: workspace.path, label: 'Retirar do inventário', action: async () => {
        await catalogChange(`/api/workspaces/${encodeURIComponent(workspace.id)}`, 'DELETE', 'Projeto retirado do inventário.');
        setConfirmation(null);
      } });
  }

  function backToList() {
    setVisibleOnMobile(false);
    window.requestAnimationFrame(() => (lastRow.current?.isConnected ? lastRow.current : search.current)?.focus());
  }

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Biblioteca">
        <button className="brand" type="button" aria-label="Biblioteca de skills, abrir catálogo" onClick={() => go('catalog')}>
          <span className="brand-mark"><LibraryBig size={29} aria-hidden="true" /></span><span className="brand-label"><span>Biblioteca</span><span>de skills</span></span>
        </button>
        <nav aria-label="Navegação principal" className="nav-list">
          {pages.map(({ id, label, icon: Icon }) => <button type="button" className="nav-item" key={id} data-active={page === id}
            aria-current={page === id ? 'page' : undefined} onClick={() => go(id)}><Icon size={21} aria-hidden="true" /> {label}</button>)}
        </nav>
        <div className="sidebar-foot"><span>Inventário local</span>{catalog && <time dateTime={catalog.scannedAt}>{dateLabel(catalog.scannedAt)}</time>}</div>
      </aside>
      <main className="main-area">
        <header className="page-header">
          <div><h1 className="page-title">{currentPage.label}</h1><p className="page-description">{currentPage.description}</p></div>
          <button className="button button-outline" type="button" disabled={busy} onClick={() => void rescan()}>
            <RefreshCw size={18} aria-hidden="true" /> {scanning ? 'Atualizando…' : 'Atualizar'}
          </button>
        </header>
        {!catalog ? <div className="content-page">{loadError ? <p className="notice" data-kind="error" role="alert">{loadError}</p> :
          <p className="empty-state" role="status">Lendo o inventário da máquina…</p>}</div> :
          page === 'village' ? <Suspense fallback={<p className="empty-state" role="status">Abrindo a vila de skills…</p>}>
            <Village skills={catalog.skills} onOpen={openRelated} />
          </Suspense> :
          page === 'sources' ? <Sources catalog={catalog} busy={busy} add={(path) => catalogChange('/api/workspaces', 'POST', 'Projeto adicionado.', { path })} remove={removeSource} /> :
          page === 'installations' ? <Installations catalog={catalog} busy={busy} reviewInstall={reviewInstall} change={changeInstallation} /> :
          <div className="catalog-grid" data-detail-open={Boolean(visibleOnMobile && copy)}>
            <section className="catalog-pane" aria-label="Lista de skills">
              <div className="catalog-tools">
                <div className="search-box">
                  <Search size={21} aria-hidden="true" />
                  <input ref={search} type="search" value={query} placeholder="Buscar por nome ou descrição" aria-label="Buscar por nome ou descrição"
                    onChange={(event) => { setQuery(event.currentTarget.value); setVisibleOnMobile(false); }} />
                  {query && <button className="icon-button" type="button" aria-label="Limpar busca" onClick={() => { setQuery(''); search.current?.focus(); }}><X size={16} /></button>}
                </div>
                <div className="filter-list" aria-label="Filtrar por agente">
                  <button type="button" className="filter-button" aria-pressed={!client} onClick={() => { setClient(null); setVisibleOnMobile(false); }}>Todas</button>
                  {clients.map((item) => <button type="button" className="filter-button" key={item} aria-pressed={client === item}
                    onClick={() => { setClient(item); setCopyId(null); setVisibleOnMobile(false); }}>{clientLabels[item]}</button>)}
                </div>
                <p className="results-meta" role="status">{cards.length === 1 ? '1 skill' : `${cards.length} skills`}</p>
              </div>
              {cards.length === 0 ? <p className="empty-state">{page === 'favorites' && !all.some((item) => item.annotation.favorite)
                ? 'Use a estrela no catálogo para guardar uma skill aqui.' : 'Nenhuma skill corresponde à busca e aos filtros.'}</p> :
                <ul className="skill-list">{cards.map((item) => {
                  const locations = listClients(item);
                  const label = client ? clientLabels[client] : locations[0] ? clientLabels[locations[0]] : 'Local';
                  return <li className="skill-row" key={item.key} data-selected={card?.key === item.key}>
                    <button type="button" className="skill-row-button" aria-current={card?.key === item.key ? 'true' : undefined}
                      onClick={(event) => openCard(item, event.currentTarget)}>
                      <BookOpen size={26} className="skill-icon" aria-hidden="true" />
                      <span className="skill-row-text"><strong className="skill-name">{item.name}</strong>
                        <span className="skill-description"><Description card={item} /></span></span>
                      <span className="badge-list"><span className="badge" title={locations.map((entry) => clientLabels[entry]).join(', ')}>
                        {label}{!client && locations.length > 1 ? ` +${locations.length - 1}` : ''}
                      </span></span>
                    </button>
                    <FavoriteButton name={item.name} favorite={item.annotation.favorite} busy={busy} toggle={() => favorite(item)} />
                  </li>;
                })}</ul>}
            </section>
            {card && copy ? <Detail key={card.key} card={card} active={copy} copies={copies} detail={activeDetail} problem={problem} busy={busy}
              targets={catalog.targets} clientInfo={catalog.clients} preferred={client} onBack={backToList} onCopyChange={setCopyId}
              onRelated={openRelated} onCopy={(value) => void copyText(value)} onFavorite={() => favorite(card)}
              onUpdate={(patch) => updateAnnotation(card, copy, patch, 'Anotações salvas.')}
              onUse={(selected, note) => useSkill(copy, selected, note)} onReview={reviewInstall}
              onReload={() => { setDetailProblem(null); setDetailRefresh((current) => current + 1); }} /> :
              <div className="detail-pane empty-state"><p>Escolha uma skill para ver sua documentação e exemplos.</p></div>}
          </div>}
      </main>
      {notice && <div className="toast" data-kind={notice.kind} role={notice.kind === 'error' ? 'alert' : 'status'}>
        <span>{notice.text}</span><button className="icon-button" aria-label="Fechar aviso" onClick={() => setNotice(null)}><X size={17} /></button>
      </div>}
      {confirmation && <ConfirmationDialog confirmation={confirmation} busy={busy} close={() => setConfirmation(null)} />}
    </div>
  );
}
