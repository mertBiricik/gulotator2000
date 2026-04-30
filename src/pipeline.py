"""CLI orchestrator for the translation pipeline."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from dotenv import load_dotenv

from .build_epub import build_epub
from .build_pdf import build_pdf
from .render import get_page_count, render_pdf_pages
from .schema import PageOutput
from .setup import (
    build_config,
    clean_book_artifacts,
    detect_book,
    find_pdf_in_input,
    slugify,
    write_config,
)
from .translate import GeminiTranslator, get_api_key, translate_book

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"


def load_config(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_all_cached(json_dir: Path) -> List[PageOutput]:
    files = sorted(json_dir.glob("page_*.json"))
    out: List[PageOutput] = []
    for f in files:
        try:
            out.append(PageOutput.model_validate_json(f.read_text(encoding="utf-8")))
        except Exception as e:
            print(f"[load] skipping {f.name}: {e}", file=sys.stderr)
    return out


def resolve_path(p: str, root: Path) -> Path:
    pp = Path(p)
    return pp if pp.is_absolute() else (root / pp)


def cmd_render(args: argparse.Namespace, cfg: Dict[str, Any]) -> None:
    pdf_in = resolve_path(args.pdf or cfg["pdf_input"]["path"], ROOT)
    out_dir = resolve_path(cfg["render"]["out_dir"], ROOT)
    page_start = args.page_start or cfg["pdf_input"].get("page_start")
    page_end = args.page_end or cfg["pdf_input"].get("page_end")

    total = get_page_count(pdf_in)
    print(f"[render] {pdf_in.name}: {total} pages total")
    rendered = render_pdf_pages(
        pdf_path=pdf_in,
        out_dir=out_dir,
        dpi=cfg["render"]["dpi"],
        page_start=page_start,
        page_end=page_end,
        image_format=cfg["render"]["format"],
    )
    print(f"[render] wrote {len(rendered)} images to {out_dir}")


def cmd_translate(args: argparse.Namespace, cfg: Dict[str, Any]) -> None:
    load_dotenv(ROOT / ".env")
    api_key = get_api_key()

    pdf_in = resolve_path(args.pdf or cfg["pdf_input"]["path"], ROOT)
    pages_dir = resolve_path(cfg["render"]["out_dir"], ROOT)
    json_dir = resolve_path(cfg["cache"]["json_dir"], ROOT)
    glossary_path = resolve_path(cfg["context"]["glossary_path"], ROOT)

    image_paths = sorted(pages_dir.glob(f"page_*.{cfg['render']['format']}"))
    if not image_paths:
        print(
            f"[translate] no rendered pages found in {pages_dir}. Run `render` first.",
            file=sys.stderr,
        )
        sys.exit(2)

    total_pages = get_page_count(pdf_in)
    rendered_pages = []
    for path in image_paths:
        try:
            num = int(path.stem.split("_")[1])
        except Exception:
            continue
        rendered_pages.append({"page_number": num, "image_path": path, "total_pages": total_pages})

    translator = GeminiTranslator(
        api_key=api_key,
        model=cfg["gemini"]["model"],
        temperature=cfg["gemini"]["temperature"],
        thinking_budget=cfg["gemini"]["thinking_budget"],
        max_concurrent=cfg["gemini"]["max_concurrent"],
        max_retries=cfg["gemini"]["max_retries"],
        retry_min_wait_s=cfg["gemini"]["retry_min_wait_s"],
        retry_max_wait_s=cfg["gemini"]["retry_max_wait_s"],
    )

    asyncio.run(
        translate_book(
            rendered_pages=rendered_pages,
            json_dir=json_dir,
            glossary_path=glossary_path,
            translator=translator,
            prev_page_chars=cfg["context"]["prev_page_chars"],
        )
    )
    print(f"[translate] complete; cache at {json_dir}")


def cmd_build_epub(args: argparse.Namespace, cfg: Dict[str, Any]) -> None:
    pdf_in = resolve_path(args.pdf or cfg["pdf_input"]["path"], ROOT)
    json_dir = resolve_path(cfg["cache"]["json_dir"], ROOT)
    output_path = resolve_path(cfg["output"]["epub_path"], ROOT)
    images_dir = resolve_path(cfg["cache"]["images_dir"], ROOT)

    pages = load_all_cached(json_dir)
    if not pages:
        print(f"[build-epub] no cached pages in {json_dir}", file=sys.stderr)
        sys.exit(2)

    out = build_epub(
        pages=pages,
        pdf_source_path=pdf_in,
        output_path=output_path,
        title_en=cfg["book"]["title_en"],
        author=cfg["book"]["author"],
        language=cfg["book"]["language_source"],
        identifier=cfg["book"].get("identifier"),
        images_dir=images_dir,
    )
    print(f"[build-epub] wrote {out}")


def cmd_build_pdf(args: argparse.Namespace, cfg: Dict[str, Any]) -> None:
    pdf_in = resolve_path(args.pdf or cfg["pdf_input"]["path"], ROOT)
    json_dir = resolve_path(cfg["cache"]["json_dir"], ROOT)
    output_path = resolve_path(cfg["output"]["pdf_path"], ROOT)
    images_dir = resolve_path(cfg["cache"]["images_dir"], ROOT)
    css_path = ROOT / "assets" / "css" / "pdf.css"

    pages = load_all_cached(json_dir)
    if not pages:
        print(f"[build-pdf] no cached pages in {json_dir}", file=sys.stderr)
        sys.exit(2)

    out = build_pdf(
        pages=pages,
        pdf_source_path=pdf_in,
        output_path=output_path,
        title_tr=cfg["book"]["title_tr"],
        title_en=cfg["book"]["title_en"],
        author=cfg["book"]["author"],
        css_path=css_path,
        images_dir=images_dir,
    )
    print(f"[build-pdf] wrote {out}")


def cmd_init(args: argparse.Namespace, _cfg: Dict[str, Any]) -> None:
    """Auto-detect book metadata and rewrite config.yaml. Optionally clean cache."""
    load_dotenv(ROOT / ".env")
    input_dir = ROOT / "input"
    if args.pdf:
        pdf_path = resolve_path(args.pdf, ROOT)
    else:
        found = find_pdf_in_input(input_dir)
        if not found:
            print(
                f"[init] no PDF found in {input_dir}. Place your PDF there or pass --pdf.",
                file=sys.stderr,
            )
            sys.exit(2)
        pdf_path = found
    if not pdf_path.exists():
        print(f"[init] PDF not found: {pdf_path}", file=sys.stderr)
        sys.exit(2)

    api_key: Optional[str] = None
    if args.detect_with_gemini:
        try:
            api_key = get_api_key()
        except Exception as e:
            print(f"[init] {e}", file=sys.stderr)
            sys.exit(2)

    detected, source = detect_book(
        pdf_path=pdf_path,
        use_gemini=args.detect_with_gemini,
        api_key=api_key,
    )
    print(
        f"[init] detected via {source}: title_en='{detected.title_en}' "
        f"title_tr='{detected.title_tr}' author='{detected.author}'"
    )

    slug = args.slug or slugify(detected.title_en) or slugify(detected.title_tr)
    config = build_config(pdf_path=pdf_path, detected=detected, project_root=ROOT, slug=slug)

    if args.clean:
        deleted = clean_book_artifacts(config, ROOT)
        for p in deleted:
            print(f"[init] cleaned {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")

    config_path = Path(args.config)
    write_config(config, config_path, backup=not args.no_backup)
    print(f"[init] wrote {config_path.relative_to(ROOT) if config_path.is_relative_to(ROOT) else config_path}")
    print(f"[init] slug: {config['book']['slug']}")
    print(f"[init] outputs:")
    print(f"  EPUB -> {config['output']['epub_path']}")
    print(f"  PDF  -> {config['output']['pdf_path']}")
    if args.print_config:
        print("---")
        print(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))


def cmd_all(args: argparse.Namespace, cfg: Dict[str, Any]) -> None:
    cmd_render(args, cfg)
    cmd_translate(args, cfg)
    cmd_build_epub(args, cfg)
    cmd_build_pdf(args, cfg)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="gulotator2000")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser(
        "init",
        help="Auto-detect book metadata and (re)generate config.yaml",
    )
    p_init.add_argument("--pdf", help="Path to PDF (default: only PDF in input/)")
    p_init.add_argument(
        "--detect-with-gemini",
        action="store_true",
        help="Use Gemini vision on first pages to detect title/author and Turkish title",
    )
    p_init.add_argument("--slug", help="Override auto-generated slug")
    p_init.add_argument(
        "--clean",
        action="store_true",
        help="Delete previous cache + outputs for the new config before writing",
    )
    p_init.add_argument(
        "--no-backup",
        action="store_true",
        help="Do not back up existing config.yaml",
    )
    p_init.add_argument(
        "--print-config",
        action="store_true",
        help="Print the generated config to stdout",
    )
    p_init.set_defaults(func=cmd_init)

    p_render = sub.add_parser("render", help="Render PDF pages to images")
    p_render.add_argument("--pdf")
    p_render.add_argument("--page-start", type=int)
    p_render.add_argument("--page-end", type=int)
    p_render.set_defaults(func=cmd_render)

    p_tr = sub.add_parser("translate", help="Translate rendered pages via Gemini")
    p_tr.add_argument("--pdf")
    p_tr.set_defaults(func=cmd_translate)

    p_epub = sub.add_parser("build-epub", help="Build the English EPUB")
    p_epub.add_argument("--pdf")
    p_epub.set_defaults(func=cmd_build_epub)

    p_pdf = sub.add_parser("build-pdf", help="Build the Turkish PDF")
    p_pdf.add_argument("--pdf")
    p_pdf.set_defaults(func=cmd_build_pdf)

    p_all = sub.add_parser("all", help="Run the whole pipeline")
    p_all.add_argument("--pdf")
    p_all.add_argument("--page-start", type=int)
    p_all.add_argument("--page-end", type=int)
    p_all.set_defaults(func=cmd_all)

    args = parser.parse_args(argv)
    config_path = Path(args.config)
    if args.cmd == "init":
        cfg: Dict[str, Any] = {}
    else:
        if not config_path.exists():
            print(
                f"[pipeline] config not found: {config_path}\n"
                f"Run `python -m src.pipeline init` first to auto-generate it from your PDF.",
                file=sys.stderr,
            )
            sys.exit(2)
        cfg = load_config(config_path)
    args.func(args, cfg)


if __name__ == "__main__":
    main()
