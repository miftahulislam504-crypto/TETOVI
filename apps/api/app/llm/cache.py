"""A small on-disk cache of model answers, so running the same story again does not spend a cloud quota.

Only answers the story engine accepted are stored (see `accept_last` in base.py), so a rejected answer is never
replayed. The key covers everything that decides the answer: provider, model, messages, schema and settings.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Optional


class LLMCache:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    @staticmethod
    def key(*parts) -> str:
        blob = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> Optional[str]:
        try:
            data = json.loads(self._path(key).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        text = data.get("text") if isinstance(data, dict) else None
        return text if isinstance(text, str) and text else None

    def put(self, key: str, text: str) -> None:
        """Best effort: a cache that cannot be written is only a missed saving, never an error."""
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"text": text}, handle, ensure_ascii=False)
            os.replace(temp, path)
        except OSError:
            pass
