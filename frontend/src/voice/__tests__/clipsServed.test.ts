// A recorded clip only helps if the deployed site serves it as audio (SPEC §6.3). A missing route once made
// /voice/... fall through to the web page, so no clip could play. These checks keep clips.json, the files and
// the routes in step.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import manifest from '../clips.json';

const root = new URL('../../../', import.meta.url);
const vercel = JSON.parse(readFileSync(new URL('../vercel.json', root), 'utf8')) as { routes: Array<{ src: string; dest?: string }> };
const firstRouteFor = (path: string) => vercel.routes.find((r) => new RegExp(`^${r.src}$`).test(path));

describe('recorded voice clips', () => {
  for (const lang of ['sn', 'nd'] as const) {
    it(`every ${lang} clip in clips.json exists as an mp3, and every mp3 is listed`, () => {
      const listed = [...manifest[lang]].sort();
      const dir = new URL(`public/voice/${lang}/`, root);
      const onDisk = existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith('.mp3')).map((f) => f.slice(0, -4)).sort() : [];
      expect(onDisk).toEqual(listed);
    });

    it(`the deployment routes /voice/${lang}/... to the audio files, not the web page`, () => {
      for (const key of manifest[lang]) {
        const route = firstRouteFor(`/voice/${lang}/${key}.mp3`);
        expect(route?.dest, `/voice/${lang}/${key}.mp3`).toBe('/frontend/voice/$1/$2');
      }
    });
  }
});
