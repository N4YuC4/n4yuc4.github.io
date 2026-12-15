"""Deterministic, ground-truth-free field parsers for simulated ATS profiles."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

from bs4 import BeautifulSoup

from ats_sim.analyzers.integrity import (
    detect_ligature_and_encoding_corruptions,
    normalize_text,
)
from ats_sim.extractors.base import ExtractionResult, split_lines

_MONTH_ALIASES: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "oca": 1,
    "ocak": 1,
    "feb": 2,
    "february": 2,
    "şub": 2,
    "şubat": 2,
    "mar": 3,
    "march": 3,
    "mart": 3,
    "apr": 4,
    "april": 4,
    "nis": 4,
    "nisan": 4,
    "may": 5,
    "mayıs": 5,
    "jun": 6,
    "june": 6,
    "haz": 6,
    "haziran": 6,
    "jul": 7,
    "july": 7,
    "tem": 7,
    "temmuz": 7,
    "aug": 8,
    "august": 8,
    "ağu": 8,
    "ağustos": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "eyl": 9,
    "eylül": 9,
    "oct": 10,
    "october": 10,
    "eki": 10,
    "ekim": 10,
    "nov": 11,
    "november": 11,
    "kas": 11,
    "kasım": 11,
    "dec": 12,
    "december": 12,
    "ara": 12,
    "aralık": 12,
}

_PRESENT_TOKENS: frozenset[str] = frozenset(
    {"present", "current", "ongoing", "now", "halen", "devam ediyor", "günümüz"}
)

_MONTH_NAME_ALT = "|".join(
    sorted((re.escape(k) for k in _MONTH_ALIASES), key=len, reverse=True)
)
_SINGLE_DATE_PART = rf"(?:\d{{1,2}}/\d{{4}}|(?:{_MONTH_NAME_ALT})\s+(?:19|20)\d{{2}}|(?:19|20)\d{{2}})"
_END_DATE_PART = rf"(?:{_SINGLE_DATE_PART}|present|current|ongoing|now|halen|devam\s+ediyor|günümüz)"
_DATE_RANGE_EXTRACT_RE = re.compile(
    rf"(?P<start>{_SINGLE_DATE_PART})\s*[–—-]\s*(?P<end>{_END_DATE_PART})",
    re.IGNORECASE,
)
_STANDALONE_DATE_RANGE_RE = re.compile(
    rf"^(?P<start>{_SINGLE_DATE_PART})\s*[–—-]\s*(?P<end>{_END_DATE_PART})$",
    re.IGNORECASE,
)
_MM_YYYY_RE = re.compile(r"^(\d{1,2})/(\d{4})$")
_MONTH_YEAR_RE = re.compile(rf"^({_MONTH_NAME_ALT})\s+((?:19|20)\d{{2}})$", re.IGNORECASE)
_YEAR_ONLY_RE = re.compile(r"^((?:19|20)\d{2})$")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL_SCHEME_OR_HANDLE_RE = re.compile(
    r"(?:https?://\S+|mailto:\S+|(?:www\.)?(?:linkedin\.com|github\.com|kaggle\.com|orcid\.org)/[^\s,;]+|[A-Za-z0-9-]+\.github\.io(?:/[^\s,;]*)?)",
    re.IGNORECASE,
)
_PHONE_CANDIDATE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}|\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4})(?!\d)"
)
_ORCID_ID_RE = re.compile(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b", re.IGNORECASE)

_BRACKET_LABEL_RE = re.compile(r"\[([^\]]+)\]")
_PAGE_COUNTER_RE = re.compile(r"^(?:page|sayfa)\s+\d+\s*/\s*\d+$", re.IGNORECASE)
_FOOTER_CV_RE = re.compile(
    r"^.+?\s+[–—-]\s+cv(?:\s+(?:page|sayfa)\s+\d+\s*/\s*\d+)?$",
    re.IGNORECASE,
)
_RIGHT_META_RE = re.compile(
    rf"^(?:(?:{_SINGLE_DATE_PART})\s*[–—-]\s*(?:{_END_DATE_PART})|(?:page|sayfa)\s+\d+\s*/\s*\d+|(?:\[[^\]]+\]\s*)+|\(?(?:gpa|gno)\s*:?\s*\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)?\)?)$",
    re.IGNORECASE,
)
_MULTI_SPACE_SPLIT_RE = re.compile(r" {4,}")
_GPA_RE = re.compile(
    r"\b(?:GPA|GNO)\s*:\s*([0-9]+(?:[.,][0-9]+)?(?:\s*/\s*[0-9]+(?:[.,][0-9]+)?)?)",
    re.IGNORECASE,
)
_INLINE_LANG_PREFIX_RE = re.compile(
    r"^(?:languages|dil\s+bilgisi)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_LANG_PAIR_RE = re.compile(r"([^,()]+?)\s*\(([^)]+)\)")

_STRICT_WORKDAY_HEADINGS: dict[str, str] = {
    "summary": "summary",
    "experience": "experience",
    "education": "education",
    "skills": "skills",
    "languages": "languages",
    "references": "references",
}

_BILINGUAL_HEADINGS: dict[str, str] = {
    "technical profile": "summary",
    "summary": "summary",
    "professional summary": "summary",
    "profile": "summary",
    "career profile": "summary",
    "teknik profil": "summary",
    "özet": "summary",
    "profesyonel özet": "summary",
    "profil": "summary",
    "hakkımda": "summary",
    "skills": "skills",
    "technical skills": "skills",
    "core competencies": "skills",
    "yetenekler": "skills",
    "beceriler": "skills",
    "teknik beceriler": "skills",
    "yetkinlikler": "skills",
    "languages": "languages",
    "dil bilgisi": "languages",
    "diller": "languages",
    "yabancı diller": "languages",
    "experience": "experience",
    "work experience": "experience",
    "professional experience": "experience",
    "employment history": "experience",
    "mesleki deneyim": "experience",
    "iş deneyimi": "experience",
    "deneyim": "experience",
    "kariyer geçmişi": "experience",
    "projects": "projects",
    "selected projects": "projects",
    "projeler": "projects",
    "publications": "publications",
    "academic publications": "publications",
    "yayınlar": "publications",
    "makaleler": "publications",
    "akademik yayınlar": "publications",
    "education": "education",
    "education background": "education",
    "eğitim bilgileri": "education",
    "eğitim": "education",
    "öğrenim bilgileri": "education",
    "references": "references",
    "referanslar": "references",
}

_KNOWN_SKILL_CATEGORIES: tuple[str, ...] = (
    "Programming Languages",
    "ML & AI Frameworks",
    "Core Domains",
    "Tools & Deployment",
    "Programlama Dilleri",
    "ML & Yapay Zeka Kütüphaneleri",
    "Temel Alanlar",
    "Araçlar & Dağıtım",
)

# Deterministic ATS skill lexicon for Textkernel/Lever and Greenhouse/Ashby entity matching.
# Never reads GroundTruthCV; matches only skills actually present in extracted PDF text.
_ATS_SKILL_LEXICON: tuple[str, ...] = (
    "Python",
    "SQL",
    "Bash/Shell Scripting",
    "Bash",
    "C++",
    "TensorFlow",
    "PyTorch",
    "Keras",
    "Scikit-learn",
    "Hugging Face",
    "LoRA",
    "PEFT",
    "ONNX",
    "ONNX Runtime",
    "ORT Mobile",
    "llama-cpp-python",
    "llama.cpp",
    "Computer Vision",
    "OpenCV",
    "YOLOv8-seg",
    "YOLOv8",
    "NLP",
    "Natural Language Processing",
    "Transformers",
    "RAG",
    "Embeddings",
    "Model Optimization",
    "Quantization",
    "Pruning",
    "Edge AI",
    "Git/GitHub",
    "Git",
    "Linux",
    "REST API",
    "FastAPI",
    "Gradio",
    "Docling",
    "Docker",
    "SQLite",
    "PyQt5",
    "Flet",
    "Google Gemini API",
    "Gemini API",
    "TinyML",
    "Arduino",
    "BM25",
    "Kubernetes",
    "AWS",
    "GCP",
    "MLflow",
    "CI/CD",
    "TensorRT",
)


def parse_single_date(
    token: str,
    reference_date: date,
) -> tuple[int, int] | None:
    """Parse a single EN/TR date token into ``(year, month)``."""
    cleaned = token.strip()
    if not cleaned:
        return None

    norm_tr = normalize_text(cleaned, lang="tr")
    norm_en = normalize_text(cleaned, lang="en")
    if norm_tr in _PRESENT_TOKENS or norm_en in _PRESENT_TOKENS:
        return (reference_date.year, reference_date.month)

    mm_match = _MM_YYYY_RE.match(cleaned)
    if mm_match:
        month = int(mm_match.group(1))
        year = int(mm_match.group(2))
        if 1 <= month <= 12:
            return (year, month)
        return None

    my_match = _MONTH_YEAR_RE.match(norm_tr) or _MONTH_YEAR_RE.match(norm_en)
    if my_match:
        month_key = my_match.group(1).lower()
        year = int(my_match.group(2))
        month = _MONTH_ALIASES.get(month_key)
        if month is not None:
            return (year, month)

    y_match = _YEAR_ONLY_RE.match(cleaned)
    if y_match:
        return (int(y_match.group(1)), 1)

    return None


def parse_date_range_months(
    start_str: str,
    end_str: str,
    reference_date: date = date(2026, 12, 14),
) -> int | None:
    """Compute elapsed months between ``start_str`` and ``end_str`` relative to ``reference_date``."""
    start = parse_single_date(start_str, reference_date)
    end = parse_single_date(end_str, reference_date)
    if start is None or end is None:
        return None

    start_idx = start[0] * 12 + (start[1] - 1)
    end_idx = end[0] * 12 + (end[1] - 1)
    if end_idx < start_idx:
        return None
    return max(1, end_idx - start_idx)


def compute_experience_months(
    experiences: list[dict[str, Any]],
    reference_date: date = date(2026, 12, 14),
) -> int:
    """Compute unioned experience duration in months across parsed experience records."""
    intervals: list[tuple[int, int]] = []
    for exp in experiences:
        start_str = str(exp.get("start_date") or exp.get("startDate") or "").strip()
        end_str = str(exp.get("end_date") or exp.get("endDate") or "").strip()
        if not start_str or not end_str:
            continue
        start = parse_single_date(start_str, reference_date)
        end = parse_single_date(end_str, reference_date)
        if start is None or end is None:
            continue
        start_idx = start[0] * 12 + (start[1] - 1)
        end_idx = end[0] * 12 + (end[1] - 1)
        if end_idx < start_idx:
            continue
        if end_idx == start_idx:
            end_idx = start_idx + 1
        intervals.append((start_idx, end_idx))

    if not intervals:
        return 0

    intervals.sort()
    merged: list[tuple[int, int]] = [intervals[0]]
    for s_idx, e_idx in intervals[1:]:
        prev_s, prev_e = merged[-1]
        if s_idx <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e_idx))
        else:
            merged.append((s_idx, e_idx))
    return sum(e_idx - s_idx for s_idx, e_idx in merged)


def is_generic_footer_line(line: str, parsed_name: str | None = None) -> bool:
    """Detect generic running footer or page counter lines without consulting ground truth."""
    stripped = line.strip()
    if not stripped:
        return False
    if _PAGE_COUNTER_RE.match(stripped):
        return True
    if _FOOTER_CV_RE.match(stripped):
        return True
    if parsed_name:
        norm_line = normalize_text(stripped, lang="tr")
        norm_name = normalize_text(parsed_name, lang="tr")
        if norm_name and norm_line.startswith(norm_name) and "cv" in norm_line:
            return True
    return False


def _extract_tika_page_lines(res: ExtractionResult) -> tuple[list[str], list[str]]:
    """Extract ordered body lines from Tika XHTML `<div class="page">` without outline noise."""
    anomalies: list[str] = []
    xhtml = str(res.metadata.get("xhtml") or res.raw_text or "")
    if "<html" in xhtml.lower():
        soup = BeautifulSoup(xhtml, "lxml-xml")
        page_divs = soup.find_all("div", class_="page")
        if page_divs:
            chunks: list[str] = []
            annot_count = 0
            for div in page_divs:
                for annot in div.find_all("div", class_="annotation"):
                    annot_count += 1
                    annot.decompose()
                chunks.append(div.get_text("\n"))
            if soup.find("ul"):
                anomalies.append("Tika XHTML contained trailing PDF bookmark outline <ul> (isolated from body)")
            if annot_count:
                anomalies.append(f"Tika XHTML extracted {annot_count} annotation div(s) separate from body text")
            lines = split_lines("\n".join(chunks))
            return lines, anomalies

    plain = str(res.metadata.get("plain_text") or "")
    if plain:
        return split_lines(plain), anomalies
    return (list(res.lines) or split_lines(res.raw_text)), anomalies


def _extract_sorted_pymupdf_lines(res: ExtractionResult) -> list[str]:
    """Order PyMuPDF blocks by (page, y0-bucket, x0) and strip standalone bullet blocks."""
    if not res.blocks:
        return list(res.lines) or split_lines(res.raw_text)

    sorted_blocks = sorted(
        res.blocks,
        key=lambda b: (
            int(b.get("page", 1)),
            round(float(b.get("y0", 0.0)) / 4.0),
            float(b.get("x0", 0.0)),
        ),
    )
    lines: list[str] = []
    for block in sorted_blocks:
        block_text = str(block.get("text") or "").strip()
        if not block_text or block_text in {"•", "-", "*"}:
            continue
        for ln in block_text.splitlines():
            cleaned = ln.strip()
            if cleaned and cleaned != "•":
                lines.append(cleaned)
    return lines


def _inject_annotation_uri(
    lines: list[str],
    uri: str,
    anchor_text: str,
) -> tuple[list[str], bool]:
    """Attach a PDF annotation URI directly to its anchor token inside extracted lines."""
    if any(uri in line for line in lines):
        return lines, True

    updated = list(lines)
    clean_anchor = anchor_text.strip()
    if not clean_anchor:
        return updated, False

    bracketed_anchor = clean_anchor if clean_anchor.startswith("[") else f"[{clean_anchor}]"
    slug_tokens = [
        tok
        for tok in re.split(r"[/\-_.?=&]+", uri.lower())
        if len(tok) >= 4 and tok not in {"https", "http", "mailto", "github", "com", "www", "org"}
    ]

    # Pass 1: prioritize un-annotated bracketed pills (`[Link]`, `[GitHub]`) so an
    # anchor like `Link` never collides with `WikiLinks` and repeated pills never stack URIs.
    bracket_pattern = re.compile(
        re.escape(bracketed_anchor) + r"(?!\s*\((?:https?://|mailto:))"
    )
    word_pattern = re.compile(
        rf"(?<!\w){re.escape(clean_anchor)}(?!\w)(?!\s*\((?:https?://|mailto:))"
    )
    bracket_candidates: list[int] = []
    word_candidates: list[int] = []

    for idx, line in enumerate(updated):
        if bracket_pattern.search(line):
            bracket_candidates.append(idx)
        elif not clean_anchor.startswith("[") and word_pattern.search(line):
            word_candidates.append(idx)

    candidates = bracket_candidates or word_candidates
    if not candidates:
        return updated, False

    best_idx = candidates[0]
    if len(candidates) > 1 and slug_tokens:
        best_score = -1
        for idx in candidates:
            line_low = updated[idx].lower()
            score = sum(4 for tok in slug_tokens if tok in line_low)
            if idx > 0:
                prev_low = updated[idx - 1].lower()
                score += sum(2 for tok in slug_tokens if tok in prev_low)
                if idx > 1 and (_is_tech_stack_line(updated[idx - 1]) or _is_link_pills_only(updated[idx - 1])):
                    prev2_low = updated[idx - 2].lower()
                    score += sum(1 for tok in slug_tokens if tok in prev2_low)
            if idx + 1 < len(updated):
                nxt = updated[idx + 1].strip()
                if nxt.startswith("•") or nxt.startswith("("):
                    nxt_low = nxt.lower()
                    score += sum(1 for tok in slug_tokens if tok in nxt_low)
            if score > best_score:
                best_score = score
                best_idx = idx

    target_line = updated[best_idx]
    active_pattern = bracket_pattern if bracket_candidates else word_pattern
    updated[best_idx] = active_pattern.sub(
        lambda m: f"{m.group(0)} ({uri})",
        target_line,
        count=1,
    )
    return updated, True


def prepare_engine_stream(
    res: ExtractionResult,
    resolve_annotations: bool = False,
) -> dict[str, Any]:
    """Build normalized extracted lines, recovered text, link metadata, and stream anomalies."""
    if res.status != "OK":
        return {
            "available": False,
            "lines": [],
            "raw_lines": [],
            "recovered_text": "",
            "anomalies": [f"Engine {res.engine} unavailable (status={res.status})"],
            "link_info": {
                "plain_urls_or_handles": [],
                "annotation_uris": [],
                "unlinked_labels": [],
                "resolved_links": [],
            },
        }

    anomalies: list[str] = []
    if res.engine == "tika_xml":
        lines, tika_anomalies = _extract_tika_page_lines(res)
        anomalies.extend(tika_anomalies)
        raw_lines = list(lines)
    elif res.engine == "pymupdf_blocks":
        lines = _extract_sorted_pymupdf_lines(res)
        raw_lines = list(lines)
    else:
        raw_lines = [ln.rstrip() for ln in res.raw_text.splitlines() if ln.strip()]
        if not raw_lines:
            raw_lines = list(res.lines)
        lines = [ln.strip() for ln in raw_lines if ln.strip()]

    corruptions = detect_ligature_and_encoding_corruptions("\n".join(lines))
    if corruptions:
        anomalies.append(f"Ligature or encoding corruptions detected: {corruptions}")

    # Check decomposed Turkish 'i\u0307' artifacts in extracted stream
    if any("i\u0307" in ln for ln in lines):
        anomalies.append("Decomposed Turkish combining dot 'i\\u0307' detected in stream")

    orphan_bullets = sum(1 for ln in lines if ln.strip() == "•")
    if orphan_bullets >= 2:
        anomalies.append(f"Detected {orphan_bullets} standalone orphan bullet glyph lines")

    annotation_uris: list[str] = []
    resolved_links: list[dict[str, str]] = []
    if resolve_annotations and res.links:
        unmatched_uris: list[str] = []
        for link in res.links:
            uri = str(link.get("uri") or "").strip()
            anchor = str(link.get("text") or "").strip()
            if not uri:
                continue
            if uri not in annotation_uris:
                annotation_uris.append(uri)
            resolved_links.append({"uri": uri, "text": anchor})
            lines, placed = _inject_annotation_uri(lines, uri, anchor)
            if not placed:
                unmatched_uris.append(uri)
        if unmatched_uris:
            lines.append("Recovered Annotations: " + ", ".join(unmatched_uris))

    plain_urls: list[str] = []
    unlinked_labels: list[str] = []
    for ln in lines:
        for val in _extract_clean_urls(ln):
            if val not in plain_urls:
                plain_urls.append(val)
        for lbl_match in _BRACKET_LABEL_RE.finditer(ln):
            pill = f"[{lbl_match.group(1)}]"
            # Check if a resolved URI immediately follows this bracketed pill
            after_pos = lbl_match.end()
            tail = ln[after_pos : after_pos + 12].lstrip()
            has_inline_uri = tail.startswith("(http") or tail.startswith("(mailto:")
            if not has_inline_uri and pill not in unlinked_labels:
                unlinked_labels.append(pill)

    if unlinked_labels:
        anomalies.append(
            f"Plain-text link label(s) without resolved URI in stream: {', '.join(unlinked_labels)}"
        )

    recovered_text = "\n".join(raw_lines if not resolve_annotations else lines)
    return {
        "available": True,
        "lines": lines,
        "raw_lines": raw_lines,
        "recovered_text": recovered_text,
        "anomalies": anomalies,
        "link_info": {
            "plain_urls_or_handles": plain_urls,
            "annotation_uris": annotation_uris,
            "unlinked_labels": unlinked_labels,
            "resolved_links": resolved_links,
        },
    }


def detect_layout_column_merges(raw_lines: list[str]) -> list[str]:
    """Detect multi-column horizontal merges in extracted lines without consulting ground truth."""
    findings: list[str] = []
    for ln in raw_lines:
        stripped = ln.strip()
        if not stripped:
            continue

        # 1) Multi-space layout gap detection (e.g. pdftotext_layout)
        segs = [s.strip() for s in _MULTI_SPACE_SPLIT_RE.split(stripped) if s.strip()]
        if len(segs) >= 2 and not (len(segs) == 2 and _RIGHT_META_RE.match(segs[1])):
            if len(segs) >= 3 or sum(1 for s in segs if _EMAIL_RE.search(s) or _URL_SCHEME_OR_HANDLE_RE.search(s)) >= 2:
                findings.append(f"Horizontal multi-column merge ({len(segs)} cols): {stripped[:100]}")
                continue
            cat_hits = sum(1 for cat in _KNOWN_SKILL_CATEGORIES if cat.lower() in stripped.lower())
            if cat_hits >= 2:
                findings.append(f"Horizontal multi-column skills merge: {stripped[:100]}")
                continue

        # 2) Single-space column merges (e.g. pdfbox_sorted)
        url_hits = _URL_SCHEME_OR_HANDLE_RE.findall(stripped)
        email_hits = _EMAIL_RE.findall(stripped)
        if len(url_hits) + len(email_hits) >= 2:
            findings.append(f"Header multi-column horizontal merge: {stripped[:100]}")
            continue
        cat_hits = sum(1 for cat in _KNOWN_SKILL_CATEGORIES if cat.lower() in stripped.lower())
        if cat_hits >= 2:
            findings.append(f"Skills multi-column horizontal merge: {stripped[:100]}")

    return findings


def detect_footer_bleeds(
    lines: list[str],
    parsed_name: str | None = None,
) -> list[dict[str, Any]]:
    """Detect running CV footer lines interleaved before trailing CV content."""
    events: list[dict[str, Any]] = []
    for idx, ln in enumerate(lines):
        if not is_generic_footer_line(ln, parsed_name):
            continue
        trailing = [t.strip() for t in lines[idx + 1 :] if t.strip()]
        has_body_after = any(
            not is_generic_footer_line(t, parsed_name)
            and t != "•"
            and not t.startswith("Recovered Annotations:")
            for t in trailing
        )
        if has_body_after:
            events.append(
                {
                    "line_index": idx,
                    "footer_text": ln.strip(),
                    "next_line": trailing[0] if trailing else "",
                }
            )
    return events


def _is_all_caps_heading_candidate(line: str) -> bool:
    """Return True if a standalone line looks like an uppercase CV section heading."""
    stripped = line.strip()
    if not stripped or len(stripped) > 48:
        return False
    if any(ch in stripped for ch in ("@", "/", "•", "·", "|", "(", ")", "[", "]", ",", ".")):
        return False
    if any(ch.isdigit() for ch in stripped):
        return False
    alpha_chars = [ch for ch in unicodedata.normalize("NFKC", stripped) if ch.isalpha()]
    if len(alpha_chars) < 4:
        return False
    words = stripped.split()
    if len(words) > 5:
        return False
    return all(ch.isupper() for ch in alpha_chars)


def segment_sections(
    lines: list[str],
    mode: str = "bilingual",
) -> dict[str, Any]:
    """Segment extracted lines into canonical section buckets using deterministic rules.

    Modes:
    - ``strict_en``: Workday/Taleo strict taxonomy (only SUMMARY, EXPERIENCE, EDUCATION,
      SKILLS, LANGUAGES, REFERENCES). Any unmapped uppercase heading routes content to
      ``unclassified`` and emits a classification warning.
    - ``bilingual``: Turkish + English heading taxonomy for TR Kariyer/HRPeak,
      Textkernel/Lever, and Greenhouse/Ashby.
    """
    sections: dict[str, list[str]] = {
        "header": [],
        "summary": [],
        "skills": [],
        "languages": [],
        "experience": [],
        "projects": [],
        "publications": [],
        "education": [],
        "references": [],
        "unclassified": [],
    }
    heading_map: dict[str, str] = {}
    unmapped_headings: list[str] = []
    warnings: list[str] = []

    current_section = "header"
    seen_first_heading = False
    parsed_name = lines[0].strip() if lines else None

    for idx, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped or stripped == "•":
            continue

        if mode == "strict_en":
            norm_en = normalize_text(stripped, lang="en")
            mapped = _STRICT_WORKDAY_HEADINGS.get(norm_en)
            if mapped is not None:
                current_section = mapped
                seen_first_heading = True
                heading_map[stripped] = mapped
                continue
            if _is_all_caps_heading_candidate(stripped):
                # Do not mistake the header title/subtitle on line 1 for a section heading
                if idx > 1 or seen_first_heading:
                    seen_first_heading = True
                    current_section = "unclassified"
                    unmapped_headings.append(stripped)
                    warnings.append(
                        f"Non-standard or non-English heading {stripped!r} failed strict Workday/Taleo taxonomy"
                    )
                    sections["unclassified"].append(stripped)
                    continue
        else:
            norm_tr = normalize_text(stripped, lang="tr")
            norm_en = normalize_text(stripped, lang="en")
            mapped = _BILINGUAL_HEADINGS.get(norm_tr) or _BILINGUAL_HEADINGS.get(norm_en)
            if mapped is not None:
                current_section = mapped
                seen_first_heading = True
                heading_map[stripped] = mapped
                continue

        # Flag trailing bottom footer outside body sections without discarding inline bleeds
        if is_generic_footer_line(stripped, parsed_name):
            trailing = [t.strip() for t in lines[idx + 1 :] if t.strip()]
            has_body_after = any(
                not is_generic_footer_line(t, parsed_name)
                and t != "•"
                and not t.startswith("Recovered Annotations:")
                for t in trailing
            )
            if not has_body_after:
                continue

        sections[current_section].append(stripped)

    return {
        "sections": sections,
        "heading_map": heading_map,
        "unmapped_headings": unmapped_headings,
        "warnings": warnings,
    }


def _extract_clean_urls(text: str) -> list[str]:
    """Extract URLs/handles while stripping trailing punctuation such as `.,);`."""
    urls: list[str] = []
    for match in _URL_SCHEME_OR_HANDLE_RE.finditer(text):
        val = match.group(0).rstrip(".,);")
        if val and val not in urls:
            urls.append(val)
    return urls


def extract_contact_fields(header_lines: list[str]) -> dict[str, Any]:
    """Extract name, title, location, email, phone, and plain links from header lines."""
    name: str | None = None
    title: str | None = None
    location: str | None = None
    email: str | None = None
    phone: str | None = None
    links: list[str] = []

    for idx, ln in enumerate(header_lines):
        stripped = ln.strip()
        if not stripped:
            continue

        if email is None:
            em = _EMAIL_RE.search(stripped)
            if em:
                email = em.group(0)

        for val in _extract_clean_urls(stripped):
            if val not in links:
                links.append(val)

        # Strip URLs & ORCID identifiers before scanning for phone numbers so
        # `orcid.org/0009-0009-5885-7406` is never mistaken for a phone number.
        scrubbed = _URL_SCHEME_OR_HANDLE_RE.sub(" ", stripped)
        scrubbed = _ORCID_ID_RE.sub(" ", scrubbed)
        scrubbed = _EMAIL_RE.sub(" ", scrubbed)
        if phone is None:
            ph = _PHONE_CANDIDATE_RE.search(scrubbed)
            if ph:
                phone = ph.group(0).strip()

        if name is None and idx == 0:
            if not _EMAIL_RE.search(stripped) and not _URL_SCHEME_OR_HANDLE_RE.search(stripped):
                name = stripped
                continue

        if title is None and not _EMAIL_RE.search(stripped) and not _URL_SCHEME_OR_HANDLE_RE.search(stripped):
            if "•" in stripped:
                left, right = stripped.split("•", 1)
                title = left.strip() or None
                location = right.strip() or None
            elif "|" in stripped:
                left, right = stripped.split("|", 1)
                title = left.strip() or None
                location = right.strip() or None
            else:
                title = stripped

    return {
        "name": name,
        "title": title,
        "location": location,
        "email": email,
        "phone": phone,
        "links": links,
    }


def _split_outside_parens(text: str) -> list[str]:
    """Split comma-separated skill items without breaking commas inside parentheses."""
    items: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        if ch == "," and depth == 0:
            token = "".join(current).strip()
            if token:
                items.append(token)
            current = []
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        items.append(tail)
    return items


def extract_languages(
    lang_lines: list[str],
    skills_lines: list[str],
    allow_inline_from_skills: bool = True,
) -> tuple[list[dict[str, str]], bool]:
    """Extract structured language entries and whether they came from inline skills lines."""
    candidates = list(lang_lines)
    from_inline = False
    if not candidates and allow_inline_from_skills:
        for ln in skills_lines:
            if _INLINE_LANG_PREFIX_RE.match(ln.strip()):
                candidates.append(ln.strip())
                from_inline = True

    parsed: list[dict[str, str]] = []
    for ln in candidates:
        m = _INLINE_LANG_PREFIX_RE.match(ln.strip())
        payload = m.group(1) if m else ln.strip()
        for pair_m in _LANG_PAIR_RE.finditer(payload):
            lang_name = pair_m.group(1).strip()
            level = pair_m.group(2).strip()
            if lang_name:
                parsed.append({"language": lang_name, "level": level})
    return parsed, from_inline


def extract_skills(
    skills_lines: list[str],
    all_lines: list[str],
    use_dictionary: bool = False,
    lang: str = "en",
) -> dict[str, Any]:
    """Parse skill categories and tokens strictly from extracted lines."""
    known_cat_map = {normalize_text(cat, lang): cat for cat in _KNOWN_SKILL_CATEGORIES}
    groups: list[dict[str, Any]] = []
    skill_tokens: list[str] = []
    column_merged = False

    cleaned_lines = [
        ln.strip()
        for ln in skills_lines
        if ln.strip() and not _INLINE_LANG_PREFIX_RE.match(ln.strip())
    ]

    for ln in cleaned_lines:
        norm_ln = normalize_text(ln, lang)
        matched_cats = [
            cat for cat_norm, cat in known_cat_map.items() if cat_norm in norm_ln
        ]
        if len(matched_cats) >= 2:
            column_merged = True

    if column_merged:
        # Horizontal merge collapses column boundaries; collect flat tokens only.
        raw_blob = " ".join(cleaned_lines)
        for cat in _KNOWN_SKILL_CATEGORIES:
            raw_blob = re.sub(re.escape(cat), "", raw_blob, flags=re.IGNORECASE)
        for item in _split_outside_parens(raw_blob):
            cleaned_item = re.sub(r"\s+", " ", item).strip()
            if cleaned_item and cleaned_item not in skill_tokens:
                skill_tokens.append(cleaned_item)
        if skill_tokens:
            groups.append({"category": None, "items": list(skill_tokens)})
    else:
        current_cat: str | None = None
        buffer: list[str] = []

        def flush() -> None:
            if not buffer and current_cat is None:
                return
            joined = re.sub(r"\s+", " ", " ".join(buffer)).strip()
            items = _split_outside_parens(joined) if joined else []
            groups.append({"category": current_cat, "items": items})
            for item in items:
                if item not in skill_tokens:
                    skill_tokens.append(item)

        for ln in cleaned_lines:
            norm_ln = normalize_text(ln, lang)
            if norm_ln in known_cat_map:
                if current_cat is not None or buffer:
                    flush()
                current_cat = known_cat_map[norm_ln]
                buffer = []
            else:
                buffer.append(ln)
        flush()

    if use_dictionary and all_lines:
        full_norm = normalize_text(" ".join(all_lines), lang="en")
        for term in _ATS_SKILL_LEXICON:
            term_norm = normalize_text(term, lang="en")
            if not term_norm:
                continue
            pattern = rf"(?<![0-9a-zA-ZçğıöşüÇĞİÖŞÜ+-]){re.escape(term_norm)}(?![0-9a-zA-ZçğıöşüÇĞİÖŞÜ+-])"
            if re.search(pattern, full_norm) and term not in skill_tokens:
                skill_tokens.append(term)

    return {
        "groups": groups,
        "skill_tokens": skill_tokens,
        "column_merged": column_merged,
    }


def extract_experiences(
    exp_lines: list[str],
    reference_date: date = date(2026, 12, 14),
    strict_at_only: bool = False,
    parsed_name: str | None = None,
) -> dict[str, Any]:
    """Parse experience records (`title`, `company`, `start_date`, `end_date`, `months`, `bullets`)."""
    experiences: list[dict[str, Any]] = []
    anomalies: list[str] = []
    split_failed = False
    footer_interrupted = False
    polluted_by_non_experience = False

    known_skill_cat_norms = {normalize_text(c, "tr") for c in _KNOWN_SKILL_CATEGORIES} | {
        normalize_text(c, "en") for c in _KNOWN_SKILL_CATEGORIES
    }

    cleaned: list[str] = []
    for idx, ln in enumerate(exp_lines):
        stripped = ln.strip()
        if not stripped or stripped == "•":
            continue
        if is_generic_footer_line(stripped, parsed_name):
            footer_interrupted = True
            anomalies.append(f"Footer bleed inside experience: {stripped!r}")
            continue
        norm_tr = normalize_text(stripped, "tr")
        if norm_tr in known_skill_cat_norms:
            polluted_by_non_experience = True
            anomalies.append(f"Non-experience skill category {stripped!r} leaked into experience section")
        cleaned.append(stripped)

    i = 0
    while i < len(cleaned):
        line = cleaned[i]
        # Skip pure bullet lines before an initial role header
        if line.startswith("•"):
            if experiences:
                experiences[-1]["bullets"].append(line.lstrip("•").strip())
            i += 1
            continue

        date_match = _DATE_RANGE_EXTRACT_RE.search(line)
        start_date: str | None = None
        end_date: str | None = None
        header_part = line
        consumed_next = False

        if date_match:
            start_date = date_match.group("start").strip()
            end_date = date_match.group("end").strip()
            header_part = (line[: date_match.start()] + line[date_match.end() :]).strip(" –—-")
        elif i + 1 < len(cleaned) and _STANDALONE_DATE_RANGE_RE.match(cleaned[i + 1]):
            next_dm = _STANDALONE_DATE_RANGE_RE.match(cleaned[i + 1])
            assert next_dm is not None
            start_date = next_dm.group("start").strip()
            end_date = next_dm.group("end").strip()
            consumed_next = True

        # Check role/company split patterns
        at_match = re.match(r"^(.+?)\s+at\s+(.+)$", header_part, re.IGNORECASE)
        bunye_match = re.match(r"^(.+?)\s+bünyesinde\s+(.+)$", header_part, re.IGNORECASE)

        is_role_header = bool(at_match or bunye_match or start_date)
        if not is_role_header:
            if experiences:
                experiences[-1]["bullets"].append(line)
            i += 1
            continue

        title: str | None = None
        company: str | None = None
        if at_match:
            title = at_match.group(1).strip()
            company = at_match.group(2).strip()
        elif bunye_match and not strict_at_only:
            company = bunye_match.group(1).strip()
            title = bunye_match.group(2).strip()
        else:
            split_failed = True
            anomalies.append(f"Could not split experience role/company cleanly: {header_part!r}")

        months = (
            parse_date_range_months(start_date, end_date, reference_date)
            if start_date and end_date
            else None
        )
        experiences.append(
            {
                "title": title,
                "company": company,
                "start_date": start_date,
                "end_date": end_date,
                "months": months,
                "raw_header": header_part,
                "bullets": [],
            }
        )
        i += 2 if consumed_next else 1

    total_months = compute_experience_months(experiences, reference_date)
    return {
        "experiences": experiences,
        "experience_months": total_months,
        "split_failed": split_failed,
        "footer_interrupted": footer_interrupted,
        "polluted_by_non_experience": polluted_by_non_experience,
        "anomalies": anomalies,
    }


def _is_tech_stack_line(line: str) -> bool:
    """Return True if a line looks like a parenthesized project tech stack `(Python, ...)`."""
    stripped = line.strip()
    if not (stripped.startswith("(") and stripped.endswith(")")):
        return False
    if len(stripped) > 180:
        return False
    if _GPA_RE.search(stripped):
        return False
    return "," in stripped


def _is_link_pills_only(line: str) -> bool:
    return bool(re.match(r"^(?:\[[^\]]+\](?:\s*\([^)]+\))?\s*)+$", line.strip()))


def extract_projects(proj_lines: list[str]) -> list[dict[str, Any]]:
    """Extract structured projects across inline and multi-line `[Label]` + `(TechStack)` layouts."""
    cleaned = [ln.strip() for ln in proj_lines if ln.strip() and ln.strip() != "•"]
    if not cleaned:
        return []

    tech_indices = [idx for idx, ln in enumerate(cleaned) if _is_tech_stack_line(ln)]
    projects: list[dict[str, Any]] = []

    if tech_indices:
        prev_desc_start = 0
        # Pre-pass: locate the title block immediately preceding each `(TechStack)` line.
        entries_meta: list[tuple[int, int, str, list[str], str]] = []
        for t_idx in tech_indices:
            title_idx = t_idx - 1
            pills: list[str] = []
            # Skip link-pills-only line above tech stack (e.g. PyMuPDF/pdfminer EN layout)
            while title_idx >= prev_desc_start and _is_link_pills_only(cleaned[title_idx]):
                pills.extend(f"[{m.group(1)}]" for m in _BRACKET_LABEL_RE.finditer(cleaned[title_idx]))
                title_idx -= 1

            raw_title = cleaned[title_idx] if title_idx >= prev_desc_start else ""
            # Also capture link-pills-only line immediately AFTER tech stack (e.g. pdfminer TR layout)
            desc_start = t_idx + 1
            if desc_start < len(cleaned) and _is_link_pills_only(cleaned[desc_start]):
                pills.extend(f"[{m.group(1)}]" for m in _BRACKET_LABEL_RE.finditer(cleaned[desc_start]))
                desc_start += 1

            for m in _BRACKET_LABEL_RE.finditer(raw_title):
                pill = f"[{m.group(1)}]"
                if pill not in pills:
                    pills.append(pill)
            clean_title = re.sub(
                r"\s*\[[^\]]+\](?:\s*\((?:https?://|mailto:)[^)]+\))?",
                "",
                raw_title,
            ).strip()
            tech_stack = cleaned[t_idx][1:-1].strip()
            entries_meta.append((max(prev_desc_start, title_idx), desc_start, clean_title, pills, tech_stack))
            prev_desc_start = desc_start

        for idx, (title_start, desc_start, clean_title, pills, tech_stack) in enumerate(entries_meta):
            desc_end = entries_meta[idx + 1][0] if idx + 1 < len(entries_meta) else len(cleaned)
            desc_lines = [
                ln.lstrip("•").strip()
                for ln in cleaned[desc_start:desc_end]
                if not _is_link_pills_only(ln)
            ]
            projects.append(
                {
                    "title": clean_title,
                    "tech_stack": tech_stack,
                    "link_labels": pills,
                    "description": " ".join(desc_lines).strip(),
                }
            )
        return projects

    # Fallback for simple synthetic project lines without `(TechStack)`
    for ln in cleaned:
        if ln.startswith("•") or ln.endswith("."):
            if projects:
                projects[-1]["description"] = (
                    f"{projects[-1]['description']} {ln.lstrip('•').strip()}"
                ).strip()
            continue
        pills = [f"[{m.group(1)}]" for m in _BRACKET_LABEL_RE.finditer(ln)]
        clean_title = re.sub(
            r"\s*\[[^\]]+\](?:\s*\((?:https?://|mailto:)[^)]+\))?",
            "",
            ln,
        ).strip()
        if clean_title:
            projects.append(
                {
                    "title": clean_title,
                    "tech_stack": "",
                    "link_labels": pills,
                    "description": "",
                }
            )
    return projects


def extract_publications(
    pub_lines: list[str],
    parsed_name: str | None = None,
) -> list[dict[str, Any]]:
    """Extract publication title, authors, journal, year, and link indicators."""
    cleaned = [
        ln.strip()
        for ln in pub_lines
        if ln.strip() and ln.strip() != "•" and not is_generic_footer_line(ln, parsed_name)
    ]
    if not cleaned:
        return []

    combined = " ".join(cleaned)
    pills = [f"[{m.group(1)}]" for m in _BRACKET_LABEL_RE.finditer(combined)]
    uris = _extract_clean_urls(combined)
    scrubbed = re.sub(
        r"\s*\[[^\]]+\](?:\s*\((?:https?://|mailto:)[^)]+\))?",
        "",
        combined,
    ).strip()
    parts = [p.strip() for p in re.split(r"\s+—\s+", scrubbed) if p.strip()]

    title = parts[0] if parts else scrubbed
    authors = parts[1] if len(parts) >= 3 else ""
    journal_raw = parts[-1] if len(parts) >= 2 else ""
    year_match = re.search(r"\((\d{4})\)", journal_raw)
    year = year_match.group(1) if year_match else ""
    journal = re.sub(r"\s*\(\d{4}\)", "", journal_raw).strip()

    return [
        {
            "title": title,
            "authors": authors,
            "journal": journal,
            "year": year,
            "link_labels": pills,
            "uris": uris,
        }
    ]


def extract_education(
    edu_lines: list[str],
    parsed_name: str | None = None,
) -> dict[str, Any]:
    """Extract education degree, institution, GPA/GNO, date range, and footer-bleed flags."""
    entries: list[dict[str, Any]] = []
    footer_interrupted = False
    footer_bleed_lines: list[str] = []
    anomalies: list[str] = []

    kept_lines: list[str] = []
    for idx, ln in enumerate(edu_lines):
        stripped = ln.strip()
        if not stripped or stripped == "•":
            continue
        if is_generic_footer_line(stripped, parsed_name):
            trailing = [
                t.strip()
                for t in edu_lines[idx + 1 :]
                if t.strip() and t.strip() != "•" and not is_generic_footer_line(t, parsed_name)
            ]
            if trailing:
                footer_interrupted = True
                footer_bleed_lines.append(stripped)
                anomalies.append(
                    f"Footer bleed inside education: {stripped!r} interleaved before {trailing[0]!r}"
                )
            continue
        kept_lines.append(stripped)

    if not kept_lines:
        return {
            "education": [],
            "footer_interrupted": footer_interrupted,
            "footer_bleed_lines": footer_bleed_lines,
            "anomalies": anomalies,
        }

    # Group lines into entries; a completed entry (having a date range) flushes before the next institution line.
    chunks: list[list[str]] = [[]]
    for ln in kept_lines:
        if chunks[-1] and _DATE_RANGE_EXTRACT_RE.search(" ".join(chunks[-1])) and "—" in ln:
            chunks.append([ln])
        else:
            chunks[-1].append(ln)

    for chunk in chunks:
        combined = " ".join(chunk)
        gpa_match = _GPA_RE.search(combined)
        gpa = gpa_match.group(1).replace(" ", "") if gpa_match else None

        date_match = _DATE_RANGE_EXTRACT_RE.search(combined)
        dates = date_match.group(0).strip() if date_match else None
        start_year = date_match.group("start").strip() if date_match else None
        end_year = date_match.group("end").strip() if date_match else None

        text_no_meta = combined
        if date_match:
            text_no_meta = (
                text_no_meta[: date_match.start()] + text_no_meta[date_match.end() :]
            )
        text_no_meta = re.sub(r"\(\s*(?:GPA|GNO)\s*:[^)]+\)", "", text_no_meta, flags=re.IGNORECASE)
        text_no_meta = re.sub(r"\b(?:GPA|GNO)\s*:\s*\S+", "", text_no_meta, flags=re.IGNORECASE)
        text_no_meta = re.sub(r"\s+", " ", text_no_meta).strip(" —–-")

        if "—" in text_no_meta:
            deg_part, inst_part = [p.strip() for p in text_no_meta.split("—", 1)]
        else:
            deg_part, inst_part = text_no_meta, ""

        entries.append(
            {
                "degree": deg_part or None,
                "institution": inst_part or None,
                "gpa": gpa,
                "dates": dates,
                "start_year": start_year,
                "end_year": end_year,
                "footer_interrupted": footer_interrupted,
            }
        )

    return {
        "education": entries,
        "footer_interrupted": footer_interrupted,
        "footer_bleed_lines": footer_bleed_lines,
        "anomalies": anomalies,
    }
