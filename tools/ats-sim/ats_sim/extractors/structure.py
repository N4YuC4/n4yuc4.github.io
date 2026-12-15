"""PDF structure, tag tree, metadata, font CMap, and image-ratio inspector."""

from collections import Counter
from pathlib import Path
from typing import Any

import pypdf
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

from ats_sim.extractors.base import ExtractionResult, error_result, split_lines
from ats_sim.extractors.poppler import collect_pdffonts, collect_pdfinfo


def _resolve_object(obj: Any) -> Any:
    """Dereference pypdf IndirectObject instances safely."""
    if isinstance(obj, IndirectObject):
        return obj.get_object()
    return obj


def _walk_struct_tree(
    node: Any,
    tag_counts: Counter[str],
    visited: set[tuple[int, int]],
) -> int:
    """Recursively traverse /StructTreeRoot and return total structure element count."""
    if isinstance(node, IndirectObject):
        ref_key = (node.idnum, node.generation)
        if ref_key in visited:
            return 0
        visited.add(ref_key)
        node = node.get_object()

    if isinstance(node, (ArrayObject, list)):
        return sum(_walk_struct_tree(item, tag_counts, visited) for item in node)

    if not isinstance(node, (DictionaryObject, dict)):
        return 0

    count = 0
    node_type = str(node.get("/Type", ""))
    if "/S" in node or node_type == "/StructElem":
        tag_name = str(node.get("/S", "")).lstrip("/")
        if tag_name:
            tag_counts[tag_name] += 1
        count += 1

    kids = node.get("/K")
    if kids is not None:
        count += _walk_struct_tree(kids, tag_counts, visited)

    return count


def _extract_page_links(page: Any, page_num: int) -> list[dict[str, str]]:
    """Extract URI link annotations from a single pypdf page object."""
    links: list[dict[str, str]] = []
    annots = _resolve_object(page.get("/Annots"))
    if not annots:
        return links

    for annot_ref in annots:
        annot = _resolve_object(annot_ref)
        if not isinstance(annot, (DictionaryObject, dict)):
            continue
        if str(annot.get("/Subtype", "")) != "/Link":
            continue
        action = _resolve_object(annot.get("/A"))
        if not isinstance(action, (DictionaryObject, dict)):
            continue
        uri = action.get("/URI")
        if uri is not None:
            links.append({"uri": str(uri), "page": str(page_num)})
    return links


def _count_container_images(
    container: Any,
    visited: set[tuple[int, int]],
) -> int:
    """Count image XObjects under a page or Form XObject without decoding pixels."""
    resolved_container = _resolve_object(container)
    if not isinstance(resolved_container, (DictionaryObject, dict)):
        return 0

    resources = _resolve_object(resolved_container.get("/Resources"))
    if not isinstance(resources, (DictionaryObject, dict)):
        return 0

    xobjects = _resolve_object(resources.get("/XObject"))
    if not isinstance(xobjects, (DictionaryObject, dict)):
        return 0

    count = 0
    for key in xobjects:
        raw_entry = (
            xobjects.raw_get(key)
            if isinstance(xobjects, DictionaryObject)
            else xobjects[key]
        )
        if isinstance(raw_entry, IndirectObject):
            ref_key = (raw_entry.idnum, raw_entry.generation)
            if ref_key in visited:
                continue
            visited.add(ref_key)
            entry = raw_entry.get_object()
        else:
            entry = raw_entry

        if not isinstance(entry, (DictionaryObject, dict)):
            continue

        subtype = str(entry.get("/Subtype", ""))
        if subtype == "/Image":
            count += 1
        elif subtype == "/Form":
            count += _count_container_images(entry, visited)

    return count


def extract_pdf_structure(pdf_path: Path) -> ExtractionResult:
    """Inspect PDF /StructTreeRoot tags, metadata, fonts, links, and image ratio."""
    target_pdf = Path(pdf_path)
    if not target_pdf.is_file():
        return error_result("pdf_structure", f"PDF file not found: {target_pdf}")

    try:
        reader = pypdf.PdfReader(str(target_pdf))
    except Exception as exc:
        return error_result("pdf_structure", f"Failed to open PDF with pypdf: {exc}")

    try:
        root = _resolve_object(reader.trailer["/Root"])
        struct_root_ref = root.get("/StructTreeRoot") if isinstance(root, dict) else None
        has_struct_tree = struct_root_ref is not None

        tag_counts: Counter[str] = Counter()
        node_count = (
            _walk_struct_tree(struct_root_ref, tag_counts, set())
            if has_struct_tree
            else 0
        )

        mark_info = _resolve_object(root.get("/MarkInfo")) if isinstance(root, dict) else None
        marked_flag = (
            bool(mark_info.get("/Marked", False))
            if isinstance(mark_info, (DictionaryObject, dict))
            else False
        )
        raw_lang = root.get("/Lang") if isinstance(root, dict) else None
        doc_lang = str(raw_lang) if raw_lang is not None else None

        doc_info = (
            {str(k).lstrip("/"): str(v) for k, v in reader.metadata.items()}
            if reader.metadata
            else {}
        )
        has_xmp = reader.xmp_metadata is not None

        page_texts: list[str] = []
        links: list[dict[str, str]] = []
        image_count = 0
        for page_num, page in enumerate(reader.pages, start=1):
            page_texts.append(page.extract_text() or "")
            image_count += _count_container_images(page, set())
            links.extend(_extract_page_links(page, page_num))
    except Exception as exc:
        return error_result("pdf_structure", f"Failed to inspect PDF structure: {exc}")

    raw_text = "\n".join(page_texts)
    text_char_count = len(raw_text)
    non_whitespace_char_count = sum(1 for ch in raw_text if not ch.isspace())

    pdfinfo_data, pdfinfo_err = collect_pdfinfo(target_pdf)
    pdffonts_data, pdffonts_err = collect_pdffonts(target_pdf)
    encodings = sorted(
        {font["encoding"] for font in pdffonts_data if font.get("encoding")}
    )

    tags: dict[str, Any] = {
        "tagged": has_struct_tree,
        "has_struct_tree_root": has_struct_tree,
        "marked": marked_flag,
        "lang": doc_lang,
        "node_count": node_count,
        "tag_counts": dict(tag_counts),
    }

    metadata: dict[str, Any] = {
        "page_count": len(reader.pages),
        "doc_info": doc_info,
        "has_xmp": has_xmp,
        "image_count": image_count,
        "text_char_count": text_char_count,
        "non_whitespace_char_count": non_whitespace_char_count,
        "image_to_text_ratio": round(image_count / max(text_char_count, 1), 6),
        "is_scanned_like": image_count > 0 and non_whitespace_char_count < 50,
        "annot_link_count": len(links),
        "pdfinfo": pdfinfo_data,
        "pdffonts": pdffonts_data,
        "font_count": len(pdffonts_data),
        "encodings": encodings,
        "has_identity_h": "Identity-H" in encodings,
        "all_fonts_embedded": (
            all(font.get("emb", False) for font in pdffonts_data)
            if pdffonts_data
            else False
        ),
        "all_fonts_subset": (
            all(font.get("sub", False) for font in pdffonts_data)
            if pdffonts_data
            else False
        ),
        "all_fonts_unicode": (
            all(font.get("uni", False) for font in pdffonts_data)
            if pdffonts_data
            else False
        ),
        "custom_metadata": (
            pdfinfo_data.get("Custom Metadata") == "yes"
            if "Custom Metadata" in pdfinfo_data
            else None
        ),
        "metadata_stream": (
            pdfinfo_data.get("Metadata Stream") == "yes"
            if "Metadata Stream" in pdfinfo_data
            else None
        ),
    }
    if pdfinfo_err is not None:
        metadata["pdfinfo_error"] = pdfinfo_err
    if pdffonts_err is not None:
        metadata["pdffonts_error"] = pdffonts_err

    return ExtractionResult(
        engine="pdf_structure",
        status="OK",
        raw_text=raw_text,
        lines=split_lines(raw_text),
        links=links,
        metadata=metadata,
        tags=tags,
    )
