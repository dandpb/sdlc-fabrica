import type { CuratedGuide } from '../shared/model.ts';
import pstack from '../data/pstack.json' with { type: 'json' };

const guides = new Map<string, CuratedGuide>(Object.entries(pstack.guides));

export function curatedGuide(name: string): CuratedGuide | null {
  const key = name.trim().toLowerCase().replace(/^pstack:/, '');
  return guides.get(key) ?? null;
}
