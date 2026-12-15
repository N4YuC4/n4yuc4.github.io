"""Real Java PDFBox 3.0.8 and Apache Tika 3.4.0 PDF extractors."""

import shutil
import subprocess
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
import requests

from ats_sim.extractors.base import (
    ExtractionResult,
    error_result,
    skipped_result,
    split_lines,
)
from ats_sim.jar_manager import DEFAULT_CACHE_DIR, ensure_jars

_PDFBOX_CONSOLE_NOTICE = "The encoding parameter is ignored when writing to the console."

_ENGINE_SPECS: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    ("pdfbox_raw", "pdfbox", ("export:text", "-i", "{pdf}", "-console"), False),
    (
        "pdfbox_sorted",
        "pdfbox",
        ("export:text", "-i", "{pdf}", "-console", "-sort"),
        False,
    ),
    ("tika_text", "tika", ("--text", "{pdf}"), False),
    ("tika_xml", "tika", ("--xml", "{pdf}"), True),
)


def _strip_pdfbox_console_notice(text: str) -> tuple[str, str | None]:
    """Remove PDFBox CLI's -console notice line from stdout when present."""
    if not text.startswith(_PDFBOX_CONSOLE_NOTICE):
        return text, None
    remainder = text[len(_PDFBOX_CONSOLE_NOTICE) :]
    if remainder.startswith("\r\n"):
        remainder = remainder[2:]
    elif remainder.startswith("\n"):
        remainder = remainder[1:]
    return remainder, _PDFBOX_CONSOLE_NOTICE


def _parse_tika_xhtml(xhtml: str) -> tuple[list[str], list[dict[str, str]], dict[str, Any]]:
    """Strip XHTML tags into lines and extract <meta>/<a> metadata via BeautifulSoup."""
    soup = BeautifulSoup(xhtml, "lxml-xml")
    tika_meta: dict[str, str | list[str]] = {}
    for meta in soup.find_all("meta"):
        name = meta.get("name")
        content = meta.get("content")
        if not name or content is None:
            continue
        if name in tika_meta:
            existing = tika_meta[name]
            if isinstance(existing, list):
                existing.append(content)
            else:
                tika_meta[name] = [existing, content]
        else:
            tika_meta[name] = content

    links = [
        {"uri": str(anchor["href"]), "text": anchor.get_text(" ", strip=True)}
        for anchor in soup.find_all("a", href=True)
    ]

    content_root = soup.body if soup.body is not None else soup
    plain_text = content_root.get_text("\n")
    lines = split_lines(plain_text)
    extra_meta: dict[str, Any] = {
        "xhtml": xhtml,
        "plain_text": plain_text,
        "tika_meta": tika_meta,
    }
    return lines, links, extra_meta


def _run_java_engine(
    engine: str,
    jar_path: Path,
    args: tuple[str, ...],
    pdf_path: Path,
    is_xml: bool,
    timeout: int = 60,
) -> ExtractionResult:
    """Invoke a single PDFBox or Tika CLI command and normalize its output."""
    resolved_args = [str(pdf_path) if arg == "{pdf}" else arg for arg in args]
    cmd = ["java", "-jar", str(jar_path), *resolved_args]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return error_result(engine, str(exc))

    stderr = proc.stderr.strip()
    if proc.returncode != 0:
        return error_result(
            engine,
            stderr or f"Command exited with status {proc.returncode}",
            metadata={"returncode": proc.returncode, "stderr": stderr},
        )

    raw_text = proc.stdout
    metadata: dict[str, Any] = {"returncode": 0}
    if stderr:
        metadata["stderr"] = stderr

    if engine.startswith("pdfbox"):
        raw_text, cli_notice = _strip_pdfbox_console_notice(raw_text)
        if cli_notice is not None:
            metadata["cli_notice"] = cli_notice

    if is_xml:
        lines, links, xml_meta = _parse_tika_xhtml(raw_text)
        metadata.update(xml_meta)
    else:
        lines = split_lines(raw_text)
        links = []

    return ExtractionResult(
        engine=engine,
        status="OK",
        raw_text=raw_text,
        lines=lines,
        links=links,
        metadata=metadata,
    )


def extract_pdfbox_tika(
    pdf_path: Path,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    no_java: bool = False,
    skip_download: bool = False,
) -> dict[str, ExtractionResult]:
    """Run Apache PDFBox 3.0.8 and Apache Tika 3.4.0 extractors on a PDF.

    Returns a dictionary keyed by ``pdfbox_raw``, ``pdfbox_sorted``,
    ``tika_text``, and ``tika_xml``.
    """
    engine_keys = [spec[0] for spec in _ENGINE_SPECS]

    if no_java:
        return {
            key: skipped_result(key, "Java extraction disabled (--no-java)")
            for key in engine_keys
        }

    if shutil.which("java") is None:
        return {
            key: skipped_result(key, "Java runtime not found on PATH")
            for key in engine_keys
        }

    target_pdf = Path(pdf_path)
    if not target_pdf.is_file():
        return {
            key: error_result(key, f"PDF file not found: {target_pdf}")
            for key in engine_keys
        }

    resolved_cache_dir = DEFAULT_CACHE_DIR if cache_dir is None else Path(cache_dir)
    try:
        jars = ensure_jars(cache_dir=resolved_cache_dir, skip_download=skip_download)
    except requests.RequestException as exc:
        return {
            key: error_result(key, f"Failed to download Java extractor JARs: {exc}")
            for key in engine_keys
        }

    results: dict[str, ExtractionResult] = {}
    for engine, jar_key, args, is_xml in _ENGINE_SPECS:
        jar_path = jars.get(jar_key)
        if jar_path is None:
            results[engine] = skipped_result(
                engine,
                f"Missing {jar_key} JAR in {resolved_cache_dir} with skip_download=True",
            )
            continue
        results[engine] = _run_java_engine(
            engine=engine,
            jar_path=jar_path,
            args=args,
            pdf_path=target_pdf,
            is_xml=is_xml,
        )

    return results
