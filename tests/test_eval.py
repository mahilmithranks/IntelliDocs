"""Unit tests for Phase 7 evaluation matching rules and metric computations."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, List

import pytest

from eval.run_eval import (
    compare_field_values,
    evaluate_predictions,
    match_discovered_fields,
    match_documents_by_jaccard,
    match_line_items,
    run_evaluation,
    write_evaluation_report,
)
from app.config import Settings
from app.kb import SchemaKB
from app.models import (
    DebugInfo,
    DocumentExtraction,
    ExtractedField,
    ExtractedLineItem,
    ExtractionResponse,
    FieldStatus,
    PageClassificationVotes,
    RejectedField,
    ValueType,
)


def _fld(
    val: Any,
    norm: Any = None,
    conf: float = 0.9,
    status: FieldStatus = FieldStatus.ok,
    page: int = 1,
    evidence: str = "ev",
    source: str = "schema",
) -> ExtractedField:
    """Construct a compact ExtractedField for unit tests."""
    return ExtractedField(
        value=val,
        normalized_value=norm if norm is not None else val,
        confidence=conf,
        status=status,
        page=page if val is not None else None,
        evidence=evidence if val is not None else None,
        source=source,
    )


def test_field_matching_rules_section_11_2() -> None:
    """Verify amount tolerance, date parsing, ID lookalikes, and fuzzy >= 90 matching."""
    assert compare_field_values("total_amount", "1,23,323.40", "123323.41", ValueType.amount) is True
    assert compare_field_values("total_amount", "100.00", "100.05", ValueType.amount) is False

    assert compare_field_values("due_date", "25/10/2026", "2026-10-25", ValueType.date) is True
    assert compare_field_values("due_date", "07/01/2026", "2026-01-07", ValueType.date) is False

    assert compare_field_values("invoice_number", "INV/2O26-B1", "INV202681", ValueType.string) is True
    assert compare_field_values("invoice_number", "INV-2026-99", "INV-2026-81", ValueType.string) is False

    assert (
        compare_field_values(
            "vendor_name",
            "Apex Precision Industries Ltd",
            "Apex Precision Industres Ltd",
            ValueType.string,
        )
        is True
    )
    assert compare_field_values("vendor_name", "Metro Traders", "Omega Suppliers", ValueType.string) is False
    assert compare_field_values("due_date", None, None, ValueType.date) is True
    assert compare_field_values("due_date", "2026-01-01", None, ValueType.date) is False


def test_hand_computed_metrics_and_errors_csv() -> None:
    """Verify every metric and error row matches exact hand arithmetic on a tiny 2-file fixture."""
    # File 1 (clean): 2 GT docs cleanly split [1] and [2]
    gt1 = {
        "file": "f1.pdf",
        "condition": "clean",
        "documents": [
            {
                "document_type": "invoice",
                "pages": [1],
                "fields": {
                    "invoice_number": "INV-1",
                    "total_amount": "100.00",
                    "due_date": None,  # abstained cleanly
                },
                "field_pages": {"invoice_number": 1, "total_amount": 1, "due_date": None},
                "discovered_fields": {"project_code": "PRJ-10"},
                "line_items": [{"description": "Motor", "amount": "100.00"}],
            },
            {
                "document_type": "grn",
                "pages": [2],
                "fields": {
                    "grn_number": "GRN-1",
                    "received_by": "Alice",
                },
                "field_pages": {"grn_number": 2, "received_by": 2},
                "discovered_fields": {},
                "line_items": [],
            },
        ],
    }
    resp1 = ExtractionResponse(
        request_id="r1",
        filename="f1.pdf",
        num_pages=2,
        processing_ms=1000,
        timings_ms={"ingest": 100, "preprocess": 100, "classify": 300, "extract": 450, "guardrails": 50},
        documents=[
            DocumentExtraction(
                document_index=0,
                document_type="invoice",
                type_confidence=0.95,
                pages=[1],
                needs_review=False,
                fields={
                    "invoice_number": _fld("INV-1", "INV-1", conf=0.95, status=FieldStatus.ok, page=1),
                    "total_amount": _fld("100.00", "100.00", conf=0.90, status=FieldStatus.ok, page=1),
                    "due_date": _fld(None, None, conf=0.0, status=FieldStatus.missing),
                },
                discovered_fields={
                    "project_code": _fld("PRJ-10", "PRJ-10", conf=0.9, status=FieldStatus.ok, page=1, source="discovered")
                },
                line_items=[
                    ExtractedLineItem(row=1, page=1, confidence=0.9, cells={"description": "Motor", "amount": "100.00"})
                ],
            ),
            DocumentExtraction(
                document_index=1,
                document_type="grn",
                type_confidence=0.92,
                pages=[2],
                needs_review=False,
                fields={
                    "grn_number": _fld("GRN-1", "GRN-1", conf=0.92, status=FieldStatus.ok, page=2),
                    # Page mismatch on citation (page 1 instead of 2) -> right value, wrong cited page
                    "received_by": _fld("Alice", "Alice", conf=0.85, status=FieldStatus.ok, page=1),
                },
            ),
        ],
        debug=DebugInfo(
            classification_votes=[
                PageClassificationVotes(
                    page=1,
                    llm_type="invoice",
                    llm_confidence=0.95,
                    keyword_scores={},
                    embedding_scores={},
                    combined_scores={"invoice": 0.95},
                    final_type="invoice",
                    type_confidence=0.95,
                    starts_new_document=True,
                ),
                PageClassificationVotes(
                    page=2,
                    llm_type="grn",
                    llm_confidence=0.92,
                    keyword_scores={},
                    embedding_scores={},
                    combined_scores={"grn": 0.92},
                    final_type="grn",
                    type_confidence=0.92,
                    starts_new_document=True,
                ),
            ]
        ),
    )

    # File 2 (noisy): wrong ok field, rejected wrong field, hallucinated null field, missed line item
    gt2 = {
        "file": "f2.pdf",
        "condition": "noisy",
        "documents": [
            {
                "document_type": "invoice",
                "pages": [1],
                "fields": {
                    "invoice_number": "INV-2",   # wrong with status=ok! -> 1 FP + 1 FN
                    "total_amount": "200.00",    # rejected fake -> raw_wrong, 1 FN
                    "vendor_name": "Bravo Co",   # correct -> 1 TP
                    "discount_total": None,      # hallucinated spurious! -> 1 FP
                },
                "field_pages": {"invoice_number": 1, "total_amount": 1, "vendor_name": 1, "discount_total": None},
                "discovered_fields": {"salesperson": "Bob"},  # missed -> 1 FN
                "line_items": [{"description": "Valve", "amount": "200.00"}],  # missed -> 1 FN
            }
        ],
    }
    resp2 = ExtractionResponse(
        request_id="r2",
        filename="f2.pdf",
        num_pages=1,
        processing_ms=2000,
        timings_ms={"ingest": 50, "preprocess": 1200, "classify": 350, "extract": 380, "guardrails": 20},
        documents=[
            DocumentExtraction(
                document_index=0,
                document_type="invoice",
                type_confidence=0.90,
                pages=[1],
                needs_review=True,
                fields={
                    "invoice_number": _fld("INV-999", "INV-999", conf=0.88, status=FieldStatus.ok, page=1),
                    "total_amount": ExtractedField(
                        value=None, normalized_value=None, confidence=0.0, status=FieldStatus.rejected_ungrounded, page=1
                    ),
                    "vendor_name": _fld("Bravo Co", "Bravo Co", conf=0.65, status=FieldStatus.low_confidence, page=1),
                    "discount_total": _fld("10.00", "10.00", conf=0.82, status=FieldStatus.ok, page=1),
                },
                rejected_fields=[RejectedField(name="total_amount", raw_llm_value="9999.00", reason="ungrounded")],
                warnings=["Rejected ungrounded field 'total_amount'"],
            )
        ],
        debug=DebugInfo(
            classification_votes=[
                PageClassificationVotes(
                    page=1,
                    llm_type="invoice",
                    llm_confidence=0.90,
                    keyword_scores={},
                    embedding_scores={},
                    combined_scores={"invoice": 0.90},
                    final_type="invoice",
                    type_confidence=0.90,
                    starts_new_document=True,
                ),
            ]
        ),
    )

    results, errors = evaluate_predictions(
        [(Path("f1.pdf"), gt1, resp1), (Path("f2.pdf"), gt2, resp2)],
        schema_types_by_doc={
            "invoice": {
                "header": {
                    "invoice_number": ValueType.string,
                    "total_amount": ValueType.amount,
                    "due_date": ValueType.date,
                    "vendor_name": ValueType.string,
                    "discount_total": ValueType.amount,
                },
                "line_item": {"description": ValueType.string, "amount": ValueType.amount},
            },
            "grn": {"header": {"grn_number": ValueType.string, "received_by": ValueType.string}, "line_item": {}},
        },
    )

    # Doc/page/split metrics
    cs = results["classification_and_splitting"]
    assert cs["document_type_accuracy"] == 1.0  # 3/3
    assert cs["page_classification_accuracy"] == 1.0  # 3/3
    assert cs["document_split_accuracy"] == 1.0  # 2/2
    assert cs["mixed_split_accuracy"] == 1.0  # 1/1

    # Hand-computed field metrics:
    # Slots=9: f1=(4 ok + 1 null abstain = 5/5), f2=(vendor_name ok = 1/4) -> 6/9 = 0.6667
    # TP=5 (INV-1, 100.00, GRN-1, Alice, Bravo Co)
    # FP=2 (INV-999 wrong, discount_total 10.00 spurious)
    # FN=2 (INV-2 wrong, total_amount 200.00 rejected)
    flds = results["fields"]
    assert flds["accuracy_overall"] == pytest.approx(6 / 9, abs=1e-4)
    assert flds["tp"] == 5 and flds["fp"] == 2 and flds["fn"] == 2
    assert flds["precision"] == pytest.approx(5 / 7, abs=1e-4)
    assert flds["recall"] == pytest.approx(5 / 7, abs=1e-4)
    assert flds["f1"] == pytest.approx(5 / 7, abs=1e-4)
    assert flds["abstention_accuracy"] == pytest.approx(0.5, abs=1e-4)  # 1/2 null GT
    assert flds["hallucination_rate"] == pytest.approx(0.5, abs=1e-4)

    # Line items: 1 matched / 1 pred / 2 gt -> P=1.0, R=0.5, F1=0.6667; cells=2/2
    li = results["line_items"]
    assert li["precision"] == 1.0
    assert li["recall"] == 0.5
    assert li["f1"] == pytest.approx(2 / 3, abs=1e-4)
    assert li["cell_accuracy"] == 1.0

    # Discovery: 1/2 planted -> R=0.5, P=1.0
    assert results["discovery"]["precision"] == 1.0
    assert results["discovery"]["recall"] == 0.5

    # Page citation: 4/5 TP fields matched page (Alice cited p1 vs GT p2)
    assert results["page_citation"]["correct"] == 4
    assert results["page_citation"]["total_evaluated"] == 5
    assert results["page_citation"]["accuracy"] == pytest.approx(0.8, abs=1e-4)

    # Guardrails & calibration: 1 rejection (raw wrong), wrong_but_ok=2 (INV-999, 10.00) out of 6 ok
    gr = results["guardrails_and_calibration"]
    assert gr["rejected_ungrounded_count"] == 1
    assert gr["rejected_raw_wrong_count"] == 1
    assert gr["confidence_buckets"]["[0.5,0.8)"]["accuracy"] == 1.0  # Bravo Co (0.65) correct
    assert gr["confidence_buckets"]["[0.8,1.0]"]["accuracy"] == pytest.approx(4 / 6, abs=1e-4)
    assert gr["wrong_but_ok_count"] == 2
    assert gr["needs_review_precision"] == 1.0  # f2 flagged & has errors

    # Errors CSV rows: 3 errors (INV-999 wrong, total_amount rejected, discount_total spurious)
    assert len(errors) == 3


def test_run_evaluation_custom_dataset_and_preserved_prose(tmp_path: Path) -> None:
    """Verify --dataset custom dir, baseline saving, and prose preservation across reruns."""
    ds_dir = tmp_path / "unseen_ds"
    (ds_dir / "pdfs").mkdir(parents=True)
    (ds_dir / "ground_truth").mkdir(parents=True)
    (ds_dir / "pdfs" / "sample_01.pdf").write_bytes(b"%PDF-1.4\n")
    (ds_dir / "ground_truth" / "sample_01.json").write_text(
        json.dumps(
            {
                "file": "sample_01.pdf",
                "condition": "clean",
                "documents": [
                    {
                        "document_type": "invoice",
                        "pages": [1],
                        "fields": {"invoice_number": "INV-10"},
                        "field_pages": {"invoice_number": 1},
                        "discovered_fields": {},
                        "line_items": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    def _stub_pipeline(pdf_bytes: bytes, filename: str, debug: bool, settings: Settings, kb: SchemaKB) -> ExtractionResponse:
        return ExtractionResponse(
            request_id="stub",
            filename=filename,
            num_pages=1,
            processing_ms=250,
            timings_ms={"ingest": 10, "preprocess": 0, "classify": 100, "extract": 130, "guardrails": 10},
            documents=[
                DocumentExtraction(
                    document_index=0,
                    document_type="invoice",
                    type_confidence=0.95,
                    pages=[1],
                    fields={"invoice_number": _fld("INV-10", "INV-10")},
                )
            ],
        )

    res_dir = tmp_path / "results"
    rep_path = tmp_path / "EVALUATION_REPORT.md"
    rep_path.write_text(
        "# Report\n\n<!-- GENERATED_EVAL_TABLES_START -->\nOLD\n<!-- GENERATED_EVAL_TABLES_END -->\n\n"
        "## Failure Modes\n\nCustom failure analysis must stay!\n",
        encoding="utf-8",
    )

    kb = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=tmp_path / "chroma")
    cfg = Settings(mock_llm=True)

    results, errors = run_evaluation(
        dataset_dir=ds_dir,
        results_dir=res_dir,
        report_path=rep_path,
        save_baseline=True,
        settings=cfg,
        kb=kb,
        pipeline_fn=_stub_pipeline,
    )

    assert results["fields"]["f1"] == 1.0
    assert errors == []
    assert (res_dir / "results.json").exists()
    assert (res_dir / "baseline_results.json").exists()
    assert (res_dir / "errors.csv").exists()
    with (res_dir / "errors.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
        assert rows == []

    report_txt = rep_path.read_text(encoding="utf-8")
    assert "Custom failure analysis must stay!" in report_txt
    assert "OLD" not in report_txt
    assert "100.00%" in report_txt


def test_docs_headline_numbers_match_results_json() -> None:
    """Verify README.md and docs/EVALUATION_REPORT.md headline numbers equal eval/results/results.json."""
    import re

    results_path = Path("eval/results/results.json")
    readme_path = Path("README.md")
    report_path = Path("docs/EVALUATION_REPORT.md")

    results = json.loads(results_path.read_text(encoding="utf-8"))
    readme_txt = readme_path.read_text(encoding="utf-8")
    report_txt = report_path.read_text(encoding="utf-8")

    cs = results["classification_and_splitting"]
    flds = results["fields"]
    li = results["line_items"]
    disc = results["discovery"]
    pg = results["page_citation"]
    gr = results["guardrails_and_calibration"]
    lat = results["latency"]["overall"]

    def _pct(val: float) -> str:
        return f"{val * 100:.2f}%"

    def _extract_table_row(md: str, label_prefix: str) -> str:
        for line in md.splitlines():
            if line.startswith("|") and label_prefix in line:
                return line
        raise AssertionError(f"Missing table row matching {label_prefix!r}")

    # Check docs/EVALUATION_REPORT.md generated headline table rows against results.json
    report_checks = [
        ("Document-type accuracy", f"{_pct(cs['document_type_accuracy'])} | {cs['document_type_correct']}/{cs['document_count_gt']}"),
        ("Page classification accuracy", f"{_pct(cs['page_classification_accuracy'])} | {cs['page_classification_correct']}/{cs['page_count_gt']}"),
        ("Document split accuracy (all / mixed)", f"{_pct(cs['document_split_accuracy'])} / {_pct(cs['mixed_split_accuracy'])} | {cs['document_split_correct']}/{cs['pdfs_total']} all; {cs['mixed_split_correct']}/{cs['mixed_pdfs_total']} mixed"),
        ("Field accuracy (all slots incl. nulls)", f"{_pct(flds['accuracy_overall'])} | {flds['overall_correct_slots']}/{flds['overall_slots']}"),
        ("Field Precision / Recall / F1", f"{_pct(flds['precision'])} / {_pct(flds['recall'])} / {_pct(flds['f1'])} | TP={flds['tp']}, FP={flds['fp']}, FN={flds['fn']}"),
        ("Abstention accuracy (GT null)", f"{_pct(flds['abstention_accuracy'])} | {flds['abstention_count']}/{flds['gt_null_total']}"),
        ("Hallucination rate (GT null)", f"{_pct(flds['hallucination_rate'])} | {flds['hallucination_count']}/{flds['gt_null_total']}"),
        ("Line-item row P / R / F1", f"{_pct(li['precision'])} / {_pct(li['recall'])} / {_pct(li['f1'])} | {li['matched_rows']}/{li['gt_rows']}"),
        ("Line-item cell accuracy", f"{_pct(li['cell_accuracy'])} | {li['cell_correct']}/{li['cell_total']}"),
        ("Discovery Precision / Recall / F1", f"{_pct(disc['precision'])} / {_pct(disc['recall'])} / {_pct(disc['f1'])} | TP={disc['tp']}/{disc['gt_count']}"),
        ("Page-citation accuracy", f"{_pct(pg['accuracy'])} | {pg['correct']}/{pg['total_evaluated']}"),
        ("`needs_review` precision / recall", f"{_pct(gr['needs_review_precision'])} / {_pct(gr['needs_review_recall'])} | flagged={gr['needs_review_flagged']}, with_error={gr['docs_with_errors']}"),
    ]
    for metric_lbl, expected_fragment in report_checks:
        row = _extract_table_row(report_txt, metric_lbl)
        assert expected_fragment in row, f"EVALUATION_REPORT mismatch for {metric_lbl}: expected {expected_fragment!r} in {row!r}"

    # Check overall latency mean in EVALUATION_REPORT.md
    overall_row = _extract_table_row(report_txt, "| **overall** |")
    assert f"{lat['mean_s_per_doc']:.3f}" in overall_row

    # Check README.md headline table Dev column (column index 1 after Metric) against results.json
    readme_checks = [
        ("Document-type accuracy", f"{_pct(cs['document_type_accuracy'])} ({cs['document_type_correct']}/{cs['document_count_gt']})"),
        ("Page classification accuracy", f"{_pct(cs['page_classification_accuracy'])} ({cs['page_classification_correct']}/{cs['page_count_gt']})"),
        ("Document split accuracy (all / mixed)", f"{_pct(cs['document_split_accuracy'])} / {_pct(cs['mixed_split_accuracy'])} ({cs['document_split_correct']}/{cs['pdfs_total']}; {cs['mixed_split_correct']}/{cs['mixed_pdfs_total']})"),
        ("Field accuracy (all slots incl. nulls)", f"{_pct(flds['accuracy_overall'])} ({flds['overall_correct_slots']}/{flds['overall_slots']})"),
        ("Field Precision / Recall / F1", f"{_pct(flds['precision'])} / {_pct(flds['recall'])} / {_pct(flds['f1'])}"),
        ("Abstention accuracy / Hallucination rate", f"{_pct(flds['abstention_accuracy'])} / {_pct(flds['hallucination_rate'])} ({flds['abstention_count']}/{flds['gt_null_total']})"),
        ("Line-item row F1", f"{_pct(li['f1'])} ({li['matched_rows']}/{li['gt_rows']})"),
        ("Line-item cell accuracy", f"{_pct(li['cell_accuracy'])} ({li['cell_correct']}/{li['cell_total']})"),
        ("Discovery P / R / F1", f"{_pct(disc['precision'])} / {_pct(disc['recall'])} / {_pct(disc['f1'])} ({disc['tp']}/{disc['gt_count']})"),
        ("Page-citation accuracy", f"{_pct(pg['accuracy'])} ({pg['correct']}/{pg['total_evaluated']})"),
        ("`needs_review` precision / recall", f"{_pct(gr['needs_review_precision'])} / {_pct(gr['needs_review_recall'])}"),
        ("Mean latency (s/doc)", f"{lat['mean_s_per_doc']:.3f}s"),
    ]
    for metric_lbl, expected_val in readme_checks:
        row = _extract_table_row(readme_txt, metric_lbl)
        dev_col = re.sub(r"\*", "", row.split("|")[2]).strip()
        assert expected_val in dev_col, f"README Dev column mismatch for {metric_lbl}: expected {expected_val!r} in {dev_col!r}"
