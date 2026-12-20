"""Ground-truth parity, Turkish Unicode normalization, and PDF integrity diagnostics."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from bs4 import BeautifulSoup

from ats_sim.extractors.base import ExtractionResult, split_lines

if TYPE_CHECKING:
    from ats_sim.ground_truth import GroundTruthCV

_TURKISH_UPPER_MAP = str.maketrans({"İ": "i", "I": "ı"})
_TURKISH_LOWER_MAP = str.maketrans({"i": "İ", "ı": "I"})
_WORD_TOKEN_RE = re.compile(r"[^\W_]+(?:\+\+)?", re.UNICODE)
_MONTH_NAME_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|"
    r"Oca(?:k)?|Şub(?:at)?|Mar(?:t)?|Nis(?:an)?|May(?:ıs)?|Haz(?:iran)?|"
    r"Tem(?:muz)?|Ağu(?:stos)?|Eyl(?:ül)?|Eki(?:m)?|Kas(?:ım)?|Ara(?:lık)?)"
)
_SINGLE_DATE_PATTERN = rf"(?:\d{{1,2}}/\d{{4}}|(?:19|20)\d{{2}}|{_MONTH_NAME_PATTERN}\s+(?:19|20)\d{{2}})"
_END_DATE_PATTERN = rf"(?:{_SINGLE_DATE_PATTERN}|present|current|ongoing|now|halen|devam\s+ediyor|günümüz)"
_DATE_RANGE_RE = re.compile(
    rf"^(?:{_SINGLE_DATE_PATTERN}\s*[–—-]\s*{_END_DATE_PATTERN}|{_SINGLE_DATE_PATTERN}|present|current|halen|devam\s+ediyor|günümüz)$",
    re.IGNORECASE,
)
_LINK_PILLS_RE = re.compile(r"^(?:\[[^\]]+\]\s*)+$")
_GPA_BADGE_RE = re.compile(
    r"^\(?(?:gpa|gno)\s*:?\s*\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)?\)?$",
    re.IGNORECASE,
)
_PAGE_COUNTER_RE = re.compile(r"^(?:page|sayfa)\s+\d+\s*/\s*\d+$", re.IGNORECASE)
_MULTI_SPACE_SPLIT_RE = re.compile(r" {4,}")

# Pre-NFKC ligature/encoding corruption patterns:
# - Latin typographic ligatures U+FB00..U+FB06
# - Unicode replacement character U+FFFD
# - C1 control bytes U+0080..U+009F (common when UTF-8 is misread as Latin-1)
# - Classic Latin-1/Windows-1252 UTF-8 mojibake sequences (especially Turkish & punctuation)
_MOJIBAKE_OR_LIGATURE_RE = re.compile(
    r"[\ufb00-\ufb06\ufffd\x80-\x9f]"
    r"|â€[œ”™“˜¢¦…\x80-\xbf]?"
    r"|â[\x80-\x9f][\x80-\xbf]"
    r"|[ÃÂ][\u0080-\u00bf\u0152-\u02dc\u2013-\u2122]"
    r"|Ä[±°Ÿž\u0080-\u00bf]"
    r"|Å[Ÿž\u0080-\u00bf]"
)

_URL_SCHEME_RE = re.compile(r"^(?:https?://|mailto:)", re.IGNORECASE)


@dataclass
class IntegrityReport:
    """Extraction integrity metrics and anomaly findings for a single PDF engine."""

    engine: str
    status: str
    token_recall: float = 0.0
    missing_tokens: list[str] = field(default_factory=list)
    reading_order_inversions: int = 0
    anchor_positions: dict[str, int] = field(default_factory=dict)
    missing_anchors: list[str] = field(default_factory=list)
    horizontal_column_merges: list[dict[str, Any]] = field(default_factory=list)
    footer_bleed_events: list[dict[str, Any]] = field(default_factory=list)
    ligature_or_encoding_corruptions: list[str] = field(default_factory=list)
    hidden_link_urls: list[str] = field(default_factory=list)
    missing_annotation_urls: list[str] = field(default_factory=list)
    link_audit: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def normalize_text(
    text: str,
    lang: str = "en",
    collapse_whitespace: bool = True,
) -> str:
    """Normalize text with Unicode NFKC and Turkish-aware case folding (`İ -> i`, `I -> ı`)."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    if lang.strip().lower().startswith("tr"):
        # Handle Turkish uppercase I/İ explicitly before .lower(), then remove any
        # pre-existing decomposed combining dot above after 'i'.
        normalized = normalized.translate(_TURKISH_UPPER_MAP).lower().replace("i\u0307", "i")
    else:
        normalized = normalized.lower()

    if collapse_whitespace:
        return re.sub(r"\s+", " ", normalized).strip()
    lines = [
        re.sub(r"[ \t\f\v]+", " ", line).strip()
        for line in normalized.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    return "\n".join(lines).strip()


def tokenize_words(text: str, lang: str = "en") -> list[str]:
    """Tokenize normalized text into word/number tokens (preserving `c++`)."""
    norm = normalize_text(text, lang=lang, collapse_whitespace=True)
    if not norm:
        return []
    return _WORD_TOKEN_RE.findall(norm)


def detect_ligature_and_encoding_corruptions(raw_text: str) -> list[str]:
    """Detect typographic ligatures and encoding/mojibake anomalies BEFORE NFKC."""
    if not raw_text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in _MOJIBAKE_OR_LIGATURE_RE.finditer(raw_text):
        seq = match.group(0)
        if seq not in seen:
            seen.add(seq)
            found.append(seq)
    return found


def _extract_analysis_text_and_lines(res: ExtractionResult) -> tuple[str, list[str]]:
    """Return the plain-text stream and lines for an ExtractionResult.

    For `tika_xml`, parses the XHTML `<div class="page">` content when present so
    markup tags and Tika's trailing PDF bookmark outline do not pollute integrity checks.
    """
    if res.engine == "tika_xml":
        xhtml = res.metadata.get("xhtml") or res.raw_text
        if "<html" in xhtml.lower():
            soup = BeautifulSoup(xhtml, "lxml-xml")
            page_divs = soup.find_all("div", class_="page")
            if page_divs:
                chunks: list[str] = []
                for div in page_divs:
                    # Exclude Tika's appended annotation link div when evaluating body flow.
                    clone = BeautifulSoup(str(div), "lxml-xml")
                    for annot in clone.find_all("div", class_="annotation"):
                        annot.decompose()
                    chunks.append(clone.get_text("\n"))
                plain = "\n".join(chunks)
                return plain, split_lines(plain)
        plain_fallback = str(res.metadata.get("plain_text") or "")
        if plain_fallback:
            return plain_fallback, split_lines(plain_fallback)
    return res.raw_text, list(res.lines)


def _strip_url_core(url: str) -> str:
    """Normalize a URL to lowercase host+path/email core for plain-text visibility checks."""
    core = _URL_SCHEME_RE.sub("", url.strip().lower())
    if core.startswith("www."):
        core = core[4:]
    return core.rstrip("/")


def _is_footer_line(line: str, gt: GroundTruthCV) -> bool:
    """Return True if a line matches the PDF running footer or page counter."""
    stripped = line.strip()
    if not stripped:
        return False
    if _PAGE_COUNTER_RE.match(stripped):
        return True
    norm_line = normalize_text(stripped, gt.lang)
    norm_name = normalize_text(gt.full_name, gt.lang)
    if norm_name and re.match(
        rf"^{re.escape(norm_name)}\s*[–—-]\s*cv(?:\s+(?:page|sayfa)\s+\d+\s*/\s*\d+)?$",
        norm_line,
    ):
        return True
    for pattern in gt.footer_patterns:
        norm_pat = normalize_text(pattern, gt.lang)
        if norm_pat and norm_line == norm_pat:
            return True
    return False


def _match_heading_section(line: str, gt: GroundTruthCV) -> str | None:
    """Match a line against expected CV section headings."""
    norm_line = normalize_text(line, gt.lang)
    if not norm_line:
        return None
    for sec_key, heading in gt.expected_headings.items():
        if norm_line == normalize_text(heading, gt.lang):
            return sec_key
    return None


def _infer_section_from_context(text_chunk: str, gt: GroundTruthCV) -> str:
    """Infer the most likely CV section from entity clues when no explicit heading precedes."""
    norm_chunk = normalize_text(text_chunk, gt.lang)
    if not norm_chunk:
        return "body"

    for edu in gt.education:
        inst = normalize_text(str(edu.get("institution") or ""), gt.lang)
        deg = normalize_text(str(edu.get("degree") or ""), gt.lang)
        start_y = str(edu.get("startYear") or "").strip()
        if (inst and inst in norm_chunk) or (deg and deg in norm_chunk) or (start_y and start_y in norm_chunk):
            return "education"

    for exp in gt.experiences:
        comp = normalize_text(str(exp.get("company") or ""), gt.lang)
        role = normalize_text(str(exp.get("title") or ""), gt.lang)
        if (comp and comp in norm_chunk) or (role and role in norm_chunk):
            return "experience"

    for proj in gt.projects:
        title = normalize_text(str(proj.get("title") or ""), gt.lang)
        if title and title in norm_chunk:
            return "projects"

    for pub in gt.publications:
        journal = normalize_text(str(pub.get("journal") or ""), gt.lang)
        title = normalize_text(str(pub.get("title") or ""), gt.lang)
        if (journal and journal in norm_chunk) or (title and title in norm_chunk):
            return "publications"

    for group in gt.skills:
        cat = normalize_text(str(group.get("category") or ""), gt.lang)
        if cat and cat in norm_chunk:
            return "skills"

    return "body"


def _to_upper(text: str, lang: str = "en") -> str:
    """Uppercase text with Turkish `i -> İ` / `ı -> I` folding when `lang` is Turkish."""
    nfkc = unicodedata.normalize("NFKC", text)
    if lang.strip().lower().startswith("tr"):
        return nfkc.translate(_TURKISH_LOWER_MAP).upper()
    return nfkc.upper()


def _locate_anchor(
    anchor: str,
    raw_lines: list[str],
    norm_flat: str,
    gt: GroundTruthCV,
) -> int:
    """Locate the first canonical character offset of an anchor in `norm_flat`."""
    norm_anchor = normalize_text(anchor, gt.lang)
    if not norm_anchor:
        return -1

    is_heading = any(
        normalize_text(h, gt.lang) == norm_anchor for h in gt.expected_headings.values()
    )
    if is_heading:
        # Match standalone heading lines first to avoid substring hits in summary prose
        # (e.g., "computer vision experience" before the EXPERIENCE heading).
        offset = 0
        for line in raw_lines:
            norm_line = normalize_text(line, gt.lang)
            if norm_line == norm_anchor:
                if norm_flat[offset : offset + len(norm_anchor)] == norm_anchor:
                    return offset
                matched_pos = norm_flat.find(norm_anchor, max(0, offset - 8))
                return matched_pos if matched_pos >= 0 else offset
            if norm_line:
                offset += len(norm_line) + 1

        # Fall back to Turkish-aware uppercase heading inside a line, mapping to norm_flat offset.
        upper_heading = _to_upper(anchor, gt.lang)
        upper_re = re.compile(rf"(?<!\w){re.escape(upper_heading)}(?!\w)")
        norm_word_re = re.compile(rf"(?<!\w){re.escape(norm_anchor)}(?!\w)")
        offset = 0
        for line in raw_lines:
            norm_line = normalize_text(line, gt.lang)
            if not norm_line:
                continue
            if upper_re.search(unicodedata.normalize("NFKC", line)):
                m_norm = norm_word_re.search(norm_line)
                if m_norm:
                    candidate_pos = offset + m_norm.start()
                    if norm_flat[candidate_pos : candidate_pos + len(norm_anchor)] == norm_anchor:
                        return candidate_pos
                    matched_pos = norm_flat.find(norm_anchor, max(0, candidate_pos - 8))
                    if matched_pos >= 0:
                        return matched_pos
            offset += len(norm_line) + 1

    pos = norm_flat.find(norm_anchor)
    if pos >= 0:
        return pos

    # Fallback for hyphen/en-dash variants on date ranges or titles.
    alt_anchor = norm_anchor.replace("–", "-").replace("—", "-")
    alt_flat = norm_flat.replace("–", "-").replace("—", "-")
    return alt_flat.find(alt_anchor)


def _compute_reading_order_inversions(
    raw_lines: list[str],
    norm_flat: str,
    gt: GroundTruthCV,
) -> tuple[int, dict[str, int], list[str]]:
    """Compute Kendall-tau inversion count on ground-truth ordered anchors."""
    positions: dict[str, int] = {}
    missing: list[str] = []
    ordered_offsets: list[int] = []

    for anchor in gt.expected_ordered_anchors:
        pos = _locate_anchor(anchor, raw_lines, norm_flat, gt)
        if pos < 0:
            missing.append(anchor)
        else:
            positions[anchor] = pos
            ordered_offsets.append(pos)

    inversions = 0
    for i in range(len(ordered_offsets)):
        for j in range(i + 1, len(ordered_offsets)):
            if ordered_offsets[i] > ordered_offsets[j]:
                inversions += 1

    return inversions, positions, missing


def _map_segment_to_gt_columns(segment: str, gt: GroundTruthCV) -> list[str]:
    """Identify which ground-truth header or skill columns match a text segment."""
    norm_seg = normalize_text(segment, gt.lang)
    if not norm_seg:
        return []

    matched: list[str] = []

    header_col0 = [gt.email, gt.website_display]
    header_col1 = [s["display"] for s in gt.social_links if s.get("platform") in {"LinkedIn", "GitHub"}]
    header_col2 = [s["display"] for s in gt.social_links if s.get("platform") in {"Kaggle", "ORCID"}]
    for col_name, candidates in (
        ("header_col_0", header_col0),
        ("header_col_1", header_col1),
        ("header_col_2", header_col2),
    ):
        for cand in candidates:
            norm_cand = normalize_text(cand, gt.lang)
            if norm_cand and norm_cand in norm_seg:
                matched.append(col_name)
                break

    for idx, group in enumerate(gt.skills):
        col_name = f"skills_col_{idx}:{group.get('category', idx)}"
        cat_norm = normalize_text(str(group.get("category") or ""), gt.lang)
        if cat_norm and cat_norm in norm_seg:
            matched.append(col_name)
            continue
        for skill in group.get("skill_list") or []:
            skill_norm = normalize_text(str(skill), gt.lang)
            # Strip parenthetical qualifiers so wrapped lines like "TensorFlow, PyTorch" or
            # "Computer Vision" still match their canonical skill group while avoiding
            # substring collisions like "python" inside "llama-cpp-python".
            base_norm = re.sub(r"\s*\(.*?\)", "", skill_norm).strip()
            if skill_norm and re.search(
                rf"(?<![0-9a-zçğıöşü-]){re.escape(skill_norm)}(?![0-9a-zçğıöşü-])",
                norm_seg,
            ):
                matched.append(col_name)
                break
            if base_norm and len(base_norm) >= 3 and re.search(
                rf"(?<![0-9a-zçğıöşü-]){re.escape(base_norm)}(?![0-9a-zçğıöşü-])",
                norm_seg,
            ):
                matched.append(col_name)
                break

    return matched


def _map_segments_to_columns(
    segments: list[str],
    gt: GroundTruthCV,
) -> tuple[list[str], int]:
    """Map multi-column segments to ground-truth columns or distinct sections.

    Returns ``(matched_columns, segments_with_distinct_matches)``.
    """
    matched_cols: list[str] = []
    segment_match_sets: list[set[str]] = []

    for seg in segments:
        seg_cols = set(_map_segment_to_gt_columns(seg, gt))
        if not seg_cols:
            heading_sec = _match_heading_section(seg, gt)
            if heading_sec is not None:
                seg_cols.add(f"section:{heading_sec}")
            else:
                inferred = _infer_section_from_context(seg, gt)
                if inferred != "body":
                    seg_cols.add(f"section:{inferred}")
        segment_match_sets.append(seg_cols)
        for col in sorted(seg_cols):
            if col not in matched_cols:
                matched_cols.append(col)

    distinct_contributing = sum(1 for cols in segment_match_sets if cols)
    # Require at least 2 distinct columns/sections across at least 2 distinct segments
    # so right-aligned single-column rows are never misclassified as column merges.
    if len(matched_cols) < 2 or distinct_contributing < 2:
        return [], 0
    return matched_cols, distinct_contributing


def _is_right_aligned_meta_pair(segments: list[str], gt: GroundTruthCV) -> bool:
    """Return True for single-row `title + right-aligned date/badge` or `footer + page` pairs."""
    if len(segments) != 2:
        return False
    right = segments[1].strip()
    if (
        _DATE_RANGE_RE.match(right)
        or _PAGE_COUNTER_RE.match(right)
        or _LINK_PILLS_RE.match(right)
        or _GPA_BADGE_RE.match(right)
    ):
        return True
    if gt.location and normalize_text(right, gt.lang) == normalize_text(gt.location, gt.lang):
        return True
    return _is_footer_line(segments[0], gt) and _PAGE_COUNTER_RE.match(right) is not None


def _build_bbox_ybands(
    bbox_result: ExtractionResult | None,
    gt: GroundTruthCV,
) -> list[dict[str, Any]]:
    """Group `-bbox-layout` line blocks into co-linear horizontal y-bands."""
    if bbox_result is None or bbox_result.status != "OK" or not bbox_result.blocks:
        return []

    line_blocks = [b for b in bbox_result.blocks if b.get("kind") == "line"]
    if not line_blocks:
        return []

    bands: list[list[dict[str, Any]]] = []
    for block in sorted(line_blocks, key=lambda b: (int(b["page"]), (b["y0"] + b["y1"]) / 2.0, b["x0"])):
        y_mid = (float(block["y0"]) + float(block["y1"])) / 2.0
        page = int(block["page"])
        if bands and int(bands[-1][0]["page"]) == page:
            band_y_mid = (float(bands[-1][0]["y0"]) + float(bands[-1][0]["y1"])) / 2.0
            if abs(y_mid - band_y_mid) <= 3.0:
                bands[-1].append(block)
                continue
        bands.append([block])

    colinear_bands: list[dict[str, Any]] = []
    for band in bands:
        if len(band) < 2:
            continue
        sorted_band = sorted(band, key=lambda b: float(b["x0"]))
        texts = [str(b["text"]).strip() for b in sorted_band]
        if _is_right_aligned_meta_pair(texts, gt):
            continue
        gaps = [
            round(float(sorted_band[i + 1]["x0"]) - float(sorted_band[i]["x1"]), 2)
            for i in range(len(sorted_band) - 1)
        ]
        if any(gap >= 12.0 for gap in gaps):
            colinear_bands.append(
                {
                    "page": int(sorted_band[0]["page"]),
                    "y0": round(min(float(b["y0"]) for b in sorted_band), 2),
                    "y1": round(max(float(b["y1"]) for b in sorted_band), 2),
                    "segments": texts,
                    "x_clusters": [
                        [round(float(b["x0"]), 2), round(float(b["x1"]), 2)]
                        for b in sorted_band
                    ],
                    "gaps_pt": gaps,
                }
            )
    return colinear_bands


def _detect_horizontal_column_merges(
    res: ExtractionResult,
    lines: list[str],
    gt: GroundTruthCV,
    bbox_bands: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect lines merging multiple side-by-side columns horizontally."""
    merges: list[dict[str, Any]] = []
    seen_lines: set[int] = set()

    if res.engine == "pdftotext_bbox" and bbox_bands:
        for idx, band in enumerate(bbox_bands):
            joined = " ".join(band["segments"])
            matched_cols, _ = _map_segments_to_columns(band["segments"], gt)
            if not matched_cols:
                continue
            if any(c.startswith("header_col") for c in matched_cols):
                section = "header"
            elif any(c.startswith("skills_col") for c in matched_cols):
                section = "skills"
            else:
                section = _infer_section_from_context(joined, gt)
            merges.append(
                {
                    "line_index": idx,
                    "section": section,
                    "segments": band["segments"],
                    "matched_columns": matched_cols,
                    "detection_method": "bbox_colinear_x_clusters",
                    "x_clusters": band["x_clusters"],
                    "gaps_pt": band["gaps_pt"],
                    "raw_line": "    ".join(band["segments"]),
                }
            )
        return merges

    current_section = "header"
    lang_label_norm = normalize_text(f"{gt.languages_label}:", gt.lang)

    for idx, line in enumerate(lines):
        heading_sec = _match_heading_section(line, gt)
        if heading_sec is not None:
            current_section = heading_sec
            continue

        stripped = line.strip()
        if not stripped:
            continue

        # 1) Multi-space gap detection (>= 4 consecutive spaces between segments), gated on
        # mapping >= 2 distinct ground-truth columns/sections across >= 2 segments.
        segments = [seg.strip() for seg in _MULTI_SPACE_SPLIT_RE.split(stripped) if seg.strip()]
        if len(segments) >= 2 and not _is_right_aligned_meta_pair(segments, gt):
            matched_cols, _ = _map_segments_to_columns(segments, gt)
            if not matched_cols:
                continue

            section = current_section
            if any(c.startswith("header_col") for c in matched_cols):
                section = "header"
            elif any(c.startswith("skills_col") for c in matched_cols):
                section = "skills"

            bbox_match = None
            seg_norms = {normalize_text(s, gt.lang) for s in segments}
            for band in bbox_bands:
                band_norms = {normalize_text(s, gt.lang) for s in band["segments"]}
                if seg_norms & band_norms:
                    bbox_match = band
                    break

            entry: dict[str, Any] = {
                "line_index": idx,
                "section": section,
                "segments": segments,
                "matched_columns": matched_cols,
                "detection_method": "layout_and_bbox" if bbox_match else "layout_gap",
                "raw_line": stripped,
            }
            if bbox_match:
                entry["bbox_crosscheck"] = {
                    "x_clusters": bbox_match["x_clusters"],
                    "gaps_pt": bbox_match["gaps_pt"],
                }
            merges.append(entry)
            seen_lines.add(idx)
            continue

        # 2) Single-space column merges (e.g. pdfbox_sorted) restricted to Header and Skills
        # so multi-topic prose in Summary/Experience never false-positives.
        norm_line = normalize_text(stripped, gt.lang)
        if idx not in seen_lines and current_section in {"header", "skills"}:
            if norm_line.startswith(lang_label_norm) or norm_line.startswith("languages:") or norm_line.startswith("dil bilgisi:"):
                continue
            matched_cols = _map_segment_to_gt_columns(stripped, gt)
            header_hits = [c for c in matched_cols if c.startswith("header_col")] if current_section == "header" else []
            skill_hits = [c for c in matched_cols if c.startswith("skills_col")] if current_section == "skills" else []
            if len(header_hits) >= 2 or len(skill_hits) >= 2:
                merges.append(
                    {
                        "line_index": idx,
                        "section": "header" if len(header_hits) >= 2 else "skills",
                        "segments": [stripped],
                        "matched_columns": matched_cols,
                        "detection_method": "colinear_multi_column_text",
                        "raw_line": stripped,
                    }
                )

    return merges


def _is_body_content_line(line: str, gt: GroundTruthCV) -> bool:
    """Return True if a line carries actual CV body data rather than footer/outline/URL noise."""
    stripped = line.strip()
    if not stripped or stripped == "•" or _is_footer_line(stripped, gt):
        return False
    if _URL_SCHEME_RE.match(stripped):
        return False
    if _DATE_RANGE_RE.match(stripped):
        return True
    norm = normalize_text(stripped, gt.lang)
    if norm == normalize_text(gt.full_name, gt.lang):
        return False
    # Bare heading or skill category titles alone can come from Tika's trailing PDF outline.
    if _match_heading_section(stripped, gt) is not None:
        return False
    for group in gt.skills:
        if norm == normalize_text(str(group.get("category") or ""), gt.lang):
            return False
    return True


def _detect_footer_bleed_events(
    lines: list[str],
    gt: GroundTruthCV,
) -> list[dict[str, Any]]:
    """Detect running footer lines (`Nazmi Yücel Çan – CV`, `Page/Sayfa 1 / 1`) inside body flow."""
    events: list[dict[str, Any]] = []
    current_section: str | None = None

    for idx, line in enumerate(lines):
        heading_sec = _match_heading_section(line, gt)
        if heading_sec is not None:
            current_section = heading_sec
            continue

        if not _is_footer_line(line, gt):
            continue

        trailing_lines = lines[idx + 1 :]
        if not any(_is_body_content_line(later, gt) for later in trailing_lines):
            continue

        # Determine enclosing section from explicit heading or surrounding entity context.
        context_window = " ".join(lines[max(0, idx - 2) : min(len(lines), idx + 3)])
        section = current_section or _infer_section_from_context(context_window, gt)

        prev_nonempty = next((ln.strip() for ln in reversed(lines[:idx]) if ln.strip()), "")
        next_nonempty = next((ln.strip() for ln in trailing_lines if ln.strip()), "")
        events.append(
            {
                "line_index": idx,
                "footer_text": line.strip(),
                "section": section,
                "context_before": prev_nonempty,
                "context_after": next_nonempty,
            }
        )

    return events


def _audit_links(
    res: ExtractionResult,
    plain_text: str,
    gt: GroundTruthCV,
    global_annot_uris: set[str],
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Check which ground-truth URIs are absent from plain text and PDF link annotations."""
    # URLs are ASCII/protocol identifiers; use ASCII case folding ("I" -> "i", not "ı")
    # so uppercase "I" inside Turkish CV URLs does not mismatch _strip_url_core().
    ascii_plain = normalize_text(plain_text, lang="en")
    ascii_compact = re.sub(r"\s+", "", ascii_plain)
    engine_annot_uris = {
        _strip_url_core(str(link.get("uri") or ""))
        for link in res.links
        if link.get("uri")
    }
    annot_capable = res.engine in {"pymupdf_blocks", "tika_xml", "pdf_structure"}
    annot_reference_uris = engine_annot_uris if annot_capable else global_annot_uris

    hidden_link_urls: list[str] = []
    missing_annotation_urls: list[str] = []
    audit: list[dict[str, Any]] = []

    for rec in gt.expected_link_records:
        uri = rec["uri"]
        core = _strip_url_core(uri)
        in_plain_text = bool(core) and (core in ascii_plain or core in ascii_compact)
        exact_uri_in_text = unicodedata.normalize("NFKC", uri).lower() in ascii_plain
        in_engine_annots = core in engine_annot_uris
        in_pdf_annots = core in annot_reference_uris

        if not in_plain_text and uri not in hidden_link_urls:
            hidden_link_urls.append(uri)
        if not in_pdf_annots and uri not in missing_annotation_urls:
            missing_annotation_urls.append(uri)

        audit.append(
            {
                "uri": uri,
                "display": rec["display"],
                "source": rec["source"],
                "in_plain_text": in_plain_text,
                "exact_uri_in_text": exact_uri_in_text,
                "in_engine_annotations": in_engine_annots,
                "in_pdf_annotations": in_pdf_annots,
            }
        )

    return hidden_link_urls, missing_annotation_urls, audit


def analyze_extraction_integrity(
    gt: GroundTruthCV,
    extractions: dict[str, ExtractionResult],
) -> dict[str, IntegrityReport]:
    """Compare all engine ExtractionResults against GroundTruthCV without altering clean truth."""
    bbox_bands = _build_bbox_ybands(extractions.get("pdftotext_bbox"), gt)

    global_annot_uris: set[str] = set()
    for res in extractions.values():
        if res.status == "OK":
            for link in res.links:
                uri = str(link.get("uri") or "").strip()
                if uri:
                    global_annot_uris.add(_strip_url_core(uri))

    reports: dict[str, IntegrityReport] = {}
    expected_token_set = set(gt.canonical_tokens)

    for engine, res in extractions.items():
        if res.status != "OK":
            reports[engine] = IntegrityReport(
                engine=engine,
                status=res.status,
                error=res.error or res.metadata.get("reason"),
            )
            continue

        plain_text, lines = _extract_analysis_text_and_lines(res)
        corruptions = detect_ligature_and_encoding_corruptions(plain_text)

        extracted_tokens = set(tokenize_words(plain_text, lang=gt.lang))
        missing_tokens = [tok for tok in gt.canonical_tokens if tok not in extracted_tokens]
        matched_count = len(expected_token_set - set(missing_tokens))
        token_recall = (
            round(matched_count / len(expected_token_set), 4)
            if expected_token_set
            else 1.0
        )

        norm_flat = normalize_text(plain_text, lang=gt.lang, collapse_whitespace=True)
        inversions, anchor_positions, missing_anchors = _compute_reading_order_inversions(
            lines,
            norm_flat,
            gt,
        )
        merges = _detect_horizontal_column_merges(res, lines, gt, bbox_bands)
        bleeds = _detect_footer_bleed_events(lines, gt)
        hidden_urls, missing_annot_urls, link_audit = _audit_links(
            res,
            plain_text,
            gt,
            global_annot_uris,
        )

        reports[engine] = IntegrityReport(
            engine=engine,
            status="OK",
            token_recall=token_recall,
            missing_tokens=missing_tokens,
            reading_order_inversions=inversions,
            anchor_positions=anchor_positions,
            missing_anchors=missing_anchors,
            horizontal_column_merges=merges,
            footer_bleed_events=bleeds,
            ligature_or_encoding_corruptions=corruptions,
            hidden_link_urls=hidden_urls,
            missing_annotation_urls=missing_annot_urls,
            link_audit=link_audit,
        )

    return reports
