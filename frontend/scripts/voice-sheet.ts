// Cue sheets for recording (SPEC §6.3): the static cues (no {placeholders}) in chiShona and isiNdebele, with the
// English wording beside each so a speaker can check the meaning. Run: npx tsx scripts/voice-sheet.ts
import { mkdirSync, writeFileSync } from 'node:fs';
import { PHRASES } from '../src/voice/phrases';

const OUT = new URL('../../docs/voice/', import.meta.url);
mkdirSync(OUT, { recursive: true });

// Cues a patient hears most, recorded first.
const PRIORITY = ['cal_', 'ready', 'session_complete', 'set_complete', 'rest', 'keep_going', 'well_done', 'great', 'good_form', 'stop_if', 'safety'];
const isStatic = (t: string) => !/[{}]/.test(t);
const rank = (key: string) => {
  const i = PRIORITY.findIndex((p) => key.startsWith(p) || key.includes(p));
  return i < 0 ? 99 : i;
};

for (const lang of ['sn', 'nd'] as const) {
  const keys = Object.keys(PHRASES[lang]).filter((k) => isStatic(PHRASES[lang][k]) && PHRASES.en[k] && isStatic(PHRASES.en[k]));
  keys.sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  const rows = keys.map((k, i) => ({ order: i + 1, key: k, text: PHRASES[lang][k], english: PHRASES.en[k] }));
  writeFileSync(new URL(`cues-${lang}.json`, OUT), JSON.stringify(rows, null, 1) + '\n');
  const q = (s: string) => `"${s.replace(/"/g, '""')}"`;
  const csv = ['order,file name,text to record,English meaning,corrected text (if different)', ...rows.map((r) => [r.order, `${r.key}.mp3`, q(r.text), q(r.english), ''].join(','))].join('\n');
  writeFileSync(new URL(`recording-sheet-${lang}.csv`, OUT), csv + '\n');
  console.log(`${lang}: ${rows.length} static cues (of ${Object.keys(PHRASES[lang]).length})`);
}
