import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, isAbsolute, join, relative, resolve, sep } from 'node:path';
import type { CuratedGuide, Example } from '../shared/model.ts';

const defaultProject = '.minimax/agents/mavis/miniapps/minimax-bot/pstack-voxel-world';
const defaultPlugin = '.minimax/plugins/pstack/plugin.json';
const catalogPath = 'src/data/skills.js';
const examplePaths = ['a', 'b', 'c', 'd'].map((section) => `src/data/exemplos/${section}.json`);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function record(value: unknown, field: string): Record<string, unknown> {
  if (!isRecord(value)) throw new Error(`Objeto esperado em ${field}.`);
  return value;
}

function string(value: unknown, field: string): string {
  if (typeof value !== 'string') throw new Error(`Texto esperado em ${field}.`);
  return value;
}

function strings(value: unknown, field: string): string[] {
  if (!Array.isArray(value) || !value.every((item) => typeof item === 'string')) {
    throw new Error(`Lista de textos esperada em ${field}.`);
  }
  return value;
}

function parseExample(value: unknown): Example {
  const example = record(value, 'exemplo');
  return {
    title: string(example.titulo, 'titulo'),
    context: string(example.contexto, 'contexto'),
    steps: strings(example.passos, 'passos'),
    result: string(example.resultado, 'resultado'),
  };
}

function compatibility(value: unknown): string {
  switch (value) {
    case 'sim': return 'Compatível no MiniMax Code segundo a Vila pstack';
    case 'parcial': return 'Parcialmente compatível no MiniMax Code segundo a Vila pstack';
    case 'nao': return 'Incompatível no MiniMax Code segundo a Vila pstack';
    default: throw new Error('Classificação de compatibilidade desconhecida.');
  }
}

function projectReference(project: string): string {
  const local = relative(homedir(), resolve(project));
  if (local === '..' || local.startsWith(`..${sep}`) || isAbsolute(local)) return basename(resolve(project));
  return local ? `~/${local.split(sep).join('/')}` : '~';
}

function createCorpus(project: string, pluginPath: string) {
  const hashes: Record<string, string> = {};
  function readSource(relativePath: string): string {
    const bytes = readFileSync(join(project, relativePath));
    hashes[relativePath] = createHash('sha256').update(bytes).digest('hex');
    return bytes.toString('utf8');
  }

  const source = readSource(catalogPath);
  const declaration = /^export const SKILLS = ([\s\S]+?);[\t ]*\r?$/m.exec(source);
  if (!declaration?.[1]) throw new Error(`Catálogo SKILLS ausente em ${catalogPath}.`);
  const skills = record(JSON.parse(declaration[1]), 'SKILLS');

  const examplesByName = new Map<string, Example[]>();
  for (const path of examplePaths) {
    const sections = record(JSON.parse(readSource(path)), path);
    for (const [name, value] of Object.entries(sections)) {
      const { exemplos } = record(value, `${path}/${name}`);
      if (!Array.isArray(exemplos) || !exemplos.length || examplesByName.has(name) || !Object.hasOwn(skills, name)) {
        throw new Error(`Exemplos ausentes, repetidos ou sem skill em ${path}/${name}.`);
      }
      examplesByName.set(name, exemplos.map(parseExample));
    }
  }

  const guides = Object.fromEntries(Object.entries(skills).map(([name, raw]) => {
    const skill = record(raw, name);
    const examples = examplesByName.get(name);
    if (skill.id !== name || !examples) throw new Error(`Identidade ou exemplos inválidos em ${name}.`);
    const calls = strings(skill.chama, 'chama');
    const calledBy = strings(skill.chamado_por, 'chamado_por');
    if ([...calls, ...calledBy].some((related) => !Object.hasOwn(skills, related))) {
      throw new Error(`Skill relacionada ausente em ${name}.`);
    }
    const guide: CuratedGuide = {
      summary: string(skill.pt, 'pt'),
      group: string(skill.grupo, 'grupo'),
      compatibility: compatibility(skill.funciona),
      limitations: [string(skill.motivo, 'motivo'), ...strings(skill.cursor_only, 'cursor_only')].filter(Boolean),
      triggers: strings(skill.gatilho, 'gatilho'),
      calls,
      calledBy,
      examples,
    };
    return [name, guide];
  }));

  const pluginBytes = readFileSync(pluginPath);
  const plugin = record(JSON.parse(pluginBytes.toString('utf8')), 'plugin.json');
  if (plugin.name !== 'pstack') throw new Error('O metadado informado não pertence ao pstack.');
  return {
    version: 1,
    source: {
      title: 'Vila pstack',
      repository: 'https://github.com/dandpb/vila-voxel-pstack',
      localProject: projectReference(project),
      filesSha256: hashes,
      note: 'Exemplos e compatibilidade são curadoria da Vila pstack. A classificação retrata o MiniMax Code.',
      plugin: {
        author: string(record(plugin.author, 'author').name, 'author.name'),
        version: string(plugin.version, 'version'),
        license: string(plugin.license, 'license'),
        homepage: string(plugin.homepage, 'homepage'),
        manifestSha256: createHash('sha256').update(pluginBytes).digest('hex'),
      },
    },
    guides,
  };
}

const args = process.argv.slice(2);
const paths = args.filter((arg) => arg !== '--check');
if (paths.length > 2) throw new Error('Use node tools/import-pstack.ts [vila] [plugin.json] [--check].');
const corpus = createCorpus(paths[0] ?? join(homedir(), defaultProject), paths[1] ?? join(homedir(), defaultPlugin));
const serialized = `${JSON.stringify(corpus, null, 2)}\n`;
const output = new URL('../data/pstack.json', import.meta.url);
if (args.includes('--check')) {
  if (readFileSync(output, 'utf8') !== serialized) throw new Error('O corpus local diverge do catálogo importado.');
} else {
  mkdirSync(new URL('../data/', import.meta.url), { recursive: true });
  writeFileSync(output, serialized, 'utf8');
}

const guides = Object.values(corpus.guides);
process.stdout.write(`${guides.length} skills e ${guides.reduce((total, guide) => total + guide.examples.length, 0)} exemplos da Vila pstack.\n`);
