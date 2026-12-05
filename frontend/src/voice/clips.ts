// Recorded voice clips (SPEC §6.3). A native speaker, or a text-to-speech model whose output a native speaker has
// checked, can record the static cues in public/voice/<lang>/<cueKey>.mp3. The list of files that exist is written
// to clips.json by `npx tsx scripts/voice-manifest.ts`; a cue with no clip uses the device voice, if the device has one.
import manifest from './clips.json';

export type ClipLang = 'sn' | 'nd';
export type ClipManifest = Record<string, readonly string[]>;

/** The URL of the recorded clip for a cue, or null when none exists. English has no clips: the device voice is fine. */
export function clipUrl(lang: string, key: string, available: ClipManifest = manifest): string | null {
  if (lang !== 'sn' && lang !== 'nd') return null;
  return available[lang]?.includes(key) ? `/voice/${lang}/${key}.mp3` : null;
}
