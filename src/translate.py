"""Async Gemini client with retries, caching, and rolling context."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image
from google import genai
from google.genai import types
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from tqdm.asyncio import tqdm_asyncio

from .glossary import Glossary
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .schema import PageOutput

RETRYABLE_EXCEPTIONS = (
    asyncio.TimeoutError,
    ConnectionError,
    OSError,
)


class TranslationError(RuntimeError):
    pass


class GeminiTranslator:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        temperature: float = 0.2,
        thinking_budget: int = 0,
        max_concurrent: int = 4,
        max_retries: int = 5,
        retry_min_wait_s: float = 2.0,
        retry_max_wait_s: float = 60.0,
    ) -> None:
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.temperature = temperature
        self.thinking_budget = thinking_budget
        self.semaphore = asyncio.Semaphore(max_concurrent)
        self.max_retries = max_retries
        self.retry_min_wait_s = retry_min_wait_s
        self.retry_max_wait_s = retry_max_wait_s

    def _config(self) -> types.GenerateContentConfig:
        kwargs: Dict[str, object] = {
            "system_instruction": SYSTEM_PROMPT,
            "temperature": self.temperature,
            "response_mime_type": "application/json",
            "response_schema": PageOutput,
        }
        if self.model.startswith("gemini-2.5"):
            kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_budget=self.thinking_budget
            )
        return types.GenerateContentConfig(**kwargs)

    async def _call_once(self, image: Image.Image, user_prompt: str) -> PageOutput:
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=[image, user_prompt],
            config=self._config(),
        )
        text = response.text
        if not text:
            raise TranslationError("Empty response from Gemini")
        try:
            return PageOutput.model_validate_json(text)
        except Exception as e:
            raise TranslationError(f"Schema validation failed: {e}\nRaw: {text[:500]}")

    async def translate_page(
        self,
        image_path: Path,
        page_number: int,
        total_pages: int,
        previous_summary: str,
        previous_tail: str,
        glossary: Glossary,
    ) -> PageOutput:
        user_prompt = build_user_prompt(
            page_number=page_number,
            total_pages=total_pages,
            previous_summary=previous_summary,
            previous_tail=previous_tail,
            glossary=glossary.as_entries(),
        )
        image = Image.open(image_path)
        async with self.semaphore:
            async for attempt in AsyncRetrying(
                reraise=True,
                stop=stop_after_attempt(self.max_retries),
                wait=wait_exponential(
                    multiplier=1,
                    min=self.retry_min_wait_s,
                    max=self.retry_max_wait_s,
                ),
                retry=retry_if_exception_type(
                    RETRYABLE_EXCEPTIONS + (TranslationError,)
                ),
            ):
                with attempt:
                    return await self._call_once(image, user_prompt)
        raise TranslationError("Unreachable")


def _cache_file(json_dir: Path, page_number: int) -> Path:
    return json_dir / f"page_{page_number:04d}.json"


def _load_cached(json_dir: Path, page_number: int) -> Optional[PageOutput]:
    path = _cache_file(json_dir, page_number)
    if not path.exists():
        return None
    try:
        return PageOutput.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_cached(json_dir: Path, page_number: int, data: PageOutput) -> None:
    path = _cache_file(json_dir, page_number)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data.model_dump_json(indent=2), encoding="utf-8")


def _last_paragraph(blocks) -> str:
    for block in reversed(blocks):
        if block.type == "paragraph" and block.english:
            return block.english
    return ""


async def translate_book(
    rendered_pages: List[Dict],
    json_dir: Path,
    glossary_path: Path,
    translator: GeminiTranslator,
    prev_page_chars: int = 600,
    show_progress: bool = True,
) -> List[PageOutput]:
    """Translate all rendered pages, with rolling context and shared glossary.

    rendered_pages is a list of dicts: {page_number, image_path, total_pages}.
    Returns the list of PageOutput in page order.
    """
    glossary = Glossary.load(glossary_path)

    last_completed_summary: str = ""
    last_completed_tail: str = ""
    state_lock = asyncio.Lock()

    results: Dict[int, PageOutput] = {}
    total_pages = len(rendered_pages)

    cached_pages = []
    pending_pages = []
    for entry in rendered_pages:
        page_no = entry["page_number"]
        cached = _load_cached(json_dir, page_no)
        if cached is not None:
            results[page_no] = cached
            cached_pages.append(page_no)
            glossary.add_many(cached.new_glossary_terms)
            last_completed_summary = cached.page_summary_en or last_completed_summary
            tail = _last_paragraph(cached.blocks)
            if tail:
                last_completed_tail = tail[-prev_page_chars:]
        else:
            pending_pages.append(entry)

    if show_progress and cached_pages:
        print(f"[translate] cache hits: {len(cached_pages)} / {total_pages}")

    async def worker(entry: Dict) -> None:
        nonlocal last_completed_summary, last_completed_tail
        page_no = entry["page_number"]
        image_path = entry["image_path"]
        async with state_lock:
            ctx_summary = last_completed_summary
            ctx_tail = last_completed_tail
            current_glossary_snapshot = Glossary(
                {g.en: g.tr for g in glossary.as_entries()}
            )

        page_output = await translator.translate_page(
            image_path=image_path,
            page_number=page_no,
            total_pages=total_pages,
            previous_summary=ctx_summary,
            previous_tail=ctx_tail,
            glossary=current_glossary_snapshot,
        )

        async with state_lock:
            results[page_no] = page_output
            _save_cached(json_dir, page_no, page_output)
            glossary.add_many(page_output.new_glossary_terms)
            glossary.save(glossary_path)
            if page_output.page_summary_en:
                last_completed_summary = page_output.page_summary_en
            tail = _last_paragraph(page_output.blocks)
            if tail:
                last_completed_tail = tail[-prev_page_chars:]

    if pending_pages:
        coros = [worker(e) for e in pending_pages]
        if show_progress:
            await tqdm_asyncio.gather(*coros, desc="translate")
        else:
            await asyncio.gather(*coros)

    return [results[entry["page_number"]] for entry in rendered_pages if entry["page_number"] in results]


def get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Put it in .env or export it in your shell."
        )
    return key
