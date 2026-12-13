"""Build the 12-PDF eval/test_final2/ unseen set (seed 11000) combining Layout C and 2-line right-aligned Amount [EUR] layouts."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
from typing import List

from scripts.build_dataset import _write_gt, build_all
from scripts.build_multiline2 import _draw_multiline2_invoice
from scripts.make_noisy import PageNoiseProfile, degrade_pdf, make_noisy_ground_truth


def build_test_final2(out_root: Path = Path("eval/test_final2"), seed: int = 11000) -> List[Path]:
    """Generate 12 unseen PDFs mixing Layout C variants and 2-line right-aligned EUR tables."""
    pdfs_dir = out_root / "pdfs"
    gt_dir = out_root / "ground_truth"

    paths = build_all(
        pdf_dir=pdfs_dir,
        gt_dir=gt_dir,
        seed_offset=seed,
        holdout_layouts=True,
        gt_only=False,
    )

    # Replace inv_clean_02 (clean Layout C duplicate) and inv_noisy_01 with 2-line right-aligned Amount [EUR] + page-break splits
    clean_ml_pdf = pdfs_dir / "inv_clean_02.pdf"
    clean_ml_gt = _draw_multiline2_invoice(
        clean_ml_pdf,
        seed=seed + 201,
        n_items=9,
        split_after_item_index=4,
        swap_party_cols=True,
    )
    _write_gt(gt_dir / "inv_clean_02.json", clean_ml_gt)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_clean = Path(tmp) / "inv_noisy_01_clean.pdf"
        noisy_clean_gt = _draw_multiline2_invoice(
            tmp_clean,
            seed=seed + 202,
            n_items=8,
            split_after_item_index=3,
            swap_party_cols=False,
        )
        noisy_pdf = pdfs_dir / "inv_noisy_01.pdf"
        profiles = [
            PageNoiseProfile(
                rot90_clockwise=270,
                skew_deg=-5.8,
                contrast_alpha=0.80,
                gaussian_sigma=3.8,
                add_border=True,
                jpeg_quality=64,
            ),
            PageNoiseProfile(
                rot90_clockwise=90,
                skew_deg=4.2,
                gaussian_sigma=3.2,
                jpeg_quality=66,
            ),
        ]
        degrade_pdf(tmp_clean, noisy_pdf, profiles=profiles, seed=seed + 202)
        _write_gt(gt_dir / "inv_noisy_01.json", make_noisy_ground_truth(noisy_clean_gt, noisy_pdf.name))

    return paths


def main() -> None:
    """CLI entry point for building eval/test_final2/."""
    parser = argparse.ArgumentParser(description="Build eval/test_final2 unseen benchmark set.")
    parser.add_argument("--out", type=Path, default=Path("eval/test_final2"))
    parser.add_argument("--seed", type=int, default=11000)
    args = parser.parse_args()
    built = build_test_final2(args.out, args.seed)
    print(f"Generated {len(built)} PDFs in {args.out}: {[p.name for p in built]}")


if __name__ == "__main__":
    main()

