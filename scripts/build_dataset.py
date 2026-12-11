"""Build the 12-document sample dataset (PDFs + ground-truth JSONs)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
from typing import Any, Dict, List

from scripts.generate_samples import generate_mixed_pdf, generate_single_pdf
from scripts.make_noisy import (
    PageNoiseProfile,
    build_hybrid_pdf,
    degrade_pdf,
    make_noisy_ground_truth,
)


PDF_DIR = Path("eval/dataset/pdfs")
GT_DIR = Path("eval/dataset/ground_truth")


def _write_gt(gt_path: Path, payload: Dict[str, Any]) -> None:
    """Write formatted ground-truth JSON with LF endings and a single trailing newline."""
    gt_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    gt_path.write_bytes(text.encode("utf-8"))


def build_all(
    pdf_dir: Path = PDF_DIR,
    gt_dir: Path = GT_DIR,
    seed_offset: int = 0,
    holdout_layouts: bool = False,
) -> List[Path]:
    """Generate all 12 sample PDFs and their matching ground-truth JSON files."""
    pdf_dir.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)
    for stale in [pdf_dir / "inv_noisy_multipage_01.pdf", gt_dir / "inv_noisy_multipage_01.json"]:
        if stale.exists():
            stale.unlink()
    created: List[Path] = []

    # 1-6: Clean digital PDFs
    clean_single_specs = [
        ("inv_clean_01.pdf", "invoice", "C" if holdout_layouts else "A", False, 101 + seed_offset),
        ("inv_clean_02.pdf", "invoice", "C" if holdout_layouts else "B", False, 102 + seed_offset),
        ("po_clean_01.pdf", "purchase_order", "C" if holdout_layouts else "A", False, 103 + seed_offset),
        ("grn_clean_01.pdf", "grn", "C" if holdout_layouts else "A", False, 104 + seed_offset),
        ("boe_clean_01.pdf", "bill_of_exchange", "C" if holdout_layouts else "A", False, 105 + seed_offset),
    ]
    for filename, doc_type, layout, multipage, seed in clean_single_specs:
        out_pdf = pdf_dir / filename
        gt = generate_single_pdf(out_pdf, doc_type=doc_type, seed=seed, layout=layout, multipage=multipage)
        _write_gt(gt_dir / f"{out_pdf.stem}.json", gt)
        created.append(out_pdf)

    # 6: mixed_clean_01.pdf — Invoice (2p) + PO (1p) + GRN (1p) = 4 pages
    mixed_clean_pdf = pdf_dir / "mixed_clean_01.pdf"
    mixed_clean_gt = generate_mixed_pdf(
        mixed_clean_pdf,
        specs=[
            ("invoice", "C" if holdout_layouts else "B", True),
            ("purchase_order", "C" if holdout_layouts else "B", False),
            ("grn", "C" if holdout_layouts else "B", False),
        ],
        seed=106 + seed_offset,
    )
    _write_gt(gt_dir / "mixed_clean_01.json", mixed_clean_gt)
    created.append(mixed_clean_pdf)

    # 7-12: Noisy image-only & hybrid PDFs
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        if holdout_layouts:
            noisy_single_specs = [
                (
                    "inv_noisy_01.pdf",
                    "invoice",
                    "C",
                    False,
                    207 + seed_offset,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=270,
                            skew_deg=-6.5,
                            blur_ksize=3,
                            speckle_prob=0.0025,
                            gaussian_sigma=5.0,
                            contrast_alpha=0.78,
                            jpeg_quality=60,
                        )
                    ],
                ),
                (
                    "po_noisy_01.pdf",
                    "purchase_order",
                    "C",
                    False,
                    208 + seed_offset,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=90,
                            skew_deg=5.2,
                            speckle_prob=0.004,
                            gaussian_sigma=4.5,
                            add_border=True,
                            jpeg_quality=62,
                        )
                    ],
                ),
                (
                    "grn_noisy_01.pdf",
                    "grn",
                    "C",
                    False,
                    209 + seed_offset,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=180,
                            skew_deg=-4.8,
                            contrast_alpha=0.68,
                            brightness_beta=-12.0,
                            perspective=True,
                            jpeg_quality=64,
                        )
                    ],
                ),
                (
                    "boe_noisy_01.pdf",
                    "bill_of_exchange",
                    "C",
                    False,
                    210 + seed_offset,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=270,
                            skew_deg=-7.2,
                            blur_ksize=3,
                            speckle_prob=0.003,
                            add_border=True,
                            jpeg_quality=62,
                        )
                    ],
                ),
            ]
        else:
            noisy_single_specs = [
                (
                    "inv_noisy_01.pdf",
                    "invoice",
                    "A",
                    False,
                    207,
                    [
                        PageNoiseProfile(
                            skew_deg=7.0,
                            blur_ksize=3,
                            gaussian_sigma=4.0,
                            jpeg_quality=68,
                        )
                    ],
                ),
                (
                    "po_noisy_01.pdf",
                    "purchase_order",
                    "B",
                    False,
                    208,
                    [
                        PageNoiseProfile(
                            skew_deg=-3.5,
                            speckle_prob=0.0035,
                            gaussian_sigma=5.0,
                            add_border=True,
                            perspective=True,
                            jpeg_quality=65,
                        )
                    ],
                ),
                (
                    "grn_noisy_01.pdf",
                    "grn",
                    "A",
                    False,
                    209,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=90,
                            contrast_alpha=0.72,
                            brightness_beta=-10.0,
                            gaussian_sigma=4.0,
                            jpeg_quality=70,
                        )
                    ],
                ),
                (
                    "boe_noisy_01.pdf",
                    "bill_of_exchange",
                    "B",
                    False,
                    210,
                    [
                        PageNoiseProfile(
                            rot90_clockwise=180,
                            skew_deg=5.5,
                            blur_ksize=3,
                            speckle_prob=0.002,
                            jpeg_quality=68,
                        )
                    ],
                ),
            ]

        for filename, doc_type, layout, multipage, seed, profiles in noisy_single_specs:
            clean_tmp = tmp_dir / f"clean_{filename}"
            clean_gt = generate_single_pdf(
                clean_tmp, doc_type=doc_type, seed=seed, layout=layout, multipage=multipage
            )
            out_pdf = pdf_dir / filename
            degrade_pdf(clean_tmp, out_pdf, profiles=profiles, seed=seed)
            _write_gt(gt_dir / f"{out_pdf.stem}.json", make_noisy_ground_truth(clean_gt, filename))
            created.append(out_pdf)

        # 12: inv_hybrid_multipage_01.pdf — page 1 clean digital, page 2 scanned noisy
        hybrid_seed = 212 + seed_offset
        hybrid_tmp = tmp_dir / "clean_inv_hybrid_multipage_01.pdf"
        hybrid_clean = generate_single_pdf(
            hybrid_tmp,
            doc_type="invoice",
            seed=hybrid_seed,
            layout="C" if holdout_layouts else "B",
            multipage=True,
        )
        hybrid_pdf = pdf_dir / "inv_hybrid_multipage_01.pdf"
        hybrid_profile = (
            PageNoiseProfile(
                skew_deg=6.2,
                speckle_prob=0.003,
                contrast_alpha=0.74,
                blur_ksize=3,
                add_border=True,
                jpeg_quality=60,
            )
            if holdout_layouts
            else PageNoiseProfile(
                skew_deg=-5.0,
                speckle_prob=0.0025,
                contrast_alpha=0.80,
                perspective=True,
                add_border=True,
                jpeg_quality=66,
            )
        )
        build_hybrid_pdf(
            hybrid_tmp,
            hybrid_pdf,
            noisy_page_profiles={1: hybrid_profile},
            seed=hybrid_seed,
        )
        _write_gt(
            gt_dir / "inv_hybrid_multipage_01.json",
            make_noisy_ground_truth(hybrid_clean, "inv_hybrid_multipage_01.pdf", condition="hybrid"),
        )
        created.append(hybrid_pdf)

        # 11: mixed_noisy_01.pdf
        mixed_noisy_seed = 211 + seed_offset
        mixed_tmp = tmp_dir / "clean_mixed_noisy_01.pdf"
        mixed_clean = generate_mixed_pdf(
            mixed_tmp,
            specs=[
                ("invoice", "C" if holdout_layouts else "A", True),
                ("bill_of_exchange", "C" if holdout_layouts else "A", False),
                ("purchase_order", "C" if holdout_layouts else "A", True),
            ],
            seed=mixed_noisy_seed,
        )
        mixed_profiles = (
            [
                PageNoiseProfile(skew_deg=-5.5, blur_ksize=3, gaussian_sigma=4.5, jpeg_quality=62),
                PageNoiseProfile(rot90_clockwise=90, skew_deg=4.0, contrast_alpha=0.75, jpeg_quality=62),
                PageNoiseProfile(rot90_clockwise=270, speckle_prob=0.0035, add_border=True, jpeg_quality=60),
                PageNoiseProfile(skew_deg=6.5, perspective=True, gaussian_sigma=4.0, jpeg_quality=62),
                PageNoiseProfile(rot90_clockwise=180, skew_deg=-4.0, blur_ksize=3, jpeg_quality=60),
            ]
            if holdout_layouts
            else [
                PageNoiseProfile(skew_deg=4.0, add_border=True, gaussian_sigma=4.0, jpeg_quality=68),
                PageNoiseProfile(skew_deg=-4.5, blur_ksize=3, perspective=True, jpeg_quality=68),
                PageNoiseProfile(rot90_clockwise=90, speckle_prob=0.003, jpeg_quality=68),
                PageNoiseProfile(rot90_clockwise=180, contrast_alpha=0.76, skew_deg=3.5, jpeg_quality=66),
                PageNoiseProfile(skew_deg=6.0, add_border=True, blur_ksize=3, jpeg_quality=66),
            ]
        )
        mixed_noisy_pdf = pdf_dir / "mixed_noisy_01.pdf"
        degrade_pdf(mixed_tmp, mixed_noisy_pdf, profiles=mixed_profiles, seed=mixed_noisy_seed)
        _write_gt(
            gt_dir / "mixed_noisy_01.json",
            make_noisy_ground_truth(mixed_clean, "mixed_noisy_01.pdf"),
        )
        created.append(mixed_noisy_pdf)

    return created


def main() -> None:
    """CLI entry point supporting --seed and --out dataset directories."""
    parser = argparse.ArgumentParser(description="Build synthetic 12-PDF IntelliDocs dataset.")
    parser.add_argument("--seed", type=int, default=0, help="Seed offset (0 preserves default dev set).")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("eval/dataset"),
        help="Output dataset root containing pdfs/ and ground_truth/.",
    )
    args = parser.parse_args()

    out_pdf_dir = args.out / "pdfs"
    out_gt_dir = args.out / "ground_truth"
    use_holdout = args.seed != 0 or args.out != Path("eval/dataset")
    paths = build_all(
        pdf_dir=out_pdf_dir,
        gt_dir=out_gt_dir,
        seed_offset=args.seed,
        holdout_layouts=use_holdout,
    )
    print(f"Generated {len(paths)} PDFs in {out_pdf_dir} and {len(paths)} ground-truth files in {out_gt_dir}:")
    for p in paths:
        print(f"  - {p.name}")


if __name__ == "__main__":
    main()
