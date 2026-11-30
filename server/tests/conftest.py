import os
import sys
import tempfile
from pathlib import Path

# Isolated data folders, and no real keys, before the app reads its settings.
_tmp = tempfile.mkdtemp(prefix="ordersuno-test-")
os.environ["DATA_DIR"] = str(Path(_tmp) / "data")
os.environ["REPLAY_DIR"] = str(Path(_tmp) / "replays")
for key in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "SMART_MODE"):
    os.environ.pop(key, None)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
