"""Turkish Markdown and structured JSON diagnostic reporter for ATS simulation runs."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ats_sim.analyzers.integrity import IntegrityReport
from ats_sim.analyzers.profiles import ParsedProfileResult
from ats_sim.extractors.base import ExtractionResult
from ats_sim.ground_truth import GroundTruthCV

_ENGINE_DISPLAY_ORDER: tuple[str, ...] = (
    "pdfbox_raw",
    "pdfbox_sorted",
    "tika_text",
    "tika_xml",
    "pdftotext_default",
    "pdftotext_layout",
    "pdftotext_raw",
    "pdftotext_bbox",
    "pymupdf_blocks",
    "pdfminer_default",
    "pdf_structure",
)

_PROFILE_DISPLAY_ORDER: tuple[str, ...] = (
    "workday_taleo_class",
    "tr_kariyer_hrpeak_class",
    "textkernel_lever_class",
    "greenhouse_ashby_class",
)

_PROFILE_SHORT_NAMES: dict[str, str] = {
    "workday_taleo_class": "Workday/Taleo",
    "tr_kariyer_hrpeak_class": "Kariyer/HRPeak",
    "textkernel_lever_class": "Textkernel/Lever",
    "greenhouse_ashby_class": "Greenhouse/Ashby",
}

_FIELD_DISPLAY_LABELS: tuple[tuple[str, str], ...] = (
    ("name", "Ad Soyad"),
    ("title", "Ünvan"),
    ("location", "Konum"),
    ("email", "E-posta"),
    ("phone", "Telefon"),
    ("links", "Bağlantılar / URI"),
    ("summary", "Özet / Teknik Profil"),
    ("skills", "Yetenekler"),
    ("languages", "Diller"),
    ("experience", "İş Deneyimi"),
    ("experience_months", "Deneyim Süresi (Ay)"),
    ("projects", "Projeler"),
    ("publications", "Yayınlar"),
    ("education", "Eğitim"),
)


def _json_safe(value: Any) -> Any:
    """Recursively convert values into JSON-serializable built-in Python types."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return str(value)


def _ordered_keys(mapping: dict[str, Any], preferred: tuple[str, ...]) -> list[str]:
    ordered = [key for key in preferred if key in mapping]
    for key in mapping:
        if key not in ordered:
            ordered.append(key)
    return ordered


def _md_cell(value: Any, max_len: int | None = None) -> str:
    """Format a scalar value safely for single-line GitHub-Flavored Markdown table cells."""
    text = str(value) if value is not None else "—"
    text = re.sub(r"\s+", " ", text.replace("\r", " ").replace("\n", " ")).strip()
    if max_len is not None and len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text.replace("|", "\\|") or "—"


def _md_prose(value: Any, max_len: int | None = None) -> str:
    """Format a single-line prose value for non-table Markdown bullets without pipe escaping."""
    text = str(value) if value is not None else "—"
    text = re.sub(r"\s+", " ", text.replace("\r", " ").replace("\n", " ")).strip()
    if max_len is not None and len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text or "—"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^\w\-]+", "-", value.strip().lower(), flags=re.UNICODE).strip("-")
    return slug or "item"


def _serialize_pdf_structure(
    extractions: dict[str, ExtractionResult],
    ground_truth: GroundTruthCV,
) -> dict[str, Any]:
    struct_res = extractions.get("pdf_structure")
    pymupdf_res = extractions.get("pymupdf_blocks")
    tika_res = extractions.get("tika_xml")

    if struct_res is None:
        return {
            "status": "MISSING",
            "error": "pdf_structure extractor did not run",
            "page_count": None,
            "tagged": None,
            "has_struct_tree_root": None,
            "marked": None,
            "doc_lang": None,
            "struct_node_count": None,
            "tag_counts": {},
            "doc_info": {},
            "has_xmp": None,
            "custom_metadata": None,
            "metadata_stream": None,
            "image_count": None,
            "text_char_count": None,
            "non_whitespace_char_count": None,
            "image_to_text_ratio": None,
            "is_scanned_like": None,
            "annot_link_count": None,
            "annot_links": [],
            "pymupdf_annot_links": [],
            "tika_annot_links": [],
            "expected_link_count": len(ground_truth.expected_link_records),
            "pdfinfo": {},
            "pdffonts": [],
            "font_count": None,
            "encodings": [],
            "has_identity_h": None,
            "all_fonts_embedded": None,
            "all_fonts_subset": None,
            "all_fonts_unicode": None,
            "pdfinfo_error": None,
            "pdffonts_error": None,
        }

    if struct_res.status != "OK":
        return {
            "status": struct_res.status,
            "error": struct_res.error or struct_res.metadata.get("reason"),
            "page_count": None,
            "tagged": None,
            "has_struct_tree_root": None,
            "marked": None,
            "doc_lang": None,
            "struct_node_count": None,
            "tag_counts": {},
            "doc_info": {},
            "has_xmp": None,
            "custom_metadata": None,
            "metadata_stream": None,
            "image_count": None,
            "text_char_count": None,
            "non_whitespace_char_count": None,
            "image_to_text_ratio": None,
            "is_scanned_like": None,
            "annot_link_count": None,
            "annot_links": [],
            "pymupdf_annot_links": [],
            "tika_annot_links": [],
            "expected_link_count": len(ground_truth.expected_link_records),
            "pdfinfo": {},
            "pdffonts": [],
            "font_count": None,
            "encodings": [],
            "has_identity_h": None,
            "all_fonts_embedded": None,
            "all_fonts_subset": None,
            "all_fonts_unicode": None,
            "pdfinfo_error": None,
            "pdffonts_error": None,
        }

    meta = struct_res.metadata
    tags = struct_res.tags
    pymupdf_links = (
        [dict(lk) for lk in pymupdf_res.links]
        if pymupdf_res is not None and pymupdf_res.status == "OK"
        else []
    )
    tika_links = (
        [dict(lk) for lk in tika_res.links]
        if tika_res is not None and tika_res.status == "OK"
        else []
    )

    return {
        "status": "OK",
        "error": None,
        "page_count": meta.get("page_count"),
        "tagged": tags.get("tagged"),
        "has_struct_tree_root": tags.get("has_struct_tree_root"),
        "marked": tags.get("marked"),
        "doc_lang": tags.get("lang"),
        "struct_node_count": tags.get("node_count"),
        "tag_counts": _json_safe(tags.get("tag_counts") or {}),
        "doc_info": _json_safe(meta.get("doc_info") or {}),
        "has_xmp": meta.get("has_xmp"),
        "custom_metadata": meta.get("custom_metadata"),
        "metadata_stream": meta.get("metadata_stream"),
        "image_count": meta.get("image_count"),
        "text_char_count": meta.get("text_char_count"),
        "non_whitespace_char_count": meta.get("non_whitespace_char_count"),
        "image_to_text_ratio": meta.get("image_to_text_ratio"),
        "is_scanned_like": meta.get("is_scanned_like"),
        "annot_link_count": meta.get("annot_link_count"),
        "annot_links": _json_safe(struct_res.links),
        "pymupdf_annot_links": _json_safe(pymupdf_links),
        "tika_annot_links": _json_safe(tika_links),
        "expected_link_count": len(ground_truth.expected_link_records),
        "pdfinfo": _json_safe(meta.get("pdfinfo") or {}),
        "pdffonts": _json_safe(meta.get("pdffonts") or []),
        "font_count": meta.get("font_count"),
        "encodings": _json_safe(meta.get("encodings") or []),
        "has_identity_h": meta.get("has_identity_h"),
        "all_fonts_embedded": meta.get("all_fonts_embedded"),
        "all_fonts_subset": meta.get("all_fonts_subset"),
        "all_fonts_unicode": meta.get("all_fonts_unicode"),
        "pdfinfo_error": meta.get("pdfinfo_error"),
        "pdffonts_error": meta.get("pdffonts_error"),
    }


def _serialize_extractors(
    extractions: dict[str, ExtractionResult],
    integrity_reports: dict[str, IntegrityReport],
) -> dict[str, dict[str, Any]]:
    all_engines = _ordered_keys(
        {**{k: True for k in extractions}, **{k: True for k in integrity_reports}},
        _ENGINE_DISPLAY_ORDER,
    )
    serialized: dict[str, dict[str, Any]] = {}

    for engine in all_engines:
        ext = extractions.get(engine)
        rep = integrity_reports.get(engine)
        status = rep.status if rep is not None else (ext.status if ext is not None else "MISSING")

        # Strictly gate all numeric IntegrityReport values on status == "OK" so SKIPPED/ERROR
        # engines never display misleading 0.0 / 0 scores.
        if status != "OK" or rep is None:
            err_msg = (
                (rep.error if rep is not None else None)
                or (ext.error if ext is not None else None)
                or (str(ext.metadata.get("reason")) if ext is not None and ext.metadata.get("reason") else None)
            )
            serialized[engine] = {
                "engine": engine,
                "status": status,
                "error": err_msg,
                "line_count": None,
                "char_count": None,
                "token_recall": None,
                "missing_token_count": None,
                "missing_tokens": [],
                "reading_order_inversions": None,
                "missing_anchor_count": None,
                "missing_anchors": [],
                "horizontal_column_merge_count": None,
                "horizontal_column_merges": [],
                "footer_bleed_count": None,
                "footer_bleed_events": [],
                "ligature_corruption_count": None,
                "ligature_or_encoding_corruptions": [],
                "hidden_link_url_count": None,
                "hidden_link_urls": [],
                "missing_annotation_url_count": None,
                "missing_annotation_urls": [],
                "link_audit": [],
            }
            continue

        serialized[engine] = {
            "engine": engine,
            "status": "OK",
            "error": None,
            "line_count": len(ext.lines) if ext is not None else None,
            "char_count": len(ext.raw_text) if ext is not None else None,
            "token_recall": rep.token_recall,
            "missing_token_count": len(rep.missing_tokens),
            "missing_tokens": list(rep.missing_tokens),
            "reading_order_inversions": rep.reading_order_inversions,
            "missing_anchor_count": len(rep.missing_anchors),
            "missing_anchors": list(rep.missing_anchors),
            "horizontal_column_merge_count": len(rep.horizontal_column_merges),
            "horizontal_column_merges": _json_safe(rep.horizontal_column_merges),
            "footer_bleed_count": len(rep.footer_bleed_events),
            "footer_bleed_events": _json_safe(rep.footer_bleed_events),
            "ligature_corruption_count": len(rep.ligature_or_encoding_corruptions),
            "ligature_or_encoding_corruptions": list(rep.ligature_or_encoding_corruptions),
            "hidden_link_url_count": len(rep.hidden_link_urls),
            "hidden_link_urls": list(rep.hidden_link_urls),
            "missing_annotation_url_count": len(rep.missing_annotation_urls),
            "missing_annotation_urls": list(rep.missing_annotation_urls),
            "link_audit": _json_safe(rep.link_audit),
        }

    return serialized


def _serialize_profiles(
    profile_results: dict[str, ParsedProfileResult],
) -> dict[str, dict[str, Any]]:
    ordered_ids = _ordered_keys(profile_results, _PROFILE_DISPLAY_ORDER)
    serialized: dict[str, dict[str, Any]] = {}

    for prof_id in ordered_ids:
        prof = profile_results[prof_id]
        summary_counts: dict[str, int] = {
            "Matched": 0,
            "Corrupted": 0,
            "Dropped": 0,
            "Misclassified": 0,
        }
        for entry in prof.field_statuses.values():
            st = str(entry.get("status") or "")
            summary_counts[st] = summary_counts.get(st, 0) + 1

        serialized[prof_id] = {
            "profile_id": prof.profile_id,
            "label": prof.label,
            "lang": prof.lang,
            "engine_used": prof.engine_used,
            "recovered_text_chars": len(prof.recovered_text),
            "recovered_text_preview": prof.recovered_text[:600],
            "fields": _json_safe(prof.fields),
            "field_statuses": _json_safe(prof.field_statuses),
            "status_summary": summary_counts,
            "anomalies": list(prof.anomalies),
        }

    return serialized


def _serialize_jd_results(jd_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    serialized: list[dict[str, Any]] = []
    for item in jd_results:
        jd_obj = item.get("jd")
        if jd_obj is not None:
            jd_id = str(jd_obj.jd_id)
            title = str(jd_obj.title)
            jd_lang = str(jd_obj.lang)
            is_structured = bool(jd_obj.is_structured)
            must_have = list(jd_obj.must_have_skills) if is_structured else "N/A"
            nice_to_have = list(jd_obj.nice_to_have_skills) if is_structured else "N/A"
            bool_queries = list(jd_obj.boolean_queries) if is_structured else "N/A"
            knockout_rules = _json_safe(jd_obj.knockout_rules) if is_structured else "N/A"
        else:
            jd_id = str(item["jd_id"])
            title = str(item["title"])
            jd_lang = str(item["lang"])
            is_structured = bool(item["is_structured"])
            must_have = _json_safe(item.get("must_have_skills", "N/A"))
            nice_to_have = _json_safe(item.get("nice_to_have_skills", "N/A"))
            bool_queries = _json_safe(item.get("boolean_queries", "N/A"))
            knockout_rules = _json_safe(item.get("knockout_rules", "N/A"))

        profiles_map = item.get("profiles") or {}
        ordered_profs = _ordered_keys(profiles_map, _PROFILE_DISPLAY_ORDER)
        serialized_profiles: dict[str, Any] = {}
        for prof_id in ordered_profs:
            pm = profiles_map[prof_id]
            serialized_profiles[prof_id] = {
                "profile_id": prof_id,
                "engine_used": pm.get("engine_used"),
                "recovered_text_chars": pm.get("recovered_text_chars"),
                "bm25": _json_safe(pm.get("bm25")),
                "boolean_results": _json_safe(pm.get("boolean_results")),
                "knockout_results": _json_safe(pm.get("knockout_results")),
                "taxonomy_hits": _json_safe(pm.get("taxonomy_hits")),
                "tfidf_cosine": pm.get("tfidf_cosine"),
                "semantic_status": pm.get("semantic_status"),
                "semantic_reason": pm.get("semantic_reason"),
                "semantic_model": pm.get("semantic_model"),
                "semantic_prob": pm.get("semantic_prob"),
                "semantic_logit": pm.get("semantic_logit"),
                "criteria_matrix": _json_safe(pm.get("criteria_matrix")),
                "criteria_summary": _json_safe(pm.get("criteria_summary")),
                "match_band": pm.get("match_band"),
                "match_band_basis": pm.get("match_band_basis"),
            }

        serialized.append(
            {
                "jd_id": jd_id,
                "anchor_slug": _slugify(jd_id),
                "title": title,
                "lang": jd_lang,
                "is_custom": bool(item.get("is_custom", False)),
                "is_structured": is_structured,
                "source_path": str(item["source_path"]) if item.get("source_path") else None,
                "pool_size": int(item.get("pool_size", 0)),
                "must_have_skills": must_have,
                "nice_to_have_skills": nice_to_have,
                "boolean_queries": bool_queries,
                "knockout_rules": knockout_rules,
                "profiles": serialized_profiles,
            }
        )
    return serialized


def _resolve_pdf_producer(pdf_structure: dict[str, Any]) -> str:
    """Return the observed PDF producer string or a neutral fallback label."""
    producer = str((pdf_structure.get("pdfinfo") or {}).get("Producer") or "").strip()
    return producer or "PDF üreticisi"


def _build_downstream_finding(
    profiles: dict[str, dict[str, Any]],
    all_jds: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Build Finding #6 conditionally from observed Boolean, knockout, and criteria gaps."""
    boolean_gap_jds: list[str] = []
    boolean_gap_terms: list[str] = []
    knockout_fails: list[str] = []
    knockout_fail_reasons: list[str] = []
    knockout_unknown_reasons: list[str] = []
    ko_failed_checks: set[str] = set()
    missing_must_counts: dict[str, int] = {}
    downstream_profiles_set: set[str] = set()

    for jd in all_jds:
        if not jd.get("is_structured"):
            continue
        for pid, pm in (jd.get("profiles") or {}).items():
            br = pm.get("boolean_results")
            if isinstance(br, dict):
                ex_ok = br.get("exact_passed_count", 0)
                st_ok = br.get("stemmed_taxonomy_passed_count", 0)
                if st_ok > ex_ok:
                    downstream_profiles_set.add(pid)
                    boolean_gap_jds.append(
                        f"{jd['jd_id']}({pid}: exact {ex_ok}/{br.get('total_queries')} vs tax {st_ok}/{br.get('total_queries')})"
                    )
                    for pq in br.get("per_query") or []:
                        if (
                            isinstance(pq, dict)
                            and pq.get("stemmed_taxonomy_passed")
                            and not pq.get("exact_passed")
                        ):
                            for term in pq.get("exact_missing") or []:
                                t_str = str(term).strip()
                                if t_str and t_str not in boolean_gap_terms:
                                    boolean_gap_terms.append(t_str)

            kr = pm.get("knockout_results")
            if isinstance(kr, dict) and kr.get("overall_status") in {"FAIL", "UNKNOWN"}:
                downstream_profiles_set.add(pid)
                failed_reasons = [str(r) for r in (kr.get("failed_reasons") or []) if r]
                unknown_reasons = [str(r) for r in (kr.get("unknown_reasons") or []) if r]
                reasons = failed_reasons + unknown_reasons
                if reasons:
                    knockout_fails.append(f"{jd['jd_id']}({pid}: {kr['overall_status']} - {reasons[0]})")
                else:
                    knockout_fails.append(f"{jd['jd_id']}({pid}: {kr['overall_status']})")
                for r in failed_reasons:
                    if r not in knockout_fail_reasons:
                        knockout_fail_reasons.append(r)
                for r in unknown_reasons:
                    if r not in knockout_unknown_reasons:
                        knockout_unknown_reasons.append(r)
                checks = kr.get("checks") or {}
                if isinstance(checks, dict):
                    for cname, cval in checks.items():
                        if isinstance(cval, dict) and cval.get("status") in {"FAIL", "UNKNOWN"}:
                            ko_failed_checks.add(str(cname))

            cm = pm.get("criteria_matrix")
            if isinstance(cm, list):
                for row in cm:
                    if row.get("tier") == "must_have" and row.get("status") == "Missing":
                        req = str(row.get("requirement") or "").strip()
                        if req:
                            downstream_profiles_set.add(pid)
                            missing_must_counts[req] = missing_must_counts.get(req, 0) + 1

    if not (boolean_gap_jds or knockout_fails or missing_must_counts):
        return None

    top_missing = sorted(missing_must_counts.items(), key=lambda x: (-x[1], x[0]))[:8]

    title_parts: list[str] = []
    if boolean_gap_jds:
        title_parts.append("Exact Boolean Eşleşmesi Taksonomiye Göre Düşük")
    if knockout_fails:
        if "min_experience_months" in ko_failed_checks:
            title_parts.append("Deneyim Süresi / Eleme (Knockout) Engelleri")
        else:
            title_parts.append("Eleme (Knockout) Doğrulama Engelleri")
    if top_missing:
        title_parts.append("İlan Zorunlu Kriter Boşlukları")

    downstream_evidence: list[str] = []
    if boolean_gap_jds:
        gap_terms_note = (
            f" [eksik exact terimler: {', '.join(boolean_gap_terms[:6])}]"
            if boolean_gap_terms
            else ""
        )
        downstream_evidence.append(
            f"Exact vs Taksonomi Boolean farkı{gap_terms_note}: {'; '.join(boolean_gap_jds[:4])}"
        )
    if knockout_fails:
        downstream_evidence.append(f"Knockout engelleri: {'; '.join(knockout_fails[:4])}")
    if top_missing:
        downstream_evidence.append(
            "En sık eksik zorunlu kriterler: " + ", ".join(f"{k} ({v})" for k, v in top_missing)
        )

    root_parts: list[str] = []
    if boolean_gap_jds:
        if boolean_gap_terms:
            terms_str = ", ".join(repr(t) for t in boolean_gap_terms[:6])
            root_parts.append(
                f"Stemming ve taksonomi genişletmesi kullanmayan katı Boolean aramalarında {terms_str} "
                f"terimleri birebir (exact) token eşleşmesini kaçırıyor; buna karşın stemmed+taksonomi katmanında yakalanıyor."
            )
        else:
            root_parts.append(
                "Stemming ve taksonomi genişletmesi kullanmayan katı Boolean aramaları bazı teknik terimleri "
                "birebir (exact) biçimde eşleyemiyor."
            )
    if knockout_fails:
        reason_samples = (knockout_fail_reasons[:2] + knockout_unknown_reasons[:2])[:3]
        if reason_samples:
            reasons_str = "; ".join(repr(r) for r in reason_samples)
            root_parts.append(
                f"Eleme (knockout) kuralları şu gözlenen nedenlerle FAIL/UNKNOWN verdi: {reasons_str}."
            )
        else:
            root_parts.append(
                "Eleme (knockout) kuralları değerlendirilen profillerde FAIL veya UNKNOWN sonucu üretti."
            )
    if top_missing:
        missing_terms = ", ".join(k for k, _ in top_missing[:6])
        root_parts.append(
            f"Değerlendirilen ilanların zorunlu (must-have) kriterlerinden {missing_terms} "
            f"PDF'ten kurtarılan CV metninde kanıtlanamadı."
        )

    fix_parts: list[str] = []
    if boolean_gap_jds:
        if boolean_gap_terms:
            terms_str = ", ".join(boolean_gap_terms[:5])
            fix_parts.append(
                f"Exact Boolean aramalarında kaçan terimleri ({terms_str}) birleşik/parantezli yazım yerine "
                f"bağımsız anahtar kelimeler olarak da CV metnine ekleyin."
            )
        else:
            fix_parts.append(
                "Gruplanmış/parantezli anahtar kelimeleri virgülle ayrılmış bağımsız tokenlar olarak da yazın."
            )
    if knockout_fails:
        if "min_experience_months" in ko_failed_checks:
            fix_parts.append(
                "Deneyim süresi eleme eşiğini karşılayabilmek için tarihli iş/staj kayıtlarını açık biçimde "
                "belirtin ve deneyim süresi şartına uygun rolleri hedefleyin."
            )
        other_ko = sorted(c for c in ko_failed_checks if c != "min_experience_months")
        if other_ko:
            fix_parts.append(
                f"Doğrulanamayan eleme alanlarının ({', '.join(other_ko)}) CV bölüm ve alanlarından eksiksiz "
                f"ayrıştırıldığından emin olun."
            )
    if top_missing:
        missing_terms = ", ".join(k for k, _ in top_missing[:5])
        fix_parts.append(
            f"Gerçek deneyiminiz bulunan eksik zorunlu kriterleri ({missing_terms}) yalnızca etiket listesinde "
            f"bırakmayıp özet ve proje maddelerinde somut kanıtla geçirin."
        )

    return {
        "id": "downstream_boolean_knockout_and_skill_gaps",
        "priority": "P1",
        "title": "; ".join(title_parts),
        "affected_engines": [],
        "affected_profiles": [pid for pid in profiles if pid in downstream_profiles_set],
        "observed_evidence": "; ".join(downstream_evidence),
        "root_cause": " ".join(root_parts),
        "recommended_fix": " ".join(fix_parts),
    }


def _derive_findings(
    lang: str,
    ground_truth: GroundTruthCV,
    pdf_structure: dict[str, Any],
    extractors: dict[str, dict[str, Any]],
    profiles: dict[str, dict[str, Any]],
    all_jds: list[dict[str, Any]],
    is_custom_pdf: bool = False,
) -> list[dict[str, Any]]:
    """Derive concrete, prioritized root-cause findings strictly from observed run data."""
    findings: list[dict[str, Any]] = []
    ok_extractors = {k: v for k, v in extractors.items() if v.get("status") == "OK"}
    resolved_lang = (getattr(ground_truth, "lang", None) or lang or "en").strip().lower()
    producer_name = _resolve_pdf_producer(pdf_structure)

    # 1. Running footer bleed (@bottom-left / @bottom-right)
    bleed_engines: list[str] = []
    bleed_samples: list[str] = []
    for eng, info in ok_extractors.items():
        events = info.get("footer_bleed_events") or []
        if events:
            bleed_engines.append(eng)
            for ev in events[:2]:
                bleed_samples.append(
                    f"{eng} [{ev.get('section', 'body')}]: {ev.get('footer_text')!r} -> {ev.get('context_after')!r}"
                )
    edu_footer_profs = [
        pid
        for pid, pinfo in profiles.items()
        if pinfo.get("fields", {}).get("education_footer_interrupted")
        or pinfo.get("fields", {}).get("experience_footer_interrupted")
    ]
    if bleed_engines or edu_footer_profs:
        f1_root = (
            f"Sayfa kenar boşluğu altbilgi/üstbilgi (running footer) öğeleri {producer_name} çıktısındaki metin akışında "
            "eğitim veya deneyim satırlarının arasına gömülü metin olarak çıkarılıyor."
            if is_custom_pdf
            else (
                "templates/cv_pdf.html içindeki @page {@bottom-left / @bottom-right} kuralları "
                f"{producer_name} çıktısındaki metin akışında eğitim veya deneyim satırlarının arasına gömülü metin olarak çıkarılıyor."
            )
        )
        f1_fix = (
            "CV PDF şablonunda sayfa altı/üstü (running footer) metin kutularını kaldırın veya gövde metni akışından izole edin."
            if is_custom_pdf
            else (
                "Tek sayfalık CV PDF şablonunda @bottom-left ve @bottom-right marjin kutularını kaldırın "
                "(veya yalnızca görünür olmayan dekoratif meta yerine sayfa numarasını dışarıda bırakın)."
            )
        )
        findings.append(
            {
                "id": "footer_bleed",
                "priority": "P0",
                "title": "Üst/Altbilgi (Running Footer) Gövde Metnine Sızıyor",
                "affected_engines": bleed_engines,
                "affected_profiles": edu_footer_profs,
                "observed_evidence": (
                    f"{len(bleed_engines)} çıkarma motorunda altbilgi sızıntısı gözlendi: "
                    + ("; ".join(bleed_samples[:3]) if bleed_samples else ", ".join(edu_footer_profs))
                ),
                "root_cause": f1_root,
                "recommended_fix": f1_fix,
            }
        )

    # 2. Horizontal column merges (.header-contact & .skills-grid flex columns) + block reordering
    merge_engines: list[str] = []
    merge_sections: set[str] = set()
    merge_samples: list[str] = []
    for eng, info in ok_extractors.items():
        merges = info.get("horizontal_column_merges") or []
        if merges:
            merge_engines.append(eng)
            for mg in merges:
                merge_sections.add(str(mg.get("section") or "unknown"))
            for mg in merges[:2]:
                sec = str(mg.get("section") or "unknown")
                merge_samples.append(f"{eng} ({sec}): {mg.get('raw_line', '')[:90]!r}")

    reordered_engines = [
        f"{eng} (tersinme={info['reading_order_inversions']})"
        for eng, info in ok_extractors.items()
        if (info.get("reading_order_inversions") or 0) > 0
    ]
    layout_affected_engines = set(merge_engines) | {e.split(" ")[0] for e in reordered_engines}

    def _has_direct_merge_anomaly(anomalies: list[str]) -> bool:
        for anom in anomalies:
            low = anom.lower()
            if "cross-check" in low:
                continue
            if (
                "horizontal" in low
                or "multi-column" in low
                or "column merge" in low
                or "merged across columns" in low
            ):
                return True
        return False

    merged_affected_profiles = [
        pid
        for pid, pinfo in profiles.items()
        if pinfo.get("fields", {}).get("skills_column_merged")
        or pinfo.get("engine_used") in layout_affected_engines
        or _has_direct_merge_anomaly(pinfo.get("anomalies") or [])
    ]
    if merge_engines or reordered_engines or merged_affected_profiles:
        evidence_parts: list[str] = []
        if merge_engines:
            evidence_parts.append(
                f"Sütun birleşmesi ({', '.join(sorted(merge_sections))}): {', '.join(merge_engines)}"
            )
        if reordered_engines:
            evidence_parts.append("Okuma sırası tersinmesi: " + ", ".join(reordered_engines))
        if merge_samples:
            evidence_parts.append("Örnek: " + merge_samples[0])
        f2_root = (
            "İncelenen PDF içindeki çok sütunlu iletişim ve yetenek yerleşimi, satır/koordinat bazlı ATS parser'larında "
            "aynı Y bandındaki hücreleri tek satırda birleştiriyor ve blok okuma sırasını bozuyor."
            if is_custom_pdf
            else (
                "templates/cv_pdf.html içindeki 3 sütunlu .header-contact ve 4 sütunlu .skills-grid "
                "(display: flex; flex-wrap: wrap) düzeni, satır/koordinat bazlı ATS parser'larında aynı Y bandındaki "
                "hücreleri tek satırda birleştiriyor ve pdfminer.six blok sırasını bozuyor."
            )
        )
        f2_fix = (
            "Çok sütunlu iletişim ve yetenek bloklarını tek sütunlu dikey listeye veya temiz satır içi "
            "kategori satırlarına dönüştürün."
            if is_custom_pdf
            else (
                ".header-contact ve .skills-grid bölümlerini tek sütunlu dikey liste veya temiz satır içi "
                "kategori satırlarına ('Kategori: beceri1, beceri2') dönüştürün."
            )
        )
        findings.append(
            {
                "id": "multi_column_layout_merges",
                "priority": "P0",
                "title": "Çok Sütunlu CSS Flex Düzeni Yatay Satır Birleşmesi ve Sıra Tersinmesi Üretiyor",
                "affected_engines": sorted(set(merge_engines + [e.split(" ")[0] for e in reordered_engines])),
                "affected_profiles": merged_affected_profiles,
                "observed_evidence": "; ".join(evidence_parts),
                "root_cause": f2_root,
                "recommended_fix": f2_fix,
            }
        )

    # 3. Missing / hidden PDF /Annot URIs and bracketed link pills
    expected_links = pdf_structure.get("expected_link_count")
    if expected_links is None:
        expected_links = len(ground_truth.expected_link_records)
    annot_count = pdf_structure.get("annot_link_count")
    hidden_urls_union: list[str] = []
    missing_annot_union: list[str] = []
    for info in ok_extractors.values():
        for url in info.get("hidden_link_urls") or []:
            if url not in hidden_urls_union:
                hidden_urls_union.append(url)
        for url in info.get("missing_annotation_urls") or []:
            if url not in missing_annot_union:
                missing_annot_union.append(url)
    unlinked_pills_profiles = {
        pid: pinfo.get("fields", {}).get("links", {}).get("unlinked_labels", [])
        for pid, pinfo in profiles.items()
        if pinfo.get("fields", {}).get("links", {}).get("unlinked_labels")
    }
    has_missing_annot = (
        annot_count is not None and annot_count < expected_links
    ) or bool(missing_annot_union)
    has_hidden_pills = bool(hidden_urls_union) or bool(unlinked_pills_profiles)
    if has_missing_annot or has_hidden_pills:
        affected_link_engines: list[str] = []
        if pdf_structure.get("status") == "OK" and has_missing_annot:
            affected_link_engines.append("pdf_structure")
        for eng, info in ok_extractors.items():
            if eng == "pdf_structure":
                continue
            if info.get("hidden_link_urls") or info.get("missing_annotation_urls"):
                affected_link_engines.append(eng)
        if not affected_link_engines and unlinked_pills_profiles:
            for pid in unlinked_pills_profiles:
                eng_used = (profiles.get(pid) or {}).get("engine_used")
                if eng_used and eng_used in ok_extractors and eng_used not in affected_link_engines:
                    affected_link_engines.append(eng_used)

        affected_link_profiles = [
            pid
            for pid, pinfo in profiles.items()
            if pid in unlinked_pills_profiles
            or (pinfo.get("field_statuses") or {}).get("links", {}).get("status")
            in {"Corrupted", "Dropped", "Misclassified"}
        ]
        if not affected_link_profiles and has_missing_annot:
            affected_link_profiles = list(profiles.keys())

        pill_sample = next(iter(unlinked_pills_profiles.values()), [])[:4]
        pill_note = f" Etiketsiz pill örnekleri: {pill_sample}." if pill_sample else ""

        if has_missing_annot and has_hidden_pills:
            f3_title = "Link Etiketleri Hedef URL'leri Gizliyor ve Flex Bağlantılarda PDF /Annot URI Üretilmiyor"
        elif has_missing_annot:
            f3_title = "PDF Bağlantılarında Beklenen /Annot URI Nesneleri Eksik"
        else:
            f3_title = "Link Etiketleri Düz Metinde Hedef URL'leri Gizliyor"

        evidence_parts_f3: list[str] = []
        if has_missing_annot:
            evidence_parts_f3.append(
                f"Beklenen {expected_links} bağlantıya karşılık PDF içinde yalnızca "
                f"{annot_count if annot_count is not None else '?'} adet /Annot URI bulundu "
                f"({len(missing_annot_union)} bağlantıda /Annot eksik)"
            )
        if has_hidden_pills:
            evidence_parts_f3.append(
                f"düz metinde {len(hidden_urls_union)} URL pill etiketleri arkasında gizli.{pill_note}"
            )
        f3_evidence = "; ".join(evidence_parts_f3)

        root_parts_f3: list[str] = []
        if has_missing_annot:
            if is_custom_pdf:
                root_parts_f3.append(
                    f"İncelenen PDF kaynağındaki bağlantılar {producer_name} çıktısında beklenen tüm PDF /Annot URI nesnelerini oluşturmuyor"
                )
            else:
                root_parts_f3.append(
                    f"templates/cv_pdf.html içindeki .header-contact / .project-links flex kapsayıcılarında bulunan "
                    f"<a> etiketleri {producer_name} çıktısında PDF /Annot nesnesi oluşturmuyor"
                )
        if has_hidden_pills:
            root_parts_f3.append(
                "[GitHub] / [Link] gibi pill etiketleri /Annot okumayan klasik ATS'lerde hedef adresi gizliyor"
            )
        f3_root_cause = "; ".join(root_parts_f3) + "."
        f3_fix = (
            "Bağlantı öğelerinin düzenli metin akışı içinde geçerli PDF /Annot URI nesnesi ürettiğinden emin olun ve "
            "kritik profil/proje URL'lerini açık veya kısa domain/path formatında metne yazın."
            if is_custom_pdf
            else (
                "Flex kapsayıcı içindeki <a> öğelerini block/inline-block düzenli akışa alın ve kritik GitHub/proje "
                "URL'lerini açık veya kısa domain/path formatında metne yazın."
            )
        )

        findings.append(
            {
                "id": "hidden_or_unannotated_links",
                "priority": "P1",
                "title": f3_title,
                "affected_engines": affected_link_engines,
                "affected_profiles": affected_link_profiles,
                "observed_evidence": f3_evidence,
                "root_cause": f3_root_cause,
                "recommended_fix": f3_fix,
            }
        )

    # 4. Non-standard headings & inline Languages line (strict schema drops)
    unmapped_by_profile: dict[str, list[str]] = {}
    strict_failures: list[str] = []
    for pid, pinfo in profiles.items():
        unmapped = pinfo.get("fields", {}).get("unmapped_headings") or []
        if unmapped:
            unmapped_by_profile[pid] = unmapped
        for fld, st_entry in (pinfo.get("field_statuses") or {}).items():
            if st_entry.get("status") in {"Misclassified", "Dropped"} and fld in {
                "summary",
                "skills",
                "languages",
                "experience",
                "projects",
                "publications",
                "education",
            }:
                strict_failures.append(f"{pid}.{fld}={st_entry.get('status')}")

    if unmapped_by_profile or strict_failures:
        heading_evidence: list[str] = []
        if unmapped_by_profile:
            heading_evidence.append(f"Eşlenmeyen başlıklar: {unmapped_by_profile}")
        if strict_failures:
            heading_evidence.append("Düşen/yanlış sınıflanan alanlar: " + ", ".join(strict_failures[:8]))

        observed_unmapped = list(dict.fromkeys(h for hs in unmapped_by_profile.values() for h in hs))
        if resolved_lang == "en":
            if is_custom_pdf:
                unmapped_desc = ", ".join(observed_unmapped[:6]) if observed_unmapped else "TECHNICAL PROFILE, PROJECTS, PUBLICATIONS"
                f4_root = (
                    f"İncelenen İngilizce PDF standart SUMMARY/LANGUAGES yerine özel bölüm başlıkları ({unmapped_desc}) "
                    "veya SKILLS içine gömülü dil satırı kullanıyor; WORKDAY sınıfı yalnızca dar standart İngilizce "
                    "şemayı (SUMMARY, EXPERIENCE, EDUCATION, SKILLS, LANGUAGES, REFERENCES ve 'Title at Company') kabul "
                    "ettiği için bu bölümler eşlenemiyor."
                )
            else:
                f4_root = (
                    "templates/cv_pdf.html ve data/translations.json standart SUMMARY/LANGUAGES yerine "
                    "TECHNICAL PROFILE, PROJECTS, PUBLICATIONS ve SKILLS içine gömülü .lang-line kullanıyor; "
                    "WORKDAY sınıfı yalnızca dar standart İngilizce şemayı (SUMMARY, EXPERIENCE, EDUCATION, SKILLS, "
                    "LANGUAGES, REFERENCES ve 'Title at Company') kabul ettiği için bu bölümler eşlenemiyor."
                )
            f4_fix = (
                "İngilizce CV'de 'TECHNICAL PROFILE' başlığını 'SUMMARY' veya 'PROFESSIONAL SUMMARY' yapın; "
                "diller için ayrı bir 'LANGUAGES' bölümü açın; Workday/Taleo uyumluluğu için deneyimlerde "
                "'Title at Company' yapısını koruyup kritik proje ve yayın içeriklerini standart bölümlerde de özetleyin."
            )
        else:
            if is_custom_pdf:
                unmapped_desc = (
                    ", ".join(observed_unmapped[:6])
                    if observed_unmapped
                    else "TEKNİK PROFİL, YETENEKLER, MESLEKİ DENEYİM, EĞİTİM BİLGİLERİ"
                )
                f4_root = (
                    f"İncelenen Türkçe PDF standart İngilizce SUMMARY/LANGUAGES şeması yerine Türkçe bölüm başlıkları ({unmapped_desc}), "
                    "yetenekler içine gömülü dil satırı veya 'bünyesinde' kalıbı kullanıyor; WORKDAY sınıfı yalnızca dar "
                    "standart İngilizce şemayı kabul ettiği için bu bölümler eşlenemiyor."
                )
            else:
                f4_root = (
                    "templates/cv_pdf.html ve data/translations.json standart SUMMARY/LANGUAGES yerine TEKNİK PROFİL "
                    "ve YETENEKLER içine gömülü .lang-line kullanıyor; ayrıca WORKDAY sınıfı Türkçe başlıkları "
                    "(TEKNİK PROFİL, YETENEKLER, MESLEKİ DENEYİM, PROJELER, YAYINLAR, EĞİTİM BİLGİLERİ) ve 'bünyesinde' kalıbını tanımıyor."
                )
            f4_fix = (
                "Türkçe CV'de diller için ayrı bir 'DİL BİLGİSİ' bölümü açın; İngilizce ve uluslararası kurumsal ATS "
                "(Workday/Taleo) başvurularında standart İngilizce başlıklı ('SUMMARY', 'EXPERIENCE', 'EDUCATION', 'SKILLS', "
                "'LANGUAGES' ve 'Title at Company') CV kullanın."
            )

        findings.append(
            {
                "id": "non_standard_headings_and_inline_languages",
                "priority": "P1",
                "title": "Standart Dışı Bölüm Başlıkları ve Gömülü Dil Satırı Şema Eşlemesini Düşürüyor",
                "affected_engines": sorted({p["engine_used"] for p in profiles.values() if p.get("engine_used") != "NONE"}),
                "affected_profiles": sorted(set(unmapped_by_profile.keys()) | {s.split(".")[0] for s in strict_failures}),
                "observed_evidence": "; ".join(heading_evidence),
                "root_cause": f4_root,
                "recommended_fix": f4_fix,
            }
        )

    # 5. Missing phone number
    phone_dropped_profs = [
        pid
        for pid, pinfo in profiles.items()
        if (pinfo.get("field_statuses") or {}).get("phone", {}).get("status") == "Dropped"
    ]
    if (not is_custom_pdf and ground_truth.phone is None) or phone_dropped_profs:
        f5_evidence = (
            f"{len(phone_dropped_profs)}/{len(profiles)} ATS profilinde 'phone' alanı Dropped "
            "(incelenen PDF iletişim bloğundan telefon numarası çıkarılamadı)."
            if is_custom_pdf
            else (
                f"Kaynak JSON'da phone={ground_truth.phone!r}; "
                f"{len(phone_dropped_profs)}/{len(profiles)} ATS profilinde 'phone' alanı Dropped."
            )
        )
        f5_root = (
            "İncelenen PDF iletişim bloğunda telefon numarası bulunmuyor veya ATS ayrıştırıcıları tarafından tanınan biçimde çıkarılamıyor."
            if is_custom_pdf
            else (
                "data/cvData.json ve data/tr/cvData.json dosyalarındaki personalInfo / socialLinks yapısında "
                "telefon numarası alanı tanımlı değil."
            )
        )
        findings.append(
            {
                "id": "missing_phone_number",
                "priority": "P2",
                "title": "CV İletişim Bloğunda Telefon Numarası Bulunmuyor",
                "affected_engines": [],
                "affected_profiles": phone_dropped_profs,
                "observed_evidence": f5_evidence,
                "root_cause": f5_root,
                "recommended_fix": (
                    "Başvurularda iletişim alanı zorunlu tutuluyorsa CV şablonuna telefon alanı ekleyin "
                    "(veya portal formunda manuel tamamlanacağını göz önünde bulundurun)."
                ),
            }
        )

    # 6. Downstream Boolean exact-match friction, knockout gaps & market skill gaps
    downstream_finding = _build_downstream_finding(profiles=profiles, all_jds=all_jds)
    if downstream_finding is not None:
        findings.append(downstream_finding)

    # 7. PDF structural / font CMap / decomposed Turkish 'i\u0307' diagnostics
    decomposed_engines = [
        pid
        for pid, pinfo in profiles.items()
        if any("i\\u0307" in a or "combining dot" in a.lower() for a in pinfo.get("anomalies") or [])
    ]
    if pdf_structure.get("status") == "OK":
        has_id_h = bool(pdf_structure.get("has_identity_h"))
        custom_meta = pdf_structure.get("custom_metadata")
        img_cnt = pdf_structure.get("image_count")
        tagged = pdf_structure.get("tagged")
        if has_id_h or custom_meta is False or not tagged or decomposed_engines or (img_cnt or 0) > 0:
            producer_name = _resolve_pdf_producer(pdf_structure)
            root_clauses: list[str] = []
            if tagged:
                root_clauses.append(f"{producer_name} /StructTreeRoot ağacını oluşturuyor")
            else:
                root_clauses.append(f"{producer_name} /StructTreeRoot (Tagged PDF) ağacı oluşturmamış")
            if has_id_h:
                root_clauses.append("alt kümeli Identity-H fontlar kullanıyor")
            if custom_meta is False:
                root_clauses.append("özel XMP/Custom Metadata alanları üretmiyor")
            if decomposed_engines:
                root_clauses.append(
                    f"ayrışık Unicode 'i\\u0307' karakterleri gözlendi ({', '.join(decomposed_engines)})"
                )
            if (img_cnt or 0) > 0:
                root_clauses.append(f"PDF içinde {img_cnt} adet gömülü görsel bulunuyor")
            if len(root_clauses) == 1:
                root_cause_f7 = root_clauses[0] + "."
            else:
                root_cause_f7 = ", ".join(root_clauses[:-1]) + " ve " + root_clauses[-1] + "."
            findings.append(
                {
                    "id": "pdf_structure_and_font_encoding",
                    "priority": "P2",
                    "title": "PDF Yapısal Etiketler, Identity-H Font Alt Kümesi ve Gömülü Meta Durumu",
                    "affected_engines": ["pdf_structure"],
                    "affected_profiles": decomposed_engines,
                    "observed_evidence": (
                        f"Tagged={tagged}, /StructTreeRoot={pdf_structure.get('has_struct_tree_root')} "
                        f"({pdf_structure.get('struct_node_count')} düğüm), /Lang={pdf_structure.get('doc_lang')!r}, "
                        f"Identity-H={has_id_h} (font sayısı={pdf_structure.get('font_count')}, "
                        f"all_fonts_unicode={pdf_structure.get('all_fonts_unicode')}), "
                        f"image_count={img_cnt}, Custom Metadata={custom_meta}, "
                        f"ayrışık 'i\\u0307' görülen profil={decomposed_engines or 'yok'}"
                    ),
                    "root_cause": root_cause_f7,
                    "recommended_fix": (
                        "Mevcut PDF tamamen metin tabanlı (is_scanned_like=False) ve ToUnicode CMap geçerli; "
                        "ancak profil fotoğrafı eklenecekse image_count artacağından yalnızca metin akışını bozmayan "
                        "yerleşim korunmalıdır."
                        if not pdf_structure.get("is_scanned_like") and pdf_structure.get("all_fonts_unicode")
                        else "Metin çıkarımı ve ToUnicode CMap eşlemesini koruyacak biçimde PDF font ve etiket yapısını doğrulayın."
                    ),
                }
            )

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    findings.sort(key=lambda item: priority_order.get(str(item.get("priority")), 99))
    return findings


def build_simulation_report(
    lang: str,
    pdf_path: Path | str,
    blog_root: Path | str,
    ground_truth: GroundTruthCV,
    extractions: dict[str, ExtractionResult],
    integrity_reports: dict[str, IntegrityReport],
    profile_results: dict[str, ParsedProfileResult],
    jd_results: list[dict[str, Any]],
    semantic_config: dict[str, Any] | None = None,
    generated_at: str | None = None,
    is_custom_pdf: bool | None = None,
) -> dict[str, Any]:
    """Assemble the complete, strictly truthful JSON diagnostic payload for one CV language."""
    resolved_lang = lang.strip().lower()
    if is_custom_pdf is None:
        default_rel = {
            "en": Path("docs") / "Nazmi-Yucel-Can_CV_EN.pdf",
            "tr": Path("docs") / "tr" / "Nazmi-Yucel-Can_CV_TR.pdf",
        }.get(resolved_lang)
        if default_rel is not None:
            try:
                resolved_is_custom_pdf = (
                    Path(pdf_path).resolve() != (Path(blog_root) / default_rel).resolve()
                )
            except OSError:
                resolved_is_custom_pdf = True
        else:
            resolved_is_custom_pdf = True
    else:
        resolved_is_custom_pdf = bool(is_custom_pdf)

    pdf_structure = _serialize_pdf_structure(extractions, ground_truth)
    serialized_extractors = _serialize_extractors(extractions, integrity_reports)
    serialized_profiles = _serialize_profiles(profile_results)
    serialized_jds = _serialize_jd_results(jd_results)

    builtin_jds = [j for j in serialized_jds if not j.get("is_custom")]
    custom_jds = [j for j in serialized_jds if j.get("is_custom")]

    findings = _derive_findings(
        lang=resolved_lang,
        ground_truth=ground_truth,
        pdf_structure=pdf_structure,
        extractors=serialized_extractors,
        profiles=serialized_profiles,
        all_jds=serialized_jds,
        is_custom_pdf=resolved_is_custom_pdf,
    )

    return {
        "schema_version": "1.0",
        "lang": resolved_lang,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
        "pdf_path": str(pdf_path),
        "is_custom_pdf": resolved_is_custom_pdf,
        "blog_root": str(blog_root),
        "semantic_config": _json_safe(
            semantic_config
            or {
                "enabled": False,
                "model": None,
                "reason": "Not specified",
            }
        ),
        "ground_truth_summary": {
            "full_name": ground_truth.full_name,
            "title": ground_truth.title,
            "location": ground_truth.location,
            "email": ground_truth.email,
            "phone": ground_truth.phone,
            "expected_headings": _json_safe(ground_truth.expected_headings),
            "expected_url_count": len(ground_truth.expected_link_records),
            "expected_urls": list(ground_truth.expected_urls),
            "canonical_token_count": len(ground_truth.canonical_tokens),
            "skill_count": len(ground_truth.skill_tokens),
            "experience_count": len(ground_truth.experiences),
            "project_count": len(ground_truth.projects),
            "publication_count": len(ground_truth.publications),
            "education_count": len(ground_truth.education),
        },
        "pdf_structure": pdf_structure,
        "extractors": serialized_extractors,
        "profiles": serialized_profiles,
        "jd_matches": builtin_jds,
        "custom_jd_matches": custom_jds,
        "findings": findings,
    }


def _render_structure_section(report: dict[str, Any]) -> list[str]:
    lines: list[str] = ["## 1. PDF Yapısal Sağlık", ""]
    ps = report.get("pdf_structure") or {}
    status = ps.get("status", "MISSING")
    if status != "OK":
        lines.append(
            f"- **Durum:** `{status}` — Hata/Neden: `{_md_prose(ps.get('error') or 'Bilinmiyor')}`"
        )
        lines.append("")
        return lines

    pdfinfo = ps.get("pdfinfo") or {}
    lines.append("| Özellik | Gözlenen Değer |")
    lines.append("|---|---|")
    lines.append(f"| Sayfa Sayısı | {_md_cell(ps.get('page_count'))} |")
    lines.append(
        f"| `/StructTreeRoot` (Tagged PDF) | `{'Evet' if ps.get('tagged') else 'Hayır'}` "
        f"(düğüm: {_md_cell(ps.get('struct_node_count'))}, `/Marked`: `{_md_cell(ps.get('marked'))}`, "
        f"`/Lang`: `{_md_cell(ps.get('doc_lang'))}`) |"
    )
    lines.append(
        f"| `pdfinfo` Üretici / Boyut | {_md_cell(pdfinfo.get('Producer') or '—')} / "
        f"{_md_cell(pdfinfo.get('Page size') or '—')} / Tagged=`{_md_cell(pdfinfo.get('Tagged') or '—')}` |"
    )
    lines.append(
        f"| Meta Veri (`XMP` / `Custom`) | has_xmp=`{_md_cell(ps.get('has_xmp'))}`, "
        f"Custom Metadata=`{_md_cell(ps.get('custom_metadata'))}`, "
        f"Metadata Stream=`{_md_cell(ps.get('metadata_stream'))}` |"
    )
    lines.append(
        f"| Görüntü / Metin Oranı | `image_count={_md_cell(ps.get('image_count'))}`, "
        f"`chars={_md_cell(ps.get('text_char_count'))}`, "
        f"`ratio={_md_cell(ps.get('image_to_text_ratio'))}`, "
        f"`is_scanned_like={_md_cell(ps.get('is_scanned_like'))}` |"
    )
    lines.append(
        f"| Fontlar (`pdffonts`) | Sayı: `{_md_cell(ps.get('font_count'))}`, "
        f"Kodlama: `{_md_cell(', '.join(ps.get('encodings') or []))}`, "
        f"`emb={_md_cell(ps.get('all_fonts_embedded'))}`, "
        f"`sub={_md_cell(ps.get('all_fonts_subset'))}`, "
        f"`uni={_md_cell(ps.get('all_fonts_unicode'))}` |"
    )
    lines.append(
        f"| PDF Link URI'leri (`/Annot`) | Bulunan: `{_md_cell(ps.get('annot_link_count'))}` / "
        f"Beklenen (Ground Truth): `{_md_cell(ps.get('expected_link_count'))}` |"
    )
    lines.append("")

    pdffonts = ps.get("pdffonts") or []
    if pdffonts:
        lines.append("**Gömülü Font Dökümü (`pdffonts`):**")
        lines.append("")
        lines.append("| Font Adı | Tip | Encoding | Gömülü | Alt Küme | ToUnicode |")
        lines.append("|---|---|---|---|---|---|")
        for f in pdffonts:
            lines.append(
                f"| `{_md_cell(f.get('name'))}` | {_md_cell(f.get('type'))} | "
                f"`{_md_cell(f.get('encoding'))}` | `{_md_cell(f.get('emb'))}` | "
                f"`{_md_cell(f.get('sub'))}` | `{_md_cell(f.get('uni'))}` |"
            )
        lines.append("")

    annot_links = ps.get("annot_links") or []
    if annot_links:
        lines.append("**PDF `/Annot` Nesnelerinden Çıkarılan Gerçek URI'ler:**")
        for lk in annot_links:
            lines.append(
                f"- Sayfa {lk.get('page', '?')}: `{lk.get('uri')}`"
                + (f" (etiket: `{lk.get('text')}`)" if lk.get("text") else "")
            )
    else:
        lines.append("- **PDF `/Annot` URI'si:** Hiçbir tıklanabilir URI annotasyonu bulunamadı.")
    lines.append("")
    return lines


def _render_extractors_section(report: dict[str, Any]) -> list[str]:
    lines: list[str] = ["## 2. Çıkarma Motorları Karşılaştırması", ""]
    extractors = report.get("extractors") or {}
    lines.append(
        "| Motor | Durum | Token Recall | Sıra Tersinmesi | Eksik Çapa | "
        "Sütun Birleşmesi | Footer Sızıntısı | Ligatür/UTF-8 | Gizli URL |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")

    skipped_notes: list[str] = []
    merge_notes: list[str] = []
    bleed_notes: list[str] = []
    missing_tok_notes: list[str] = []

    for eng, info in extractors.items():
        status = info.get("status", "UNKNOWN")
        if status != "OK":
            # Strictly render SKIPPED/ERROR without fabricating 0.0 / 0 values.
            lines.append(
                f"| `{_md_cell(eng)}` | `{_md_cell(status)}` | `{status}` | `{status}` | "
                f"`{status}` | `{status}` | `{status}` | `{status}` | `{status}` |"
            )
            skipped_notes.append(f"- `{eng}` (`{status}`): {_md_prose(info.get('error') or 'Çalıştırılmadı')}")
            continue

        recall = info.get("token_recall")
        recall_str = f"%{recall * 100:.2f} ({recall:.4f})" if isinstance(recall, (int, float)) else "—"
        inversions = info.get("reading_order_inversions")
        miss_anchors = info.get("missing_anchor_count")
        col_merges = info.get("horizontal_column_merge_count")
        bleeds = info.get("footer_bleed_count")
        corrupts = info.get("ligature_corruption_count")
        hidden_urls = info.get("hidden_link_url_count")

        lines.append(
            f"| `{_md_cell(eng)}` | `OK` | {recall_str} | {_md_cell(inversions)} | "
            f"{_md_cell(miss_anchors)} | {_md_cell(col_merges)} | {_md_cell(bleeds)} | "
            f"{_md_cell(corrupts)} | {_md_cell(hidden_urls)} |"
        )

        for mg in info.get("horizontal_column_merges") or []:
            merge_notes.append(
                f"- `{eng}` [{mg.get('section', '?')} / {mg.get('detection_method', '?')}]: "
                f"`{_md_prose(mg.get('raw_line'), max_len=110)}`"
            )
        for ev in info.get("footer_bleed_events") or []:
            bleed_notes.append(
                f"- `{eng}` [{ev.get('section', '?')}]: `{_md_prose(ev.get('footer_text'))}` "
                f"(`{_md_prose(ev.get('context_before'), max_len=45)}` → `{_md_prose(ev.get('context_after'), max_len=45)}`)"
            )
        missing_toks = info.get("missing_tokens") or []
        if missing_toks:
            preview = ", ".join(missing_toks[:12])
            suffix = f" (+{len(missing_toks) - 12} daha)" if len(missing_toks) > 12 else ""
            missing_tok_notes.append(f"- `{eng}` ({len(missing_toks)} eksik): `{_md_prose(preview + suffix)}`")

    lines.append("")

    if skipped_notes:
        lines.append("**Atlanan / Hatalı Motorlar:**")
        lines.extend(skipped_notes)
        lines.append("")
    if merge_notes:
        lines.append("**Tespit Edilen Yatay Sütun Birleşmeleri:**")
        lines.extend(merge_notes[:16])
        lines.append("")
    if bleed_notes:
        lines.append("**Tespit Edilen Altbilgi (Footer) Sızıntıları:**")
        lines.extend(bleed_notes[:16])
        lines.append("")
    if missing_tok_notes:
        lines.append("**Ground-Truth Token Kayıpları:**")
        lines.extend(missing_tok_notes)
        lines.append("")

    return lines


def _render_profiles_section(report: dict[str, Any]) -> list[str]:
    lines: list[str] = ["## 3. 4 ATS Sınıfı Yapılandırılmış Alan Kurtarma Matrisi", ""]
    profiles = report.get("profiles") or {}
    if not profiles:
        lines.append("Hiçbir ATS profil sonucu üretilmedi.")
        lines.append("")
        return lines

    prof_ids = list(profiles.keys())
    header_cols = ["Alan"] + [
        f"`{_md_cell(pid)}` ({_PROFILE_SHORT_NAMES.get(pid, pid)})" for pid in prof_ids
    ]
    lines.append("| " + " | ".join(header_cols) + " |")
    lines.append("|" + "|".join(["---"] * len(header_cols)) + "|")

    lines.append(
        "| Kullanılan Motor | "
        + " | ".join(f"`{_md_cell(profiles[pid].get('engine_used'))}`" for pid in prof_ids)
        + " |"
    )
    lines.append(
        "| Kurtarılan Metin (Karakter) | "
        + " | ".join(str(profiles[pid].get("recovered_text_chars", 0)) for pid in prof_ids)
        + " |"
    )

    seen_fields: set[str] = set()
    field_rows: list[tuple[str, str]] = list(_FIELD_DISPLAY_LABELS)
    for key, _ in field_rows:
        seen_fields.add(key)
    for pid in prof_ids:
        for key in (profiles[pid].get("field_statuses") or {}):
            if key not in seen_fields:
                seen_fields.add(key)
                field_rows.append((key, key))

    for field_key, field_label in field_rows:
        cells = [_md_cell(field_label)]
        for pid in prof_ids:
            st_entry = (profiles[pid].get("field_statuses") or {}).get(field_key)
            st = st_entry.get("status") if isinstance(st_entry, dict) else "—"
            cells.append(f"`{_md_cell(st)}`")
        lines.append("| " + " | ".join(cells) + " |")

    lines.append(
        "| Özet (Matched / Corrupted / Dropped / Misclassified) | "
        + " | ".join(
            "{M}/{C}/{D}/{X}".format(
                M=(profiles[pid].get("status_summary") or {}).get("Matched", 0),
                C=(profiles[pid].get("status_summary") or {}).get("Corrupted", 0),
                D=(profiles[pid].get("status_summary") or {}).get("Dropped", 0),
                X=(profiles[pid].get("status_summary") or {}).get("Misclassified", 0),
            )
            for pid in prof_ids
        )
        + " |"
    )
    lines.append("")

    for pid in prof_ids:
        pinfo = profiles[pid]
        fields = pinfo.get("fields") or {}
        anomalies = pinfo.get("anomalies") or []
        lines.append(f"### `{pid}` — {_md_prose(pinfo.get('label'))}")
        lines.append(
            f"- **Motor:** `{pinfo.get('engine_used')}` | **Deneyim Süresi:** "
            f"`{fields.get('experience_months', 0)} ay` | "
            f"**Çıkarılan Deneyim Sayısı:** `{len(fields.get('experiences') or [])}` | "
            f"**Eğitim Kaydı:** `{len(fields.get('education') or [])}`"
        )
        link_info = fields.get("links") or {}
        lines.append(
            f"- **Link Kurtarma:** `{len(link_info.get('annotation_uris') or [])}` `/Annot` URI, "
            f"`{len(link_info.get('plain_urls_or_handles') or [])}` düz metin/handle, "
            f"`{len(link_info.get('unlinked_labels') or [])}` etiketsiz pill"
        )
        if anomalies:
            lines.append("- **Tespit Edilen Anomaliler:**")
            for anom in anomalies[:10]:
                lines.append(f"  - {_md_prose(anom, max_len=200)}")
        lines.append("")

    return lines


def _format_bool_summary(bool_res: Any) -> str:
    if bool_res == "N/A":
        return "N/A"
    if not isinstance(bool_res, dict):
        return _md_cell(bool_res)
    tot = bool_res.get("total_queries", 0)
    ex = bool_res.get("exact_passed_count", 0)
    st = bool_res.get("stemmed_taxonomy_passed_count", 0)
    return f"{ex}/{tot} → {st}/{tot}"


def _format_knockout_summary(ko_res: Any) -> str:
    if ko_res == "N/A":
        return "N/A"
    if not isinstance(ko_res, dict):
        return _md_cell(ko_res)
    return str(ko_res.get("overall_status") or "—")


def _format_semantic_cell(pm: dict[str, Any]) -> str:
    st = pm.get("semantic_status")
    prob = pm.get("semantic_prob")
    if st == "OK" and isinstance(prob, (int, float)):
        return f"{prob:.4f}"
    return str(st or "SKIPPED")


def _format_ratio(ratio: Any) -> str:
    if isinstance(ratio, (int, float)) and not isinstance(ratio, bool):
        return f"%{float(ratio) * 100:.1f}"
    return "N/A"


def _render_single_jd_detail(jd: dict[str, Any], is_custom_section: bool = False) -> list[str]:
    lines: list[str] = []
    heading_prefix = "###"
    tag = " [Özel İlan]" if is_custom_section else ""
    lines.append(
        f"{heading_prefix} `{jd['jd_id']}` — {_md_prose(jd['title'])}{tag} "
        f"(Dil: `{jd['lang']}`, Havuz: `{jd.get('pool_size', 0)}` aday, "
        f"Şema: `{'Yapılandırılmış' if jd.get('is_structured') else 'Ham .txt (N/A)'}`)"
    )
    if jd.get("source_path"):
        lines.append(f"- **Kaynak Dosya:** `{jd['source_path']}`")

    profiles_map = jd.get("profiles") or {}
    prof_ids = list(profiles_map.keys())
    if not prof_ids:
        lines.append("- Profil eşleştirme sonucu bulunamadı.")
        lines.append("")
        return lines

    # Structured JD details: Boolean queries, Knockout breakdown, Criteria evidence matrix
    if jd.get("is_structured"):
        # Boolean queries breakdown across profiles
        lines.append("")
        lines.append("**Boolean Sorgu Analizi (Exact vs Stemmed+Taksonomi):**")
        first_pm = profiles_map[prof_ids[0]]
        first_bool = first_pm.get("boolean_results")
        if isinstance(first_bool, dict) and first_bool.get("per_query"):
            for q_idx, q_row in enumerate(first_bool["per_query"]):
                query_str = q_row.get("query", "")
                status_bits: list[str] = []
                for pid in prof_ids:
                    p_bool = profiles_map[pid].get("boolean_results")
                    if isinstance(p_bool, dict) and q_idx < len(p_bool.get("per_query") or []):
                        qr = p_bool["per_query"][q_idx]
                        ex_sym = "PASS" if qr.get("exact_passed") else f"FAIL({','.join(qr.get('exact_missing') or [])})"
                        st_sym = "PASS" if qr.get("stemmed_taxonomy_passed") else f"FAIL({','.join(qr.get('stemmed_taxonomy_missing') or [])})"
                        status_bits.append(f"{_PROFILE_SHORT_NAMES.get(pid, pid)}: exact={ex_sym} / tax={st_sym}")
                lines.append(f"- Sorgu: `{_md_prose(query_str)}` → " + " | ".join(status_bits))
        else:
            lines.append("- Tanımlı Boolean sorgu yok.")

        # Criteria summary ratios per profile
        summary_bits: list[str] = []
        for pid in prof_ids:
            csum = profiles_map[pid].get("criteria_summary")
            if isinstance(csum, dict):
                m_str = _format_ratio(csum.get("must_have_ratio"))
                o_str = _format_ratio(csum.get("overall_ratio"))
                summary_bits.append(
                    f"{_PROFILE_SHORT_NAMES.get(pid, pid)}: zorunlu={m_str} / genel={o_str}"
                )
        if summary_bits:
            lines.append("")
            lines.append("**Kriter Karşılama Oranları:** " + " | ".join(summary_bits))

        # Knockout breakdown across profiles
        lines.append("")
        lines.append("**Eleme (Knockout) Kural Sonuçları:**")
        for pid in prof_ids:
            ko = profiles_map[pid].get("knockout_results")
            if isinstance(ko, dict):
                checks = ko.get("checks") or {}
                chk_parts = [
                    f"{cname}={cval.get('status')}"
                    for cname, cval in checks.items()
                    if isinstance(cval, dict) and cval.get("status") != "N/A"
                ]
                lines.append(
                    f"- `{pid}`: **{ko.get('overall_status')}** ({', '.join(chk_parts) or 'kural yok'})"
                )

        # Criteria Evidence Matrix side-by-side across profiles
        ref_pid = "greenhouse_ashby_class" if "greenhouse_ashby_class" in profiles_map else prof_ids[0]
        ref_matrix = profiles_map[ref_pid].get("criteria_matrix")
        if isinstance(ref_matrix, list) and ref_matrix:
            lines.append("")
            lines.append("**Kriter Kanıt Matrisi (Yalnızca Bozulmuş PDF Metninden Birebir Kanıt):**")
            lines.append("")
            prof_headers = [_PROFILE_SHORT_NAMES.get(pid, pid) for pid in prof_ids]
            lines.append(
                "| Gereksinim | Seviye | "
                + " | ".join(prof_headers)
                + f" | Qwen3 Prob ({_PROFILE_SHORT_NAMES.get(ref_pid, ref_pid)}) | Birebir PDF Kanıtı |"
            )
            lines.append("|---|---|" + "|".join(["---"] * len(prof_ids)) + "|---|---|")
            for r_idx, ref_row in enumerate(ref_matrix):
                tier_label = "Zorunlu" if ref_row.get("tier") == "must_have" else "Tercih"
                prof_statuses: list[str] = []
                for pid in prof_ids:
                    mat = profiles_map[pid].get("criteria_matrix")
                    if isinstance(mat, list) and r_idx < len(mat):
                        prof_statuses.append(f"`{mat[r_idx].get('status', '—')}`")
                    else:
                        prof_statuses.append("—")
                rp = ref_row.get("rerank_prob")
                rp_str = f"{rp:.4f}" if isinstance(rp, (int, float)) else (
                    "SKIPPED" if profiles_map[ref_pid].get("semantic_status") != "OK" else "—"
                )
                ev_span = ref_row.get("evidence_span")
                ev_str = f"`{_md_cell(ev_span, max_len=110)}`" if ev_span else "—"
                lines.append(
                    f"| {_md_cell(ref_row.get('requirement'))} | {tier_label} | "
                    + " | ".join(prof_statuses)
                    + f" | {rp_str} | {ev_str} |"
                )
    else:
        lines.append("")
        lines.append(
            "- **Yapılandırılmış Alanlar:** `must_have / nice_to_have`, `boolean_results` = `N/A`, "
            "`knockout_results` = `N/A`, `criteria_matrix` = `N/A` (ham `.txt` ilan modu)."
        )
        for pid in prof_ids:
            tax = profiles_map[pid].get("taxonomy_hits") or {}
            lines.append(
                f"- `{pid}` Taksonomi Kapsamı: `%{float(tax.get('coverage') or 0.0) * 100:.1f}` "
                f"({len(tax.get('matched_concepts') or [])}/{len(tax.get('jd_concepts') or [])} kavram)"
            )

    lines.append("")
    return lines


def _render_jd_benchmark_section(report: dict[str, Any]) -> list[str]:
    lines: list[str] = ["## 4. Gerçek İlan Benchmark Sonuçları", ""]
    builtin_jds = report.get("jd_matches") or []
    custom_jds = report.get("custom_jd_matches") or []
    all_jds = list(builtin_jds) + list(custom_jds)

    if not all_jds:
        lines.append("Değerlendirilen iş ilanı bulunmuyor.")
        lines.append("")
        return lines

    lines.append(
        "> Tüm sıralamalar ve skorlar temiz JSON'dan değil, yalnızca ilgili ATS sınıfının PDF'ten kurtarabildiği "
        "metin (`recovered_text`) ve yapılandırılmış alanlar üzerinden hesaplanmıştır."
    )
    lines.append("")
    lines.append(
        "| İlan | ATS Profili | Motor | BM25 (Exact) | BM25 (Stemmed) | "
        "Boolean (Exact → Stem+Tax) | Knockout | TF-IDF | Qwen3-Reranker | Uyum Bandı |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|")

    for jd in all_jds:
        jd_label = f"`{jd['jd_id']}`" + (" (Özel)" if jd.get("is_custom") else "")
        for pid, pm in (jd.get("profiles") or {}).items():
            bm25 = pm.get("bm25") or {}
            ex_b = bm25.get("exact") or {}
            st_b = bm25.get("stemmed") or {}
            ex_rank = f"#{ex_b.get('rank', '?')}/{ex_b.get('total_pool', '?')} ({ex_b.get('candidate_score', 0):.2f})"
            st_rank = f"#{st_b.get('rank', '?')}/{st_b.get('total_pool', '?')} ({st_b.get('candidate_score', 0):.2f})"
            bool_str = _format_bool_summary(pm.get("boolean_results"))
            ko_str = _format_knockout_summary(pm.get("knockout_results"))
            tfidf = pm.get("tfidf_cosine")
            tfidf_str = f"{tfidf:.4f}" if isinstance(tfidf, (int, float)) else "—"
            sem_str = _format_semantic_cell(pm)
            band_str = _md_cell(pm.get("match_band") or "—")

            lines.append(
                f"| {jd_label} | `{_md_cell(pid)}` | `{_md_cell(pm.get('engine_used'))}` | "
                f"{ex_rank} | {st_rank} | {bool_str} | `{ko_str}` | {tfidf_str} | {sem_str} | {band_str} |"
            )

    lines.append("")
    for jd in builtin_jds:
        lines.extend(_render_single_jd_detail(jd, is_custom_section=False))

    if custom_jds:
        lines.append("## 4b. Özel İlan Değerlendirmesi (`--jd`)")
        lines.append("")
        for jd in custom_jds:
            lines.extend(_render_single_jd_detail(jd, is_custom_section=True))

    return lines


def _render_findings_section(report: dict[str, Any]) -> list[str]:
    lines: list[str] = ["## 5. Somut Kök Neden ve Öncelikli İyileştirme Bulguları", ""]
    findings = report.get("findings") or []
    if not findings:
        lines.append("Bu çalıştırmada kritik bir yapısal veya eşleştirme kırılması tespit edilmedi.")
        lines.append("")
        return lines

    for idx, finding in enumerate(findings, start=1):
        lines.append(
            f"### {idx}. [{finding.get('priority', 'P2')}] {_md_prose(finding.get('title'))}"
        )
        lines.append(f"- **Gözlenen Kanıt:** {_md_prose(finding.get('observed_evidence'))}")
        lines.append(f"- **Kök Neden:** {_md_prose(finding.get('root_cause'))}")
        lines.append(f"- **Önerilen Düzeltme:** {_md_prose(finding.get('recommended_fix'))}")
        lines.append("")

    return lines


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a structured simulation report dict into verifiable Turkish Markdown."""
    lang = str(report.get("lang") or "en").upper()
    sem_cfg = report.get("semantic_config") or {}
    sem_desc = (
        f"Aktif (`{sem_cfg.get('model')}`, cihaz=`{sem_cfg.get('device')}`)"
        if sem_cfg.get("enabled")
        else f"SKIPPED (`{sem_cfg.get('reason') or 'Devre dışı'}`)"
    )

    lines: list[str] = [
        f"# Gerçek Saha ATS Simülasyonu Teşhis Raporu ({lang})",
        "",
        f"- **PDF Dosyası:** `{report.get('pdf_path')}`",
        f"- **Blog Kök Dizini (Salt-Okunur):** `{report.get('blog_root')}`",
        f"- **Oluşturulma Zamanı (UTC):** `{report.get('generated_at')}`",
        f"- **Semantik Katman (`Qwen3-Reranker`):** {sem_desc}",
        "- **Metodoloji Notu:** Sahte 0–100 ATS puanı üretilmez; tüm sonuçlar gerçek PDF çıkarıcılarından "
        "elde edilen ham/bozulmuş metin ve alanlar üzerinden ölçülür.",
        "",
    ]

    lines.extend(_render_structure_section(report))
    lines.extend(_render_extractors_section(report))
    lines.extend(_render_profiles_section(report))
    lines.extend(_render_jd_benchmark_section(report))
    lines.extend(_render_findings_section(report))

    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "build_simulation_report",
    "render_markdown_report",
]
