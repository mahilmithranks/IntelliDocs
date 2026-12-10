"""Demo CLI for querying field definitions in the ChromaDB schema knowledge base."""

from __future__ import annotations

import argparse
from typing import Optional

from app.kb import get_kb


def run_query(query: str, doc_type: Optional[str] = None, top_k: int = 5) -> None:
    """Query the schema knowledge base and print top matching field definitions."""
    kb = get_kb()
    hits = kb.search_fields(query=query, doc_type=doc_type, n_results=top_k)

    print(f"\nKB query: {query!r}" + (f" (doc_type={doc_type})" if doc_type else ""))
    print("-" * 105)
    print(
        f"{'#':>2} | {'Doc Type':<17} | {'Field Name':<26} | {'Section':<9} | {'Req':<3} | {'Sim':>5} | Synonyms"
    )
    print("-" * 105)
    for idx, hit in enumerate(hits, start=1):
        fld = hit.field
        syns = ", ".join(fld.synonyms[:4])
        req = "yes" if fld.required else "no"
        print(
            f"{idx:>2} | {hit.doc_type:<17} | {fld.name:<26} | {fld.section.value:<9} | "
            f"{req:<3} | {hit.similarity:>5.3f} | {syns}"
        )
    if hits:
        print("-" * 105)
        print(f"Top match description: {hits[0].field.description}")


def main() -> None:
    """Parse CLI arguments and display matching schema field definitions."""
    parser = argparse.ArgumentParser(description="Search field definitions in the schema KB.")
    parser.add_argument("query", type=str, help="Query text (e.g. 'Inv No. 4521', 'Received By').")
    parser.add_argument("--doc-type", type=str, default=None, help="Optional document type filter.")
    parser.add_argument("--top-k", type=int, default=5, help="Number of results to display.")
    args = parser.parse_args()
    run_query(query=args.query, doc_type=args.doc_type, top_k=args.top_k)


if __name__ == "__main__":
    main()
