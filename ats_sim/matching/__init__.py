"""Job posting corpus, language-separated competing CV pools, and custom JD loader."""

from ats_sim.matching.corpus import (
    CompetingCV,
    JobPosting,
    get_builtin_jds,
    get_competing_cvs,
    load_custom_jd,
)

__all__ = [
    "CompetingCV",
    "JobPosting",
    "get_builtin_jds",
    "get_competing_cvs",
    "load_custom_jd",
]
