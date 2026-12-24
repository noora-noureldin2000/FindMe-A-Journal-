"""Small on-disk JSON cache so API calls are not repeated unnecessarily."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

from .config import get_cache_dir


def _path_for(namespace: str, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    folder = get_cache_dir() / namespace
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{digest}.json"


def cached_json(
    namespace: str,
    key: str,
    fetch: Callable[[], Any],
    ttl_seconds: int = 7 * 24 * 3600,
    allow_null: bool = True,
) -> Any:
    """Return cached JSON, or call ``fetch`` and cache a successful result.

    Errors are represented by fetch raising; exceptions are not cached.
    """

    path = _path_for(namespace, key)
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - float(payload.get("ts", 0)) < ttl_seconds:
                if payload.get("data") is not None or allow_null:
                    return payload.get("data")
        except Exception:
            pass

    data = fetch()
    if data is not None or allow_null:
        try:
            path.write_text(
                json.dumps({"ts": time.time(), "key": key, "data": data}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
    return data


def clear_cache() -> int:
    """Delete cached files and return how many files were removed."""

    root = get_cache_dir()
    removed = 0
    for path in root.rglob("*.json"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed
