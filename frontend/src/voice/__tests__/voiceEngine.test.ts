import { describe, expect, it } from 'vitest';
import { phrase } from '../phrases';
import { COOLDOWN_MS, REPEAT_MS, type AudioLike, type SpeechLike, type UtteranceLike, VoiceEngine } from '../voiceEngine';
import { clipUrl } from '../clips';

class MockSynth implements SpeechLike {
  speaking = false;
  pending = false;
  spoken: string[] = [];
  cancels = 0;
  speak(u: UtteranceLike) {
    this.spoken.push(u.text);
    if (u.text) this.speaking = true;
  }
  cancel() {
    this.cancels += 1;
    this.speaking = false;
  }
  finish() {
    this.speaking = false;
  }
}

function setup() {
  const synth = new MockSynth();
  let t = 0;
  const engine = new VoiceEngine({
    synth,
    createUtterance: (text) => ({ text, lang: '', rate: 1, pitch: 1, voice: null }),
    now: () => t,
    storage: null,
  });
  return { synth, engine, advance: (ms: number) => (t += ms) };
}

describe('VoiceEngine (SPEC §6.1 / §12.5)', () => {
  it('a rep announcement interrupts a correction', () => {
    const { synth, engine } = setup();
    expect(engine.speak('Keep your torso upright.', 2)).toBe(true);
    expect(synth.speaking).toBe(true);
    expect(engine.speak('Rep 3 of 10.', 1)).toBe(true);
    expect(synth.cancels).toBe(1);
    expect(synth.spoken).toEqual(['Keep your torso upright.', 'Rep 3 of 10.']);
  });

  it('never repeats the same cue within 6 s', () => {
    const { synth, engine, advance } = setup();
    engine.speak('Keep your torso upright.', 2);
    synth.finish();
    advance(COOLDOWN_MS + 100);
    expect(engine.speak('Keep your torso upright.', 2)).toBe(false);
    advance(REPEAT_MS - COOLDOWN_MS);
    expect(engine.speak('Keep your torso upright.', 2)).toBe(true);
    expect(synth.spoken.filter((t) => t === 'Keep your torso upright.')).toHaveLength(2);
  });

  it('allows at most one low-priority cue every 2.5 s', () => {
    const { synth, engine, advance } = setup();
    engine.speak('Keep your torso upright.', 2);
    synth.finish();
    advance(1000);
    expect(engine.speak('Raise both arms evenly.', 2)).toBe(false);
    advance(COOLDOWN_MS);
    expect(engine.speak('Raise both arms evenly.', 2)).toBe(true);
  });

  it('skips low-priority cues while anything is speaking', () => {
    const { synth, engine, advance } = setup();
    engine.speak('Rep 1 of 10.', 1);
    advance(5000);
    expect(synth.speaking).toBe(true);
    expect(engine.speak('Hold.', 3)).toBe(false);
  });

  it('never skips rep announcements, even back to back', () => {
    const { synth, engine } = setup();
    for (let n = 1; n <= 10; n++) expect(engine.speak(`Rep ${n} of 10.`, 1, 'rep')).toBe(true);
    expect(synth.spoken).toHaveLength(10);
  });

  it('when muted it records the text but does not speak', () => {
    const { synth, engine } = setup();
    engine.setMuted(true);
    expect(engine.speak('Rep 1 of 10.', 1)).toBe(true);
    expect(synth.spoken).toEqual([]);
    expect(engine.lastText).toBe('Rep 1 of 10.');
  });

  it('remembers the mute choice', () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    new VoiceEngine({ synth: null, storage }).setMuted(true);
    expect(new VoiceEngine({ synth: null, storage }).muted).toBe(true);
  });

  it('unlock speaks an empty utterance once', () => {
    const { synth, engine } = setup();
    engine.unlock();
    engine.unlock();
    expect(synth.spoken).toEqual(['']);
    expect(synth.speaking).toBe(false);
  });
});

describe('phrases (SPEC §6.2)', () => {
  it('fills templates', () => {
    expect(phrase('rep_of', { vars: { n: 3, total: 10 } })).toBe('Rep 3 of 10.');
  });

  it('uses caregiver variants in caregiver mode', () => {
    expect(phrase('keep_torso_upright', { mode: 'caregiver' })).toBe('Ask them to keep their back straight.');
    expect(phrase('rep_of', { mode: 'caregiver', vars: { n: 3, total: 10 } })).toBe("That's a rep. 3 of 10.");
  });

  it('speaks Shona and Ndebele, with caregiver variants', () => {
    expect(phrase('rep_of', { lang: 'sn', vars: { n: 1, total: 5 } })).toBe('Nhamba 1 pa5.');
    expect(phrase('dont_arch_back', { lang: 'nd' })).toBe('Lingagobi umhlane wenu.');
    expect(phrase('rep_of', { lang: 'nd', mode: 'caregiver', vars: { n: 2, total: 5 } })).toBe('Kubaliwe. 2 ku-5.');
  });

  it('makes left and right agree with arm and leg', () => {
    expect(phrase('abd_raising_one', { vars: { side: 'left' } })).toBe('Raise your left arm slowly out to the side.');
    expect(phrase('abd_raising_one', { lang: 'sn', vars: { side: 'left' } })).toContain('ruoko rwenyu rworuboshwe');
    expect(phrase('abd_raising_one', { lang: 'nd', vars: { side: 'right' } })).toContain('ingalo yenu yesokudla');
    expect(phrase('screen_slb_intro', { lang: 'sn', vars: { side: 'right', seconds: 20 } })).toBe(
      'Mirai negumbo renyu rerudyi kwemasekondi 20.',
    );
    expect(phrase('screen_sls_intro', { lang: 'nd', vars: { side: 'left' } })).toContain('ngomlenze wenu wesokhohlo');
  });

  it('falls back to English for a missing key', () => {
    expect(phrase('no_such_cue', { lang: 'sn' })).toBe('');
    expect(phrase('none', { lang: 'nd' })).toBe('');
  });
});


describe('chiShona and isiNdebele voice (SPEC §6.3)', () => {
  class FakeAudio implements AudioLike {
    onended: (() => void) | null = null;
    onerror: (() => void) | null = null;
    played = false;
    paused = false;
    constructor(public url: string) {}
    play() {
      this.played = true;
    }
    pause() {
      this.paused = true;
    }
  }

  function setupLang(lang: 'sn' | 'nd', opts: { voices?: string[]; clips?: Record<string, string> } = {}) {
    const synth = new MockSynth() as MockSynth & { getVoices(): Array<{ lang: string; name: string }> };
    synth.getVoices = () => (opts.voices ?? []).map((l) => ({ lang: l, name: l }));
    const players: FakeAudio[] = [];
    let t = 0;
    const engine = new VoiceEngine({
      synth,
      createUtterance: (text) => ({ text, lang: '', rate: 1, pitch: 1, voice: null }),
      createAudio: (url) => {
        const a = new FakeAudio(url);
        players.push(a);
        return a;
      },
      clips: (_l, key) => opts.clips?.[key] ?? null,
      now: () => t,
      storage: null,
    });
    engine.lang = lang;
    return { synth, engine, players, advance: (ms: number) => (t += ms) };
  }

  it('never reads chiShona with an English voice: the words stay on screen and nothing is spoken', () => {
    const { synth, engine } = setupLang('sn', { voices: ['en-GB'] });
    const seen: string[] = [];
    engine.onText((x) => seen.push(x));
    expect(engine.speak('Mirai pakati.', 1, 'cal_move_center', 'Mirai pakati')).toBe(true);
    expect(synth.spoken).toEqual([]);
    expect(seen).toEqual(['Mirai pakati']);
  });

  it('speaks with the device voice when it has one for the language', () => {
    const { synth, engine } = setupLang('sn', { voices: ['sn-ZW'] });
    engine.speak('Mirai pakati.', 1, 'cal_move_center');
    expect(synth.spoken).toEqual(['Mirai pakati.']);
  });

  it('isiNdebele may use a close relative (Zulu) when that is the voice the device has', () => {
    const { synth, engine } = setupLang('nd', { voices: ['zu-ZA'] });
    engine.speak('Sala maphakathi.', 1, 'cal_move_center');
    expect(synth.spoken).toEqual(['Sala maphakathi.']);
  });

  it('plays a recorded clip when one exists, and the device voice is not used', () => {
    const { synth, engine, players } = setupLang('sn', { voices: [], clips: { cal_ready: '/voice/sn/cal_ready.mp3' } });
    engine.speak('Zvakanaka, magadzirira.', 1, 'cal_ready');
    expect(players.map((p) => [p.url, p.played])).toEqual([['/voice/sn/cal_ready.mp3', true]]);
    expect(synth.spoken).toEqual([]);
  });

  it('a clip that is playing holds back lower-priority cues, and a priority-1 cue interrupts it', () => {
    const { engine, players, advance } = setupLang('sn', { clips: { cal_ready: '/a.mp3', rep: '/b.mp3', tip: '/c.mp3' } });
    engine.speak('a', 1, 'cal_ready');
    advance(COOLDOWN_MS + 100);
    expect(engine.speak('c', 2, 'tip')).toBe(false);
    engine.speak('b', 1, 'rep');
    expect(players[0].paused).toBe(true);
    expect(players).toHaveLength(2);
    players[1].onended?.();
    advance(COOLDOWN_MS + 100);
    expect(engine.speak('c', 2, 'tip')).toBe(true);
  });

  it('muting stops a clip, and a muted engine plays nothing', () => {
    const { engine, players } = setupLang('nd', { clips: { cal_ready: '/a.mp3' } });
    engine.speak('a', 1, 'cal_ready');
    engine.setMuted(true);
    expect(players[0].paused).toBe(true);
    engine.speak('a', 1, 'cal_ready');
    expect(players).toHaveLength(1);
  });

  it('English is unchanged: no clips, and the device voice speaks as before', () => {
    const { synth, engine, players } = setupLang('sn', { voices: [], clips: { cal_ready: '/a.mp3' } });
    engine.lang = 'en';
    engine.speak('Ready.', 1, 'cal_ready');
    expect(players).toHaveLength(0);
    expect(synth.spoken).toEqual(['Ready.']);
  });

  it('clipUrl finds a clip only for chiShona and isiNdebele cues that are listed', () => {
    const list = { sn: ['cal_ready'], nd: [] };
    expect(clipUrl('sn', 'cal_ready', list)).toBe('/voice/sn/cal_ready.mp3');
    expect(clipUrl('sn', 'other', list)).toBeNull();
    expect(clipUrl('nd', 'cal_ready', list)).toBeNull();
    expect(clipUrl('en', 'cal_ready', list)).toBeNull();
  });
});
