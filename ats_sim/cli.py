"""Command-line interface for running the end-to-end ATS simulation suite."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ats_sim import DEFAULT_BLOG_ROOT, DEFAULT_RERANKER_MODEL
from ats_sim.analyzers.integrity import analyze_extraction_integrity
from ats_sim.analyzers.profiles import ParsedProfileResult, run_ats_profiles
from ats_sim.extractors import run_all_extractors
from ats_sim.ground_truth import load_ground_truth
from ats_sim.matching.corpus import (
    JobPosting,
    get_builtin_jds,
    get_competing_cvs,
    load_custom_jd,
)
from ats_sim.matching.criteria_semantic import (
    QwenReranker,
    is_reranker_available,
    run_criteria_and_semantic_match,
)
from ats_sim.matching.lexical_boolean import run_lexical_and_boolean_match
from ats_sim.reporter import build_simulation_report, render_markdown_report

_DOWNSTREAM_PROFILES_BY_LANG: dict[str, tuple[str, ...]] = {
    "en": (
        "workday_taleo_class",
        "textkernel_lever_class",
        "greenhouse_ashby_class",
    ),
    "tr": (
        "tr_kariyer_hrpeak_class",
        "workday_taleo_class",
        "textkernel_lever_class",
        "greenhouse_ashby_class",
    ),
}

_DEFAULT_PDF_RELPATH: dict[str, Path] = {
    "en": Path("docs") / "Nazmi-Yucel-Can_CV_EN.pdf",
    "tr": Path("docs") / "tr" / "Nazmi-Yucel-Can_CV_TR.pdf",
}


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for ``python -m ats_sim``."""
    parser = argparse.ArgumentParser(
        prog="ats_sim",
        description="Real-world PDF extraction and ATS parsing/matching diagnostic simulator.",
    )
    parser.add_argument(
        "--lang",
        choices=("en", "tr", "both"),
        default="both",
        help="Target CV language(s) to evaluate (default: both).",
    )
    parser.add_argument(
        "--blog-root",
        type=Path,
        default=DEFAULT_BLOG_ROOT,
        help=f"Read-only path to n4yuc4-blog repository (default: {DEFAULT_BLOG_ROOT}).",
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=None,
        help="Optional single PDF file override instead of the default compiled CV PDF.",
    )
    parser.add_argument(
        "--jd",
        type=Path,
        default=None,
        help="Optional custom job description file (.json structured schema or .txt raw text).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("reports"),
        help="Directory where ats_report_<lang>.md and .json files are written (default: reports).",
    )
    parser.add_argument(
        "--no-semantic",
        action="store_true",
        help="Disable Qwen3-Reranker neural cross-encoder scoring and mark semantic status SKIPPED.",
    )
    parser.add_argument(
        "--no-java",
        action="store_true",
        help="Skip Java PDFBox and Apache Tika extractors and mark them SKIPPED.",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Do not download missing PDFBox/Tika JARs into .cache/ats_jars/.",
    )
    return parser


def _evaluate_single_jd(
    jd: JobPosting,
    profile_results: dict[str, ParsedProfileResult],
    profile_ids: tuple[str, ...],
    competing_cvs: list[Any],
    use_semantic: bool,
    reranker: QwenReranker | None,
    is_custom: bool = False,
    source_path: Path | None = None,
) -> dict[str, Any]:
    """Evaluate one JD strictly over each ATS profile's recovered text and parsed fields."""
    per_profile: dict[str, Any] = {}
    for prof_id in profile_ids:
        parsed_prof = profile_results.get(prof_id)
        if parsed_prof is None:
            continue
        lexical = run_lexical_and_boolean_match(parsed_prof, jd, competing_cvs)
        semantic = run_criteria_and_semantic_match(
            parsed_prof,
            jd,
            use_semantic=use_semantic,
            reranker=reranker,
        )
        per_profile[prof_id] = {
            "profile_id": prof_id,
            "engine_used": parsed_prof.engine_used,
            "recovered_text_chars": semantic["recovered_text_chars"],
            "bm25": lexical["bm25"],
            "boolean_results": lexical["boolean_results"],
            "knockout_results": lexical["knockout_results"],
            "taxonomy_hits": lexical["taxonomy_hits"],
            "tfidf_cosine": semantic["tfidf_cosine"],
            "semantic_status": semantic["semantic_status"],
            "semantic_reason": semantic["semantic_reason"],
            "semantic_model": semantic["semantic_model"],
            "semantic_prob": semantic["semantic_prob"],
            "semantic_logit": semantic["semantic_logit"],
            "criteria_matrix": semantic["criteria_matrix"],
            "criteria_summary": semantic["criteria_summary"],
            "match_band": semantic["match_band"],
            "match_band_basis": semantic["match_band_basis"],
        }

    return {
        "jd": jd,
        "is_custom": is_custom,
        "source_path": source_path,
        "pool_size": len(competing_cvs) + 1,
        "profiles": per_profile,
    }


def _inspect_custom_jd_explicit_lang(jd_path: Path) -> str | None:
    """Return explicit `lang` from a JSON custom JD if specified, otherwise None."""
    if jd_path.suffix.lower() != ".json":
        return None
    payload = json.loads(jd_path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, dict) and payload.get("lang") is not None:
        return str(payload["lang"]).strip().lower()
    return None


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint running extraction, ATS profiling, matching, and report generation."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    blog_root = Path(args.blog_root)
    if not blog_root.is_dir():
        print(f"Error: blog root directory not found: {blog_root}", file=sys.stderr)
        return 1

    target_langs: tuple[str, ...] = ("en", "tr") if args.lang == "both" else (args.lang,)

    pdf_paths: dict[str, Path] = {}
    for lang in target_langs:
        pdf_path = Path(args.pdf) if args.pdf is not None else (blog_root / _DEFAULT_PDF_RELPATH[lang])
        if not pdf_path.is_file():
            print(f"Error: target PDF file not found for lang={lang!r}: {pdf_path}", file=sys.stderr)
            return 1
        pdf_paths[lang] = pdf_path

    custom_jd_explicit_lang: str | None = None
    if args.jd is not None:
        jd_path = Path(args.jd)
        try:
            # Validate custom JD eagerly before initializing heavy GPU models.
            load_custom_jd(jd_path, default_lang=target_langs[0])
            custom_jd_explicit_lang = _inspect_custom_jd_explicit_lang(jd_path)
        except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError) as exc:
            print(f"Error loading custom JD {jd_path}: {exc}", file=sys.stderr)
            return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    use_semantic = not args.no_semantic
    reranker: QwenReranker | None = None
    if not use_semantic:
        semantic_config: dict[str, Any] = {
            "enabled": False,
            "model": None,
            "device": None,
            "reason": "Disabled via --no-semantic",
        }
    else:
        avail_ok, avail_reason = is_reranker_available(DEFAULT_RERANKER_MODEL)
        if not avail_ok:
            use_semantic = False
            semantic_config = {
                "enabled": False,
                "model": None,
                "device": None,
                "reason": avail_reason or "Local reranker unavailable",
            }
        else:
            try:
                reranker = QwenReranker(
                    model_name=DEFAULT_RERANKER_MODEL,
                    local_files_only=True,
                )
                semantic_config = {
                    "enabled": True,
                    "model": getattr(reranker, "model_name", DEFAULT_RERANKER_MODEL),
                    "device": getattr(reranker, "device", "unknown"),
                    "reason": None,
                }
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                reranker = None
                use_semantic = False
                semantic_config = {
                    "enabled": False,
                    "model": None,
                    "device": None,
                    "reason": f"Semantic reranker initialization failed: {exc}",
                }

    use_semantic = bool(semantic_config["enabled"])

    try:
        for lang in target_langs:
            pdf_path = pdf_paths[lang]
            ground_truth = load_ground_truth(lang=lang, blog_root=blog_root)
            extractions = run_all_extractors(
                pdf_path,
                no_java=args.no_java,
                skip_download=args.skip_download,
            )
            integrity_reports = analyze_extraction_integrity(ground_truth, extractions)
            profile_results = run_ats_profiles(ground_truth, extractions)

            profile_ids = _DOWNSTREAM_PROFILES_BY_LANG[lang]
            competing_cvs = get_competing_cvs(lang)
            jd_results: list[dict[str, Any]] = []

            for jd in get_builtin_jds(lang):
                jd_results.append(
                    _evaluate_single_jd(
                        jd=jd,
                        profile_results=profile_results,
                        profile_ids=profile_ids,
                        competing_cvs=competing_cvs,
                        use_semantic=use_semantic,
                        reranker=reranker,
                        is_custom=False,
                    )
                )

            if args.jd is not None:
                include_custom = (
                    len(target_langs) == 1
                    or custom_jd_explicit_lang is None
                    or custom_jd_explicit_lang == lang
                )
                if include_custom:
                    custom_jd = load_custom_jd(Path(args.jd), default_lang=lang)
                    custom_pool = (
                        competing_cvs
                        if custom_jd.lang == lang
                        else get_competing_cvs(custom_jd.lang)
                    )
                    jd_results.append(
                        _evaluate_single_jd(
                            jd=custom_jd,
                            profile_results=profile_results,
                            profile_ids=profile_ids,
                            competing_cvs=custom_pool,
                            use_semantic=use_semantic,
                            reranker=reranker,
                            is_custom=True,
                            source_path=Path(args.jd),
                        )
                    )

            report = build_simulation_report(
                lang=lang,
                pdf_path=pdf_path,
                blog_root=blog_root,
                ground_truth=ground_truth,
                extractions=extractions,
                integrity_reports=integrity_reports,
                profile_results=profile_results,
                jd_results=jd_results,
                semantic_config=semantic_config,
                is_custom_pdf=(args.pdf is not None),
            )
            markdown_text = render_markdown_report(report)

            json_out = out_dir / f"ats_report_{lang}.json"
            md_out = out_dir / f"ats_report_{lang}.md"
            json_out.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            md_out.write_text(markdown_text, encoding="utf-8")
            print(
                f"[{lang.upper()}] Wrote {md_out} and {json_out} "
                f"(findings={len(report['findings'])}, jds={len(jd_results)})"
            )
    finally:
        if reranker is not None:
            reranker.release()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
