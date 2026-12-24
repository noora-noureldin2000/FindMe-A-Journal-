"""Batch manuscript loading and ZIP export helpers."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from .models import Manuscript, PipelineResult


def _parse_keywords(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if not value:
        return []
    return [part.strip() for part in str(value).replace(";", ",").split(",") if part.strip()]


def load_manuscripts(source: str | Path | io.TextIOBase, filename: str = "") -> list[Manuscript]:
    """Load one or more manuscripts from a CSV or JSON file/stream.

    CSV columns: title, abstract (required); author, field, keywords, language,
    notes, filename (optional). JSON can be a list of objects or {"manuscripts": [...]}.
    """

    if isinstance(source, (str, Path)):
        path = Path(source)
        text = path.read_text(encoding="utf-8-sig")
        name = path.name.lower()
    else:
        content = source.read()
        text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
        name = (filename or getattr(source, "name", "")).lower()

    stripped = text.lstrip()
    items: list[dict[str, Any]]
    if name.endswith(".json") or stripped.startswith("[") or stripped.startswith("{"):
        payload = json.loads(text)
        if isinstance(payload, dict) and "manuscripts" in payload:
            items = list(payload["manuscripts"])
        elif isinstance(payload, dict) and "title" in payload:
            items = [payload]
        elif isinstance(payload, list):
            items = list(payload)
        else:
            raise ValueError("JSON must be a list of manuscripts or {'manuscripts': [...]}")
    else:
        reader = csv.DictReader(io.StringIO(text))
        items = []
        for row in reader:
            cleaned = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if not cleaned.get("title") and not cleaned.get("abstract"):
                continue
            items.append(cleaned)

    manuscripts: list[Manuscript] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        clean = {str(k).strip().lower(): v for k, v in item.items()}
        manuscript = Manuscript.from_dict(
            {
                "title": clean.get("title", ""),
                "abstract": clean.get("abstract", ""),
                "author": clean.get("author", ""),
                "field": clean.get("field", ""),
                "keywords": _parse_keywords(clean.get("keywords")),
                "language": clean.get("language", "en") or "en",
                "notes": clean.get("notes", ""),
                "filename": clean.get("filename", "") or f"paper_{idx}",
            }
        )
        if manuscript.title.strip() and manuscript.abstract.strip():
            manuscripts.append(manuscript)
    if not manuscripts:
        raise ValueError("No valid manuscripts found (each needs a non-empty title and abstract).")
    return manuscripts


def write_results_zip(results: list[PipelineResult]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for result in results:
            name = Path(result.output_path).name
            archive.writestr(name, result.docx_bytes)
    return buffer.getvalue()
