"""Smoke-test real-world PDFs in a local folder without ground truth.

Usage:
    python -m scripts.smoke_real
    python -m scripts.smoke_real path/to/pdfs
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import List

from app.config import get_settings
from app.kb import get_kb
from app.llm import get_llm_client
from app.models import ExtractionResponse
from app.pipeline import run_pipeline

DEFAULT_REAL_DIR = Path("eval/real")


def _configure_utf8() -> None:
    """Configure UTF-8 console output on Windows."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def smoke_folder(folder: Path = DEFAULT_REAL_DIR, items: int = 0) -> List[ExtractionResponse]:
    """Run the extraction pipeline on every PDF in folder and print types, fields, and flags."""
    if not folder.exists() or not folder.is_dir():
        print(f"Folder not found: {folder} (place real PDFs in {DEFAULT_REAL_DIR} and re-run).")
        return []

    pdf_files = sorted(folder.glob("*.pdf"))
    if not pdf_files:
        print(f"No PDF files found in {folder}.")
        return []

    settings = get_settings()
    kb = get_kb()
    kb.ensure_loaded()
    llm_client = get_llm_client(settings)

    responses: List[ExtractionResponse] = []
    for pdf_path in pdf_files:
        resp = run_pipeline(
            pdf_bytes=pdf_path.read_bytes(),
            filename=pdf_path.name,
            debug=False,
            settings=settings,
            kb=kb,
            llm_client=llm_client,
        )
        responses.append(resp)

        page_modes = ", ".join(
            f"p{p.page}:{p.mode}(rot={p.rotation_applied})" for p in resp.pages
        )
        print(f"\n=== {pdf_path.name} ({resp.num_pages} page(s), {resp.processing_ms} ms) [{page_modes}] ===")
        if resp.warnings:
            print(f"  Top warnings: {resp.warnings}")

        for doc in resp.documents:
            print(
                f"  Doc #{doc.document_index}: type={doc.document_type} "
                f"(conf={doc.type_confidence:.2f}, pages={doc.pages}) | "
                f"needs_review={doc.needs_review}"
            )
            print(
                f"    Review flags -> missing_required={doc.missing_required_fields}, "
                f"low_confidence={doc.low_confidence_fields}, "
                f"rejected={[r.name for r in doc.rejected_fields]}"
            )
            if doc.warnings:
                print(f"    Warnings: {doc.warnings}")

            populated = [
                (k, f) for k, f in doc.fields.items() if f.value is not None
            ]
            print(f"    Schema fields ({len(populated)}/{len(doc.fields)} populated):")
            for fname, fld in populated:
                print(
                    f"      - {fname}: {fld.value!r} "
                    f"(norm={fld.normalized_value!r}, conf={fld.confidence:.2f}, "
                    f"status={fld.status.value}, page={fld.page})"
                )

            if doc.discovered_fields:
                print(f"    Discovered fields ({len(doc.discovered_fields)}):")
                for dname, dfld in doc.discovered_fields.items():
                    print(
                        f"      - {dname}: {dfld.value!r} "
                        f"(conf={dfld.confidence:.2f}, status={dfld.status.value}, page={dfld.page})"
                    )

            if doc.validation.checks:
                print("    Validation checks:")
                for chk in doc.validation.checks:
                    print(f"      - {chk.name}: passed={chk.passed} ({chk.detail})")

            print(f"    Line items: {len(doc.line_items)} row(s)")
            if items > 0 and doc.line_items:
                shown = doc.line_items[:items]
                print(f"    First {len(shown)} line item(s):")
                for idx, li in enumerate(shown, start=1):
                    print(
                        f"      - row {idx} (page={li.page}, conf={li.confidence:.2f}, "
                        f"checks={li.checks}): {li.cells}"
                    )

    return responses


def main() -> None:
    """CLI entry point for python -m scripts.smoke_real."""
    _configure_utf8()
    parser = argparse.ArgumentParser(
        description="Run IntelliDocs pipeline on local PDFs without ground truth."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=DEFAULT_REAL_DIR,
        help="Folder containing PDFs to test (default: eval/real/).",
    )
    parser.add_argument(
        "--items",
        type=int,
        default=0,
        metavar="N",
        help="Print the first N line items' cells per document (default: 0).",
    )
    args = parser.parse_args()
    smoke_folder(args.folder, items=max(0, args.items))


if __name__ == "__main__":
    main()

