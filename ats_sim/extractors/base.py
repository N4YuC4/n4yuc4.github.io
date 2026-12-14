"""Common dataclasses and text utilities for PDF extraction engines."""

from dataclasses import dataclass, field
from typing import Any

VALID_EXTRACTION_STATUSES = frozenset({"OK", "SKIPPED", "ERROR"})


@dataclass
class ExtractionResult:
    """Normalized output container returned by every PDF extraction engine."""

    engine: str
    status: str
    raw_text: str = ""
    lines: list[str] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    tags: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def __post_init__(self) -> None:
        if self.status not in VALID_EXTRACTION_STATUSES:
            raise ValueError(
                f"Invalid extraction status {self.status!r}; "
                f"expected one of {sorted(VALID_EXTRACTION_STATUSES)}"
            )


def split_lines(text: str, strip_each: bool = True) -> list[str]:
    """Split extracted text into non-empty lines.

    Args:
        text: Raw extracted text.
        strip_each: When True, strips leading and trailing whitespace per line;
            when False, strips only trailing whitespace to preserve layout indentation.
    """
    if not text:
        return []
    transform = str.strip if strip_each else str.rstrip
    return [transform(line) for line in text.splitlines() if line.strip()]


def skipped_result(engine: str, reason: str) -> ExtractionResult:
    """Construct a uniform SKIPPED ExtractionResult with an explicit reason."""
    return ExtractionResult(
        engine=engine,
        status="SKIPPED",
        metadata={"reason": reason},
    )


def error_result(
    engine: str,
    error: str,
    metadata: dict[str, Any] | None = None,
) -> ExtractionResult:
    """Construct a uniform ERROR ExtractionResult."""
    return ExtractionResult(
        engine=engine,
        status="ERROR",
        metadata=metadata or {},
        error=error,
    )
