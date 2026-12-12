"""Run IntelliDocs extraction on the 12 dev PDFs and write demo/outputs/*.json and demo/DEMO.md."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from app.config import get_settings
from app.kb import get_kb
from app.llm import get_llm_client
from app.models import ExtractionResponse
from app.pipeline import run_pipeline

DEFAULT_DATASET_DIR = Path("eval/dataset")
DEFAULT_OUT_DIR = Path("demo/outputs")
DEFAULT_DEMO_MD = Path("demo/DEMO.md")


def _configure_utf8() -> None:
    """Configure UTF-8 console output on Windows."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _summarize_response(
    pdf_name: str,
    expected_types: List[str],
    resp: ExtractionResponse,
) -> Dict[str, Any]:
    """Build one summary row dict for demo/DEMO.md from an ExtractionResponse."""
    detected_types = [doc.document_type for doc in resp.documents]
    non_null_schema = sum(
        1
        for doc in resp.documents
        for fld in doc.fields.values()
        if fld.value is not None
    )
    total_schema = sum(len(doc.fields) for doc in resp.documents)
    disc_count = sum(len(doc.discovered_fields) for doc in resp.documents)
    line_count = sum(len(doc.line_items) for doc in resp.documents)
    needs_review = any(doc.needs_review for doc in resp.documents)
    seconds = round(resp.processing_ms / 1000.0, 3)

    return {
        "file": pdf_name,
        "expected_types": ", ".join(expected_types) if expected_types else "unknown",
        "detected_types": ", ".join(detected_types) if detected_types else "none",
        "fields_extracted": f"{non_null_schema}/{total_schema} (+{disc_count} disc, {line_count} rows)",
        "needs_review": needs_review,
        "seconds": seconds,
    }


def render_demo_markdown(rows: List[Dict[str, Any]], model_label: str) -> str:
    """Render demo/DEMO.md with reproduction commands and the 12-document summary table."""
    lines: List[str] = [
        "# IntelliDocs Demo Outputs",
        "",
        f"Generated across all {len(rows)} development PDFs (`eval/dataset/pdfs/`) using `{model_label}`.",
        "",
        "## How to Reproduce",
        "",
        "From the repository root on Windows (PowerShell):",
        "",
        "```powershell",
        ".\\.venv\\Scripts\\Activate.ps1",
        "python -m scripts.run_demo",
        "```",
        "",
        "To exercise the demo completely offline without a Gemini API key (regex-based deterministic stub):",
        "",
        "```powershell",
        "$env:MOCK_LLM=\"true\"",
        "python -m scripts.run_demo",
        "```",
        "",
        "Each PDF's full structured response is saved to `demo/outputs/<stem>.json`.",
        "",
        "## Sample Run Summary",
        "",
        "| File | Expected Types | Detected Types | Fields Extracted | `needs_review` | Seconds |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| [`{r['file']}`](../eval/dataset/pdfs/{r['file']}) | "
            f"{r['expected_types']} | {r['detected_types']} | "
            f"{r['fields_extracted']} | `{r['needs_review']}` | {r['seconds']:.3f} |"
        )
    lines.append("")
    return "\n".join(lines)


def run_demo(
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
    demo_md_path: Path = DEFAULT_DEMO_MD,
) -> List[Dict[str, Any]]:
    """Run the extraction pipeline over dataset_dir PDFs and write outputs + DEMO.md."""
    settings = get_settings()
    kb = get_kb()
    kb.ensure_loaded()
    llm_client = get_llm_client(settings)

    pdfs_dir = dataset_dir / "pdfs"
    gt_dir = dataset_dir / "ground_truth"
    pdf_files = sorted(pdfs_dir.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(f"No PDFs found in {pdfs_dir}")

    out_dir.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []

    for pdf_path in pdf_files:
        gt_path = gt_dir / f"{pdf_path.stem}.json"
        expected_types: List[str] = []
        if gt_path.exists():
            gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
            expected_types = [str(d.get("document_type", "unknown")) for d in gt_data.get("documents", [])]

        resp = run_pipeline(
            pdf_bytes=pdf_path.read_bytes(),
            filename=pdf_path.name,
            debug=False,
            settings=settings,
            kb=kb,
            llm_client=llm_client,
        )

        out_json = out_dir / f"{pdf_path.stem}.json"
        out_json.write_text(
            resp.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        row = _summarize_response(pdf_path.name, expected_types, resp)
        rows.append(row)
        print(
            f"{row['file']:<28} | {row['detected_types']:<32} | "
            f"{row['fields_extracted']:<26} | review={str(row['needs_review']):<5} | {row['seconds']:.3f}s"
        )

    model_label = (
        f"mock ({llm_client.model_name})"
        if settings.mock_llm
        else f"{llm_client.provider_name}/{llm_client.model_name}"
    )
    demo_md_path.parent.mkdir(parents=True, exist_ok=True)
    demo_md_path.write_text(
        render_demo_markdown(rows, model_label=model_label),
        encoding="utf-8",
        newline="\n",
    )
    print(f"\nWrote {len(rows)} JSON outputs to {out_dir} and summary to {demo_md_path}.")
    return rows


def main() -> None:
    """CLI entry point for python -m scripts.run_demo."""
    _configure_utf8()
    parser = argparse.ArgumentParser(description="Run IntelliDocs demo on the 12 sample PDFs.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--demo-md", type=Path, default=DEFAULT_DEMO_MD)
    args = parser.parse_args()
    run_demo(dataset_dir=args.dataset, out_dir=args.out_dir, demo_md_path=args.demo_md)


if __name__ == "__main__":
    main()

