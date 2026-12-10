"""Demo script showing per-page classification votes and document splits across all 12 PDFs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

from app.classify import classify_pages
from app.config import get_settings
from app.ingest import ingest_pdf
from app.kb import get_kb
from app.llm import get_llm_client
from app.utils import Timer


PDF_DIR = Path("eval/dataset/pdfs")
GT_DIR = Path("eval/dataset/ground_truth")


def _top_vote(scores: Dict[str, float]) -> Tuple[str, float]:
    """Return (doc_type, score) with the highest value in a score dictionary."""
    if not scores:
        return "none", 0.0
    best = max(scores, key=lambda k: scores[k])
    return best, scores[best]


def run_demo() -> None:
    """Run ingest + classification on all 12 sample PDFs and compare cache speed."""
    settings = get_settings()
    pdf_paths = sorted(PDF_DIR.glob("*.pdf"))
    print(f"Ingesting {len(pdf_paths)} sample PDFs...", flush=True)
    ingested = {}
    for p in pdf_paths:
        ingested[p.name] = ingest_pdf(p.read_bytes(), settings=settings, request_id=f"cls_{p.stem}")

    kb = get_kb()
    kb.ensure_loaded()
    llm_client = get_llm_client(settings)

    print(
        f"\nClassification Demo (provider={llm_client.provider_name}, model={llm_client.model_name}, "
        f"mock_llm={settings.mock_llm}, cache_enabled={settings.cache_enabled})"
    )
    print("=" * 116)
    print(
        f"{'File':<28} | {'Pg':>2} | {'LLM Vote':<21} | {'Keyword Vote':<21} | "
        f"{'Embed Vote':<21} | {'Final (Conf)':<19} | {'Grp'}"
    )
    print("-" * 116)

    correct_pages = 0
    total_pages = 0
    correct_splits = 0

    with Timer("classify_pass_1", request_id="demo_pass1") as t1:
        for p in pdf_paths:
            pages = ingested[p.name]
            groups = classify_pages(pages, kb=kb, llm_client=llm_client, settings=settings)

            gt = json.loads((GT_DIR / f"{p.stem}.json").read_text(encoding="utf-8"))
            gt_page_type: Dict[int, str] = {}
            gt_splits: List[Tuple[str, List[int]]] = []
            for doc in gt["documents"]:
                gt_splits.append((doc["document_type"], doc["pages"]))
                for pg in doc["pages"]:
                    gt_page_type[pg] = doc["document_type"]

            pred_splits = [(g.doc_type, [pg.page_no for pg in g.pages]) for g in groups]
            if pred_splits == gt_splits:
                correct_splits += 1

            for grp in groups:
                for v in grp.votes:
                    total_pages += 1
                    if v.final_type == gt_page_type.get(v.page):
                        correct_pages += 1
                    kw_dt, kw_s = _top_vote(v.keyword_scores)
                    emb_dt, emb_s = _top_vote(v.embedding_scores)
                    llm_str = f"{v.llm_type[:13]}({v.llm_confidence:.2f})"
                    kw_str = f"{kw_dt[:13]}({kw_s:.2f})"
                    emb_str = f"{emb_dt[:13]}({emb_s:.2f})"
                    fin_str = f"{v.final_type[:13]}({v.type_confidence:.2f})"
                    new_flag = "*" if v.starts_new_document else " "
                    print(
                        f"{p.name:<28} | {v.page:>2} | {llm_str:<21} | {kw_str:<21} | "
                        f"{emb_str:<21} | {fin_str:<19} | {grp.doc_index}{new_flag}"
                    )

    # Second pass to demonstrate LLM disk cache speedup
    cache_hits = 0
    with Timer("classify_pass_2_cached", request_id="demo_pass2") as t2:
        for p in pdf_paths:
            pages = ingested[p.name]
            _ = classify_pages(pages, kb=kb, llm_client=llm_client, settings=settings)
            if llm_client.last_cache_hit:
                cache_hits += 1

    print("=" * 116)
    print(f"Page-level accuracy : {correct_pages}/{total_pages} ({100.0 * correct_pages / max(1, total_pages):.1f}%)")
    print(f"Document split exact: {correct_splits}/{len(pdf_paths)} PDFs")
    print(f"Pass 1 time: {t1.elapsed_ms} ms | Pass 2 (cached) time: {t2.elapsed_ms} ms (cache_hits={cache_hits}/{len(pdf_paths)})")


if __name__ == "__main__":
    run_demo()
