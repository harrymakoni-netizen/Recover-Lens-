# Recorded voice clips for chiShona and isiNdebele (SPEC §6.3)

The device's own voice speaks English well, but almost no phone or laptop has a chiShona voice, and few have an
isiNdebele (Zimbabwe) one. The app therefore:

1. plays a **recorded clip** (`frontend/public/voice/<sn|nd>/<cue key>.mp3`) when one exists for the cue;
2. otherwise uses a **device voice for that language** if there is one (isiNdebele may use a Zulu voice);
3. otherwise shows the words on screen and **stays silent**. It never reads chiShona or isiNdebele with an English voice.

## Workflow

1. `cd frontend && npx tsx scripts/voice-sheet.ts` writes `docs/voice/recording-sheet-sn.csv` and `-nd.csv` (and the
   `cues-*.json` the script below reads). Each sheet has 158 static cues, ordered by how often a patient hears them.
   Record or generate **the first 30–40**; the rest can follow.
2. **A native speaker corrects the wording** in the last column of the sheet. Wording that is wrong is not fluent
   however good the voice is. Put the corrected text back into `frontend/src/voice/phrases.ts` (`sn` / `nd`).
3. **Record** each cue (a quiet room, one phone, one speaker, about 3 s each) and name the file `<file name>` from
   the sheet, as mp3. Or, for chiShona only, generate a first version with `generate_shona_mms.py` (synthetic, CC-BY-NC,
   not fluent: a native speaker must check every clip).
4. Put the files in `frontend/public/voice/sn/` or `.../nd/`, then run `npx tsx scripts/voice-manifest.ts` so the
   app lists them, then `npm test && npm run build`.

Cues with a `{placeholder}` (such as the rep count) are not recorded as clips: they use the device voice if there is
one, and are otherwise text only. Counting numbers can be recorded as `count1` ... `count10`.

No isiNdebele (Zimbabwe) text-to-speech model or speech dataset was found that is open for this use (see SPEC §6.3),
so isiNdebele needs a native speaker's recordings.
