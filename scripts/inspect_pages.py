"""Inspect PDF ingestion, preprocessing, and OCR results per page."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from app.ingest import ingest_pdf
from app.models import PageMode
from app.utils import Timer


def inspect_pdf(pdf_path: Path) -> None:
    """Ingest a PDF with debug images enabled and print a per-page summary table."""
    if not pdf_path.exists():
        print(f"Error: file not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    request_id = f"inspect_{pdf_path.stem}"
    pdf_bytes = pdf_path.read_bytes()

    with Timer("inspect_ingest", request_id=request_id) as t:
        pages = ingest_pdf(pdf_bytes, debug=True, request_id=request_id)

    print(f"\nFile: {pdf_path} ({len(pages)} pages, {t.elapsed_ms} ms)")
    print(f"Debug images (for image-mode pages): debug_out/{request_id}/")
    print("-" * 100)
    print(
        f"{'Page':>4} | {'Mode':<5} | {'RotCW':>5} | {'Deskew':>7} | {'Border':<6} | {'Chars':>5} | First 200 chars"
    )
    print("-" * 100)

    for p in pages:
        snippet = " ".join(p.text.split())[:200]
        prep = p.preprocessing
        print(
            f"{p.page_no:>4} | {p.mode.value:<5} | {prep.rotation_applied:>5} | "
            f"{prep.deskew_angle:>+7.2f} | {str(prep.border_cropped):<6} | "
            f"{len(p.text):>5} | {snippet}"
        )

    image_pages = [p.page_no for p in pages if p.mode == PageMode.image]
    if not image_pages:
        print("(No image-mode pages; no debug_out PNGs written.)")


def main() -> None:
    """Parse CLI arguments and run page inspection."""
    parser = argparse.ArgumentParser(description="Inspect PDF page triage, preprocessing, and OCR.")
    parser.add_argument("pdf", type=Path, help="Path to the PDF file to inspect.")
    args = parser.parse_args()
    inspect_pdf(args.pdf)


if __name__ == "__main__":
    main()

