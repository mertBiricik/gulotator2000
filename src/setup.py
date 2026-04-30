"""Auto-detect book metadata and (re)generate config.yaml for a fresh book."""

from __future__ import annotations

import re
import shutil
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import fitz
import yaml
from pydantic import BaseModel

from .render import render_pdf_pages


class DetectedMetadata(BaseModel):
    title_en: str
    title_tr: str
    author: str
    language_source: str = "en"


def slugify(s: str, fallback: str = "book") -> str:
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s[:60] or fallback


def find_pdf_in_input(input_dir: Path) -> Optional[Path]:
    pdfs = sorted(input_dir.glob("*.pdf"))
    if not pdfs:
        return None
    if len(pdfs) > 1:
        print(
            f"[init] multiple PDFs found in {input_dir}; using first: {pdfs[0].name}.",
            file=sys.stderr,
        )
    return pdfs[0]


def read_pdf_metadata(pdf_path: Path) -> Dict[str, str]:
    """Read /Info dictionary from PDF. Returns possibly empty fields."""
    doc = fitz.open(pdf_path)
    try:
        meta = doc.metadata or {}
        return {
            "title": (meta.get("title") or "").strip(),
            "author": (meta.get("author") or "").strip(),
            "subject": (meta.get("subject") or "").strip(),
            "language": (meta.get("language") or "").strip(),
        }
    finally:
        doc.close()


def detect_via_gemini(
    pdf_path: Path,
    api_key: str,
    model: str = "gemini-2.5-flash",
    sample_pages: int = 2,
) -> Optional[DetectedMetadata]:
    """Render first N pages and ask Gemini for the book title and author."""
    from google import genai
    from google.genai import types
    from PIL import Image

    tmp_dir = pdf_path.parent / ".init_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        rendered = render_pdf_pages(
            pdf_path=pdf_path,
            out_dir=tmp_dir,
            dpi=150,
            page_start=1,
            page_end=sample_pages,
            image_format="png",
        )
        if not rendered:
            return None
        images = [Image.open(p.image_path) for p in rendered]

        system = (
            "You are a librarian. From the provided front-matter pages of a book, "
            "identify the book's English title and author. Provide a natural Turkish "
            "translation of the title. If author is not clearly stated, return an empty string. "
            "Output strictly the JSON schema. Do not include any extra text."
        )
        user = (
            "Identify the book's title and author from these front-matter page images. "
            "Respond in JSON with keys: title_en, title_tr, author, language_source."
        )

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=[*images, user],
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=DetectedMetadata,
                thinking_config=(
                    types.ThinkingConfig(thinking_budget=0)
                    if model.startswith("gemini-2.5")
                    else None
                ),
            ),
        )
        text = response.text or ""
        return DetectedMetadata.model_validate_json(text)
    except Exception as e:
        print(f"[init] gemini detection failed: {e}", file=sys.stderr)
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def naive_title_from_filename(pdf_path: Path) -> str:
    raw = pdf_path.stem
    raw = re.sub(r"[_\-]+", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw.title() or "Untitled"


@dataclass
class InitResult:
    config: Dict
    detected: DetectedMetadata
    source: str
    pdf_path: Path


def build_config(
    pdf_path: Path,
    detected: DetectedMetadata,
    project_root: Path,
    slug: Optional[str] = None,
) -> Dict:
    slug = slug or slugify(detected.title_en) or slugify(detected.title_tr) or "book"
    rel_pdf = pdf_path.relative_to(project_root) if pdf_path.is_relative_to(project_root) else pdf_path
    return {
        "book": {
            "title_en": detected.title_en,
            "title_tr": detected.title_tr,
            "author": detected.author or "Unknown",
            "language_source": detected.language_source or "en",
            "language_target": "tr",
            "identifier": f"urn:uuid:{uuid.uuid4()}",
            "slug": slug,
        },
        "pdf_input": {
            "path": str(rel_pdf).replace("\\", "/"),
            "page_start": None,
            "page_end": None,
        },
        "render": {
            "dpi": 200,
            "format": "png",
            "out_dir": f"cache/{slug}/pages",
        },
        "gemini": {
            "model": "gemini-2.5-flash",
            "temperature": 0.2,
            "thinking_budget": 0,
            "max_concurrent": 4,
            "max_retries": 5,
            "retry_min_wait_s": 2,
            "retry_max_wait_s": 60,
        },
        "cache": {
            "json_dir": f"cache/{slug}/json",
            "images_dir": f"cache/{slug}/images",
        },
        "output": {
            "epub_path": f"output/{slug}_en.epub",
            "pdf_path": f"output/{slug}_tr.pdf",
        },
        "context": {
            "prev_page_chars": 600,
            "glossary_path": f"cache/{slug}/glossary.yaml",
        },
    }


def write_config(config: Dict, config_path: Path, backup: bool = True) -> Path:
    if backup and config_path.exists():
        backup_path = config_path.with_suffix(config_path.suffix + ".bak")
        shutil.copy2(config_path, backup_path)
        print(f"[init] backed up existing config -> {backup_path.name}")
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, allow_unicode=True, sort_keys=False)
    return config_path


def detect_book(
    pdf_path: Path,
    use_gemini: bool,
    api_key: Optional[str],
    gemini_model: str = "gemini-2.5-flash",
) -> tuple[DetectedMetadata, str]:
    """Return DetectedMetadata and a string indicating the detection source."""
    pdf_meta = read_pdf_metadata(pdf_path)
    pdf_title = pdf_meta.get("title", "")
    pdf_author = pdf_meta.get("author", "")
    has_pdf_title = bool(pdf_title)
    has_pdf_author = bool(pdf_author)

    if has_pdf_title and not use_gemini:
        return (
            DetectedMetadata(
                title_en=pdf_title,
                title_tr=pdf_title,
                author=pdf_author or "Unknown",
                language_source="en",
            ),
            "pdf_metadata",
        )

    if use_gemini and api_key:
        detected = detect_via_gemini(pdf_path, api_key=api_key, model=gemini_model)
        if detected is not None:
            if has_pdf_author and not detected.author:
                detected = detected.model_copy(update={"author": pdf_author})
            if has_pdf_title and not detected.title_en:
                detected = detected.model_copy(update={"title_en": pdf_title})
            return detected, "gemini_vision"

    fallback_title = pdf_title or naive_title_from_filename(pdf_path)
    return (
        DetectedMetadata(
            title_en=fallback_title,
            title_tr=fallback_title,
            author=pdf_author or "Unknown",
            language_source="en",
        ),
        "filename" if not pdf_title else "pdf_metadata",
    )


def clean_book_artifacts(config: Dict, project_root: Path) -> List[Path]:
    """Delete cache + previous outputs for this book. Returns deleted paths."""
    deleted: List[Path] = []
    targets: List[Path] = []
    for key in ("render", "cache"):
        section = config.get(key, {})
        for sub in section.values():
            if isinstance(sub, str):
                targets.append(project_root / sub)
    for v in (config.get("output", {}) or {}).values():
        if isinstance(v, str):
            targets.append(project_root / v)
    glossary = (config.get("context", {}) or {}).get("glossary_path")
    if glossary:
        targets.append(project_root / glossary)

    for path in targets:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            deleted.append(path)
        elif path.is_file():
            try:
                path.unlink()
                deleted.append(path)
            except Exception:
                pass
    return deleted
