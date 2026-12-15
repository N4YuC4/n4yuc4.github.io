"""Poppler CLI PDF extractors (pdftotext variants, pdfinfo, and pdffonts)."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from lxml import etree

from ats_sim.extractors.base import (
    ExtractionResult,
    error_result,
    skipped_result,
    split_lines,
)

_PDFTOTEXT_SPECS: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("pdftotext_default", (), True),
    ("pdftotext_layout", ("-layout",), False),
    ("pdftotext_raw", ("-raw",), True),
    ("pdftotext_bbox", ("-bbox-layout",), True),
)

_PDFFONTS_RIGHT_RE = re.compile(
    r"^(?P<head>.+?)\s+(?P<encoding>\S+)\s+(?P<emb>yes|no)\s+(?P<sub>yes|no)\s+(?P<uni>yes|no)\s+(?P<obj>\d+\s+\d+)\s*$"
)
_PDFFONTS_SEP_RE = re.compile(r"^-{2,}(?:\s+-{2,})+\s*$")


def _localname(element: etree._Element) -> str:
    """Return the local XML tag name without namespace or non-element errors."""
    if not isinstance(element.tag, str):
        return ""
    return etree.QName(element).localname


def _run_poppler_cmd(args: list[str], timeout: int = 30) -> tuple[str | None, str | None]:
    """Execute a Poppler CLI command and return ``(stdout, error_message)``."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return None, str(exc)

    if proc.returncode != 0:
        err = proc.stderr.strip() or f"Command exited with status {proc.returncode}"
        return None, err

    return proc.stdout, None


def parse_pdfinfo(output: str) -> dict[str, str]:
    """Parse ``pdfinfo`` colon-delimited key-value lines into a dictionary."""
    info: dict[str, str] = {}
    for line in output.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        cleaned_key = key.strip()
        if cleaned_key:
            info[cleaned_key] = value.strip()
    return info


def parse_pdffonts(output: str) -> list[dict[str, Any]]:
    """Parse ``pdffonts`` tabular output into structured font records."""
    lines = output.splitlines()
    sep_idx: int | None = None
    for idx, line in enumerate(lines):
        if _PDFFONTS_SEP_RE.match(line):
            sep_idx = idx
            break

    if sep_idx is None:
        return []

    spans = [(m.start(), m.end()) for m in re.finditer(r"-+", lines[sep_idx])]
    fonts: list[dict[str, Any]] = []

    for line in lines[sep_idx + 1 :]:
        if not line.strip():
            continue

        parsed = _parse_pdffonts_row(line, spans)
        if parsed is not None:
            fonts.append(parsed)

    return fonts


def _parse_pdffonts_row(
    line: str,
    spans: list[tuple[int, int]],
) -> dict[str, Any] | None:
    """Parse one row of ``pdffonts`` output using separator spans with right-anchored fallback."""
    if len(spans) >= 7:
        emb_slice = line[spans[3][0] : spans[3][1]].strip()
        sub_slice = line[spans[4][0] : spans[4][1]].strip()
        uni_slice = line[spans[5][0] : spans[5][1]].strip()
        if emb_slice in {"yes", "no"} and sub_slice in {"yes", "no"} and uni_slice in {"yes", "no"}:
            return {
                "name": line[spans[0][0] : spans[0][1]].strip(),
                "type": line[spans[1][0] : spans[1][1]].strip(),
                "encoding": line[spans[2][0] : spans[2][1]].strip(),
                "emb": emb_slice == "yes",
                "sub": sub_slice == "yes",
                "uni": uni_slice == "yes",
                "object_id": " ".join(line[spans[6][0] :].split()),
            }

    match = _PDFFONTS_RIGHT_RE.match(line)
    if match is None:
        return None

    head_parts = match.group("head").split(None, 1)
    name = head_parts[0] if head_parts else ""
    font_type = head_parts[1].strip() if len(head_parts) > 1 else ""
    return {
        "name": name,
        "type": font_type,
        "encoding": match.group("encoding"),
        "emb": match.group("emb") == "yes",
        "sub": match.group("sub") == "yes",
        "uni": match.group("uni") == "yes",
        "object_id": " ".join(match.group("obj").split()),
    }


def collect_pdfinfo(pdf_path: Path) -> tuple[dict[str, str], str | None]:
    """Run ``pdfinfo`` on ``pdf_path`` and return ``(parsed_info, error_or_none)``."""
    if shutil.which("pdfinfo") is None:
        return {}, "pdfinfo not found on PATH"
    stdout, err = _run_poppler_cmd(["pdfinfo", str(pdf_path)])
    if err is not None or stdout is None:
        return {}, err or "pdfinfo failed"
    return parse_pdfinfo(stdout), None


def collect_pdffonts(pdf_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    """Run ``pdffonts`` on ``pdf_path`` and return ``(font_records, error_or_none)``."""
    if shutil.which("pdffonts") is None:
        return [], "pdffonts not found on PATH"
    stdout, err = _run_poppler_cmd(["pdffonts", str(pdf_path)])
    if err is not None or stdout is None:
        return [], err or "pdffonts failed"
    return parse_pdffonts(stdout), None


def _parse_bbox_layout_xhtml(
    xhtml: str,
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    """Parse ``pdftotext -bbox-layout`` XHTML into spatial line/word blocks."""
    root = etree.fromstring(xhtml.encode("utf-8"))
    blocks: list[dict[str, Any]] = []
    line_texts: list[str] = []
    pages_meta: list[dict[str, Any]] = []

    page_elements = [el for el in root.iter() if _localname(el) == "page"]
    for page_num, page_el in enumerate(page_elements, start=1):
        pages_meta.append(
            {
                "page": page_num,
                "width": float(page_el.attrib.get("width", 0.0)),
                "height": float(page_el.attrib.get("height", 0.0)),
            }
        )
        for line_el in page_el.iter():
            if _localname(line_el) != "line":
                continue

            word_blocks: list[dict[str, Any]] = []
            for word_el in line_el.iter():
                if _localname(word_el) != "word":
                    continue
                word_text = "".join(word_el.itertext()).strip()
                if not word_text:
                    continue
                word_blocks.append(
                    {
                        "page": page_num,
                        "x0": float(word_el.attrib["xMin"]),
                        "y0": float(word_el.attrib["yMin"]),
                        "x1": float(word_el.attrib["xMax"]),
                        "y1": float(word_el.attrib["yMax"]),
                        "text": word_text,
                        "kind": "word",
                    }
                )

            if not word_blocks:
                continue

            line_text = " ".join(wb["text"] for wb in word_blocks)
            line_texts.append(line_text)
            blocks.append(
                {
                    "page": page_num,
                    "x0": float(line_el.attrib["xMin"]),
                    "y0": float(line_el.attrib["yMin"]),
                    "x1": float(line_el.attrib["xMax"]),
                    "y1": float(line_el.attrib["yMax"]),
                    "text": line_text,
                    "kind": "line",
                }
            )
            blocks.extend(word_blocks)

    return blocks, line_texts, pages_meta


def extract_poppler(pdf_path: Path) -> dict[str, ExtractionResult]:
    """Run Poppler extractors and metadata tools on a PDF.

    Returns a dictionary keyed by ``pdftotext_default``, ``pdftotext_layout``,
    ``pdftotext_raw``, and ``pdftotext_bbox``.
    """
    engine_keys = [spec[0] for spec in _PDFTOTEXT_SPECS]
    target_pdf = Path(pdf_path)

    if not target_pdf.is_file():
        return {
            key: error_result(key, f"PDF file not found: {target_pdf}")
            for key in engine_keys
        }

    if shutil.which("pdftotext") is None:
        return {
            key: skipped_result(key, "pdftotext not found on PATH")
            for key in engine_keys
        }

    pdfinfo_data, pdfinfo_err = collect_pdfinfo(target_pdf)
    pdffonts_data, pdffonts_err = collect_pdffonts(target_pdf)

    shared_meta: dict[str, Any] = {
        "pdfinfo": pdfinfo_data,
        "pdffonts": pdffonts_data,
    }
    if pdfinfo_err is not None:
        shared_meta["pdfinfo_error"] = pdfinfo_err
    if pdffonts_err is not None:
        shared_meta["pdffonts_error"] = pdffonts_err

    results: dict[str, ExtractionResult] = {}
    for engine, flags, strip_each in _PDFTOTEXT_SPECS:
        cmd = ["pdftotext", *flags, str(target_pdf), "-"]
        stdout, err = _run_poppler_cmd(cmd)
        if err is not None or stdout is None:
            results[engine] = error_result(
                engine,
                err or "pdftotext failed",
                metadata=dict(shared_meta),
            )
            continue

        meta = dict(shared_meta)
        if engine == "pdftotext_bbox":
            try:
                blocks, line_texts, pages_meta = _parse_bbox_layout_xhtml(stdout)
            except (etree.XMLSyntaxError, KeyError, ValueError) as exc:
                results[engine] = error_result(
                    engine,
                    f"Failed to parse pdftotext -bbox-layout XML: {exc}",
                    metadata=meta,
                )
                continue
            meta["xhtml"] = stdout
            meta["pages"] = pages_meta
            meta["line_count"] = len(line_texts)
            meta["word_count"] = sum(1 for b in blocks if b["kind"] == "word")
            results[engine] = ExtractionResult(
                engine=engine,
                status="OK",
                raw_text="\n".join(line_texts),
                lines=line_texts,
                blocks=blocks,
                metadata=meta,
            )
        else:
            results[engine] = ExtractionResult(
                engine=engine,
                status="OK",
                raw_text=stdout,
                lines=split_lines(stdout, strip_each=strip_each),
                metadata=meta,
            )

    return results
