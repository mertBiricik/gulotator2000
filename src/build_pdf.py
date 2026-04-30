"""Assemble the Turkish PDF from per-page PageOutput JSON files using WeasyPrint."""

from __future__ import annotations

import html
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from weasyprint import CSS, HTML

from .render import extract_page_images
from .schema import Block, PageOutput


def _esc(s: str) -> str:
    return html.escape(s or "", quote=False)


@dataclass
class _Chapter:
    number: int
    title_en: str
    title_tr: str
    blocks: List[Tuple[int, Block]] = field(default_factory=list)


def _split_chapters(pages: List[PageOutput]) -> List[_Chapter]:
    chapters: List[_Chapter] = []
    current: Optional[_Chapter] = None
    auto_no = 0
    for p in pages:
        marker = p.chapter_marker
        if marker is not None or current is None:
            auto_no += 1
            number = (marker.number if marker and marker.number is not None else auto_no)
            title_en = (marker.title_en if marker else f"Chapter {auto_no}")
            title_tr = (marker.title_tr if marker else f"Bölüm {auto_no}")
            current = _Chapter(number=number, title_en=title_en, title_tr=title_tr)
            chapters.append(current)
        for block in p.blocks:
            current.blocks.append((p.page_number, block))
    return chapters


def _block_to_html_tr(block: Block) -> str:
    text = _esc(block.turkish or block.english)
    if "bold" in block.formatting:
        text = f"<strong>{text}</strong>"
    if "italic" in block.formatting:
        text = f"<em>{text}</em>"

    bt = block.type
    if bt == "heading":
        lvl = max(2, min(6, block.level or 2))
        return f"<h{lvl}>{text}</h{lvl}>"
    if bt == "paragraph":
        return f"<p>{text}</p>"
    if bt == "list_item":
        return f"<li>{text}</li>"
    if bt == "quote":
        return f"<blockquote>{text}</blockquote>"
    if bt == "footnote":
        return f"<p class=\"footnote\">{text}</p>"
    if bt == "figure_caption":
        return f"<figcaption>{text}</figcaption>"
    if bt == "equation":
        latex = _esc(block.latex_source or block.english or "")
        return f"<div class=\"equation\"><span class=\"latex\">{latex}</span></div>"
    if bt == "code":
        return f"<pre><code>{_esc(block.english)}</code></pre>"
    if bt == "table" and block.table:
        head = "".join(f"<th>{_esc(h)}</th>" for h in block.table.headers)
        head_html = f"<thead><tr>{head}</tr></thead>" if head else ""
        body = "".join(
            "<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in row) + "</tr>"
            for row in block.table.rows
        )
        return f"<table>{head_html}<tbody>{body}</tbody></table>"
    return f"<p>{text}</p>"


def _wrap_lists(items_html: List[str], blocks: List[Block]) -> List[str]:
    out: List[str] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        if b.type == "list_item":
            ordered = bool(b.list_ordered)
            tag = "ol" if ordered else "ul"
            j = i
            chunk: List[str] = []
            while (
                j < len(blocks)
                and blocks[j].type == "list_item"
                and bool(blocks[j].list_ordered) == ordered
            ):
                chunk.append(items_html[j])
                j += 1
            out.append(f"<{tag}>" + "".join(chunk) + f"</{tag}>")
            i = j
        else:
            out.append(items_html[i])
            i += 1
    return out


def build_pdf(
    pages: List[PageOutput],
    pdf_source_path: Path,
    output_path: Path,
    title_tr: str,
    title_en: str,
    author: str,
    css_path: Path,
    images_dir: Optional[Path] = None,
) -> Path:
    images_dir = images_dir or Path("cache/images")
    images_dir.mkdir(parents=True, exist_ok=True)

    chapters = _split_chapters(pages)

    body_parts: List[str] = []
    body_parts.append(
        f"""
<section class="title-block">
  <h1>{_esc(title_tr)}</h1>
  <div class="author">{_esc(author)}</div>
  <div style="margin-top:0.5em;font-size:11pt;color:#777;">{_esc(title_en)} (Türkçe çeviri)</div>
</section>
"""
    )

    page_to_imgs: dict[int, List[Path]] = {}

    for chap in chapters:
        body_parts.append(
            f"<h1 class=\"chapter-title\">{_esc(chap.title_tr)}</h1>"
        )

        block_only = [b for _, b in chap.blocks]
        per_block_html = [_block_to_html_tr(b) for b in block_only]
        per_block_html = _wrap_lists(per_block_html, block_only)

        figure_idx_per_page: dict[int, int] = {}
        out_idx = 0
        for (page_no, block) in chap.blocks:
            html_part = per_block_html[out_idx] if out_idx < len(per_block_html) else None
            out_idx += 1
            if block.type == "figure_caption":
                if page_no not in page_to_imgs:
                    extracted = extract_page_images(pdf_source_path, page_no, images_dir)
                    page_to_imgs[page_no] = [p for _, p in extracted]
                imgs = page_to_imgs[page_no]
                fig_idx = figure_idx_per_page.get(page_no, 0)
                if fig_idx < len(imgs):
                    img_path = imgs[fig_idx]
                    figure_idx_per_page[page_no] = fig_idx + 1
                    body_parts.append(
                        f"<figure><img src=\"{img_path.resolve().as_uri()}\" alt=\"figure\"/>{html_part or ''}</figure>"
                    )
                    continue
            if html_part:
                body_parts.append(html_part)

    full_html = (
        "<!DOCTYPE html>"
        "<html lang=\"tr\">"
        "<head><meta charset=\"utf-8\"/>"
        f"<title>{_esc(title_tr)}</title>"
        "</head><body>"
        + "".join(body_parts)
        + "</body></html>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=full_html, base_url=str(Path.cwd())).write_pdf(
        target=str(output_path),
        stylesheets=[CSS(filename=str(css_path))],
    )
    return output_path
