"""Assemble the English EPUB from per-page PageOutput JSON files."""

from __future__ import annotations

import html
import mimetypes
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from ebooklib import epub

from .render import extract_page_images
from .schema import Block, PageOutput

EPUB_CSS = """
body { font-family: Georgia, "EB Garamond", serif; line-height: 1.55; }
h1 { font-size: 1.8em; margin-top: 1.5em; }
h2 { font-size: 1.4em; margin-top: 1.2em; }
h3 { font-size: 1.2em; }
p  { text-indent: 1.2em; margin: 0.4em 0; }
pre, code { font-family: "JetBrains Mono", Menlo, Consolas, monospace; }
pre { background: #f5f5f5; padding: 0.6em 0.8em; overflow-x: auto; font-size: 0.9em; }
code { background: #f5f5f5; padding: 0 0.2em; }
table { border-collapse: collapse; margin: 0.6em 0; width: 100%; }
th, td { border: 1px solid #aaa; padding: 0.3em 0.5em; vertical-align: top; }
th { background: #eee; }
figure { text-align: center; margin: 1em 0; }
figure img { max-width: 100%; }
figcaption { font-style: italic; color: #444; font-size: 0.92em; margin-top: 0.3em; }
.equation { font-family: serif; text-align: center; margin: 0.6em 0; }
.footnote { font-size: 0.85em; color: #555; }
blockquote { border-left: 3px solid #ccc; margin: 0.6em 0; padding-left: 0.8em; color: #333; }
"""


@dataclass
class _Chapter:
    number: int
    title_en: str
    title_tr: str
    blocks: List[Tuple[int, Block]] = field(default_factory=list)
    page_image_paths: List[Path] = field(default_factory=list)


def _esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def _block_to_html_en(block: Block) -> str:
    text = _esc(block.english)
    if "bold" in block.formatting:
        text = f"<strong>{text}</strong>"
    if "italic" in block.formatting:
        text = f"<em>{text}</em>"

    bt = block.type
    if bt == "heading":
        lvl = max(1, min(6, block.level or 2))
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
        return f"<div class=\"equation\">$${latex}$$</div>"
    if bt == "code":
        lang = _esc(block.code_language or "")
        return f"<pre><code data-lang=\"{lang}\">{_esc(block.english)}</code></pre>"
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
    """Group consecutive list_item blocks into <ul>/<ol>."""
    out: List[str] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        if b.type == "list_item":
            ordered = bool(b.list_ordered)
            tag = "ol" if ordered else "ul"
            j = i
            chunk: List[str] = []
            while j < len(blocks) and blocks[j].type == "list_item" and bool(blocks[j].list_ordered) == ordered:
                chunk.append(items_html[j])
                j += 1
            out.append(f"<{tag}>" + "".join(chunk) + f"</{tag}>")
            i = j
        else:
            out.append(items_html[i])
            i += 1
    return out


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


def _slug(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", s.strip())
    s = re.sub(r"-+", "-", s).strip("-")
    return s.lower() or uuid.uuid4().hex[:8]


def build_epub(
    pages: List[PageOutput],
    pdf_source_path: Path,
    output_path: Path,
    title_en: str,
    author: str,
    language: str = "en",
    identifier: Optional[str] = None,
    images_dir: Optional[Path] = None,
) -> Path:
    book = epub.EpubBook()
    book.set_identifier(identifier or f"urn:uuid:{uuid.uuid4()}")
    book.set_title(title_en)
    book.set_language(language)
    book.add_author(author)

    css = epub.EpubItem(
        uid="style", file_name="style/main.css", media_type="text/css", content=EPUB_CSS
    )
    book.add_item(css)

    images_dir = images_dir or Path("cache/images")
    images_dir.mkdir(parents=True, exist_ok=True)

    chapters = _split_chapters(pages)
    epub_chapters: List[epub.EpubHtml] = []
    page_to_imgs: dict[int, List[Path]] = {}

    for chap_idx, chap in enumerate(chapters, start=1):
        body_parts: List[str] = []
        seen_pages: List[int] = []
        for page_no, block in chap.blocks:
            if page_no not in seen_pages:
                seen_pages.append(page_no)

        block_only = [b for _, b in chap.blocks]
        per_block_html = [_block_to_html_en(b) for b in block_only]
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
                    epub_img_name = f"images/{img_path.name}"
                    media_type = mimetypes.guess_type(img_path.name)[0] or "image/png"
                    if not any(it.file_name == epub_img_name for it in book.get_items()):
                        with open(img_path, "rb") as f:
                            book.add_item(
                                epub.EpubItem(
                                    uid=f"img-{img_path.stem}",
                                    file_name=epub_img_name,
                                    media_type=media_type,
                                    content=f.read(),
                                )
                            )
                    body_parts.append(
                        f"<figure><img src=\"{epub_img_name}\" alt=\"figure\"/>{html_part or ''}</figure>"
                    )
                    continue
            body_parts.append(html_part or "")

        chap_filename = f"chap_{chap_idx:03d}_{_slug(chap.title_en)}.xhtml"
        chap_doc = epub.EpubHtml(
            title=chap.title_en,
            file_name=chap_filename,
            lang=language,
        )
        chap_doc.content = (
            f"<?xml version='1.0' encoding='utf-8'?>"
            f"<html xmlns='http://www.w3.org/1999/xhtml'>"
            f"<head><title>{_esc(chap.title_en)}</title>"
            f"<link rel='stylesheet' type='text/css' href='style/main.css'/></head>"
            f"<body><h1>{_esc(chap.title_en)}</h1>"
            f"{''.join(body_parts)}"
            f"</body></html>"
        )
        chap_doc.add_item(css)
        book.add_item(chap_doc)
        epub_chapters.append(chap_doc)

    book.toc = tuple(epub_chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *epub_chapters]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(output_path), book)
    return output_path
