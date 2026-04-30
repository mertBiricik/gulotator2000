"""Pydantic models for Gemini structured output and downstream stages."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

BlockType = Literal[
    "heading",
    "paragraph",
    "list_item",
    "table",
    "figure_caption",
    "footnote",
    "equation",
    "code",
    "quote",
]


class GlossaryEntry(BaseModel):
    en: str
    tr: str


class ChapterMarker(BaseModel):
    number: Optional[int] = None
    title_en: str
    title_tr: str


class TableData(BaseModel):
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)


class PageImage(BaseModel):
    index: int
    caption_en: Optional[str] = None
    caption_tr: Optional[str] = None
    description_en: Optional[str] = None
    description_tr: Optional[str] = None


class Block(BaseModel):
    type: BlockType
    level: Optional[int] = None
    english: str = ""
    turkish: str = ""
    formatting: List[Literal["bold", "italic", "underline", "strike"]] = Field(
        default_factory=list
    )
    list_ordered: Optional[bool] = None
    code_language: Optional[str] = None
    latex_source: Optional[str] = None
    table: Optional[TableData] = None


class PageOutput(BaseModel):
    """Top-level structured output Gemini returns for a single page."""

    page_number: int
    chapter_marker: Optional[ChapterMarker] = None
    blocks: List[Block] = Field(default_factory=list)
    page_images: List[PageImage] = Field(default_factory=list)
    new_glossary_terms: List[GlossaryEntry] = Field(default_factory=list)
    page_summary_en: str = ""
