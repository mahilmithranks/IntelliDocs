"""CLI demo verifying Phase 6 guardrails, normalization, and fabricated-value rejection.

Usage:
    python -m scripts.guardrail_demo [path/to/file.pdf]
"""

from __future__ import annotations

from pathlib import Path
import sys

from app.config import get_settings
from app.guardrails import apply_guardrails
from app.ingest import ingest_pdf
from app.kb import get_kb
from app.models import DocumentGroup
from app.pipeline import run_pipeline


def _configure_utf8() -> None:
    """Ensure UTF-8 console output on Windows terminals for rupee symbols and symbols."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str]) -> int:
    """Run pipeline on a sample PDF, then tamper with one field to demonstrate rejection."""
    _configure_utf8()
    pdf_path = Path(argv[1]) if len(argv) > 1 else Path("eval/dataset/pdfs/inv_clean_01.pdf")
    if not pdf_path.exists():
        print(f"File not found: {pdf_path}", file=sys.stderr)
        return 1

    settings = get_settings()
    kb = get_kb()
    pdf_bytes = pdf_path.read_bytes()

    resp = run_pipeline(
        pdf_bytes=pdf_bytes,
        filename=pdf_path.name,
        debug=False,
        settings=settings,
        kb=kb,
    )

    print(f"=== Guardrail Demo: {pdf_path.name} ===")
    print(f"Timings (ms): {resp.timings_ms} | Total: {resp.processing_ms} ms")
    if resp.warnings:
        print(f"Top warnings: {resp.warnings}")

    for doc in resp.documents:
        print(
            f"\n[Document {doc.document_index}] type={doc.document_type} "
            f"(conf={doc.type_confidence:.2f}, pages={doc.pages}, needs_review={doc.needs_review})"
        )
        for fname, fld in doc.fields.items():
            if fld.value is not None or fld.status.value != "missing":
                print(
                    f"  - {fname:20s}: val={fld.value!r} -> norm={fld.normalized_value!r} "
                    f"| conf={fld.confidence:.2f} | status={fld.status.value} | bbox={fld.bbox} "
                    f"| checks={fld.checks}"
                )
        print(f"  Missing required: {doc.missing_required_fields}")
        print(f"  Low confidence:   {doc.low_confidence_fields}")
        print(f"  Rejected fields:  {[r.model_dump() for r in doc.rejected_fields]}")
        print("  Cross-field checks:")
        for chk in doc.validation.checks:
            print(f"    * {chk.name}: passed={chk.passed} | {chk.detail}")
        if doc.warnings:
            print(f"  Warnings: {doc.warnings}")

    # Tamper test: inject a fabricated value into the first populated non-missing field
    target_doc = next(
        (d for d in resp.documents if d.document_type != "unknown" and any(f.value for f in d.fields.values())),
        None,
    )
    if target_doc is None:
        print("\nNo valid extracted document available for tamper demonstration.")
        return 1

    tamper_field = "total_amount" if (
        "total_amount" in target_doc.fields and target_doc.fields["total_amount"].value is not None
    ) else next(k for k, f in target_doc.fields.items() if f.value is not None)

    orig = target_doc.fields[tamper_field]
    fake_value = "999888777.66" if tamper_field == "total_amount" else "FABRICATED-XYZ-999999"

    print(f"\n=== Tamper Check on Doc {target_doc.document_index} -> Field '{tamper_field}' ===")
    print(
        f"BEFORE tamper: value={orig.value!r}, norm={orig.normalized_value!r}, "
        f"status={orig.status.value}, conf={orig.confidence:.2f}, needs_review={target_doc.needs_review}"
    )

    tampered_doc = target_doc.model_copy(deep=True)
    tampered_doc.fields[tamper_field] = orig.model_copy(
        update={
            "value": fake_value,
            "normalized_value": fake_value,
            "confidence": 0.99,
            "checks": {},
        }
    )

    # Reconstruct matching DocumentGroup from ingested pages for guardrail verification
    pages = ingest_pdf(pdf_bytes, settings=settings)
    page_map = {p.page_no: p for p in pages}
    doc_group = DocumentGroup(
        doc_index=tampered_doc.document_index,
        doc_type=tampered_doc.document_type,
        type_confidence=tampered_doc.type_confidence,
        pages=[page_map[pno] for pno in tampered_doc.pages if pno in page_map],
    )

    rechecked = apply_guardrails([tampered_doc], [doc_group], kb=kb, settings=settings)[0]
    after = rechecked.fields[tamper_field]
    print(
        f"AFTER tamper:  value={after.value!r}, norm={after.normalized_value!r}, "
        f"status={after.status.value}, conf={after.confidence:.2f}, needs_review={rechecked.needs_review}"
    )
    print(f"Rejected records: {[r.model_dump() for r in rechecked.rejected_fields]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
