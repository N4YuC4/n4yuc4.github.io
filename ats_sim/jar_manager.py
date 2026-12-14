"""Download, cache, and SHA-512 verify Apache PDFBox and Apache Tika JARs."""

import hashlib
import os
from pathlib import Path

import requests

# Resolve default cache under the standalone n4yuc4-ats-sim repository root so
# invoking from another working directory (e.g. n4yuc4-blog) never creates .cache there.
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "ats_jars"

JAR_SPECS: dict[str, dict[str, str]] = {
    "pdfbox": {
        "filename": "pdfbox-app-3.0.8.jar",
        "url": (
            "https://repo1.maven.org/maven2/org/apache/pdfbox/"
            "pdfbox-app/3.0.8/pdfbox-app-3.0.8.jar"
        ),
        "sha512": (
            "768847238f683568507bf73570a2b6fedcbe58b25c7b4f97fba536ba110b290f"
            "e96ba065aed58629d41fb94857d76bc1978c2f31d294b553c69f287f71ee9600"
        ),
    },
    "tika": {
        "filename": "tika-app-3.4.0.jar",
        "url": (
            "https://repo1.maven.org/maven2/org/apache/tika/"
            "tika-app/3.4.0/tika-app-3.4.0.jar"
        ),
        "sha512": (
            "023e7cd72f8e07a44e8dd49a168b5ae44ad9eaf1d4178319803c35057becad7b"
            "21f3cbcb35df5f7f5df1e111322c7a3bab077d122e5790d0c4ff7d6a30857e81"
        ),
    },
}

_CHUNK_SIZE = 1024 * 1024


def verify_sha512(path: Path, expected_sha512: str) -> None:
    """Verify a file's SHA-512 hex digest, raising ValueError on mismatch."""
    hasher = hashlib.sha512()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            hasher.update(chunk)
    actual = hasher.hexdigest().lower()
    expected = expected_sha512.strip().lower()
    if actual != expected:
        raise ValueError(
            f"SHA-512 mismatch for {path}: expected {expected}, got {actual}"
        )


def _download_verified_jar(
    url: str,
    dest_path: Path,
    expected_sha512: str,
    timeout: int = 120,
) -> Path:
    """Stream a JAR to a temporary file, verify SHA-512, and atomically rename."""
    tmp_path = dest_path.with_name(f".{dest_path.name}.tmp")
    try:
        with requests.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            with tmp_path.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=_CHUNK_SIZE):
                    if chunk:
                        handle.write(chunk)
        verify_sha512(tmp_path, expected_sha512)
        os.replace(tmp_path, dest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest_path


def ensure_jars(
    cache_dir: Path = DEFAULT_CACHE_DIR,
    skip_download: bool = False,
) -> dict[str, Path | None]:
    """Ensure Apache PDFBox and Tika JARs exist locally and pass SHA-512 checks.

    Args:
        cache_dir: Directory storing verified JAR artifacts.
        skip_download: When True, missing JARs return None without network I/O;
            existing JARs are still SHA-512 verified and raise ValueError if corrupt.

    Returns:
        Mapping {"pdfbox": Path | None, "tika": Path | None}.
    """
    resolved_dir = DEFAULT_CACHE_DIR if cache_dir is None else Path(cache_dir)
    resolved: dict[str, Path | None] = {}

    for key, spec in JAR_SPECS.items():
        jar_path = resolved_dir / spec["filename"]
        if jar_path.exists():
            verify_sha512(jar_path, spec["sha512"])
            resolved[key] = jar_path
        elif skip_download:
            resolved[key] = None
        else:
            resolved_dir.mkdir(parents=True, exist_ok=True)
            resolved[key] = _download_verified_jar(
                url=spec["url"],
                dest_path=jar_path,
                expected_sha512=spec["sha512"],
            )

    return resolved
