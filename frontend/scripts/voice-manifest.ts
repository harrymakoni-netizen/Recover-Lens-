// Lists the recorded clips in public/voice/<lang>/*.mp3 into src/voice/clips.json, so the app only asks for files that
// exist (SPEC §6.3). Run after adding or removing clips: npx tsx scripts/voice-manifest.ts
import { existsSync, readdirSync, writeFileSync } from 'node:fs';

const root = new URL('../public/voice/', import.meta.url);
const out: Record<string, string[]> = {};
for (const lang of ['sn', 'nd']) {
  const dir = new URL(`${lang}/`, root);
  out[lang] = existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith('.mp3')).map((f) => f.slice(0, -4)).sort() : [];
}
writeFileSync(new URL('../src/voice/clips.json', import.meta.url), JSON.stringify(out, null, 2) + '\n');
console.log(Object.entries(out).map(([l, k]) => `${l}: ${k.length} clips`).join(', '));
