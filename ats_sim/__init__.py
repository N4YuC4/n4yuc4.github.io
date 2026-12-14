"""Real-world ATS parsing and ranking simulation suite for CV evaluation."""

from pathlib import Path

DEFAULT_BLOG_ROOT = Path("/home/n4yuc4/Belgeler/Projects/n4yuc4-blog")
DEFAULT_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B"

__all__ = [
    "DEFAULT_BLOG_ROOT",
    "DEFAULT_RERANKER_MODEL",
]
