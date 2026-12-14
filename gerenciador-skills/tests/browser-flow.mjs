import assert from 'node:assert/strict';

function waitFor(page, condition) {
  return page.waitForFunction(condition, undefined, { timeout: 15_000 });
}

function button(page, name, label) {
  return page.click(`loc=role:button[name="${name}"]`, { label });
}

async function openWorkspace({ taskId, url }) {
  const task = await taskSpace(taskId);
  const page = task.page('p1');
  await page.cdp('Emulation.setDeviceMetricsOverride', {
    width: 1536, height: 1024, deviceScaleFactor: 1, mobile: false,
  });
  await page.goto(url);
  await waitFor(page, () => !!document.querySelector('.detail-title'));
  return page;
}

export async function verifyCatalog(options) {
  const page = await openWorkspace(options);
  await waitFor(page, () => [...document.querySelectorAll('.detail-body code')]
    .some(element => element.textContent?.includes('$fabrica-guia')));
  if (options.screenshots) await page.screenshot({ path: `${options.screenshots}/catalogo.png` });
  await button(page, 'Codex', 'filtrar skills por Codex');
  await page.fill('input[type=search]', 'poteto-mode');
  await page.click('loc=css:.skill-row-button:has-text("poteto-mode")', { label: 'abrir a skill poteto-mode' });
  await waitFor(page, () => [...document.querySelectorAll('.detail-body code')]
    .some(element => element.textContent?.includes('$pstack:poteto-mode')));
  await page.click('loc=role:tab[name="Exemplos"]', { label: 'abrir exemplos do pstack' });
  await waitFor(page, () => [...document.querySelectorAll('h3')].some(heading =>
    heading.textContent === 'Exemplos da Vila pstack' && heading.closest('section')?.querySelectorAll('article').length === 2));
  assert.match(await page.evaluate(() => document.querySelector('.detail-body')?.textContent ?? ''), /Exemplos da Vila pstack/);

  await button(page, 'Origens', 'conferir origens dos agentes');
  await waitFor(page, () => document.body.textContent.includes('Pastas verificadas'));
  const agents = await page.evaluate(() => document.querySelector('[aria-label="Agentes"]')?.textContent ?? '');
  for (const name of ['Codex', 'Claude Code', 'Gemini CLI', 'MiniMax']) assert.ok(agents.includes(name));
  await button(page, 'Instalações', 'conferir cópias gerenciadas');
  await waitFor(page, () => !!document.querySelector('[aria-label="Cópias gerenciadas"]'));
  await button(page, 'Catálogo', 'abrir o catálogo principal');

  await page.cdp('Emulation.setDeviceMetricsOverride', {
    width: 390, height: 844, deviceScaleFactor: 1, mobile: true,
  });
  await page.fill('input[type=search]', 'fabrica-guia');
  await page.click('loc=css:.skill-row-button:has-text("fabrica-guia")', { label: 'abrir o guia no celular' });
  await waitFor(page, () => document.querySelector('.detail-title')?.textContent === 'fabrica-guia' &&
    (document.querySelector('.mobile-back')?.getBoundingClientRect().width ?? 0) > 0 &&
    !!document.querySelector('.detail-body code'));
  assert.ok((await page.evaluate(() => document.documentElement.scrollWidth)) <= 390);
  if (options.screenshots) await page.screenshot({ path: `${options.screenshots}/mobile.png` });
  await page.click('loc=css:button.mobile-back', { label: 'voltar à lista no celular' });
  await waitFor(page, () => (document.querySelector('.catalog-pane')?.getBoundingClientRect().width ?? 0) > 0);
  console.log('AC-5 · Catálogo desktop e móvel, invocação nativa pstack, dois exemplos e abas Origens e Instalações conferidos.');
}

export async function verifyVillage(options) {
  const page = await openWorkspace(options);
  await button(page, 'Vila', 'abrir a vila de skills');
  await waitFor(page, () => document.querySelectorAll('.village-house').length === 60);
  const packet = await page.evaluate(() => ({
    houses: document.querySelectorAll('.village-house').length,
    districts: document.querySelectorAll('.village-district').length,
    examples: document.querySelectorAll('.village-example').length,
    source: document.querySelector('.village-map-head a')?.href,
    packages: document.querySelector('.village-fields select')?.options.length ?? 0,
  }));
  assert.equal(packet.houses, 60);
  assert.equal(packet.districts, 7);
  assert.equal(packet.examples, 2);
  assert.equal(packet.source, 'https://github.com/dandpb/vila-voxel-pstack');
  assert.ok(packet.packages > 2);
  if (options.screenshots) await page.screenshot({ path: `${options.screenshots}/vila.png` });
  await page.click('loc=css:.village-relations button:has-text("architect")', { label: 'seguir relação para architect' });
  await waitFor(page, () => document.querySelector('#village-skill-title')?.textContent === 'architect');
  await page.click('loc=css:.village-house-name:text-is("how")', { label: 'escolher how no mapa' });
  await button(page, 'Abrir no catálogo', 'abrir a cópia do pacote');
  await waitFor(page, () => document.querySelector('.detail-title')?.textContent === 'how' &&
    [...document.querySelectorAll('.detail-body code')].some(element => /[\\/]plugins[\\/].*?pstack[\\/](?:[^\\/]+[\\/])?skills[\\/]how[\\/]/i.test(element.textContent ?? '')));
  await button(page, 'Vila', 'voltar para a vila');
  await waitFor(page, () => document.querySelectorAll('.village-house').length === 60);
  await page.selectOption('loc=css:.village-fields select >> nth=0', { label: 'Fábrica SDLC' });
  await waitFor(page, () => document.querySelector('.village-map-head h2')?.textContent === 'Fábrica SDLC');
  await button(page, 'Lista', 'alternar para lista de skills');
  await waitFor(page, () => document.querySelector('.village-map')?.getAttribute('data-view') === 'list');
  await page.click('loc=css:.village-list button:has-text("fabrica-guia")', { label: 'abrir o guia na vila' });
  await waitFor(page, () => document.querySelector('#village-skill-title')?.textContent === 'fabrica-guia');
  await button(page, 'Abrir no catálogo', 'abrir o guia no catálogo');
  await waitFor(page, () => document.querySelector('.detail-title')?.textContent === 'fabrica-guia');
  console.log('AC-6 · Relações, cópia do pacote no catálogo, troca de pacote, modo lista e retorno conferidos.', packet);
}
