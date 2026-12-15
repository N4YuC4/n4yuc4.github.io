"""PDF extraction engines package."""

from pathlib import Path

from ats_sim.extractors.base import ExtractionResult
from ats_sim.extractors.mupdf_pdfminer import extract_mupdf_pdfminer
from ats_sim.extractors.pdfbox_tika import extract_pdfbox_tika
from ats_sim.extractors.poppler import extract_poppler
from ats_sim.extractors.structure import extract_pdf_structure
from ats_sim.jar_manager import DEFAULT_CACHE_DIR


def run_all_extractors(
    pdf_path: Path,
    no_java: bool = False,
    skip_download: bool = False,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> dict[str, ExtractionResult]:
    """Run all 11 real-world PDF extractors and return results keyed by engine name."""
    target_pdf = Path(pdf_path)
    results: dict[str, ExtractionResult] = {}
    results.update(
        extract_pdfbox_tika(
            target_pdf,
            cache_dir=cache_dir,
            no_java=no_java,
            skip_download=skip_download,
        )
    )
    results.update(extract_poppler(target_pdf))
    results.update(extract_mupdf_pdfminer(target_pdf))
    results["pdf_structure"] = extract_pdf_structure(target_pdf)
    return results


__all__ = [
    "ExtractionResult",
    "extract_mupdf_pdfminer",
    "extract_pdf_structure",
    "extract_pdfbox_tika",
    "extract_poppler",
    "run_all_extractors",
]
