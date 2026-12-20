import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findUnusedExports } from '../tools/checar-exports.mjs';

test('resolve tipos, aliases e imports sem extensão em TSX, testes e ferramentas', () => {
  const files = new Map([
    ['src/cards/index.tsx', 'export const Title = () => <h1 />;\nexport const Obsolete = 1;'],
    ['shared/model.ts', 'export type Card = { name: string };\nexport interface Unused {}'],
    ['src/App.tsx', "import { Title as Heading } from './cards'; const app = <Heading />;"],
    ['server/data.ts', 'export const load = () => [];'],
    ['tests/data.test.ts', "import { load } from '../server/data.ts'; export const fixture = load();"],
    ['tools/import.ts', "import type { Card } from '../shared/model'; export type Row = Card;"],
  ]);
  assert.deepEqual(findUnusedExports(files), [
    { file: 'shared/model.ts', name: 'Unused', line: 2 },
    { file: 'src/cards/index.tsx', name: 'Obsolete', line: 2 },
  ]);
});

test('reconhece namespace, import dinâmico literal e reexportação com alias', () => {
  const files = new Map([
    ['src/list.ts', 'export const page = 1;'],
    ['src/lazy.ts', 'export const render = (page: number, count: number) => [page, count];'],
    ['shared/data.ts', 'export const total = 3;'],
    ['shared/index.ts', "export { total as count } from './data';"],
    ['src/main.ts', `import * as list from './list';
      import { count } from '../shared';
      const view = await import('./lazy');
      view.render(list.page, count);`],
  ]);
  assert.deepEqual(findUnusedExports(files), []);
});

test('ignora imports em comentários e strings e ordena as linhas no arquivo', () => {
  const files = new Map([
    ['src/old.ts', 'export const z = 0;\n\nexport const a = 1;'],
    ['src/app.ts', `// import { z } from './old';
      const note = "import { a } from './old'";`],
  ]);
  assert.deepEqual(findUnusedExports(files), [
    { file: 'src/old.ts', name: 'z', line: 1 },
    { file: 'src/old.ts', name: 'a', line: 3 },
  ]);
});

test('informa o arquivo com sintaxe inválida', () => {
  assert.throws(() => findUnusedExports(new Map([['src/invalid.ts', 'export const = ;']])), {
    name: 'SyntaxError', message: /src\/invalid\.ts/,
  });
});

test('sinaliza análise inconclusiva para import calculado', () => {
  const warnings = [];
  const files = new Map([['src/app.ts', 'import(path)'], ['src/mod.ts', 'export const item = 1;']]);
  assert.deepEqual(findUnusedExports(files, message => warnings.push(message)), []);
  assert.match(warnings[0], /inconclusiva.*src\/mod.ts:item/i);
});

test('distingue membros do namespace e preserva acessos incertos', () => {
  const files = new Map([
    ['shared/flags.ts', 'export const ativa = true; export const obsoleta = false;'],
    ['src/api.ts', "import * as flags from '../shared/flags'; console.log(flags.ativa);"],
  ]);
  assert.deepEqual(findUnusedExports(files), [{ file: 'shared/flags.ts', name: 'obsoleta', line: 1 }]);
  for (const expr of ["flags['ativa'], flags.obsoleta", 'flags[chave]', 'flags']) {
    files.set('src/api.ts', "import * as flags from '../shared/flags'; console.log(" + expr + ");");
    assert.deepEqual(findUnusedExports(files), []);
  }
});

test('resolve consumidor de configuração e caminho constante sem esconder exportação órfã', () => {
  assert.deepEqual(findUnusedExports(new Map([
    ['shared/host.ts', 'export const host = 1; export const unused = 2;'],
    ['vite.config.ts', "import { host } from './shared/host'; console.log(host);"],
    ['src/mod.ts', 'export const item = 1;'],
    ['src/app.ts', "const path = './mod'; import(path);"],
  ])), [{ file: 'shared/host.ts', name: 'unused', line: 1 }]);
});

test('preserva módulos referenciados por export * e por tipos importados', () => {
  const files = new Map([
    ['src/cards.ts', 'export const name = "c";'],
    ['src/index.ts', "export * from './cards.js';"],
    ['shared/rows.ts', 'export interface Row {}'],
    ['tests/cli.test.ts', "type Row = import('../shared/rows').Row;"],
  ]);
  assert.deepEqual(findUnusedExports(files), []);
});

test('limita a incerteza ao diretório, prefixo e extensão possíveis', () => {
  for (const source of ["import('./page-' + key + '.js')", 'import(`./page-${key}.js`)', "require('./page-' + key + '.js')"]) {
    const warnings = [];
    const files = new Map([
      ['src/view.ts', source],
      ['src/page-red.ts', 'export const red = 1;'],
      ['src/page-old.mjs', 'export const old = 2;'],
      ['src/other.ts', 'export const other = 3;'],
      ['shared/page-red.ts', 'export const shared = 4;'],
    ]);
    assert.deepEqual(findUnusedExports(files, m => warnings.push(m)).map(d => d.name), ['shared', 'other', 'old']);
    assert.match(warnings[0], /page-red.ts:red/);
    assert.doesNotMatch(warnings[0], /:other|:old|:shared/);
  }
});

test('um caminho calculado em tests não oculta exportação órfã da pasta shared', () => {
  const files = new Map([['tests/driver.mjs', "import('./' + nome)"], ['shared/f.ts', 'export const flag = 1;']]);
  assert.deepEqual(findUnusedExports(files, () => {}), [{ file: 'shared/f.ts', name: 'flag', line: 1 }]);
  files.set('tests/driver.mjs', "const base = '../shared/'; import(base + nome)");
  assert.deepEqual(findUnusedExports(files, () => {}), []);
});

test('um pacote externo calculado não usa módulos internos', () => {
  for (const source of ["import('external-package/' + key + '.js')", "require('@org/' + moduleName)"]) {
    const warnings = [];
    const modules = new Map([['src/app.ts', source], ['shared/x.ts', 'export const a = 1;']]);
    assert.deepEqual(findUnusedExports(modules, w => warnings.push(w)), [{ file: 'shared/x.ts', name: 'a', line: 1 }]);
    assert.deepEqual(warnings, []);
  }
});

test('normaliza a raiz do projeto em caminhos calculados locais', () => {
  for (const [file, prefix] of [['vite.config.ts', './'], ['tests/driver.mjs', '../']]) {
    const modules = new Map([[file, "import('" + prefix + "' + key + '.js')"], ['shared/x.ts', 'export const a = 1;']]);
    const warnings = [];
    assert.deepEqual(findUnusedExports(modules, w => warnings.push(w)), []);
    assert.match(warnings[0], /shared\/x.ts:a/);
  }
});

test('caminhos literais e interpolados concordam sobre TSX e parâmetros de consulta', () => {
  for (const request of ["'./page-red.js'", "'./page-' + key + '.js?raw'", "'./page-red.js?v=' + version"]) {
    const modules = new Map([['src/app.ts', 'import(' + request + ')'],
      ['src/page-red.tsx', 'export const red = 1;'], ['src/extra.ts', 'export const extra = 1;']]);
    assert.deepEqual(findUnusedExports(modules, () => {}).map(d => d.name), ['extra']);
  }
});

test('não confunde parâmetro de função com constante do módulo', () => {
  const warnings = [];
  const modules = new Map([
    ['src/app.ts', "const path = './not-it'; function load(path) { return import(path); }"],
    ['src/other.ts', 'export const other = 1;'],
  ]);
  assert.deepEqual(findUnusedExports(modules, w => warnings.push(w)), []);
  assert.match(warnings[0], /other.ts:other/);
});

test('mantém a constante externa quando um homônimo só existe em outro escopo', () => {
  for (const local of [
    'function f(base) { return base; }',
    'const f = ({base}) => base;',
    'function f() { if (ok) { var base = path; } }',
    '{ let base = path; }',
    'try {} catch (base) {}',
    'for (const base of caminhos) { console.log(base); }',
  ]) {
    const files = new Map([
      ['tests/driver.mjs', "const base = './'; " + local + " import(base + nome);"],
      ['shared/x.ts', 'export const x = 1;'],
    ]);
    assert.deepEqual(findUnusedExports(files, () => {}), [{ file: 'shared/x.ts', name: 'x', line: 1 }], local);
  }
});

test('resolve o caminho dentro de uma função sem vazar a constante para o módulo', () => {
  const files = new Map([
    ['tests/driver.mjs', "const base='./'; function f() { const base='../shared/'; return import(base + nome); }"],
    ['shared/x.ts', 'export const x = 1;'],
    ['server/y.ts', 'export const y = 1;'],
  ]);
  assert.deepEqual(findUnusedExports(files, () => {}), [{ file: 'server/y.ts', name: 'y', line: 1 }]);
});
