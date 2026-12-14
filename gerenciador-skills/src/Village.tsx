import { useMemo, useRef, useState } from 'react';
import { ArrowRight, Grid2X2, List, MapPin } from 'lucide-react';
import pstack from '../data/pstack.json';
import { clientLabels, type Client, type CuratedGuide, type Exposure, type SkillCard } from '../shared/model.ts';
import { OutLink } from './ui';
import './village.css';

type Tone = 'terracotta' | 'olive' | 'ocean' | 'gold' | 'plum';

interface District {
  label: string;
  tone: Tone;
}

interface Plot {
  name: string;
  description: string;
  district: string;
  catalog?: { key: string; copyId: string };
  guide?: CuratedGuide;
  calls: string[];
  calledBy: string[];
}

interface VillagePackage {
  key: string;
  label: string;
  description: string;
  districts: Record<string, District>;
  plots: Plot[];
  reference?: string;
}

const pstackDistricts = {
  lideranca: { label: 'Orquestração', tone: 'terracotta' },
  projeto: { label: 'Projeto e estratégia', tone: 'ocean' },
  entrega: { label: 'Código e automação', tone: 'gold' },
  qualidade: { label: 'Verificação e revisão', tone: 'olive' },
  aprendizado: { label: 'Explicação e aprendizado', tone: 'plum' },
  contexto: { label: 'Contexto', tone: 'ocean' },
  principios: { label: 'Princípios', tone: 'olive' },
} satisfies Record<string, District>;

const pstackGroups: Record<string, keyof typeof pstackDistricts> = {
  modo: 'lideranca', meta: 'lideranca', design: 'projeto', playbook: 'projeto',
  codigo: 'entrega', automacao: 'entrega', verificacao: 'qualidade', revisao: 'qualidade',
  explicacao: 'aprendizado', contexto: 'contexto', principio: 'principios',
};

const factoryDistricts = {
  coordenacao: { label: 'Coordenação', tone: 'terracotta' },
  especificacao: { label: 'Especificação', tone: 'ocean' },
  construcao: { label: 'Construção', tone: 'gold' },
  verificacao: { label: 'Verificação', tone: 'olive' },
  entrega: { label: 'Entrega', tone: 'plum' },
} satisfies Record<string, District>;

const factorySkills: { name: string; district: keyof typeof factoryDistricts; calls: string[] }[] = [
  { name: 'fabrica-guia', district: 'coordenacao', calls: ['fabrica-especificar', 'fabrica-construir', 'fabrica-verificar', 'fabrica-entregar'] },
  { name: 'fabrica-software', district: 'coordenacao', calls: ['fabrica-guia'] },
  { name: 'fabrica-especificar', district: 'especificacao', calls: ['fabrica-construir'] },
  { name: 'fabrica-construir', district: 'construcao', calls: ['fabrica-verificar'] },
  { name: 'fabrica-verificar', district: 'verificacao', calls: ['fabrica-entregar'] },
  { name: 'fabrica-entregar', district: 'entrega', calls: [] },
];

const pluginDistricts: Record<Client, District> = {
  codex: { label: clientLabels.codex, tone: 'terracotta' },
  claude: { label: clientLabels.claude, tone: 'gold' },
  gemini: { label: clientLabels.gemini, tone: 'ocean' },
  minimax: { label: clientLabels.minimax, tone: 'plum' },
};

function pluginName(exposure: Exposure): string | undefined {
  if (exposure.scope !== 'plugin') return undefined;
  const path = exposure.path.replaceAll('\\', '/');
  const cached = /\/plugins\/cache\/[^/]+\/([^/]+)\/[^/]+\//iu.exec(path);
  const installed = /\/(?:plugins|extensions)\/([^/]+)\//iu.exec(path);
  const name = cached?.[1] ?? installed?.[1];
  return name && name !== 'cache' ? name : undefined;
}

function catalogTarget(card: SkillCard, belongs: (exposure: Exposure) => boolean) {
  const matches = card.copies.filter(copy => copy.exposures.some(exposure => belongs(exposure) && exposure.state !== 'cache'));
  const selected = matches.find(copy => copy.exposures.some(exposure => belongs(exposure) && exposure.state === 'confirmed')) ?? matches[0];
  return selected && { key: card.key, copyId: selected.id };
}

function localName(name: string) {
  return name.toLowerCase().replace(/^pstack:/u, '');
}

function assemblePackages(skills: SkillCard[]): readonly [VillagePackage, ...VillagePackage[]] {
  const stackPlots = Object.entries(pstack.guides).map(([name, guide]): Plot => ({
    name, description: guide.summary, district: pstackGroups[guide.group] ?? 'contexto', guide,
    catalog: skills.filter(card => localName(card.key) === name).map(card => catalogTarget(card, exposure =>
      pluginName(exposure)?.toLowerCase() === 'pstack' || Boolean(exposure.invocationName?.startsWith('pstack:')))).find(Boolean),
    calls: guide.calls, calledBy: guide.calledBy,
  }));

  const factoryPlots = skills.filter(card => card.key.startsWith('fabrica-')).map((card): Plot => {
    const known = factorySkills.find(entry => entry.name === card.key);
    return {
      name: card.name, description: card.description, district: known?.district ?? 'coordenacao',
      catalog: catalogTarget(card, exposure => exposure.scope === 'workspace'),
      calls: known?.calls ?? [], calledBy: factorySkills.filter(entry => entry.calls.includes(card.key)).map(entry => entry.name),
    };
  });

  const detected = new Map<string, VillagePackage>();
  for (const card of skills) {
    const origins = card.copies.flatMap(copy => copy.exposures);
    for (const origin of origins) {
      const label = pluginName(origin);
      if (!label || label.toLowerCase() === 'pstack') continue;
      const key = `plugin-${label.toLowerCase()}`;
      const plugin: VillagePackage = detected.get(key) ?? {
        key, label, description: 'Skills agrupadas pela origem do pacote.', districts: pluginDistricts, plots: [],
      };
      if (!plugin.plots.some(plot => plot.name === card.name)) {
        plugin.plots.push({
          name: card.name, description: card.description, district: origin.client,
          catalog: catalogTarget(card, item => pluginName(item)?.toLowerCase() === label.toLowerCase()),
          calls: [], calledBy: [],
        });
      }
      detected.set(key, plugin);
    }
  }

  return [
    { key: 'pstack', label: 'pstack', description: 'Explore os exemplos, os gatilhos e as relações da Vila pstack original.',
      districts: pstackDistricts, plots: stackPlots, reference: 'https://github.com/dandpb/vila-voxel-pstack' },
    { key: 'factory', label: 'Fábrica SDLC', description: 'Passe pela coordenação, pela construção e pelas verificações da entrega.',
      districts: factoryDistricts, plots: factoryPlots },
    ...[...detected.values()].sort((a, b) => a.label.localeCompare(b.label)),
  ];
}

function Links({ title, names, navigate, packet }: {
  title: string; names: string[]; navigate: (name: string) => void; packet: VillagePackage;
}) {
  if (names.length === 0) return null;
  return (
    <section className="village-card-section">
      <h4>{title}</h4>
      <ul className="village-relations">
        {names.map(name => (
          <li key={name}>
            {packet.plots.some(plot => plot.name === name)
              ? <button type="button" onClick={() => navigate(name)}>{name} <ArrowRight size={14} aria-hidden="true" /></button>
              : <span>{name}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function InfoCard({ plot, packet, navigate, onOpen }: {
  plot: Plot; packet: VillagePackage; navigate: (name: string) => void; onOpen: (key: string, copyId: string) => void;
}) {
  const guide = plot.guide;
  const target = plot.catalog;
  return (
    <div key={plot.name}>
      <header className="village-card-head" data-tone={packet.districts[plot.district]?.tone}>
        <p><MapPin size={15} aria-hidden="true" /> {packet.districts[plot.district]?.label}</p>
        <h3 id="village-skill-title">{plot.name}</h3>
      </header>
      <div className="village-card-body">
        {plot.description && <p>{plot.description}</p>}
        {target
          ? <button type="button" className="button button-outline button-small" onClick={() => onOpen(target.key, target.copyId)}>
            Abrir no catálogo <ArrowRight size={15} aria-hidden="true" />
          </button>
          : <p className="village-availability">{guide ? 'Referência da Vila pstack' : 'Cópia em cache'}</p>}
        {guide?.triggers.length ? (
          <section className="village-card-section">
            <h4>Quando usar</h4>
            <ul className="village-tags">{guide.triggers.map((trigger, i) => <li key={`${trigger}-${i}`}>{trigger}</li>)}</ul>
          </section>
        ) : null}
        {guide?.examples.length ? (
          <section className="village-card-section">
            <h4>Exemplos de uso</h4>
            {guide.examples.map((example, i) => (
              <details className="village-example" key={example.title} open={i === 0 || undefined}>
                <summary>{example.title}</summary>
                <p>{example.context}</p>
                <ol>{example.steps.map((step, position) => <li key={`${position}-${step}`}>{step}</li>)}</ol>
                <p><strong>Resultado esperado</strong> {example.result}</p>
              </details>
            ))}
          </section>
        ) : null}
        <Links title="Usa ou chama" names={plot.calls} packet={packet} navigate={navigate} />
        <Links title="É usada ou chamada por" names={plot.calledBy} packet={packet} navigate={navigate} />
        {guide && (
          <section className="village-card-section">
            <h4>Compatibilidade segundo a Vila</h4>
            <p>{guide.compatibility}</p>
            {guide.limitations.length > 0 && <ul>{guide.limitations.map((limit, i) => <li key={`${limit}-${i}`}>{limit}</li>)}</ul>}
          </section>
        )}
      </div>
    </div>
  );
}

export function Village({ skills, onOpen }: { skills: SkillCard[]; onOpen: (key: string, copyId: string) => void }) {
  const packages = useMemo(() => assemblePackages(skills), [skills]);
  const [packageKey, setPackageKey] = useState('pstack');
  const [district, setDistrict] = useState('');
  const [selected, setSelected] = useState('poteto-mode');
  const [view, setView] = useState<'map' | 'list'>('map');
  const card = useRef<HTMLElement | null>(null);
  const packet = packages.find(item => item.key === packageKey) ?? packages[0];
  const districts = Object.entries(packet.districts).map(([key, info]) => ({
    key, info, plots: packet.plots.filter(plot => plot.district === key),
  })).filter(item => item.plots.length > 0);
  const visible = districts.filter(item => !district || item.key === district);
  const available = visible.flatMap(item => item.plots);
  const current = available.find(plot => plot.name === selected) ?? available[0];

  function selectPlot(name: string) {
    if (!available.some(plot => plot.name === name)) setDistrict('');
    setSelected(name);
    if (window.matchMedia('(max-width: 960px)').matches) {
      requestAnimationFrame(() => card.current?.scrollIntoView({ block: 'start' }));
    }
  }

  return (
    <section className="village" aria-label="Vila de skills">
      <div className="village-toolbar">
        <div className="village-fields">
          <label className="field"><span>Pacote</span>
            <select value={packet.key} onChange={event => { setPackageKey(event.currentTarget.value); setDistrict(''); setSelected(''); }}>
              {packages.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}
            </select>
          </label>
          <label className="field"><span>Bairro</span>
            <select value={district} onChange={event => setDistrict(event.currentTarget.value)}>
              <option value="">Todos os bairros</option>
              {districts.map(item => <option key={item.key} value={item.key}>{item.info.label}</option>)}
            </select>
          </label>
        </div>
        <div className="village-view" role="group" aria-label="Modo de exploração">
          <button type="button" aria-pressed={view === 'map'} onClick={() => setView('map')}><Grid2X2 size={17} aria-hidden="true" /> Mapa</button>
          <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}><List size={17} aria-hidden="true" /> Lista</button>
        </div>
      </div>
      <div className="village-layout">
        <div className="village-map" data-view={view}>
          <header className="village-map-head">
            <h2>{packet.label}</h2>
            <p>{packet.description}</p>
            {packet.reference && <OutLink href={packet.reference}>Vila pstack original</OutLink>}
          </header>
          {visible.length === 0 && <p className="village-empty">Este pacote ainda não tem skills no catálogo local.</p>}
          {visible.map(({ key, info, plots }) => (
            <section className="village-district" data-tone={info.tone} key={key} aria-label={info.label}>
              <header><h3>{info.label}</h3><span>{plots.length} {plots.length === 1 ? 'skill' : 'skills'}</span></header>
              {view === 'map' ? (
                <div className="village-houses">
                  {plots.map(plot => (
                    <button className="village-house" type="button" key={plot.name} onClick={() => selectPlot(plot.name)}
                      aria-pressed={current?.name === plot.name} title={plot.description}>
                      <span className="village-voxel" aria-hidden="true"><i className="village-block" /></span>
                      <span className="village-house-name">{plot.name}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="village-list">
                  {plots.map(plot => (
                    <button type="button" key={plot.name} onClick={() => selectPlot(plot.name)} aria-pressed={current?.name === plot.name}>
                      <span>{plot.name}</span><span>{plot.description}</span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          ))}
        </div>
        <aside ref={card} className="village-card" aria-labelledby={current ? 'village-skill-title' : undefined}>
          {current
            ? <InfoCard plot={current} packet={packet} navigate={selectPlot} onOpen={onOpen} />
            : <p className="village-empty">Escolha um pacote com skills para abrir uma ficha.</p>}
        </aside>
      </div>
    </section>
  );
}
