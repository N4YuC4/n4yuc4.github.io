"""Criteria evidence matrix, TF-IDF similarity, and local Qwen3-Reranker semantic matcher."""

from __future__ import annotations

import gc
import importlib.util
import inspect
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ats_sim import DEFAULT_RERANKER_MODEL
from ats_sim.analyzers.integrity import normalize_text
from ats_sim.analyzers.profiles import ParsedProfileResult
from ats_sim.matching.corpus import JobPosting
from ats_sim.matching.lexical_boolean import (
    _COMPILED_TAXONOMY,
    _TextTokenViews,
    _alias_matches_views,
    _build_token_views,
    _resolve_lang,
    _term_maps_to_concepts,
    _term_matches_views,
    extract_taxonomy_hits,
    tokenize_text,
)

_SYSTEM_PROMPT = (
    "Judge whether the Document meets the requirements based on the Query and the Instruct "
    'provided. Note that the answer can only be "yes" or "no".'
)
_PROMPT_PREFIX = f"<|im_start|>system\n{_SYSTEM_PROMPT}<|im_end|>\n<|im_start|>user\n"
_PROMPT_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"

_DEFAULT_DOC_INSTRUCT = (
    "Given a job description, evaluate whether the candidate resume meets the role requirements."
)
_DEFAULT_CRITERION_INSTRUCT = (
    "Given a job requirement, judge whether the candidate resume excerpt provides relevant "
    "evidence for that requirement."
)

_WORD_TOKEN_PATTERN = r"[^\W_]{2,}(?:\+\+|#)?|[^\W_](?:\+\+|#)"
_ALNUM_RE = re.compile(r"[^\W_]", re.UNICODE)
_COL_GAP_RE = re.compile(r" {4,}")
_BULLET_START_RE = re.compile(r"^(?:[•\-*]|\d+[.)])\s+")
_LINK_PILLS_RE = re.compile(r"^(?:\[[^\]]+\]\s*)+$")
_PAGE_COUNTER_RE = re.compile(r"^(?:page|sayfa)\s+\d+\s*/\s*\d+$", re.IGNORECASE)
_SENTENCE_END_RE = re.compile(r"[.!?](?=\s|$)")
_ABBREV_END_RE = re.compile(
    r"(?:b\.s|m\.s|b\.a|m\.a|b\.eng|m\.eng|b\.sc|m\.sc|ph\.d|dr|prof|inc|ltd|et\s+al|e\.g|i\.g|i\.e)$",
    re.IGNORECASE,
)

_PARTIAL_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
        "bir",
        "ile",
        "ve",
        "veya",
        "için",
    }
)

# Narrower tool requirements inside broader SKILL_TAXONOMY concepts: only the tool's own
# aliases count as "Meets"; sibling/broader aliases in the same canonical group yield "Partial".
_NARROW_DIRECT_ALIASES: dict[str, frozenset[str]] = {
    "opencv": frozenset({"opencv"}),
    "yolov8": frozenset({"yolov8", "yolov8-seg"}),
    "onnx runtime": frozenset({"onnx runtime", "ort mobile"}),
    "ros2": frozenset({"ros2"}),
    "bert": frozenset({"bert"}),
    "transformers": frozenset({"transformers", "transformer"}),
}

# Explicit cross-concept related families that grant "Partial" (never "Meets") when direct match fails.
_PARTIAL_RELATED_CONCEPTS: dict[str, tuple[str, ...]] = {
    "sql": ("postgresql", "sqlite", "mysql"),
    "postgresql": ("sql", "sqlite", "mysql"),
    "sqlite": ("sql", "postgresql", "mysql"),
    "mysql": ("sql", "postgresql", "sqlite"),
    "pytest": ("unit testing",),
    "unit testing": ("pytest",),
    "qdrant": ("vector database",),
    "hugging face": ("transformers", "fine-tuning"),
    "rest api": ("fastapi",),
    "embeddings": ("retrieval augmented generation", "vector database"),
}

_WEIGHT_FILENAMES: tuple[str, ...] = (
    "model.safetensors",
    "model.safetensors.index.json",
    "pytorch_model.bin",
    "pytorch_model.bin.index.json",
)


@dataclass(frozen=True)
class _CandidateSpan:
    text: str
    is_single_line: bool
    is_sentence_like: bool
    clean_start: bool
    sentence_priority: int
    order_idx: int
    views_by_lang: dict[str, _TextTokenViews]


def is_reranker_available(model_name: str = DEFAULT_RERANKER_MODEL) -> tuple[bool, str | None]:
    """Check whether torch, transformers, and local model weights are available without network I/O."""
    missing = [
        pkg
        for pkg in ("torch", "transformers", "huggingface_hub")
        if importlib.util.find_spec(pkg) is None
    ]
    if missing:
        return False, f"Missing required semantic dependencies: {', '.join(missing)}"

    model_path = Path(model_name)
    if model_path.exists():
        if not (model_path / "config.json").is_file():
            return False, f"Missing config.json in local model directory {model_name}"
        if not any((model_path / fname).is_file() for fname in _WEIGHT_FILENAMES):
            return False, f"Missing model weights in local model directory {model_name}"
        return True, None

    try:
        from huggingface_hub import try_to_load_from_cache

        cfg_cached = try_to_load_from_cache(model_name, "config.json")
        if not isinstance(cfg_cached, str) or not Path(cfg_cached).is_file():
            return False, f"Local Hugging Face cache missing config.json for {model_name}"

        for fname in _WEIGHT_FILENAMES:
            weight_cached = try_to_load_from_cache(model_name, fname)
            if isinstance(weight_cached, str) and Path(weight_cached).is_file():
                return True, None
        return False, f"Local weights for {model_name} are not cached"
    except Exception as exc:  # pragma: no cover - defensive guard against hub cache edge errors
        return False, f"Unable to verify local cache for {model_name}: {exc}"


class QwenReranker:
    """Local `Qwen/Qwen3-Reranker-0.6B` logit-scoring cross-encoder wrapper."""

    def __init__(
        self,
        model_name: str = DEFAULT_RERANKER_MODEL,
        device: str | None = None,
        max_length: int = 4096,
        local_files_only: bool = True,
    ) -> None:
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            raise ImportError(
                "QwenReranker requires torch and transformers installed in the environment"
            ) from exc

        self._torch = torch
        self.model_name = model_name
        self.max_length = int(max_length)
        self.local_files_only = bool(local_files_only)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.dtype = torch.bfloat16 if str(self.device).startswith("cuda") else torch.float32
        self._released = False

        self._tokenizer = AutoTokenizer.from_pretrained(
            self.model_name,
            local_files_only=self.local_files_only,
            padding_side="left",
        )
        if self._tokenizer.pad_token is None and self._tokenizer.eos_token is not None:
            self._tokenizer.pad_token = self._tokenizer.eos_token

        self._model = AutoModelForCausalLM.from_pretrained(
            self.model_name,
            local_files_only=self.local_files_only,
            dtype=self.dtype,
        )
        self._model = self._model.to(self.device).eval()

        yes_id = self._tokenizer.convert_tokens_to_ids("yes")
        no_id = self._tokenizer.convert_tokens_to_ids("no")
        unk_id = self._tokenizer.unk_token_id
        if yes_id is None or no_id is None or yes_id == unk_id or no_id == unk_id:
            raise ValueError(
                f"Tokenizer for {self.model_name} could not resolve 'yes'/'no' token IDs"
            )
        self._yes_token_id = int(yes_id)
        self._no_token_id = int(no_id)

        self._prefix_ids: list[int] = self._tokenizer.encode(
            _PROMPT_PREFIX, add_special_tokens=False
        )
        self._suffix_ids: list[int] = self._tokenizer.encode(
            _PROMPT_SUFFIX, add_special_tokens=False
        )
        forward_params = inspect.signature(self._model.forward).parameters
        self._supports_logits_to_keep = "logits_to_keep" in forward_params
        self._supports_use_cache = "use_cache" in forward_params

    def __enter__(self) -> QwenReranker:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()

    @staticmethod
    def format_prompt(
        query: str,
        document: str,
        instruction: str | None = None,
    ) -> str:
        """Format a query/document pair using the exact Qwen3-Reranker chat template."""
        inst = instruction or _DEFAULT_DOC_INSTRUCT
        return (
            f"{_PROMPT_PREFIX}"
            f"<Instruct>: {inst}\n<Query>: {query}\n<Document>: {document}"
            f"{_PROMPT_SUFFIX}"
        )

    def score_pairs(
        self,
        pairs: list[tuple[str, str]],
        instruction: str | None = None,
        batch_size: int = 4,
    ) -> list[dict[str, float]]:
        """Compute `logit('yes') - logit('no')` and sigmoid probabilities for `(query, doc)` pairs."""
        if self._released or self._model is None or self._tokenizer is None:
            raise RuntimeError("QwenReranker instance has been released")
        if not pairs:
            return []

        inst = instruction or _DEFAULT_DOC_INSTRUCT
        body_budget = max(64, self.max_length - len(self._prefix_ids) - len(self._suffix_ids))
        results: list[dict[str, float]] = []
        step = max(1, int(batch_size))

        for start in range(0, len(pairs), step):
            chunk = pairs[start : start + step]
            bodies = [
                f"<Instruct>: {inst}\n<Query>: {query}\n<Document>: {doc}"
                for query, doc in chunk
            ]
            encoded = self._tokenizer(
                bodies,
                padding=False,
                truncation=True,
                return_attention_mask=False,
                max_length=body_budget,
            )
            encoded["input_ids"] = [
                self._prefix_ids + body_ids + self._suffix_ids
                for body_ids in encoded["input_ids"]
            ]
            padded = self._tokenizer.pad(
                encoded,
                padding=True,
                return_tensors="pt",
            )
            batch_inputs = {k: v.to(self.device) for k, v in padded.items()}

            forward_kwargs: dict[str, Any] = {}
            if self._supports_use_cache:
                forward_kwargs["use_cache"] = False
            if self._supports_logits_to_keep:
                forward_kwargs["logits_to_keep"] = 1

            with self._torch.inference_mode():
                logits = self._model(**batch_inputs, **forward_kwargs).logits[:, -1, :]
                logit_diff = (
                    logits[:, self._yes_token_id].float()
                    - logits[:, self._no_token_id].float()
                )
                probs = self._torch.sigmoid(logit_diff)

            for diff_val, prob_val in zip(logit_diff.tolist(), probs.tolist()):
                results.append({"logit": float(diff_val), "prob": float(prob_val)})

        return results

    def score_pair(
        self,
        query: str,
        document: str,
        instruction: str | None = None,
    ) -> dict[str, float]:
        """Score a single `(query, document)` pair."""
        return self.score_pairs([(query, document)], instruction=instruction, batch_size=1)[0]

    def release(self) -> None:
        """Free model weights and flush CUDA allocator cache if initialized."""
        self._model = None
        self._tokenizer = None
        self._released = True
        gc.collect()
        if self._torch.cuda.is_available():
            self._torch.cuda.empty_cache()


def compute_tfidf_cosine(jd_text: str, recovered_text: str, lang: str = "en") -> float:
    """Compute combined word (1,2)-gram and char_wb (3,5)-gram cosine similarity safely."""
    resolved_lang = _resolve_lang(lang)
    jd_norm = normalize_text(jd_text, lang=resolved_lang, collapse_whitespace=True)
    cand_norm = normalize_text(recovered_text, lang=resolved_lang, collapse_whitespace=True)
    if (
        not jd_norm
        or not cand_norm
        or not _ALNUM_RE.search(jd_norm)
        or not _ALNUM_RE.search(cand_norm)
    ):
        return 0.0

    vectorizer_configs: tuple[dict[str, Any], ...] = (
        {
            "analyzer": "word",
            "ngram_range": (1, 2),
            "token_pattern": _WORD_TOKEN_PATTERN,
            "lowercase": False,
            "sublinear_tf": True,
        },
        {
            "analyzer": "char_wb",
            "ngram_range": (3, 5),
            "lowercase": False,
            "sublinear_tf": True,
        },
    )

    sims: list[float] = []
    for cfg in vectorizer_configs:
        try:
            vec = TfidfVectorizer(**cfg)
            matrix = vec.fit_transform([jd_norm, cand_norm])
            score = float(cosine_similarity(matrix[0:1], matrix[1:2])[0, 0])
            sims.append(max(0.0, min(1.0, score)))
        except ValueError:
            sims.append(0.0)

    combined = sum(sims) / len(sims) if sims else 0.0
    return round(max(0.0, min(1.0, combined)), 4)


def _strip_slice_offsets(raw_text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and raw_text[start].isspace():
        start += 1
    while end > start and raw_text[end - 1].isspace():
        end -= 1
    if start >= end:
        return None
    return start, end


def _is_heading_like(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and len(text) <= 45 and all(ch.isupper() for ch in letters)


def _is_sentence_boundary(block_text: str, dot_idx: int) -> bool:
    ch = block_text[dot_idx]
    if ch != ".":
        return True
    prev_ch = block_text[dot_idx - 1] if dot_idx > 0 else ""
    next_ch = block_text[dot_idx + 1] if dot_idx + 1 < len(block_text) else ""
    if prev_ch.isdigit() and next_ch.isdigit():
        return False
    prefix = block_text[max(0, dot_idx - 16) : dot_idx]
    if _ABBREV_END_RE.search(prefix):
        return False
    return True


def _extract_candidate_spans(raw_text: str) -> list[_CandidateSpan]:
    """Slice `recovered_text` into exact verbatim substrings (cells, lines, sentences, 2-line wraps)."""
    if not raw_text or not raw_text.strip():
        return []

    line_records: list[tuple[int, int, str, bool]] = []
    cursor = 0
    for line_with_nl in raw_text.splitlines(keepends=True):
        nl_trimmed = line_with_nl.rstrip("\r\n")
        raw_start = cursor
        raw_end = cursor + len(nl_trimmed)
        cursor += len(line_with_nl)
        trimmed = _strip_slice_offsets(raw_text, raw_start, raw_end)
        if trimmed is None:
            line_records.append((raw_start, raw_end, "", False))
            continue
        t_start, t_end = trimmed
        t_text = raw_text[t_start:t_end]
        has_col_gap = bool(_COL_GAP_RE.search(t_text))
        line_records.append((t_start, t_end, t_text, has_col_gap))

    candidates_raw: list[tuple[str, bool, bool, bool, int]] = []
    seen_texts: dict[str, int] = {}

    def _add_candidate(s: int, e: int, single_line: bool, from_sentence: bool = False) -> None:
        trimmed = _strip_slice_offsets(raw_text, s, e)
        if trimmed is None:
            return
        cs, ce = trimmed
        snippet = raw_text[cs:ce]
        if _PAGE_COUNTER_RE.match(snippet) or _LINK_PILLS_RE.match(snippet):
            return
        if len(snippet) > 420:
            return
        assert snippet in raw_text
        first_ch = snippet[0]
        clean_start = not first_ch.islower()
        ends_sentence = snippet[-1] in ".!?"
        is_sent_like = (
            len(snippet) >= 32
            and " " in snippet
            and not _COL_GAP_RE.search(snippet)
            and (from_sentence or ends_sentence or bool(_BULLET_START_RE.match(snippet)))
        )
        if is_sent_like and clean_start:
            sent_prio = 2
        elif clean_start and not _COL_GAP_RE.search(snippet) and (snippet.startswith("(") or "," in snippet or len(snippet) >= 12):
            sent_prio = 1
        else:
            sent_prio = 0

        if snippet in seen_texts:
            existing_idx = seen_texts[snippet]
            _, ex_single, ex_sent, ex_clean, ex_prio = candidates_raw[existing_idx]
            if (sent_prio, clean_start, single_line) > (ex_prio, ex_clean, ex_single):
                candidates_raw[existing_idx] = (
                    snippet,
                    single_line or ex_single,
                    is_sent_like or ex_sent,
                    clean_start or ex_clean,
                    max(sent_prio, ex_prio),
                )
            return
        seen_texts[snippet] = len(candidates_raw)
        candidates_raw.append((snippet, single_line, is_sent_like, clean_start, sent_prio))

    # 1. Line-level and column-cell spans
    for t_start, t_end, t_text, has_col_gap in line_records:
        if not t_text:
            continue
        if has_col_gap:
            cell_pos = t_start
            for gap_match in _COL_GAP_RE.finditer(t_text):
                _add_candidate(cell_pos, t_start + gap_match.start(), True)
                cell_pos = t_start + gap_match.end()
            _add_candidate(cell_pos, t_end, True)
        else:
            _add_candidate(t_start, t_end, True)

    # 2. Adjacent 2-line windows for wrapped skill tokens (e.g. "ONNX\nRuntime")
    for idx in range(len(line_records) - 1):
        s1, e1, t1, g1 = line_records[idx]
        s2, e2, t2, g2 = line_records[idx + 1]
        if not t1 or not t2 or g1 or g2:
            continue
        if (
            _is_heading_like(t1)
            or _is_heading_like(t2)
            or _PAGE_COUNTER_RE.match(t1)
            or _LINK_PILLS_RE.match(t1)
            or _LINK_PILLS_RE.match(t2)
            or bool(_BULLET_START_RE.match(t2))
        ):
            continue
        if (e2 - s1) <= 280:
            _add_candidate(s1, e2, False)

    # 3. Logical paragraph/bullet sentence spans across soft line wraps
    blocks: list[tuple[int, int]] = []
    cur_start: int | None = None
    cur_end: int | None = None
    for t_start, t_end, t_text, has_col_gap in line_records:
        is_break = (
            not t_text
            or has_col_gap
            or _is_heading_like(t_text)
            or _PAGE_COUNTER_RE.match(t_text)
            or _LINK_PILLS_RE.match(t_text)
            or bool(_BULLET_START_RE.match(t_text))
        )
        if (
            not t_text
            or has_col_gap
            or _is_heading_like(t_text)
            or _PAGE_COUNTER_RE.match(t_text)
            or _LINK_PILLS_RE.match(t_text)
        ):
            if cur_start is not None and cur_end is not None:
                blocks.append((cur_start, cur_end))
                cur_start = None
                cur_end = None
            continue
        if is_break and cur_start is not None and cur_end is not None:
            blocks.append((cur_start, cur_end))
            cur_start = t_start
            cur_end = t_end
        elif cur_start is None:
            cur_start = t_start
            cur_end = t_end
        else:
            cur_end = t_end
    if cur_start is not None and cur_end is not None:
        blocks.append((cur_start, cur_end))

    for b_start, b_end in blocks:
        block_text = raw_text[b_start:b_end]
        sent_pos = 0
        for end_match in _SENTENCE_END_RE.finditer(block_text):
            dot_idx = end_match.start()
            if not _is_sentence_boundary(block_text, dot_idx):
                continue
            _add_candidate(
                b_start + sent_pos,
                b_start + dot_idx + 1,
                "\n" not in block_text[sent_pos : dot_idx + 1],
                from_sentence=True,
            )
            sent_pos = dot_idx + 1
        if sent_pos < len(block_text):
            tail = block_text[sent_pos:]
            _add_candidate(b_start + sent_pos, b_end, "\n" not in tail, from_sentence=True)

    compiled_spans: list[_CandidateSpan] = []
    for order_idx, (snippet, single_line, is_sent_like, clean_start, sent_prio) in enumerate(
        candidates_raw
    ):
        compiled_spans.append(
            _CandidateSpan(
                text=snippet,
                is_single_line=single_line,
                is_sentence_like=is_sent_like,
                clean_start=clean_start,
                sentence_priority=sent_prio,
                order_idx=order_idx,
                views_by_lang={
                    "en": _build_token_views(snippet, "en"),
                    "tr": _build_token_views(snippet, "tr"),
                },
            )
        )
    return compiled_spans


def _eval_requirement_on_span(
    requirement: str,
    span: _CandidateSpan,
    jd_lang: str,
) -> tuple[str, int] | None:
    """Return `(status, match_quality)` or `None` for one `(requirement, span)` pair."""
    langs_to_check = ("tr", "en") if (jd_lang == "tr" and requirement.isascii()) else (jd_lang,)
    req_norm = normalize_text(requirement, lang=jd_lang, collapse_whitespace=True)
    # Fold Turkish dotless 'ı' -> 'i' when indexing ASCII-keyed lookup tables so uppercase ASCII
    # terms in Turkish JDs (e.g. "REST API", "ONNX RUNTIME") match cleanly.
    req_lookup_key = req_norm.replace("ı", "i") if jd_lang == "tr" else req_norm

    # 1. Exact phrase match (highest precision)
    for chk_lang in langs_to_check:
        if _term_matches_views(requirement, span.views_by_lang[chk_lang], lang=chk_lang, mode="exact"):
            return "Meets", 4

    # 2. Stemmed phrase match (guarding Turkish 'ı->i' ASCII tech folding)
    for chk_lang in langs_to_check:
        if _term_matches_views(requirement, span.views_by_lang[chk_lang], lang=chk_lang, mode="stemmed"):
            return "Meets", 3

    # 3. Canonical SKILL_TAXONOMY equivalence (checking narrower tool guards)
    concepts: list[str] = []
    for chk_lang in langs_to_check:
        for canon in _term_maps_to_concepts(requirement, chk_lang):
            if canon not in concepts:
                concepts.append(canon)

    narrow_direct = _NARROW_DIRECT_ALIASES.get(req_lookup_key)
    if concepts:
        best_partial_q = 0
        for canon in concepts:
            for alias in _COMPILED_TAXONOMY[canon]:
                # Avoid splitting hyphenated wrapper names like "llama-cpp-python" into standalone "cpp"
                if alias.raw == "cpp":
                    exact_hit = any(
                        "cpp" in span.views_by_lang[chk_lang].exact_set
                        for chk_lang in langs_to_check
                    )
                    if not exact_hit:
                        continue
                    alias_q = 2
                elif any(
                    _term_matches_views(alias.raw, span.views_by_lang[chk_lang], lang=chk_lang, mode="exact")
                    for chk_lang in langs_to_check
                ):
                    alias_q = 2
                elif any(
                    _alias_matches_views(alias, span.views_by_lang[chk_lang], chk_lang)
                    for chk_lang in langs_to_check
                ):
                    alias_q = 1
                else:
                    continue

                if narrow_direct is None or alias.raw in narrow_direct:
                    return "Meets", alias_q
                best_partial_q = max(best_partial_q, alias_q)
        if best_partial_q > 0:
            return "Partial", best_partial_q

    # 4. Explicit cross-concept partial relationships (e.g., SQL <-> PostgreSQL, pytest <-> unit testing)
    related_concepts = _PARTIAL_RELATED_CONCEPTS.get(req_lookup_key, ())
    for rel_canon in related_concepts:
        for alias in _COMPILED_TAXONOMY.get(rel_canon, ()):
            if any(
                _alias_matches_views(alias, span.views_by_lang[chk_lang], chk_lang)
                for chk_lang in langs_to_check
            ):
                return "Partial", 1

    # 5. Multi-word unmapped requirement fallback (custom JSON JDs)
    if not concepts:
        best_unmapped: tuple[str, int] | None = None
        for chk_lang in langs_to_check:
            req_tokens = [
                tok
                for tok in tokenize_text(requirement, lang=chk_lang, stemmed=True)
                if tok not in _PARTIAL_STOPWORDS and len(tok) >= 2
            ]
            if len(req_tokens) < 2:
                continue
            span_tokens = span.views_by_lang[chk_lang].stemmed_set
            if chk_lang == "tr":
                span_tokens = span_tokens | span.views_by_lang["tr"].folded_stemmed_set
            matched_cnt = sum(1 for tok in req_tokens if tok in span_tokens)
            if matched_cnt == len(req_tokens):
                return "Meets", 2
            if len(req_tokens) >= 3 and matched_cnt >= 2 and (matched_cnt / len(req_tokens)) >= 0.5:
                best_unmapped = ("Partial", 1)
        if best_unmapped is not None:
            return best_unmapped

    return None


def _span_rank_key(
    status: str,
    match_quality: int,
    span: _CandidateSpan,
) -> tuple[int, int, int, int, int, int, int]:
    status_score = 2 if status == "Meets" else 1
    clean_score = 1 if span.clean_start else 0
    single_score = 1 if span.is_single_line else 0
    concise_score = 1 if 10 <= len(span.text) <= 280 else 0
    return (
        status_score,
        match_quality,
        clean_score,
        span.sentence_priority,
        concise_score,
        single_score,
        -span.order_idx,
    )


def _select_best_evidence(
    requirement: str,
    spans: list[_CandidateSpan],
    jd_lang: str,
    raw_text: str,
) -> tuple[str, str | None]:
    best_status: str | None = None
    best_span: _CandidateSpan | None = None
    best_key: tuple[int, int, int, int, int, int, int] | None = None

    for span in spans:
        matched = _eval_requirement_on_span(requirement, span, jd_lang=jd_lang)
        if matched is None:
            continue
        status, quality = matched
        key = _span_rank_key(status, quality, span)
        if best_key is None or key > best_key:
            best_key = key
            best_status = status
            best_span = span

    if best_status is None or best_span is None:
        return "Missing", None

    if best_span.text not in raw_text:  # pragma: no cover - defensive invariant guard
        raise AssertionError(
            f"Evidence span {best_span.text!r} is not a verbatim substring of recovered_text"
        )
    return best_status, best_span.text


def _summarize_criteria(criteria_matrix: list[dict[str, Any]]) -> dict[str, Any]:
    must_rows = [row for row in criteria_matrix if row["tier"] == "must_have"]
    nice_rows = [row for row in criteria_matrix if row["tier"] == "nice_to_have"]

    def _counts(rows: list[dict[str, Any]]) -> tuple[int, int, int, int]:
        meets = sum(1 for r in rows if r["status"] == "Meets")
        partial = sum(1 for r in rows if r["status"] == "Partial")
        missing = sum(1 for r in rows if r["status"] == "Missing")
        return len(rows), meets, partial, missing

    m_tot, m_meets, m_part, m_miss = _counts(must_rows)
    n_tot, n_meets, n_part, n_miss = _counts(nice_rows)
    all_tot = m_tot + n_tot
    must_ratio = round((m_meets + 0.5 * m_part) / m_tot, 4) if m_tot else None
    overall_ratio = (
        round((m_meets + n_meets + 0.5 * (m_part + n_part)) / all_tot, 4) if all_tot else None
    )

    return {
        "must_have_total": m_tot,
        "must_have_meets": m_meets,
        "must_have_partial": m_part,
        "must_have_missing": m_miss,
        "nice_to_have_total": n_tot,
        "nice_to_have_meets": n_meets,
        "nice_to_have_partial": n_part,
        "nice_to_have_missing": n_miss,
        "must_have_ratio": must_ratio,
        "overall_ratio": overall_ratio,
    }


def _band_from_text_signals(
    tfidf_cosine: float,
    semantic_status: str,
    semantic_prob: float | None,
    taxonomy_hits: dict[str, Any],
) -> str:
    jd_concepts = taxonomy_hits.get("jd_concepts") or []
    cov = float(taxonomy_hits.get("coverage") or 0.0)

    if semantic_status == "OK" and semantic_prob is not None:
        if semantic_prob >= 0.75 and (tfidf_cosine >= 0.20 or cov >= 0.60 or not jd_concepts):
            return "Strong Match"
        if semantic_prob >= 0.45 or (tfidf_cosine >= 0.25 and cov >= 0.50):
            return "Good Match"
        if semantic_prob >= 0.15 or tfidf_cosine >= 0.15 or cov >= 0.25:
            return "Partial Match"
        return "Limited Match"

    if jd_concepts:
        if tfidf_cosine >= 0.30 and cov >= 0.70:
            return "Strong Match"
        if tfidf_cosine >= 0.22 and cov >= 0.45:
            return "Good Match"
        if tfidf_cosine >= 0.12 or cov >= 0.20:
            return "Partial Match"
        return "Limited Match"

    if tfidf_cosine >= 0.35:
        return "Strong Match"
    if tfidf_cosine >= 0.22:
        return "Good Match"
    if tfidf_cosine >= 0.12:
        return "Partial Match"
    return "Limited Match"


def _determine_match_band(
    recovered_text: str,
    is_structured: bool,
    criteria_summary: dict[str, Any] | str,
    tfidf_cosine: float,
    semantic_status: str,
    semantic_prob: float | None,
    taxonomy_hits: dict[str, Any],
) -> tuple[str, str]:
    stripped_len = len(recovered_text.strip())
    if stripped_len < 100:
        return (
            "Needs Manual Review",
            f"recovered_text length {stripped_len} < 100 chars; manual review required",
        )

    sem_str = f"{semantic_prob:.4f}" if semantic_prob is not None else "SKIPPED"
    if is_structured and isinstance(criteria_summary, dict):
        m_tot = int(criteria_summary["must_have_total"])
        n_tot = int(criteria_summary["nice_to_have_total"])
        m_meets = int(criteria_summary["must_have_meets"])
        n_meets = int(criteria_summary["nice_to_have_meets"])
        m_ratio = criteria_summary["must_have_ratio"]
        o_ratio = criteria_summary["overall_ratio"]
        has_text_support = tfidf_cosine >= 0.18 or (
            semantic_status == "OK" and semantic_prob is not None and semantic_prob >= 0.50
        )

        if m_tot > 0:
            m_ratio_f = float(m_ratio)
            o_ratio_f = float(o_ratio)
            basis = (
                f"must_have={m_meets}/{m_tot} ({m_ratio_f:.2%}), overall_ratio={o_ratio_f:.2%}, "
                f"tfidf_cosine={tfidf_cosine:.4f}, semantic_prob={sem_str}"
            )
            if m_ratio_f >= 0.85 and o_ratio_f >= 0.65 and has_text_support:
                return "Strong Match", basis
            if m_ratio_f >= 0.65 and o_ratio_f >= 0.45:
                return "Good Match", basis
            if m_ratio_f >= 0.40 or o_ratio_f >= 0.30:
                return "Partial Match", basis
            return "Limited Match", basis

        if n_tot > 0:
            o_ratio_f = float(o_ratio)
            basis = (
                f"must_have=0/0 (N/A), nice_to_have={n_meets}/{n_tot} ({o_ratio_f:.2%}), "
                f"overall_ratio={o_ratio_f:.2%}, tfidf_cosine={tfidf_cosine:.4f}, semantic_prob={sem_str}"
            )
            if o_ratio_f >= 0.85 and has_text_support:
                return "Strong Match", basis
            if o_ratio_f >= 0.65:
                return "Good Match", basis
            if o_ratio_f >= 0.30:
                return "Partial Match", basis
            return "Limited Match", basis

        jd_concepts = taxonomy_hits.get("jd_concepts") or []
        cov = float(taxonomy_hits.get("coverage") or 0.0)
        basis = (
            f"must_have=0/0 (N/A), overall_ratio=N/A, tfidf_cosine={tfidf_cosine:.4f}, "
            f"taxonomy_coverage={cov:.2%} ({len(taxonomy_hits.get('matched_concepts') or [])}/{len(jd_concepts)}), "
            f"semantic_prob={sem_str}"
        )
        return (
            _band_from_text_signals(tfidf_cosine, semantic_status, semantic_prob, taxonomy_hits),
            basis,
        )

    # Unstructured .txt JD: rely strictly on observed TF-IDF, taxonomy coverage, and semantic prob
    jd_concepts = taxonomy_hits.get("jd_concepts") or []
    cov = float(taxonomy_hits.get("coverage") or 0.0)
    basis = (
        f"unstructured JD, tfidf_cosine={tfidf_cosine:.4f}, "
        f"taxonomy_coverage={cov:.2%} ({len(taxonomy_hits.get('matched_concepts') or [])}/{len(jd_concepts)}), "
        f"semantic_prob={sem_str}"
    )
    return (
        _band_from_text_signals(tfidf_cosine, semantic_status, semantic_prob, taxonomy_hits),
        basis,
    )


def run_criteria_and_semantic_match(
    parsed_profile: ParsedProfileResult,
    jd: JobPosting,
    use_semantic: bool = True,
    reranker: QwenReranker | None = None,
) -> dict[str, Any]:
    """Run TF-IDF similarity, verbatim criteria matrix, and optional Qwen3-Reranker scoring.

    Operates strictly over ``parsed_profile.recovered_text`` and ``jd``.
    """
    jd_lang = _resolve_lang(jd.lang)
    recovered_text = parsed_profile.recovered_text or ""
    jd_text = jd.raw_jd_text.strip() or " ".join(
        [jd.title, *jd.must_have_skills, *jd.nice_to_have_skills]
    )

    tfidf_cosine = compute_tfidf_cosine(jd_text, recovered_text, lang=jd_lang)
    taxonomy_hits = extract_taxonomy_hits(jd_text, recovered_text, lang=jd_lang)

    # Build criteria matrix strictly from recovered_text lines/sentences (or "N/A" for .txt JDs)
    criteria_matrix: list[dict[str, Any]] | str
    if jd.is_structured:
        spans = _extract_candidate_spans(recovered_text)
        rows: list[dict[str, Any]] = []
        for tier_name, req_list in (
            ("must_have", jd.must_have_skills),
            ("nice_to_have", jd.nice_to_have_skills),
        ):
            for req in req_list:
                status, evidence_span = _select_best_evidence(
                    req, spans, jd_lang=jd_lang, raw_text=recovered_text
                )
                rows.append(
                    {
                        "requirement": req,
                        "tier": tier_name,
                        "status": status,
                        "evidence_span": evidence_span,
                        "rerank_prob": None,
                    }
                )
        criteria_matrix = rows
        criteria_summary: dict[str, Any] | str = _summarize_criteria(rows)
    else:
        criteria_matrix = "N/A"
        criteria_summary = "N/A"

    semantic_status = "SKIPPED"
    semantic_reason: str | None = None
    semantic_model: str | None = None
    semantic_prob: float | None = None
    semantic_logit: float | None = None

    if not use_semantic:
        semantic_reason = "Semantic reranking disabled (use_semantic=False)"
    elif not recovered_text.strip() or not jd_text.strip():
        semantic_reason = "Empty recovered_text or JD text; semantic reranking skipped"
    else:
        active_reranker = reranker
        owns_reranker = False
        try:
            if active_reranker is None:
                avail_ok, avail_reason = is_reranker_available(DEFAULT_RERANKER_MODEL)
                if not avail_ok:
                    semantic_reason = avail_reason or "Local reranker weights unavailable"
                else:
                    active_reranker = QwenReranker(
                        model_name=DEFAULT_RERANKER_MODEL,
                        local_files_only=True,
                    )
                    owns_reranker = True

            if active_reranker is not None:
                doc_score = active_reranker.score_pairs(
                    [(jd_text, recovered_text)],
                    instruction=_DEFAULT_DOC_INSTRUCT,
                    batch_size=1,
                )[0]
                semantic_prob = round(float(doc_score["prob"]), 4)
                semantic_logit = round(float(doc_score["logit"]), 4)
                semantic_model = getattr(active_reranker, "model_name", DEFAULT_RERANKER_MODEL)
                semantic_status = "OK"
                semantic_reason = None

                if isinstance(criteria_matrix, list):
                    matched_indices = [
                        idx
                        for idx, row in enumerate(criteria_matrix)
                        if row["evidence_span"] is not None
                    ]
                    if matched_indices:
                        crit_pairs = [
                            (
                                f"Candidate has experience with {criteria_matrix[idx]['requirement']}",
                                str(criteria_matrix[idx]["evidence_span"]),
                            )
                            for idx in matched_indices
                        ]
                        crit_scores = active_reranker.score_pairs(
                            crit_pairs,
                            instruction=_DEFAULT_CRITERION_INSTRUCT,
                            batch_size=8,
                        )
                        for idx, score_item in zip(matched_indices, crit_scores):
                            criteria_matrix[idx]["rerank_prob"] = round(
                                float(score_item["prob"]), 4
                            )
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            semantic_status = "SKIPPED"
            semantic_reason = f"Semantic reranker unavailable or failed: {exc}"
            semantic_model = None
            semantic_prob = None
            semantic_logit = None
            if isinstance(criteria_matrix, list):
                for row in criteria_matrix:
                    row["rerank_prob"] = None
        finally:
            if owns_reranker and active_reranker is not None:
                active_reranker.release()

    match_band, match_band_basis = _determine_match_band(
        recovered_text=recovered_text,
        is_structured=jd.is_structured,
        criteria_summary=criteria_summary,
        tfidf_cosine=tfidf_cosine,
        semantic_status=semantic_status,
        semantic_prob=semantic_prob,
        taxonomy_hits=taxonomy_hits,
    )

    return {
        "profile_id": parsed_profile.profile_id,
        "engine_used": parsed_profile.engine_used,
        "jd_id": jd.jd_id,
        "jd_title": jd.title,
        "lang": jd_lang,
        "is_structured": jd.is_structured,
        "recovered_text_chars": len(recovered_text),
        "tfidf_cosine": tfidf_cosine,
        "semantic_status": semantic_status,
        "semantic_reason": semantic_reason,
        "reason": semantic_reason,
        "semantic_model": semantic_model,
        "semantic_prob": semantic_prob,
        "semantic_logit": semantic_logit,
        "criteria_matrix": criteria_matrix,
        "criteria_summary": criteria_summary,
        "match_band": match_band,
        "match_band_basis": match_band_basis,
    }


__all__ = [
    "QwenReranker",
    "compute_tfidf_cosine",
    "is_reranker_available",
    "run_criteria_and_semantic_match",
]
