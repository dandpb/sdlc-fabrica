import assert from 'node:assert/strict';
import { mkdtemp, rmdir, unlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { readSkillDocument } from '../server/inventory.ts';

test('lê exemplos até o próximo título irmão ou o fim e filtra links sem frontmatter', async t => {
  const root = await mkdtemp(join(tmpdir(), 'skill-document-'));
  const path = join(root, 'SKILL.md');
  t.after(async () => {
    await unlink(path);
    await rmdir(root);
  });
  const markdown = `# Guia

## Exemplos
Primeiro passo.
### Detalhes
Passo complementar.

## Referências
[Manual](https://example.org/guia)
[Outro título](https://example.org/guia)
[Inválido](https://[)

## Uso rápido
Último passo.`;
  await writeFile(path, markdown);
  const doc = await readSkillDocument({
    id: 'guia', name: 'guia', description: '', path, hash: '', updatedAt: '', exposures: [],
  });
  assert.equal(doc.markdown, markdown);
  assert.deepEqual(doc.examples, [
    { title: 'Exemplos', content: 'Primeiro passo.\n### Detalhes\nPasso complementar.' },
    { title: 'Uso rápido', content: 'Último passo.' },
  ]);
  assert.deepEqual(doc.links, [{ title: 'Manual', url: 'https://example.org/guia' }]);
});
