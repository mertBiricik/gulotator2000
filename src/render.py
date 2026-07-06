"""Render PDF pages to images and extract embedded raster images."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import fitz


@dataclass
class RenderedPage:
    page_number: int
    image_path: Path
    width: int
    height: int


def render_pdf_pages(
    pdf_path: Path,
    out_dir: Path,
    dpi: int = 200,
    page_start: Optional[int] = None,
    page_end: Optional[int] = None,
    image_format: str = "png",
) -> List[RenderedPage]:
    """Render each PDF page to an image file. Returns metadata per page.

    page_start and page_end are 1-indexed and inclusive. None means whole document.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    total = doc.page_count
    start = (page_start or 1) - 1
    end = (page_end or total)
    start = max(0, start)
    end = min(total, end)

    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)

    rendered: List[RenderedPage] = []
    for idx in range(start, end):
        page = doc.load_page(idx)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        page_no = idx + 1
        path = out_dir / f"page_{page_no:04d}.{image_format}"
        if image_format.lower() == "png":
            pix.save(str(path))
        else:
            pix.pil_save(str(path), format=image_format.upper())
        rendered.append(
            RenderedPage(page_number=page_no, image_path=path, width=pix.width, height=pix.height)
        )
    doc.close()
    return rendered


def extract_page_images(
    pdf_path: Path,
    page_number: int,
    out_dir: Path,
) -> List[Tuple[int, Path]]:
    """Extract embedded raster images on a given page. Returns [(local_index, path)]."""
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    try:
        page = doc.load_page(page_number - 1)
        infos = page.get_images(full=True)
        results: List[Tuple[int, Path]] = []
        for local_idx, info in enumerate(infos):
            xref = info[0]
            pix = fitz.Pixmap(doc, xref)
            if pix.colorspace and pix.colorspace.name not in (fitz.csRGB.name, fitz.csGRAY.name):
                pix = fitz.Pixmap(fitz.csRGB, pix)
            path = out_dir / f"p{page_number:04d}_img{local_idx:02d}.png"
            pix.save(str(path))
            results.append((local_idx, path))
        return results
    finally:
        doc.close()


def get_page_count(pdf_path: Path) -> int:
    doc = fitz.open(pdf_path)
    try:
        return doc.page_count
    finally:
        doc.close()
