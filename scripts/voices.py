"""How alike is every turn of a recording to every other? For calibrating the
voice thresholds from evidence (config.SPEAKER_THRESHOLD, speakers.CHANGE_THRESHOLD).

Replays the recording through the app's own speech detection, voice-change
split and voice embeddings, then prints each turn and a similarity matrix.
Same person: high numbers; different people: low ones. The join threshold
belongs in the gap between them. Run with the server's venv:

    server/.venv/Scripts/python scripts/voices.py "Recording.mp3"     (Windows)
    server/.venv/bin/python scripts/voices.py "Recording.mp3"         (macOS, Linux)
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from app.config import settings  # noqa: E402
from app.pipeline.audio import SAMPLE_RATE, decode_any  # noqa: E402
from app.pipeline.models import models  # noqa: E402
from app.pipeline.speakers import split_by_speaker  # noqa: E402
from app.pipeline.vad import StreamingVad  # noqa: E402

path = Path(sys.argv[1])
if len(sys.argv) > 2:
    settings.split_hop_s = float(sys.argv[2])
samples = decode_any(path.read_bytes())
print(f"{path.name}: {len(samples) / SAMPLE_RATE:.1f} s")

vad = StreamingVad()
frame = SAMPLE_RATE // 50
segments = []
for i in range(0, len(samples), frame):
    segs, _, _ = vad.accept(samples[i:i + frame])
    segments += segs
segs, _, _ = vad.accept(np.zeros(SAMPLE_RATE, dtype=np.float32))
segments += segs + vad.flush()

emb = models.embedder()
turns = []
for seg in segments:
    for a, b in split_by_speaker(seg.samples, emb):
        part = seg.samples[a:b]
        turns.append((seg.start_s + a / SAMPLE_RATE, len(part) / SAMPLE_RATE, emb.embed(part), part))

print(f"{len(segments)} VAD segments -> {len(turns)} turns after the voice split")
for i, (start, dur, _, _) in enumerate(turns):
    print(f"  T{i}: {start:5.1f}s  {dur:.1f}s")
print("\nsimilarity matrix:")
print("      " + " ".join(f"  T{j:<2}" for j in range(len(turns))))
for i, (_, _, ei, _) in enumerate(turns):
    print(f"  T{i:<2} " + " ".join(f"{float(ei @ ej):5.2f}" for _, _, ej, _ in turns))
