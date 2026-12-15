"""Real-world ATS parsing and ranking simulation suite for CV evaluation."""

from pathlib import Path

_ATS_SIM_ROOT = Path(__file__).resolve().parent.parent
_NESTED_BLOG_ROOT = _ATS_SIM_ROOT.parent.parent
DEFAULT_BLOG_ROOT = (
    _NESTED_BLOG_ROOT
    if (_NESTED_BLOG_ROOT / "data").is_dir() and (_NESTED_BLOG_ROOT / "docs").is_dir()
    else Path("/home/n4yuc4/Belgeler/Projects/n4yuc4-blog")
)
DEFAULT_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B"

__all__ = [
    "DEFAULT_BLOG_ROOT",
    "DEFAULT_RERANKER_MODEL",
]
