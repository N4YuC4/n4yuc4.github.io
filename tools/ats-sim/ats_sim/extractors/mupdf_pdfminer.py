"""PyMuPDF and pdfminer.six PDF extractors."""

from pathlib import Path
from typing import Any

import pymupdf
from pdfminer.high_level import extract_text as pdfminer_extract_text

from ats_sim.extractors.base import ExtractionResult, error_result, split_lines


def _extract_pymupdf(pdf_path: Path) -> ExtractionResult:
    """Extract spatial text blocks, font spans, and link annotations via PyMuPDF."""
    doc = None
    try:
        doc = pymupdf.open(str(pdf_path))
        blocks: list[dict[str, Any]] = []
        links: list[dict[str, str]] = []
        page_texts: list[str] = []
        pages_meta: list[dict[str, Any]] = []
        unique_fonts: set[str] = set()
        image_block_count = 0

        for page_num, page in enumerate(doc, start=1):
            page_dict = page.get_text("dict")
            pages_meta.append(
                {
                    "page": page_num,
                    "width": float(page_dict.get("width", page.rect.width)),
                    "height": float(page_dict.get("height", page.rect.height)),
                }
            )
            page_texts.append(page.get_text("text"))

            for raw_block in page_dict.get("blocks", []):
                if raw_block.get("type") != 0:
                    if raw_block.get("type") == 1:
                        image_block_count += 1
                    continue

                block_lines: list[dict[str, Any]] = []
                block_spans: list[dict[str, Any]] = []
                line_strings: list[str] = []

                for raw_line in raw_block.get("lines", []):
                    line_spans: list[dict[str, Any]] = []
                    for raw_span in raw_line.get("spans", []):
                        font_name = str(raw_span.get("font", ""))
                        if font_name:
                            unique_fonts.add(font_name)
                        span_record = {
                            "text": str(raw_span.get("text", "")),
                            "font": font_name,
                            "size": round(float(raw_span.get("size", 0.0)), 3),
                            "flags": int(raw_span.get("flags", 0)),
                            "color": int(raw_span.get("color", 0)),
                            "bbox": [float(coord) for coord in raw_span.get("bbox", (0, 0, 0, 0))],
                        }
                        line_spans.append(span_record)
                        block_spans.append(span_record)

                    line_text = "".join(span["text"] for span in line_spans)
                    line_strings.append(line_text)
                    block_lines.append(
                        {
                            "text": line_text,
                            "bbox": [float(coord) for coord in raw_line.get("bbox", (0, 0, 0, 0))],
                            "spans": line_spans,
                        }
                    )

                x0, y0, x1, y1 = [float(coord) for coord in raw_block.get("bbox", (0, 0, 0, 0))]
                blocks.append(
                    {
                        "page": page_num,
                        "number": int(raw_block.get("number", 0)),
                        "type": "text",
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "text": "\n".join(line_strings),
                        "spans": block_spans,
                        "lines": block_lines,
                    }
                )

            for raw_link in page.get_links():
                uri = raw_link.get("uri")
                if not uri:
                    continue
                rect = raw_link.get("from")
                anchor_text = page.get_textbox(rect).strip() if rect is not None else ""
                links.append(
                    {
                        "uri": str(uri),
                        "text": anchor_text,
                        "page": str(page_num),
                    }
                )

        raw_text = "\n".join(page_texts)
        return ExtractionResult(
            engine="pymupdf_blocks",
            status="OK",
            raw_text=raw_text,
            lines=split_lines(raw_text),
            blocks=blocks,
            links=links,
            metadata={
                "page_count": len(pages_meta),
                "pages": pages_meta,
                "block_count": len(blocks),
                "image_block_count": image_block_count,
                "fonts": sorted(unique_fonts),
            },
        )
    except Exception as exc:
        return error_result("pymupdf_blocks", str(exc))
    finally:
        if doc is not None:
            doc.close()


def _extract_pdfminer(pdf_path: Path) -> ExtractionResult:
    """Extract text via pdfminer.six with default LAParams."""
    try:
        raw_text = pdfminer_extract_text(str(pdf_path)) or ""
    except Exception as exc:
        return error_result("pdfminer_default", str(exc))

    return ExtractionResult(
        engine="pdfminer_default",
        status="OK",
        raw_text=raw_text,
        lines=split_lines(raw_text),
        metadata={"char_count": len(raw_text)},
    )


def extract_mupdf_pdfminer(pdf_path: Path) -> dict[str, ExtractionResult]:
    """Run PyMuPDF and pdfminer.six extractors on a PDF.

    Returns a dictionary keyed by ``pymupdf_blocks`` and ``pdfminer_default``.
    """
    target_pdf = Path(pdf_path)
    if not target_pdf.is_file():
        msg = f"PDF file not found: {target_pdf}"
        return {
            "pymupdf_blocks": error_result("pymupdf_blocks", msg),
            "pdfminer_default": error_result("pdfminer_default", msg),
        }

    return {
        "pymupdf_blocks": _extract_pymupdf(target_pdf),
        "pdfminer_default": _extract_pdfminer(target_pdf),
    }
