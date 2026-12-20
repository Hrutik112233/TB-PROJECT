import json
import os
from functools import lru_cache
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "pipeline.json"


@lru_cache(maxsize=1)
def load_config() -> dict:
    path = Path(os.environ.get("ML_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    return json.loads(path.read_text(encoding="utf-8"))
