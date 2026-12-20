"""Canonical ground-truth CV loader reading n4yuc4-blog JSON data strictly read-only."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ats_sim import DEFAULT_BLOG_ROOT

_RENDERED_SOCIAL_PLATFORMS: tuple[str, ...] = ("LinkedIn", "GitHub", "Kaggle", "ORCID")
_SUPPORTED_LANGS: frozenset[str] = frozenset({"en", "tr"})


@dataclass
class GroundTruthCV:
    """Canonical CV data structure mirroring build.py and cv_pdf.html rendering rules."""

    lang: str
    blog_root: Path
    full_name: str
    first_name: str
    last_name: str
    title: str
    location: str
    email: str
    phone: str | None
    website_url: str
    website_display: str
    social_links: list[dict[str, str]]
    technical_profile: str
    skills: list[dict[str, Any]]
    skill_tokens: list[str]
    languages: list[dict[str, str]]
    experiences: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    publications: list[dict[str, Any]]
    education: list[dict[str, Any]]
    references: Any
    expected_headings: dict[str, str]
    expected_urls: list[str]
    expected_link_records: list[dict[str, str]]
    expected_ordered_anchors: list[str]
    footer_patterns: list[str]
    canonical_text: str
    canonical_tokens: list[str]
    languages_label: str = "Languages"
    raw_cv_data: dict[str, Any] = field(default_factory=dict)


def _read_json_file(path: Path, required: bool = False) -> Any:
    """Read a JSON file strictly read-only."""
    if not path.is_file():
        if required:
            raise FileNotFoundError(f"Required ground-truth JSON file not found: {path}")
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _get_lang_data_path(data_dir: Path, filename: str, lang: str) -> Path:
    """Mirror build.py _get_lang_file_path resolution rules."""
    if lang == "en":
        return data_dir / filename
    lang_path = data_dir / lang / filename
    if lang_path.is_file():
        return lang_path
    return data_dir / filename


def _load_publications_readonly(data_dir: Path, cv_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Mirror build.py _load_publications strictly offline using .publications_cache.json."""
    pub_urls = _read_json_file(data_dir / "publications.json")
    pub_cache = _read_json_file(data_dir / ".publications_cache.json") or {}

    if not pub_urls:
        return list(cv_data.get("publications") or [])

    items: list[dict[str, Any]] = []
    for url in pub_urls:
        if isinstance(url, str) and url in pub_cache:
            cached = dict(pub_cache[url])
            cached.setdefault("link", url)
            items.append(cached)
        elif isinstance(url, str):
            items.append(
                {
                    "title": "Unknown Title",
                    "authors": "",
                    "abstract": "",
                    "journal": "",
                    "year": "",
                    "link": url,
                }
            )
    return items


def _resolve_projects(cv_data: dict[str, Any], portfolio_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mirror build.py projects vs portfolioItems.json fallback rules."""
    if "projects" in cv_data:
        return list(cv_data["projects"])
    if "projeler" in cv_data:
        return list(cv_data["projeler"])
    return [
        {
            "title": item.get("title", ""),
            "description": item.get("description", ""),
            "techStack": item.get("techStack", ""),
            "slug": item.get("slug", ""),
            "links": list(item.get("links") or []),
        }
        for item in portfolio_items
    ]


def _extract_rendered_social_links(social_data: dict[str, Any]) -> list[dict[str, str]]:
    """Return header social links in the exact column/DOM order rendered by cv_pdf.html."""
    raw_links = social_data.get("links") or []
    ordered: list[dict[str, str]] = []
    for platform in _RENDERED_SOCIAL_PLATFORMS:
        for item in raw_links:
            if item.get("platform") == platform and item.get("url"):
                ordered.append(
                    {
                        "platform": platform,
                        "url": str(item["url"]),
                        "display": str(item.get("display") or item["url"]),
                    }
                )
    return ordered


def _build_expected_headings(
    lang: str,
    t: dict[str, str],
    technical_profile: str,
    skills: list[dict[str, Any]],
    experiences: list[dict[str, Any]],
    projects: list[dict[str, Any]],
    publications: list[dict[str, Any]],
    education: list[dict[str, Any]],
    references: Any,
) -> dict[str, str]:
    """Build expected section headings matching conditional blocks in cv_pdf.html."""
    headings: dict[str, str] = {}
    if technical_profile:
        headings["summary"] = t.get(
            "cv_summary_heading",
            "Technical Profile" if lang == "en" else "Teknik Profil",
        )
    if skills:
        headings["skills"] = t.get(
            "cv_skills_heading",
            "Skills" if lang == "en" else "Yetenekler",
        )
    if experiences:
        headings["experience"] = t.get(
            "cv_experience_heading",
            "Experience" if lang == "en" else "Mesleki Deneyim",
        )
    if projects:
        headings["projects"] = t.get(
            "cv_projects_heading",
            "Projects" if lang == "en" else "Projeler",
        )
    if publications:
        headings["publications"] = t.get(
            "cv_publications_heading",
            "Publications" if lang == "en" else "Yayınlar",
        )
    has_edu = any(edu.get("degree") and edu.get("institution") for edu in education)
    if has_edu:
        headings["education"] = t.get(
            "cv_education_heading",
            "Education" if lang == "en" else "Eğitim Bilgileri",
        )
    if references:
        headings["references"] = t.get(
            "cv_references_heading",
            "References" if lang == "en" else "Referanslar",
        )
    return headings


def _build_link_expectations(
    email: str,
    website_url: str,
    website_display: str,
    social_links: list[dict[str, str]],
    projects: list[dict[str, Any]],
    publications: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, str]]]:
    """Collect expected URIs and display labels rendered as <a> links in cv_pdf.html."""
    records: list[dict[str, str]] = []
    if email:
        records.append({"uri": f"mailto:{email}", "display": email, "source": "header"})
    if website_url:
        records.append(
            {
                "uri": website_url,
                "display": website_display or website_url,
                "source": "header",
            }
        )
    for item in social_links:
        records.append(
            {
                "uri": item["url"],
                "display": item["display"],
                "source": "header",
            }
        )
    for project in projects:
        for link in project.get("links") or []:
            url = str(link.get("url") or "").strip()
            if url:
                label = str(link.get("label") or "Link").strip()
                records.append(
                    {
                        "uri": url,
                        "display": f"[{label}]",
                        "source": "project",
                    }
                )
    for pub in publications:
        url = str(pub.get("link") or "").strip()
        if url:
            records.append({"uri": url, "display": "[Link]", "source": "publication"})

    unique_urls: list[str] = []
    seen: set[str] = set()
    for rec in records:
        if rec["uri"] not in seen:
            seen.add(rec["uri"])
            unique_urls.append(rec["uri"])
    return unique_urls, records


def _pick_unique_summary_anchor(technical_profile: str, header_text: str) -> str | None:
    """Select a short phrase from technical_profile that does not appear in the header."""
    words = technical_profile.split()
    if len(words) < 4:
        return technical_profile.strip() or None
    header_lower = header_text.lower()
    for idx in range(0, len(words) - 3):
        candidate = " ".join(words[idx : idx + 4])
        if candidate.lower() not in header_lower:
            return candidate
    return " ".join(words[:4])


def _build_ordered_anchors(
    full_name: str,
    title: str,
    location: str,
    email: str,
    website_display: str,
    social_links: list[dict[str, str]],
    technical_profile: str,
    skills: list[dict[str, Any]],
    languages: list[dict[str, str]],
    experiences: list[dict[str, Any]],
    projects: list[dict[str, Any]],
    publications: list[dict[str, Any]],
    education: list[dict[str, Any]],
    expected_headings: dict[str, str],
    t: dict[str, str],
) -> list[str]:
    """Build ordered canonical body anchors for Kendall-tau reading-order checks."""
    anchors: list[str] = []

    def add(value: str | None) -> None:
        cleaned = (value or "").strip()
        if cleaned and cleaned not in anchors:
            anchors.append(cleaned)

    add(full_name)
    add(email)
    if social_links:
        add(social_links[-1]["display"])
    elif website_display:
        add(website_display)

    if "summary" in expected_headings:
        add(expected_headings["summary"])
        summary_anchor = _pick_unique_summary_anchor(
            technical_profile,
            f"{full_name} {title} {location}",
        )
        add(summary_anchor)

    if "skills" in expected_headings:
        add(expected_headings["skills"])
        for group in skills:
            add(group.get("category"))
        if languages:
            lang_label = t.get("cv_languages_label", "Languages")
            first_lang = languages[0]
            add(f"{lang_label}: {first_lang.get('language', '')}")

    if "experience" in expected_headings:
        add(expected_headings["experience"])
        for exp in experiences:
            add(exp.get("company"))
            start_d = str(exp.get("startDate") or "").strip()
            end_d = str(exp.get("endDate") or "").strip()
            if start_d and end_d:
                add(f"{start_d} – {end_d}")

    if "projects" in expected_headings:
        add(expected_headings["projects"])
        for project in projects:
            add(project.get("title"))

    if "publications" in expected_headings:
        add(expected_headings["publications"])
        for pub in publications:
            add(pub.get("title"))

    if "education" in expected_headings:
        add(expected_headings["education"])
        for edu in education:
            if not (edu.get("degree") and edu.get("institution")):
                continue
            add(edu.get("institution"))
            start_y = str(edu.get("startYear") or "").strip()
            end_y = str(edu.get("endYear") or "").strip()
            if start_y and end_y:
                add(f"{start_y} – {end_y}")

    return anchors


def _build_canonical_text(
    lang: str,
    full_name: str,
    title: str,
    location: str,
    email: str,
    website_display: str,
    social_links: list[dict[str, str]],
    technical_profile: str,
    skills: list[dict[str, Any]],
    languages: list[dict[str, str]],
    experiences: list[dict[str, Any]],
    projects: list[dict[str, Any]],
    publications: list[dict[str, Any]],
    education: list[dict[str, Any]],
    references: Any,
    expected_headings: dict[str, str],
    t: dict[str, str],
) -> str:
    """Assemble plain canonical text mirroring every rendered element of cv_pdf.html."""
    lines: list[str] = [full_name]
    header_sub = f"{title} • {location}" if location else title
    if header_sub:
        lines.append(header_sub)
    if email:
        lines.append(email)
    if website_display:
        lines.append(website_display)
    for item in social_links:
        lines.append(item["display"])

    if "summary" in expected_headings:
        lines.append(expected_headings["summary"])
        lines.append(technical_profile)

    if "skills" in expected_headings:
        lines.append(expected_headings["skills"])
        for group in skills:
            lines.append(str(group.get("category") or ""))
            skill_items = [str(s) for s in (group.get("skill_list") or [])]
            if skill_items:
                lines.append(", ".join(skill_items))
        if languages:
            lang_label = t.get("cv_languages_label", "Languages")
            formatted_langs = ", ".join(
                f"{item.get('language', '')} ({item.get('level', '')})"
                for item in languages
            )
            lines.append(f"{lang_label}: {formatted_langs}")

    if "experience" in expected_headings:
        lines.append(expected_headings["experience"])
        cv_at = t.get("cv_at", "at" if lang == "en" else "bünyesinde")
        for exp in experiences:
            if lang == "tr":
                role_line = f"{exp.get('company', '')} {cv_at} {exp.get('title', '')}"
            else:
                role_line = f"{exp.get('title', '')} {cv_at} {exp.get('company', '')}"
            lines.append(f"{role_line} {exp.get('startDate', '')} – {exp.get('endDate', '')}".strip())
            desc = exp.get("description")
            if isinstance(desc, str) and desc:
                lines.append(desc)
            elif isinstance(desc, list):
                lines.extend(str(item) for item in desc if item)

    if "projects" in expected_headings:
        lines.append(expected_headings["projects"])
        for project in projects:
            link_labels = " ".join(
                f"[{link.get('label', 'Link')}]"
                for link in (project.get("links") or [])
                if link.get("url")
            )
            title_line = str(project.get("title") or "")
            if link_labels:
                title_line = f"{title_line} {link_labels}"
            lines.append(title_line)
            if project.get("techStack"):
                lines.append(f"({project['techStack']})")
            desc = project.get("description")
            if isinstance(desc, str) and desc:
                lines.append(desc)
            elif isinstance(desc, list):
                lines.extend(str(item) for item in desc if item)

    if "publications" in expected_headings:
        lines.append(expected_headings["publications"])
        for pub in publications:
            parts = [str(pub.get("title") or "")]
            if pub.get("authors"):
                parts.append(f"— {pub['authors']}")
            journal_parts = str(pub.get("journal") or "")
            if pub.get("year"):
                journal_parts = f"{journal_parts} ({pub['year']})".strip()
            if journal_parts:
                parts.append(f"— {journal_parts}")
            if pub.get("link"):
                parts.append("[Link]")
            lines.append(" ".join(p for p in parts if p))

    if "education" in expected_headings:
        lines.append(expected_headings["education"])
        cv_in = t.get("cv_in", "in")
        cv_gpa = t.get("cv_gpa", "GPA" if lang == "en" else "GNO")
        for edu in education:
            if not (edu.get("degree") and edu.get("institution")):
                continue
            if lang == "tr":
                deg_part = f"{edu.get('field', '')} - {edu.get('degree', '')}".strip(" -")
            else:
                deg_part = (
                    f"{edu.get('degree', '')} {cv_in} {edu.get('field', '')}"
                    if edu.get("field")
                    else str(edu.get("degree", ""))
                )
            gpa_part = f"({cv_gpa}: {edu['gpa']})" if edu.get("gpa") else ""
            edu_line = (
                f"{deg_part} — {edu.get('institution', '')} {gpa_part} "
                f"{edu.get('startYear', '')} – {edu.get('endYear', '')}"
            )
            lines.append(re.sub(r"\s+", " ", edu_line).strip())

    if "references" in expected_headings:
        lines.append(expected_headings["references"])
        lines.append(
            t.get(
                "cv_references_upon_request",
                "References available upon request."
                if lang == "en"
                else "Referanslar talep halinde iletilecektir.",
            )
        )

    return "\n".join(line for line in lines if line.strip())


def load_ground_truth(
    lang: str = "en",
    blog_root: Path = DEFAULT_BLOG_ROOT,
) -> GroundTruthCV:
    """Load canonical CV ground truth from `<blog_root>/data` without modifying any files."""
    resolved_lang = lang.strip().lower()
    if resolved_lang not in _SUPPORTED_LANGS:
        raise ValueError(
            f"Unsupported language {lang!r}; expected one of {sorted(_SUPPORTED_LANGS)}"
        )

    root = Path(blog_root)
    data_dir = root / "data"
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Blog data directory not found: {data_dir}")

    cv_data = _read_json_file(
        _get_lang_data_path(data_dir, "cvData.json", resolved_lang),
        required=True,
    )
    social_data = _read_json_file(
        _get_lang_data_path(data_dir, "socialLinks.json", resolved_lang),
    ) or {}
    portfolio_items = _read_json_file(
        _get_lang_data_path(data_dir, "portfolioItems.json", resolved_lang),
    ) or []
    translations_all = _read_json_file(data_dir / "translations.json") or {}
    t = dict(translations_all.get(resolved_lang) or {})

    personal = cv_data.get("personalInfo") or {}
    first_name = str(personal.get("firstName") or "").strip()
    last_name = str(personal.get("lastName") or "").strip()
    full_name = f"{first_name} {last_name}".strip()
    title = str(personal.get("title") or "").strip()
    location = str(personal.get("location") or "").strip()
    phone = personal.get("phone") or social_data.get("phone") or None

    email = str(social_data.get("email") or personal.get("email") or "").strip()
    website = social_data.get("website") or {}
    website_url = str(website.get("url") or "").strip()
    website_display = str(website.get("display") or "").strip()
    social_links = _extract_rendered_social_links(social_data)

    technical_profile = str(
        cv_data.get("technicalProfile") or cv_data.get("professionalSummary") or ""
    ).strip()
    skills = list(cv_data.get("skills") or [])
    skill_tokens: list[str] = []
    for group in skills:
        for skill in group.get("skill_list") or []:
            skill_str = str(skill).strip()
            if skill_str:
                skill_tokens.append(skill_str)

    languages = list(cv_data.get("languages") or [])
    experiences = list(cv_data.get("experiences") or [])
    projects = _resolve_projects(cv_data, portfolio_items)
    publications = _load_publications_readonly(data_dir, cv_data)
    education = list(cv_data.get("education") or [])
    references = cv_data.get("references")

    expected_headings = _build_expected_headings(
        lang=resolved_lang,
        t=t,
        technical_profile=technical_profile,
        skills=skills,
        experiences=experiences,
        projects=projects,
        publications=publications,
        education=education,
        references=references,
    )
    expected_urls, expected_link_records = _build_link_expectations(
        email=email,
        website_url=website_url,
        website_display=website_display,
        social_links=social_links,
        projects=projects,
        publications=publications,
    )
    expected_ordered_anchors = _build_ordered_anchors(
        full_name=full_name,
        title=title,
        location=location,
        email=email,
        website_display=website_display,
        social_links=social_links,
        technical_profile=technical_profile,
        skills=skills,
        languages=languages,
        experiences=experiences,
        projects=projects,
        publications=publications,
        education=education,
        expected_headings=expected_headings,
        t=t,
    )

    page_label = "Page" if resolved_lang == "en" else "Sayfa"
    footer_patterns = [
        f"{full_name} – CV",
        f"{full_name} - CV",
        f"{page_label} 1 / 1",
    ]

    canonical_text = _build_canonical_text(
        lang=resolved_lang,
        full_name=full_name,
        title=title,
        location=location,
        email=email,
        website_display=website_display,
        social_links=social_links,
        technical_profile=technical_profile,
        skills=skills,
        languages=languages,
        experiences=experiences,
        projects=projects,
        publications=publications,
        education=education,
        references=references,
        expected_headings=expected_headings,
        t=t,
    )

    from ats_sim.analyzers.integrity import tokenize_words

    seen_tokens: set[str] = set()
    canonical_tokens: list[str] = []
    for tok in tokenize_words(canonical_text, lang=resolved_lang):
        if tok not in seen_tokens:
            seen_tokens.add(tok)
            canonical_tokens.append(tok)

    return GroundTruthCV(
        lang=resolved_lang,
        blog_root=root,
        full_name=full_name,
        first_name=first_name,
        last_name=last_name,
        title=title,
        location=location,
        email=email,
        phone=phone,
        website_url=website_url,
        website_display=website_display,
        social_links=social_links,
        technical_profile=technical_profile,
        skills=skills,
        skill_tokens=skill_tokens,
        languages=languages,
        experiences=experiences,
        projects=projects,
        publications=publications,
        education=education,
        references=references,
        expected_headings=expected_headings,
        expected_urls=expected_urls,
        expected_link_records=expected_link_records,
        expected_ordered_anchors=expected_ordered_anchors,
        footer_patterns=footer_patterns,
        canonical_text=canonical_text,
        canonical_tokens=canonical_tokens,
        languages_label=t.get(
            "cv_languages_label",
            "Languages" if resolved_lang == "en" else "Dil Bilgisi",
        ),
        raw_cv_data=cv_data,
    )
