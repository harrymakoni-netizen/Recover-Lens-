"""Generate chiShona cue clips with Meta's MMS text-to-speech model (facebook/mms-tts-sna).

NOT RUN YET: written for Google Colab or any machine with internet access to Hugging Face and ffmpeg.
The model licence is CC-BY-NC 4.0 (non-commercial). The output is a clear but synthetic voice: a native chiShona
speaker must listen to every clip and correct the text before it is shipped. Do not describe it as fluent.

    pip install transformers torch scipy
    python generate_shona_mms.py cues-sn.json --limit 40 --out sn

Then copy the mp3 files into frontend/public/voice/sn/ and run, in frontend/:  npx tsx scripts/voice-manifest.ts
"""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

import scipy.io.wavfile as wavfile
import torch
from transformers import AutoTokenizer, VitsModel


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cues", help="cues-sn.json from `npx tsx scripts/voice-sheet.ts`")
    ap.add_argument("--out", default="sn")
    ap.add_argument("--limit", type=int, default=40, help="first N cues (they are ordered by how often a patient hears them)")
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained("facebook/mms-tts-sna")
    model = VitsModel.from_pretrained("facebook/mms-tts-sna").eval()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = json.loads(Path(args.cues).read_text())[: args.limit]
    for row in rows:
        # MMS Shona expects lower-case Latin letters.
        text = re.sub(r"\s+", " ", row["text"].lower()).strip()
        torch.manual_seed(0)  # the same text gives the same clip every run
        with torch.no_grad():
            wave = model(**tok(text, return_tensors="pt")).waveform[0].numpy()
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "clip.wav"
            wavfile.write(wav_path, model.config.sampling_rate, wave)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-af", "loudnorm=I=-16:TP=-1.5", "-codec:a", "libmp3lame", "-qscale:a", "4", str(out / f"{row['key']}.mp3")],
                check=True,
            )
        print("wrote", row["key"], "|", row["text"])


if __name__ == "__main__":
    main()
