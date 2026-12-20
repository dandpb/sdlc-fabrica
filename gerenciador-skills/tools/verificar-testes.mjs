// Os eventos do executor distinguem testes aprovados de arquivos vazios, skips e TODOs.
import { globSync } from 'node:fs';
import { basename } from 'node:path';
import { run } from 'node:test';

const group = process.argv[2];
if (!['integracao', 'e2e'].includes(group)) throw new Error('Informe integracao ou e2e.');
const browser = group === 'e2e';
const files = browser ? ['tests/e2e.mjs'] : globSync(['tests/*.test.ts', 'tests/*.test.mjs']);
const required = browser ? [
  ['e2e.mjs', 'Catálogo'], ['e2e.mjs', 'Vila'],
] : [
  ['app.test.ts', 'AC-1'], ['app.test.ts', 'AC-2'], ['app.test.ts', 'AC-3'],
  ['app.test.ts', 'AC-4 copia'], ['app.test.ts', 'AC-4 recusa'],
  ['installation-recovery.test.ts', 'AC-4'], ['inventory.test.ts', 'lê exemplos'],
  ['exports.test.mjs', 'informa o arquivo com sintaxe inválida'],
  ['exports.test.mjs', 'sinaliza análise inconclusiva'],
  ['exports.test.mjs', 'um caminho calculado em tests'],
];

const exportsPassed = new Set();
if (!browser && process.env.SKILLS_REQUIRE_LINK === '1') required.push(['app.test.ts', 'Vínculo real']);
let passed = 0;
let failed = 0;
let completed = false;
for await (const { type, data } of run({ files })) {
  if (type === 'test:pass' && data.skip) console.warn('SEM COBERTURA:', data.name, data.skip);
  if (type === 'test:summary' && !data.file) completed = data.success;
  if (type === 'test:fail' && !data.todo) {
    console.error(data.name, data.details.error?.cause ?? data.details.error);
    failed++;
  }
  if (type !== 'test:pass' || data.skip || data.todo || !data.file) continue;
  passed++;
  if (basename(data.file) === 'exports.test.mjs') exportsPassed.add(data.name);
  const index = required.findIndex(([file, label]) => basename(data.file) === file &&
    (data.name === label || data.name.startsWith(label + ' ')));
  if (index >= 0) required.splice(index, 1);
}

console.log('# pass', passed);
console.log('# fail', failed);
if (!browser && exportsPassed.size < 16) {
  console.error('Cobertura de exportações incompleta:', exportsPassed.size, 'de pelo menos 16 casos distintos.');
  process.exitCode = 1;
}
if (required.length) console.log('Sem aprovação:', required.map(entry => entry.join(' · ')).join(', '));
if (!completed || failed || required.length) process.exitCode = 1;
