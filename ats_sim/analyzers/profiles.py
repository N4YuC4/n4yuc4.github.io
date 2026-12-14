"""Four real-world ATS behavioral profiles and post-parse ground-truth evaluation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ats_sim.analyzers.field_parsers import (
    compute_experience_months,
    detect_footer_bleeds,
    detect_layout_column_merges,
    extract_contact_fields,
    extract_education,
    extract_experiences,
    extract_languages,
    extract_projects,
    extract_publications,
    extract_skills,
    prepare_engine_stream,
    segment_sections,
)
from ats_sim.analyzers.integrity import normalize_text, tokenize_words
from ats_sim.extractors.base import ExtractionResult
from ats_sim.ground_truth import GroundTruthCV

_URL_SCHEME_RE = re.compile(r"^(?:https?://|mailto:)", re.IGNORECASE)

_PROFILE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "profile_id": "workday_taleo_class",
        "label": "Workday / Taleo Class (Strict Linear & Schema-Driven; pdfbox_sorted / pdftotext_layout)",
        "engine_preference": (
            "pdfbox_sorted",
            "pdftotext_layout",
            "pdftotext_default",
            "tika_text",
            "pymupdf_blocks",
        ),
        "heading_mode": "strict_en",
        "strict_at_only": True,
        "allow_inline_languages": False,
        "use_skill_dictionary": False,
        "resolve_annotations": False,
    },
    {
        "profile_id": "tr_kariyer_hrpeak_class",
        "label": "Turkish Local ATS Class (Kariyer.net / HRPeak Style; pdftotext_default / pdfbox_sorted / pdfminer_default)",
        "engine_preference": (
            "pdftotext_default",
            "pdfbox_sorted",
            "pdfminer_default",
            "tika_text",
            "pymupdf_blocks",
        ),
        "heading_mode": "bilingual",
        "strict_at_only": False,
        "allow_inline_languages": True,
        "use_skill_dictionary": False,
        "resolve_annotations": False,
    },
    {
        "profile_id": "textkernel_lever_class",
        "label": "Textkernel / Lever Class (Taxonomy + Ordered Stream; tika_xml / pdftotext_default)",
        "engine_preference": (
            "tika_xml",
            "pdftotext_default",
            "pdfbox_raw",
            "pymupdf_blocks",
        ),
        "heading_mode": "bilingual",
        "strict_at_only": False,
        "allow_inline_languages": True,
        "use_skill_dictionary": True,
        "resolve_annotations": False,
    },
    {
        "profile_id": "greenhouse_ashby_class",
        "label": "Greenhouse / Ashby Class (Spatial Blocks + Link Annotations; pymupdf_blocks)",
        "engine_preference": (
            "pymupdf_blocks",
            "tika_xml",
            "pdftotext_default",
            "pdfbox_sorted",
        ),
        "heading_mode": "bilingual",
        "strict_at_only": False,
        "allow_inline_languages": True,
        "use_skill_dictionary": True,
        "resolve_annotations": True,
    },
)


@dataclass
class ParsedProfileResult:
    """Structured parse output and ground-truth comparison for one simulated ATS class."""

    profile_id: str
    label: str
    lang: str
    engine_used: str
    recovered_text: str
    sections: dict[str, list[str]] = field(default_factory=dict)
    fields: dict[str, Any] = field(default_factory=dict)
    field_statuses: dict[str, dict[str, Any]] = field(default_factory=dict)
    anomalies: list[str] = field(default_factory=list)


def _select_engine(
    extractions: dict[str, ExtractionResult],
    preference: tuple[str, ...],
) -> tuple[str | None, ExtractionResult | None]:
    """Select the first available ``OK`` ExtractionResult matching the profile preference."""
    for engine_key in preference:
        res = extractions.get(engine_key)
        if res is not None and res.status == "OK":
            return engine_key, res
    return None, None


def _strip_url_core(url: str) -> str:
    core = _URL_SCHEME_RE.sub("", url.strip().lower())
    if core.startswith("www."):
        core = core[4:]
    return core.rstrip("/")


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _collect_cross_check_anomalies(
    profile_id: str,
    engine_used: str,
    stream: dict[str, Any],
    extractions: dict[str, ExtractionResult],
    contact: dict[str, Any],
) -> list[str]:
    """Run profile-specific cross-checks purely over ExtractionResult streams (no GT access)."""
    anomalies: list[str] = []
    raw_lines = stream["raw_lines"]
    lines = stream["lines"]
    parsed_name = contact.get("name")

    if contact.get("phone") is None:
        anomalies.append("Missing phone number in extracted header contact block")

    for msg in detect_layout_column_merges(raw_lines):
        anomalies.append(f"{engine_used}: {msg}")

    for bleed in detect_footer_bleeds(lines, parsed_name):
        anomalies.append(
            f"Footer bleed in {engine_used}: {bleed['footer_text']!r} before {bleed['next_line']!r}"
        )

    if profile_id == "workday_taleo_class":
        layout_res = extractions.get("pdftotext_layout")
        if layout_res is not None and layout_res.status == "OK" and engine_used != "pdftotext_layout":
            layout_stream = prepare_engine_stream(layout_res, resolve_annotations=False)
            for msg in detect_layout_column_merges(layout_stream["raw_lines"]):
                anomalies.append(f"pdftotext_layout cross-check: {msg}")

    elif profile_id == "tr_kariyer_hrpeak_class":
        pdfbox_res = extractions.get("pdfbox_sorted")
        if pdfbox_res is not None and pdfbox_res.status == "OK" and engine_used != "pdfbox_sorted":
            pb_stream = prepare_engine_stream(pdfbox_res, resolve_annotations=False)
            for msg in detect_layout_column_merges(pb_stream["raw_lines"]):
                anomalies.append(f"pdfbox_sorted cross-check: {msg}")

        miner_res = extractions.get("pdfminer_default")
        if miner_res is not None and miner_res.status == "OK":
            miner_lines = miner_res.lines
            norm_miner = [normalize_text(ln, "tr") for ln in miner_lines]
            if "mesleki deneyim" in norm_miner:
                exp_idx = norm_miner.index("mesleki deneyim")
                for col_cat in ("temel alanlar", "araçlar & dağıtım"):
                    if col_cat in norm_miner and norm_miner.index(col_cat) > exp_idx:
                        anomalies.append(
                            f"pdfminer_default cross-check: 'MESLEKİ DENEYİM' reordered before {col_cat!r}"
                        )
            if "teknik profil" in norm_miner:
                tp_idx = norm_miner.index("teknik profil")
                for idx, ln in enumerate(norm_miner):
                    if "linkedin.com/" in ln and idx > tp_idx:
                        anomalies.append(
                            "pdfminer_default cross-check: 'TEKNİK PROFİL' reordered before header social links"
                        )
                        break

    elif profile_id == "textkernel_lever_class":
        poppler_res = extractions.get("pdftotext_default")
        if poppler_res is not None and poppler_res.status == "OK" and engine_used != "pdftotext_default":
            pop_stream = prepare_engine_stream(poppler_res, resolve_annotations=False)
            for bleed in detect_footer_bleeds(pop_stream["lines"], parsed_name):
                anomalies.append(
                    f"pdftotext_default cross-check footer bleed: {bleed['footer_text']!r} before {bleed['next_line']!r}"
                )

    elif profile_id == "greenhouse_ashby_class":
        unlinked = stream["link_info"]["unlinked_labels"]
        if unlinked:
            anomalies.append(
                "Missing PDF /Annot URI(s) for bracketed link pill(s): " + ", ".join(unlinked)
            )

    return anomalies


def _parse_with_profile(
    spec: dict[str, Any],
    extractions: dict[str, ExtractionResult],
    reference_date: date,
    eval_lang: str,
) -> dict[str, Any]:
    """Parse extracted text deterministically for one ATS profile without consulting GroundTruthCV."""
    profile_id = spec["profile_id"]
    engine_used, res = _select_engine(extractions, spec["engine_preference"])
    if res is None or engine_used is None:
        return {
            "engine_used": "NONE",
            "recovered_text": "",
            "sections": {},
            "fields": {
                "name": None,
                "title": None,
                "location": None,
                "email": None,
                "phone": None,
                "links": {
                    "plain_urls_or_handles": [],
                    "annotation_uris": [],
                    "unlinked_labels": [],
                    "resolved_links": [],
                },
                "summary": "",
                "skills": [],
                "skill_tokens": [],
                "skills_column_merged": False,
                "languages": [],
                "languages_from_inline": False,
                "experiences": [],
                "experience_months": 0,
                "projects": [],
                "publications": [],
                "education": [],
                "education_footer_interrupted": False,
                "experience_split_failed": False,
                "experience_footer_interrupted": False,
                "experience_polluted": False,
                "unmapped_headings": [],
            },
            "anomalies": [
                f"No OK extraction engine available among {spec['engine_preference']}"
            ],
        }

    stream = prepare_engine_stream(
        res,
        resolve_annotations=bool(spec["resolve_annotations"]),
    )
    lines = stream["lines"]

    seg = segment_sections(lines, mode=spec["heading_mode"])
    sections = seg["sections"]

    contact = extract_contact_fields(sections["header"])
    skills_res = extract_skills(
        sections["skills"],
        lines,
        use_dictionary=bool(spec["use_skill_dictionary"]),
        lang=eval_lang,
    )
    languages, lang_inline = extract_languages(
        sections["languages"],
        sections["skills"],
        allow_inline_from_skills=bool(spec["allow_inline_languages"]),
    )
    exp_res = extract_experiences(
        sections["experience"],
        reference_date=reference_date,
        strict_at_only=bool(spec["strict_at_only"]),
        parsed_name=contact.get("name"),
    )
    projects = extract_projects(sections["projects"])
    publications = extract_publications(
        sections["publications"],
        parsed_name=contact.get("name"),
    )
    edu_res = extract_education(
        sections["education"],
        parsed_name=contact.get("name"),
    )

    anomalies: list[str] = []
    anomalies.extend(stream["anomalies"])
    anomalies.extend(seg["warnings"])
    anomalies.extend(
        _collect_cross_check_anomalies(
            profile_id=profile_id,
            engine_used=engine_used,
            stream=stream,
            extractions=extractions,
            contact=contact,
        )
    )
    anomalies.extend(exp_res["anomalies"])
    anomalies.extend(edu_res["anomalies"])
    if skills_res["column_merged"]:
        anomalies.append(f"Skills section horizontally merged across columns in {engine_used}")

    # Annotate expected primary engine fallback if preferred primary was skipped/unavailable.
    preferred_primary = spec["engine_preference"][0]
    if engine_used != preferred_primary:
        pref_res = extractions.get(preferred_primary)
        pref_status = pref_res.status if pref_res is not None else "MISSING"
        anomalies.append(
            f"Primary engine {preferred_primary} ({pref_status}); fell back to {engine_used}"
        )

    fields: dict[str, Any] = {
        "name": contact["name"],
        "title": contact["title"],
        "location": contact["location"],
        "email": contact["email"],
        "phone": contact["phone"],
        "links": stream["link_info"],
        "summary": " ".join(sections["summary"]).strip(),
        "skills": skills_res["groups"],
        "skill_tokens": skills_res["skill_tokens"],
        "skills_column_merged": skills_res["column_merged"],
        "languages": languages,
        "languages_from_inline": lang_inline,
        "experiences": exp_res["experiences"],
        "experience_months": exp_res["experience_months"],
        "projects": projects,
        "publications": publications,
        "education": edu_res["education"],
        "education_footer_interrupted": edu_res["footer_interrupted"],
        "experience_split_failed": exp_res["split_failed"],
        "experience_footer_interrupted": exp_res["footer_interrupted"],
        "experience_polluted": exp_res["polluted_by_non_experience"],
        "unmapped_headings": seg["unmapped_headings"],
    }

    return {
        "engine_used": engine_used,
        "recovered_text": stream["recovered_text"],
        "sections": sections,
        "fields": fields,
        "anomalies": _dedupe_preserve(anomalies),
    }


def _status_entry(
    status: str,
    extracted: Any,
    expected: Any,
    reason: str,
) -> dict[str, Any]:
    return {
        "status": status,
        "extracted": extracted,
        "expected": expected,
        "reason": reason,
    }


def _has_unmapped_section(
    heading_key: str,
    parsed: dict[str, Any],
    gt: GroundTruthCV,
) -> bool:
    expected_heading = gt.expected_headings.get(heading_key, "")
    norm_exp_tr = normalize_text(expected_heading, "tr")
    norm_exp_en = normalize_text(expected_heading, "en")
    for h in parsed["fields"].get("unmapped_headings") or []:
        if normalize_text(h, "tr") == norm_exp_tr or normalize_text(h, "en") == norm_exp_en:
            return True
    unclassified_norm = normalize_text(" ".join(parsed["sections"].get("unclassified") or []), gt.lang)
    return bool(norm_exp_tr and norm_exp_tr in unclassified_norm)


def evaluate_against_ground_truth(
    parsed: dict[str, Any],
    gt: GroundTruthCV,
    reference_date: date = date(2026, 12, 14),
) -> dict[str, dict[str, Any]]:
    """Compare parsed ATS output strictly AFTER parsing against canonical GroundTruthCV."""
    fields = parsed["fields"]
    sections = parsed["sections"]
    lang = gt.lang
    statuses: dict[str, dict[str, Any]] = {}

    # 1. Identity & Contact
    ext_name = fields.get("name")
    if not ext_name:
        statuses["name"] = _status_entry("Dropped", None, gt.full_name, "Name not extracted")
    elif normalize_text(ext_name, lang) == normalize_text(gt.full_name, lang):
        statuses["name"] = _status_entry("Matched", ext_name, gt.full_name, "Exact match")
    else:
        statuses["name"] = _status_entry("Corrupted", ext_name, gt.full_name, "Partial or altered name")

    ext_title = fields.get("title")
    if not ext_title:
        statuses["title"] = _status_entry("Dropped", None, gt.title, "Title not extracted")
    elif normalize_text(gt.title, lang) in normalize_text(ext_title, lang):
        statuses["title"] = _status_entry("Matched", ext_title, gt.title, "Matched headline title")
    else:
        statuses["title"] = _status_entry("Corrupted", ext_title, gt.title, "Headline title mismatch")

    ext_loc = fields.get("location")
    if not ext_loc:
        statuses["location"] = _status_entry("Dropped", None, gt.location, "Location not extracted")
    elif normalize_text(gt.location, lang) in normalize_text(ext_loc, lang):
        statuses["location"] = _status_entry("Matched", ext_loc, gt.location, "Matched location")
    else:
        statuses["location"] = _status_entry("Corrupted", ext_loc, gt.location, "Location mismatch")

    ext_email = fields.get("email")
    if not ext_email:
        statuses["email"] = _status_entry("Dropped", None, gt.email, "Email not extracted")
    elif ext_email.strip().lower() == gt.email.strip().lower():
        statuses["email"] = _status_entry("Matched", ext_email, gt.email, "Exact email match")
    else:
        statuses["email"] = _status_entry("Corrupted", ext_email, gt.email, "Email mismatch")

    ext_phone = fields.get("phone")
    if gt.phone is None:
        if ext_phone is None:
            statuses["phone"] = _status_entry(
                "Dropped",
                None,
                None,
                "Phone number missing in source CV and not extracted",
            )
        else:
            statuses["phone"] = _status_entry(
                "Corrupted",
                ext_phone,
                None,
                "Spurious phone number extracted when source CV has none",
            )
    else:
        if ext_phone is None:
            statuses["phone"] = _status_entry("Dropped", None, gt.phone, "Phone dropped during extraction")
        elif re.sub(r"\D", "", ext_phone) == re.sub(r"\D", "", str(gt.phone)):
            statuses["phone"] = _status_entry("Matched", ext_phone, gt.phone, "Phone digits match")
        else:
            statuses["phone"] = _status_entry("Corrupted", ext_phone, gt.phone, "Phone digits differ")

    # 2. Links & Annotations
    link_info = fields.get("links") or {}
    plain_handles = {_strip_url_core(u) for u in link_info.get("plain_urls_or_handles") or []}
    if ext_email:
        plain_handles.add(_strip_url_core(ext_email))
    annot_cores = {_strip_url_core(u) for u in link_info.get("annotation_uris") or []}
    total_expected_links = len(gt.expected_link_records)
    annot_recovered = 0
    plain_visible = 0
    hidden_pills = 0
    for rec in gt.expected_link_records:
        core = _strip_url_core(rec["uri"])
        disp_core = _strip_url_core(rec["display"])
        if core in annot_cores or _strip_url_core(rec["uri"]) in {
            _strip_url_core(u) for u in link_info.get("plain_urls_or_handles") or [] if "://" in u or u.startswith("mailto:")
        }:
            annot_recovered += 1
        elif not rec["display"].startswith("[") and disp_core in plain_handles:
            plain_visible += 1
        else:
            hidden_pills += 1

    if annot_recovered == 0 and plain_visible == 0:
        statuses["links"] = _status_entry(
            "Dropped",
            link_info,
            gt.expected_urls,
            "No link handles or URI annotations recovered",
        )
    elif annot_recovered == total_expected_links:
        statuses["links"] = _status_entry(
            "Matched",
            link_info,
            gt.expected_urls,
            f"All {total_expected_links} expected link URIs recovered",
        )
    else:
        statuses["links"] = _status_entry(
            "Corrupted",
            link_info,
            gt.expected_urls,
            (
                f"Recovered {annot_recovered}/{total_expected_links} full URIs and "
                f"{plain_visible}/{total_expected_links} scheme-less handles; "
                f"{hidden_pills} target URL(s) hidden behind pill labels"
            ),
        )

    # 3. Summary
    summary_text = fields.get("summary") or ""
    if not summary_text:
        if _has_unmapped_section("summary", parsed, gt):
            statuses["summary"] = _status_entry(
                "Misclassified",
                None,
                gt.technical_profile,
                f"Heading {gt.expected_headings.get('summary')!r} unmapped by profile; summary placed in unclassified",
            )
        else:
            statuses["summary"] = _status_entry("Dropped", None, gt.technical_profile, "Summary section missing")
    else:
        exp_toks = set(tokenize_words(gt.technical_profile, lang))
        got_toks = set(tokenize_words(summary_text, lang))
        recall = len(exp_toks & got_toks) / len(exp_toks) if exp_toks else 1.0
        if recall >= 0.9:
            statuses["summary"] = _status_entry(
                "Matched",
                summary_text,
                gt.technical_profile,
                f"Summary mapped cleanly (token recall {recall:.2f})",
            )
        else:
            statuses["summary"] = _status_entry(
                "Corrupted",
                summary_text,
                gt.technical_profile,
                f"Summary truncated or altered (token recall {recall:.2f})",
            )

    # 4. Skills
    skills_section_text = " ".join(sections.get("skills") or [])
    if not skills_section_text:
        if _has_unmapped_section("skills", parsed, gt):
            statuses["skills"] = _status_entry(
                "Misclassified",
                [],
                gt.skill_tokens,
                f"Heading {gt.expected_headings.get('skills')!r} rejected by strict schema",
            )
        else:
            statuses["skills"] = _status_entry("Dropped", [], gt.skill_tokens, "Skills section missing")
    else:
        exp_skill_toks = set(tokenize_words(" ".join(gt.skill_tokens), lang))
        got_skill_toks = set(tokenize_words(skills_section_text, lang))
        recall = len(exp_skill_toks & got_skill_toks) / len(exp_skill_toks) if exp_skill_toks else 1.0
        parsed_cats = {
            normalize_text(str(g.get("category") or ""), lang)
            for g in (fields.get("skills") or [])
            if g.get("category")
        }
        expected_cats = {normalize_text(str(g.get("category") or ""), lang) for g in gt.skills if g.get("category")}
        if fields.get("skills_column_merged"):
            statuses["skills"] = _status_entry(
                "Corrupted",
                fields.get("skill_tokens"),
                gt.skill_tokens,
                "Multi-column flex grid merged horizontally across skill categories",
            )
        elif expected_cats - parsed_cats or recall < 0.9:
            statuses["skills"] = _status_entry(
                "Corrupted",
                fields.get("skill_tokens"),
                gt.skill_tokens,
                f"Missing categories or tokens in skills section (recall {recall:.2f})",
            )
        else:
            statuses["skills"] = _status_entry(
                "Matched",
                fields.get("skill_tokens"),
                gt.skill_tokens,
                f"All {len(expected_cats)} skill categories cleanly segmented",
            )

    # 5. Languages
    ext_langs = fields.get("languages") or []
    exp_lang_names = [normalize_text(str(item.get("language") or ""), lang) for item in gt.languages]
    got_lang_names = [normalize_text(str(item.get("language") or ""), lang) for item in ext_langs]
    if not gt.languages:
        statuses["languages"] = _status_entry("Matched", ext_langs, [], "No languages expected")
    elif all(name in got_lang_names for name in exp_lang_names):
        statuses["languages"] = _status_entry(
            "Matched",
            ext_langs,
            gt.languages,
            "Parsed all expected languages and levels",
        )
    else:
        skills_or_unclass = normalize_text(
            " ".join((sections.get("skills") or []) + (sections.get("unclassified") or [])),
            lang,
        )
        if any(name and name in skills_or_unclass for name in exp_lang_names):
            statuses["languages"] = _status_entry(
                "Misclassified",
                ext_langs,
                gt.languages,
                "Inline language line buried in SKILLS or unclassified without standalone LANGUAGES heading",
            )
        elif got_lang_names:
            statuses["languages"] = _status_entry("Corrupted", ext_langs, gt.languages, "Partial language match")
        else:
            statuses["languages"] = _status_entry("Dropped", [], gt.languages, "Languages not extracted")

    # 6. Experience & Experience Months
    ext_exps = fields.get("experiences") or []
    expected_months = compute_experience_months(gt.experiences, reference_date)
    ext_months = int(fields.get("experience_months") or 0)

    if not gt.experiences:
        statuses["experience"] = _status_entry("Matched", ext_exps, [], "No experience expected")
    elif not ext_exps:
        if _has_unmapped_section("experience", parsed, gt):
            statuses["experience"] = _status_entry(
                "Misclassified",
                [],
                gt.experiences,
                f"Heading {gt.expected_headings.get('experience')!r} rejected by strict schema",
            )
        else:
            statuses["experience"] = _status_entry("Dropped", [], gt.experiences, "Experience section missing")
    else:
        all_matched = len(ext_exps) >= len(gt.experiences)
        for idx, exp_gt in enumerate(gt.experiences):
            if idx >= len(ext_exps):
                all_matched = False
                break
            got = ext_exps[idx]
            gt_comp = normalize_text(str(exp_gt.get("company") or ""), lang)
            gt_title = normalize_text(str(exp_gt.get("title") or ""), lang)
            got_comp = normalize_text(str(got.get("company") or ""), lang)
            got_title = normalize_text(str(got.get("title") or ""), lang)
            if gt_comp != got_comp or gt_title != got_title or not got.get("start_date"):
                all_matched = False
                break
        if (
            all_matched
            and not fields.get("experience_split_failed")
            and not fields.get("experience_footer_interrupted")
            and not fields.get("experience_polluted")
        ):
            statuses["experience"] = _status_entry(
                "Matched",
                ext_exps,
                gt.experiences,
                f"Parsed {len(ext_exps)} experience entry/entries with title, company, and dates",
            )
        else:
            statuses["experience"] = _status_entry(
                "Corrupted",
                ext_exps,
                gt.experiences,
                "Experience split failed, dates missing, or non-experience/footer content interleaved",
            )

    if expected_months == 0 and ext_months == 0:
        statuses["experience_months"] = _status_entry("Matched", 0, 0, "Zero months expected")
    elif ext_months == expected_months:
        statuses["experience_months"] = _status_entry(
            "Matched",
            ext_months,
            expected_months,
            f"Computed {ext_months} months relative to {reference_date.isoformat()}",
        )
    elif ext_months == 0:
        statuses["experience_months"] = _status_entry(
            "Dropped",
            0,
            expected_months,
            "Failed to recover dated experience duration",
        )
    else:
        statuses["experience_months"] = _status_entry(
            "Corrupted",
            ext_months,
            expected_months,
            f"Extracted {ext_months} months vs expected {expected_months} months",
        )

    # 7. Projects
    ext_projects = fields.get("projects") or []
    if not gt.projects:
        statuses["projects"] = _status_entry("Matched", ext_projects, [], "No projects expected")
    elif not ext_projects:
        if _has_unmapped_section("projects", parsed, gt):
            statuses["projects"] = _status_entry(
                "Misclassified",
                [],
                [p.get("title") for p in gt.projects],
                f"Heading {gt.expected_headings.get('projects')!r} rejected by strict schema",
            )
        else:
            statuses["projects"] = _status_entry(
                "Dropped",
                [],
                [p.get("title") for p in gt.projects],
                "Projects section missing",
            )
    else:
        exp_titles = [normalize_text(str(p.get("title") or ""), lang) for p in gt.projects]
        got_titles = [normalize_text(str(p.get("title") or ""), lang) for p in ext_projects]
        matched_cnt = sum(1 for t in exp_titles if any(t and t in g for g in got_titles))
        if matched_cnt == len(exp_titles):
            statuses["projects"] = _status_entry(
                "Matched",
                ext_projects,
                [p.get("title") for p in gt.projects],
                f"All {matched_cnt} projects cleanly parsed",
            )
        elif matched_cnt > 0:
            statuses["projects"] = _status_entry(
                "Corrupted",
                ext_projects,
                [p.get("title") for p in gt.projects],
                f"Only {matched_cnt}/{len(exp_titles)} project titles matched",
            )
        else:
            statuses["projects"] = _status_entry(
                "Misclassified",
                ext_projects,
                [p.get("title") for p in gt.projects],
                "Extracted projects did not match expected titles",
            )

    # 8. Publications
    ext_pubs = fields.get("publications") or []
    if not gt.publications:
        statuses["publications"] = _status_entry("Matched", ext_pubs, [], "No publications expected")
    elif not ext_pubs:
        if _has_unmapped_section("publications", parsed, gt):
            statuses["publications"] = _status_entry(
                "Misclassified",
                [],
                [p.get("title") for p in gt.publications],
                f"Heading {gt.expected_headings.get('publications')!r} rejected by strict schema",
            )
        else:
            statuses["publications"] = _status_entry(
                "Dropped",
                [],
                [p.get("title") for p in gt.publications],
                "Publications section missing",
            )
    else:
        exp_pub_titles = [normalize_text(str(p.get("title") or ""), lang) for p in gt.publications]
        got_pub_titles = [normalize_text(str(p.get("title") or ""), lang) for p in ext_pubs]
        matched_cnt = sum(1 for t in exp_pub_titles if any(t and t in g for g in got_pub_titles))
        if matched_cnt == len(exp_pub_titles):
            statuses["publications"] = _status_entry(
                "Matched",
                ext_pubs,
                [p.get("title") for p in gt.publications],
                f"All {matched_cnt} publication(s) matched",
            )
        elif matched_cnt > 0:
            statuses["publications"] = _status_entry(
                "Corrupted",
                ext_pubs,
                [p.get("title") for p in gt.publications],
                f"Only {matched_cnt}/{len(exp_pub_titles)} publication(s) matched",
            )
        else:
            statuses["publications"] = _status_entry(
                "Misclassified",
                ext_pubs,
                [p.get("title") for p in gt.publications],
                "Extracted publications did not match expected titles",
            )

    # 9. Education
    valid_gt_edu = [e for e in gt.education if e.get("degree") and e.get("institution")]
    ext_edu = fields.get("education") or []
    if not valid_gt_edu:
        statuses["education"] = _status_entry("Matched", ext_edu, [], "No education expected")
    elif not ext_edu:
        if _has_unmapped_section("education", parsed, gt):
            statuses["education"] = _status_entry(
                "Misclassified",
                [],
                valid_gt_edu,
                f"Heading {gt.expected_headings.get('education')!r} rejected by strict schema",
            )
        else:
            statuses["education"] = _status_entry("Dropped", [], valid_gt_edu, "Education section missing")
    else:
        gt_first = valid_gt_edu[0]
        got_first = ext_edu[0]
        inst_ok = normalize_text(str(gt_first.get("institution") or ""), lang) in normalize_text(
            str(got_first.get("institution") or ""),
            lang,
        )
        gpa_expected = str(gt_first.get("gpa") or "").strip()
        gpa_ok = (not gpa_expected) or (str(got_first.get("gpa") or "").strip() == gpa_expected)
        dates_ok = bool(got_first.get("start_year") and got_first.get("end_year"))
        if fields.get("education_footer_interrupted"):
            statuses["education"] = _status_entry(
                "Corrupted",
                ext_edu,
                valid_gt_edu,
                "Running footer interleaved between institution/GPA and date range",
            )
        elif inst_ok and gpa_ok and dates_ok:
            statuses["education"] = _status_entry(
                "Matched",
                ext_edu,
                valid_gt_edu,
                "Institution, degree, GPA/GNO, and date range cleanly matched",
            )
        else:
            statuses["education"] = _status_entry(
                "Corrupted",
                ext_edu,
                valid_gt_edu,
                "Partial education fields recovered (missing institution, GPA, or dates)",
            )

    return statuses


def run_ats_profiles(
    gt: GroundTruthCV,
    extractions: dict[str, ExtractionResult],
    reference_date: date = date(2026, 12, 14),
) -> dict[str, ParsedProfileResult]:
    """Run all 4 real-world ATS behavioral profiles strictly over extracted PDF outputs."""
    results: dict[str, ParsedProfileResult] = {}
    for spec in _PROFILE_SPECS:
        parsed = _parse_with_profile(
            spec=spec,
            extractions=extractions,
            reference_date=reference_date,
            eval_lang=gt.lang,
        )
        statuses = evaluate_against_ground_truth(
            parsed=parsed,
            gt=gt,
            reference_date=reference_date,
        )
        results[spec["profile_id"]] = ParsedProfileResult(
            profile_id=spec["profile_id"],
            label=spec["label"],
            lang=gt.lang,
            engine_used=parsed["engine_used"],
            recovered_text=parsed["recovered_text"],
            sections=parsed["sections"],
            fields=parsed["fields"],
            field_statuses=statuses,
            anomalies=parsed["anomalies"],
        )
    return results
