"""Declaration-level content-hash cache for proved results."""

import json
import os
from pathlib import Path


def default_cache_dir() -> str:
    env = os.environ.get("PROVER_CACHE_DIR")
    if env:
        return env
    repo_root = Path(__file__).resolve().parents[2]
    return str(repo_root / ".tools" / "prover-cache")


class Cache:
    def __init__(self, cache_dir: str):
        self.dir = Path(cache_dir)

    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get(self, key: str) -> dict | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("key") != key:
            return None
        record = data.get("record")
        if not isinstance(record, dict):
            return None
        return data

    def put(self, key: str, record: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        data = {"key": key, "record": record}
        path = self._path(key)
        tmp = self.dir / f".{key}.tmp"
        tmp.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
