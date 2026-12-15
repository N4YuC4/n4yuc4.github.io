"""Lexical BM25 pool ranking, recursive-descent Boolean AST search, knockout rules, and EN/TR skill taxonomy."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

import snowballstemmer
from rank_bm25 import BM25Okapi

from ats_sim.analyzers.integrity import normalize_text
from ats_sim.analyzers.profiles import ParsedProfileResult
from ats_sim.matching.corpus import CompetingCV, JobPosting

_SUPPORTED_LANGS: frozenset[str] = frozenset({"en", "tr"})
_VALID_BOOLEAN_MODES: frozenset[str] = frozenset({"exact", "stemmed", "stemmed_taxonomy"})

_STEMMERS: dict[str, Any] = {
    "en": snowballstemmer.stemmer("english"),
    "tr": snowballstemmer.stemmer("turkish"),
}

# Preserve tech tokens with internal hyphens/slashes/dots/ampersands (e.g. yolov8-seg,
# scikit-learn, ci/cd, 8-bit, llama.cpp, w&b) and trailing ++/# (e.g. c++, c#) in exact mode.
_EXACT_TOKEN_RE = re.compile(r"[^\W_]+(?:[-/.&][^\W_]+)*(?:\+\+|#)?", re.UNICODE)
_SPLIT_CONNECTOR_RE = re.compile(r"[-/.]+")
_SPACED_AMP_RE = re.compile(r"\s&\s")

_BM25_STOPWORDS_EN: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "of",
        "on",
        "or",
        "our",
        "that",
        "the",
        "this",
        "to",
        "via",
        "we",
        "with",
    }
)
_BM25_STOPWORDS_TR: frozenset[str] = frozenset(
    {
        "az",
        "bir",
        "bu",
        "da",
        "de",
        "en",
        "gibi",
        "için",
        "ile",
        "ilgili",
        "kadar",
        "olan",
        "olarak",
        "üzerinde",
        "üzerinden",
        "ve",
        "veya",
    }
)

SKILL_TAXONOMY: dict[str, set[str]] = {
    "python": {"python"},
    "c++": {"c++", "cpp"},
    "java": {"java"},
    "sql": {"sql", "sql queries", "sql sorguları"},
    "postgresql": {"postgresql", "postgres"},
    "sqlite": {"sqlite"},
    "mysql": {"mysql"},
    "pytorch": {"pytorch", "torch"},
    "tensorflow": {"tensorflow", "keras"},
    "scikit-learn": {"scikit-learn", "sklearn"},
    "machine learning": {
        "machine learning",
        "ml",
        "makine öğrenimi",
        "makine öğrenmesi",
    },
    "deep learning": {
        "deep learning",
        "derin öğrenme",
        "neural networks",
        "yapay sinir ağları",
    },
    "artificial intelligence": {
        "artificial intelligence",
        "ai",
        "yapay zeka",
    },
    "natural language processing": {
        "nlp",
        "natural language processing",
        "doğal dil işleme",
    },
    "large language model": {
        "llm",
        "llms",
        "large language model",
        "large language models",
        "çok modlu llm",
        "büyük dil modeli",
        "büyük dil modelleri",
    },
    "retrieval augmented generation": {
        "rag",
        "retrieval augmented generation",
        "retrieval-augmented generation",
    },
    "embeddings": {
        "embeddings",
        "embedding",
        "gömme",
    },
    "qdrant": {"qdrant"},
    "vector database": {
        "vector database",
        "vektör veritabanı",
        "vektör veritabanları",
        "pgvector",
        "faiss",
        "chroma",
    },
    "transformers": {
        "transformers",
        "transformer",
        "bert",
    },
    "hugging face": {
        "hugging face",
        "huggingface",
    },
    "fine-tuning": {
        "fine-tuning",
        "fine tuning",
        "finetuning",
        "ince ayar",
        "lora",
        "peft",
        "lora/peft",
    },
    "computer vision": {
        "computer vision",
        "bilgisayarlı görü",
        "görüntü işleme",
        "opencv",
    },
    "object detection & segmentation": {
        "yolo",
        "yolov8",
        "yolov8-seg",
        "object detection",
        "nesne tespiti",
        "segmentation",
        "segmentasyon",
        "mask r-cnn",
    },
    "edge ai": {
        "edge ai",
        "uç yapay zeka",
        "gömülü yapay zeka",
        "gömülü ai",
        "gömülü sistemler",
        "embedded ai",
        "embedded",
        "gömülü",
        "jetson",
        "nvidia jetson",
        "tinyml",
    },
    "quantization": {
        "quantization",
        "kuantizasyon",
        "int8",
        "8-bit",
    },
    "model optimization": {
        "model optimization",
        "model optimizasyonu",
        "çıkarım optimizasyonu",
        "inference optimization",
        "pruning",
        "budama",
    },
    "onnx runtime": {
        "onnx",
        "onnx runtime",
        "ort mobile",
    },
    "tensorrt": {"tensorrt", "nvidia tensorrt"},
    "vllm": {"vllm"},
    "local llm inference": {"llama.cpp", "llama-cpp-python"},
    "fastapi": {"fastapi"},
    "rest api": {
        "rest api",
        "rest apis",
        "restful",
        "model serving",
        "model servisleme",
    },
    "docker": {"docker", "dockerfile", "dockerfiles"},
    "kubernetes": {"kubernetes", "k8s", "eks", "gke"},
    "aws": {"aws", "amazon web services", "ec2", "s3", "ecs"},
    "gcp": {"gcp", "google cloud", "google cloud platform", "cloud run"},
    "azure": {"azure", "microsoft azure"},
    "ci/cd": {
        "ci/cd",
        "cicd",
        "github actions",
        "jenkins",
        "continuous integration",
        "continuous deployment",
        "sürekli entegrasyon",
    },
    "unit testing": {
        "unit testing",
        "unit test",
        "unit tests",
        "unit-tested",
        "birim testi",
        "birim test",
        "birim testleri",
    },
    "pytest": {"pytest"},
    "mlflow": {"mlflow"},
    "weights & biases": {"weights & biases", "weights and biases", "wandb", "w&b"},
    "terraform": {"terraform", "iac", "infrastructure as code"},
    "prometheus": {"prometheus"},
    "grafana": {"grafana"},
    "airflow": {"airflow", "apache airflow"},
    "redis": {"redis"},
    "cuda": {"cuda"},
    "ros2": {"ros2", "ros"},
    "deepstream": {"deepstream", "nvidia deepstream"},
    "linux": {"linux", "ubuntu", "debian", "bash", "shell scripting", "bash/shell"},
    "git": {"git", "github", "git/github", "gitlab", "version control", "versiyon kontrolü"},
    "research publications": {
        "publication",
        "publications",
        "paper",
        "benchmark",
        "yayın",
        "yayınlar",
        "makale",
    },
}

_LANGUAGE_ALIASES: dict[str, frozenset[str]] = {
    "english": frozenset({"english", "ingilizce", "en", "eng"}),
    "turkish": frozenset({"turkish", "türkçe", "turkce", "tr"}),
    "german": frozenset({"german", "almanca", "de"}),
    "french": frozenset({"french", "fransızca", "fransizca", "fr"}),
    "spanish": frozenset({"spanish", "ispanyolca", "es"}),
}

_DEGREE_MARKER_RE = re.compile(
    r"(?<!\w)(?:"
    r"bachelor(?:'s|s)?|master(?:'s|s)?|doctorate|associate(?:'s)?|degree|"
    r"b\.s\.?|b\.sc\.?|b\.a\.?|b\.eng\.?|m\.s\.?|m\.sc\.?|m\.a\.?|m\.eng\.?|"
    r"bsc|msc|beng|meng|ph\.?d\.?|lisans|yüksek\s+lisans|önlisans|doktora"
    r")(?!\w)",
    re.IGNORECASE,
)

_LOCATION_NOISE_WORDS: frozenset[str] = frozenset(
    {
        "acik",
        "and",
        "at",
        "calisabilir",
        "emea",
        "eu",
        "full",
        "hibrit",
        "hybrid",
        "in",
        "ofis",
        "on",
        "onsite",
        "open",
        "or",
        "relocation",
        "remote",
        "supported",
        "tam",
        "tasinmaya",
        "time",
        "to",
        "uk",
        "uzaktan",
        "ve",
        "veya",
        "work",
        "zamanli",
    }
)
_LOCATION_ALIASES: dict[str, str] = {
    "turkiye": "turkey",
    "munchen": "munich",
    "koln": "cologne",
}
_COUNTRY_TOKENS: frozenset[str] = frozenset(
    {
        "canada",
        "deutschland",
        "england",
        "france",
        "germany",
        "italy",
        "netherlands",
        "poland",
        "spain",
        "sweden",
        "turkey",
        "usa",
    }
)
_TURKISH_ASCII_TRANS = str.maketrans({"ı": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u"})


def _resolve_lang(lang: str) -> str:
    if not isinstance(lang, str):
        raise ValueError(f"Language must be a string, got {type(lang).__name__}")
    resolved = lang.strip().lower()
    if resolved not in _SUPPORTED_LANGS:
        raise ValueError(
            f"Unsupported language {lang!r}; expected one of {sorted(_SUPPORTED_LANGS)}"
        )
    return resolved


def _stem_exact_tokens(exact_tokens: list[str], stemmer: Any, fold_turkish_i: bool = False) -> list[str]:
    expanded: list[str] = []
    for tok in exact_tokens:
        cur = tok.replace("ı", "i") if fold_turkish_i else tok
        if cur.endswith("++") or cur.endswith("#"):
            expanded.append(cur)
            continue
        parts = [part for part in _SPLIT_CONNECTOR_RE.split(cur) if part]
        expanded.extend(stemmer.stemWords(parts))
    return expanded


def tokenize_text(text: str, lang: str = "en", stemmed: bool = False) -> list[str]:
    """Normalize and tokenize text with optional EN/TR Snowball stemming.

    In exact mode (`stemmed=False`), punctuated tech tokens such as ``yolov8-seg``,
    ``c++``, ``scikit-learn``, ``8-bit``, ``ci/cd``, and ``w&b`` are preserved intact.
    In stemmed mode (`stemmed=True`), hyphen/slash/dot-joined components are split
    before stemming while preserving ``++``, ``#``, and ``&`` in compact tokens.
    """
    resolved = _resolve_lang(lang)
    if not text:
        return []

    norm = normalize_text(text, lang=resolved, collapse_whitespace=True)
    if not norm:
        return []

    raw_tokens = _EXACT_TOKEN_RE.findall(norm)
    if not stemmed:
        return raw_tokens

    return _stem_exact_tokens(raw_tokens, _STEMMERS[resolved], fold_turkish_i=False)


@dataclass(frozen=True)
class _TextTokenViews:
    normalized_text: str
    folded_normalized_text: str
    exact_tokens: list[str]
    exact_set: frozenset[str]
    stemmed_tokens: list[str]
    stemmed_set: frozenset[str]
    folded_exact_tokens: list[str]
    folded_exact_set: frozenset[str]
    folded_stemmed_tokens: list[str]
    folded_stemmed_set: frozenset[str]


def _build_token_views(text: str, lang: str) -> _TextTokenViews:
    norm_text = normalize_text(text, lang=lang, collapse_whitespace=True)
    exact_toks = _EXACT_TOKEN_RE.findall(norm_text) if norm_text else []
    stemmed_toks = _stem_exact_tokens(exact_toks, _STEMMERS[lang], fold_turkish_i=False)
    if lang == "tr":
        folded_norm = norm_text.replace("ı", "i")
        folded_exact = [t.replace("ı", "i") for t in exact_toks]
        # Fold ı -> i BEFORE Turkish Snowball stemming so ASCII-I tech terms (FastAPI, API, OpenAI)
        # match lowercase equivalents instead of losing trailing -ı under vowel harmony.
        folded_stemmed = _stem_exact_tokens(exact_toks, _STEMMERS["tr"], fold_turkish_i=True)
    else:
        folded_norm = norm_text
        folded_exact = exact_toks
        folded_stemmed = stemmed_toks
    return _TextTokenViews(
        normalized_text=norm_text,
        folded_normalized_text=folded_norm,
        exact_tokens=exact_toks,
        exact_set=frozenset(exact_toks),
        stemmed_tokens=stemmed_toks,
        stemmed_set=frozenset(stemmed_toks),
        folded_exact_tokens=folded_exact,
        folded_exact_set=frozenset(folded_exact),
        folded_stemmed_tokens=folded_stemmed,
        folded_stemmed_set=frozenset(folded_stemmed),
    )


def _spaced_ampersand_pattern(phrase: str, lang: str, allow_and: bool, fold_i: bool = False) -> re.Pattern[str] | None:
    norm_phrase = normalize_text(phrase, lang=lang, collapse_whitespace=True)
    if fold_i:
        norm_phrase = norm_phrase.replace("ı", "i")
    if not _SPACED_AMP_RE.search(norm_phrase):
        return None
    segments = [seg.strip() for seg in norm_phrase.split("&")]
    part_patterns: list[str] = []
    for seg in segments:
        words = _EXACT_TOKEN_RE.findall(seg)
        if not words:
            return None
        part_patterns.append(r"\s+".join(re.escape(w) for w in words))
    joiner = r"\s*(?:&|and)\s*" if allow_and else r"\s*&\s*"
    return re.compile(rf"(?<!\w){joiner.join(part_patterns)}(?!\w)")


def _contains_token_sequence(
    needle: list[str],
    haystack: list[str],
    haystack_set: frozenset[str],
) -> bool:
    if not needle:
        return False
    n = len(needle)
    if n == 1:
        return needle[0] in haystack_set
    if n > len(haystack) or any(tok not in haystack_set for tok in needle):
        return False
    first = needle[0]
    limit = len(haystack) - n + 1
    for idx in range(limit):
        if haystack[idx] == first and haystack[idx : idx + n] == needle:
            return True
    return False


@dataclass(frozen=True)
class _CompiledAlias:
    raw: str
    exact_by_lang: dict[str, list[str]]
    stemmed_by_lang: dict[str, list[str]]
    folded_exact_tr: list[str]
    folded_stemmed_tr: list[str]
    amp_regex_by_lang: dict[str, re.Pattern[str] | None]
    folded_amp_regex_tr: re.Pattern[str] | None


def _compile_taxonomy() -> dict[str, list[_CompiledAlias]]:
    compiled: dict[str, list[_CompiledAlias]] = {}
    for canonical, aliases in SKILL_TAXONOMY.items():
        all_forms = sorted({canonical, *aliases}, key=lambda s: (len(s), s))
        items: list[_CompiledAlias] = []
        for form in all_forms:
            exact_en = tokenize_text(form, lang="en", stemmed=False)
            exact_tr = tokenize_text(form, lang="tr", stemmed=False)
            stem_en = tokenize_text(form, lang="en", stemmed=True)
            stem_tr = tokenize_text(form, lang="tr", stemmed=True)
            items.append(
                _CompiledAlias(
                    raw=form,
                    exact_by_lang={"en": exact_en, "tr": exact_tr},
                    stemmed_by_lang={"en": stem_en, "tr": stem_tr},
                    folded_exact_tr=[t.replace("ı", "i") for t in exact_tr],
                    folded_stemmed_tr=_stem_exact_tokens(exact_tr, _STEMMERS["tr"], fold_turkish_i=True),
                    amp_regex_by_lang={
                        "en": _spaced_ampersand_pattern(form, "en", allow_and=True),
                        "tr": _spaced_ampersand_pattern(form, "tr", allow_and=True),
                    },
                    folded_amp_regex_tr=_spaced_ampersand_pattern(
                        form, "tr", allow_and=True, fold_i=True
                    ),
                )
            )
        compiled[canonical] = items
    return compiled


_COMPILED_TAXONOMY: dict[str, list[_CompiledAlias]] = _compile_taxonomy()


def _alias_matches_views(alias: _CompiledAlias, views: _TextTokenViews, lang: str) -> bool:
    amp_pat = alias.amp_regex_by_lang[lang]
    if amp_pat is not None:
        if amp_pat.search(views.normalized_text):
            return True
        if lang == "tr" and alias.folded_amp_regex_tr is not None:
            return bool(alias.folded_amp_regex_tr.search(views.folded_normalized_text))
        return False

    if _contains_token_sequence(alias.exact_by_lang[lang], views.exact_tokens, views.exact_set):
        return True
    if _contains_token_sequence(alias.stemmed_by_lang[lang], views.stemmed_tokens, views.stemmed_set):
        return True
    if lang == "tr":
        if _contains_token_sequence(
            alias.folded_exact_tr, views.folded_exact_tokens, views.folded_exact_set
        ):
            return True
        if _contains_token_sequence(
            alias.folded_stemmed_tr, views.folded_stemmed_tokens, views.folded_stemmed_set
        ):
            return True
        # Match lowercase English aliases against Turkish uppercase tech acronyms after ı->i folding.
        if _contains_token_sequence(
            alias.exact_by_lang["en"], views.folded_exact_tokens, views.folded_exact_set
        ):
            return True
        if _contains_token_sequence(
            alias.stemmed_by_lang["en"], views.folded_stemmed_tokens, views.folded_stemmed_set
        ):
            return True
    return False


def _term_maps_to_concepts(term: str, lang: str) -> list[str]:
    term_exact = tokenize_text(term, lang=lang, stemmed=False)
    term_stem = tokenize_text(term, lang=lang, stemmed=True)
    term_folded_exact = [t.replace("ı", "i") for t in term_exact] if lang == "tr" else term_exact
    term_folded_stem = (
        _stem_exact_tokens(term_exact, _STEMMERS["tr"], fold_turkish_i=True)
        if lang == "tr"
        else term_stem
    )

    matched: list[str] = []
    for canonical, compiled_aliases in _COMPILED_TAXONOMY.items():
        for alias in compiled_aliases:
            if (
                (term_exact and term_exact == alias.exact_by_lang[lang])
                or (term_stem and term_stem == alias.stemmed_by_lang[lang])
                or (term_folded_exact and term_folded_exact == alias.folded_exact_tr)
                or (term_folded_stem and term_folded_stem == alias.folded_stemmed_tr)
                or (lang == "tr" and term_folded_exact == alias.exact_by_lang["en"])
                or (lang == "tr" and term_folded_stem == alias.stemmed_by_lang["en"])
            ):
                matched.append(canonical)
                break
    return matched


def extract_taxonomy_hits(
    jd_text: str,
    candidate_text: str,
    lang: str = "en",
) -> dict[str, Any]:
    """Extract canonical EN/TR skill taxonomy hits from JD text and candidate recovered text."""
    resolved = _resolve_lang(lang)
    jd_views = _build_token_views(jd_text, resolved)
    cand_views = _build_token_views(candidate_text, resolved)

    jd_concepts: list[str] = []
    jd_aliases: dict[str, list[str]] = {}
    cand_concepts: list[str] = []
    cand_aliases: dict[str, list[str]] = {}

    for canonical, compiled_aliases in _COMPILED_TAXONOMY.items():
        jd_hits = [a.raw for a in compiled_aliases if _alias_matches_views(a, jd_views, resolved)]
        if jd_hits:
            jd_concepts.append(canonical)
            jd_aliases[canonical] = jd_hits

        cand_hits = [a.raw for a in compiled_aliases if _alias_matches_views(a, cand_views, resolved)]
        if cand_hits:
            cand_concepts.append(canonical)
            cand_aliases[canonical] = cand_hits

    cand_set = set(cand_concepts)
    matched_concepts = [c for c in jd_concepts if c in cand_set]
    missing_concepts = [c for c in jd_concepts if c not in cand_set]
    matched_aliases = {c: cand_aliases[c] for c in matched_concepts}
    coverage = round(len(matched_concepts) / len(jd_concepts), 4) if jd_concepts else 0.0

    return {
        "jd_concepts": jd_concepts,
        "candidate_concepts": cand_concepts,
        "matched_concepts": matched_concepts,
        "missing_concepts": missing_concepts,
        "jd_aliases": jd_aliases,
        "matched_aliases": matched_aliases,
        "coverage": coverage,
    }


@dataclass(frozen=True)
class _BoolToken:
    kind: str  # LPAREN | RPAREN | AND | OR | NOT | PHRASE | TERM
    value: str


class _BoolNode:
    """AST base node for recursive-descent Boolean queries."""


@dataclass(frozen=True)
class _TermNode(_BoolNode):
    value: str
    quoted: bool


@dataclass(frozen=True)
class _NotNode(_BoolNode):
    child: _BoolNode


@dataclass(frozen=True)
class _AndNode(_BoolNode):
    left: _BoolNode
    right: _BoolNode


@dataclass(frozen=True)
class _OrNode(_BoolNode):
    left: _BoolNode
    right: _BoolNode


def _lex_boolean_query(query: str) -> list[_BoolToken]:
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Boolean query must be a non-empty string")

    tokens: list[_BoolToken] = []
    i = 0
    n = len(query)
    while i < n:
        ch = query[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "(":
            tokens.append(_BoolToken("LPAREN", "("))
            i += 1
            continue
        if ch == ")":
            tokens.append(_BoolToken("RPAREN", ")"))
            i += 1
            continue
        if ch == '"':
            end_idx = query.find('"', i + 1)
            if end_idx == -1:
                raise ValueError(f"Unclosed quoted phrase in Boolean query: {query!r}")
            phrase = query[i + 1 : end_idx].strip()
            if not phrase:
                raise ValueError(f"Empty quoted phrase in Boolean query: {query!r}")
            tokens.append(_BoolToken("PHRASE", phrase))
            i = end_idx + 1
            continue

        start = i
        while i < n and not query[i].isspace() and query[i] not in '()"':
            i += 1
        word = query[start:i]
        if word in {"AND", "OR", "NOT"}:
            tokens.append(_BoolToken(word, word))
        else:
            tokens.append(_BoolToken("TERM", word))
    return tokens


class _BooleanQueryParser:
    """Recursive-descent parser for AND / OR / NOT / (...) / "..." Boolean queries."""

    def __init__(self, tokens: list[_BoolToken], raw_query: str) -> None:
        self._tokens = tokens
        self._raw_query = raw_query
        self._pos = 0

    def _peek(self) -> _BoolToken | None:
        if self._pos < len(self._tokens):
            return self._tokens[self._pos]
        return None

    def _consume(self) -> _BoolToken:
        tok = self._tokens[self._pos]
        self._pos += 1
        return tok

    def parse(self) -> _BoolNode:
        node = self._parse_or()
        if self._pos != len(self._tokens):
            extra = self._tokens[self._pos]
            raise ValueError(
                f"Unexpected token {extra.value!r} at position {self._pos} in Boolean query {self._raw_query!r}"
            )
        return node

    def _parse_or(self) -> _BoolNode:
        node = self._parse_and()
        while (tok := self._peek()) is not None and tok.kind == "OR":
            self._consume()
            right = self._parse_and()
            node = _OrNode(node, right)
        return node

    def _parse_and(self) -> _BoolNode:
        node = self._parse_not()
        while (tok := self._peek()) is not None and tok.kind == "AND":
            self._consume()
            right = self._parse_not()
            node = _AndNode(node, right)
        return node

    def _parse_not(self) -> _BoolNode:
        tok = self._peek()
        if tok is not None and tok.kind == "NOT":
            self._consume()
            return _NotNode(self._parse_not())
        return self._parse_primary()

    def _parse_primary(self) -> _BoolNode:
        tok = self._peek()
        if tok is None:
            raise ValueError(f"Unexpected end of Boolean query: {self._raw_query!r}")
        if tok.kind == "LPAREN":
            self._consume()
            inner = self._parse_or()
            close_tok = self._peek()
            if close_tok is None or close_tok.kind != "RPAREN":
                raise ValueError(f"Missing closing ')' in Boolean query: {self._raw_query!r}")
            self._consume()
            return inner
        if tok.kind in {"PHRASE", "TERM"}:
            self._consume()
            return _TermNode(value=tok.value, quoted=(tok.kind == "PHRASE"))
        raise ValueError(f"Unexpected token {tok.value!r} in Boolean query: {self._raw_query!r}")


def _format_bool_node(node: _BoolNode) -> str:
    if isinstance(node, _TermNode):
        return node.value
    if isinstance(node, _NotNode):
        inner = _format_bool_node(node.child)
        if isinstance(node.child, (_AndNode, _OrNode)):
            return f"NOT ({inner})"
        return f"NOT {inner}"
    if isinstance(node, _AndNode):
        return f"{_format_bool_node(node.left)} AND {_format_bool_node(node.right)}"
    if isinstance(node, _OrNode):
        return f"{_format_bool_node(node.left)} OR {_format_bool_node(node.right)}"
    return ""


def _term_matches_views(
    term: str,
    views: _TextTokenViews,
    lang: str,
    mode: str,
) -> bool:
    amp_pat = _spaced_ampersand_pattern(
        term, lang=lang, allow_and=(mode == "stemmed_taxonomy")
    )
    if amp_pat is not None:
        if amp_pat.search(views.normalized_text):
            return True
        if lang == "tr" and mode != "exact":
            folded_amp = _spaced_ampersand_pattern(
                term, lang="tr", allow_and=(mode == "stemmed_taxonomy"), fold_i=True
            )
            if folded_amp is not None and folded_amp.search(views.folded_normalized_text):
                return True
        if mode != "stemmed_taxonomy":
            return False
    else:
        if mode == "exact":
            needle = tokenize_text(term, lang=lang, stemmed=False)
            return _contains_token_sequence(needle, views.exact_tokens, views.exact_set)

        needle_exact = tokenize_text(term, lang=lang, stemmed=False)
        needle_stem = _stem_exact_tokens(needle_exact, _STEMMERS[lang], fold_turkish_i=False)
        if _contains_token_sequence(needle_stem, views.stemmed_tokens, views.stemmed_set):
            return True

        if lang == "tr":
            folded_needle_stem = _stem_exact_tokens(
                needle_exact, _STEMMERS["tr"], fold_turkish_i=True
            )
            if _contains_token_sequence(
                folded_needle_stem, views.folded_stemmed_tokens, views.folded_stemmed_set
            ):
                return True

        if mode == "stemmed":
            return False

    # mode == "stemmed_taxonomy": expand via canonical EN/TR skill taxonomy concepts
    for canonical in _term_maps_to_concepts(term, lang):
        for alias in _COMPILED_TAXONOMY[canonical]:
            if _alias_matches_views(alias, views, lang):
                return True
    return False


def _eval_bool_ast(
    node: _BoolNode,
    views: _TextTokenViews,
    lang: str,
    mode: str,
) -> tuple[bool, list[str]]:
    if isinstance(node, _TermNode):
        if _term_matches_views(node.value, views, lang, mode):
            return True, []
        return False, [node.value]

    if isinstance(node, _NotNode):
        child_ok, _ = _eval_bool_ast(node.child, views, lang, mode)
        if not child_ok:
            return True, []
        return False, [_format_bool_node(node)]

    if isinstance(node, _AndNode):
        left_ok, left_missing = _eval_bool_ast(node.left, views, lang, mode)
        right_ok, right_missing = _eval_bool_ast(node.right, views, lang, mode)
        if left_ok and right_ok:
            return True, []
        missing = ([] if left_ok else left_missing) + ([] if right_ok else right_missing)
        return False, missing

    if isinstance(node, _OrNode):
        left_ok, _ = _eval_bool_ast(node.left, views, lang, mode)
        right_ok, _ = _eval_bool_ast(node.right, views, lang, mode)
        if left_ok or right_ok:
            return True, []
        return False, [_format_bool_node(node)]

    raise TypeError(f"Unsupported Boolean AST node: {type(node).__name__}")


def evaluate_boolean_query(
    query: str,
    text: str,
    lang: str = "en",
    mode: str = "exact",
) -> tuple[bool, list[str]]:
    """Evaluate a Boolean recruiter search query over extracted text.

    Supports ``AND``, ``OR``, ``NOT``, nested parentheses ``(...)``, and quoted phrases.
    Returns ``(passed, missing_clauses)`` where ``missing_clauses`` lists the unmet
    terms, phrases, OR-branches, or violated negations when ``passed`` is ``False``.
    """
    resolved_lang = _resolve_lang(lang)
    if mode not in _VALID_BOOLEAN_MODES:
        raise ValueError(
            f"Unsupported Boolean mode {mode!r}; expected one of {sorted(_VALID_BOOLEAN_MODES)}"
        )

    tokens = _lex_boolean_query(query)
    ast_root = _BooleanQueryParser(tokens, query).parse()
    views = _build_token_views(text, resolved_lang)
    return _eval_bool_ast(ast_root, views, resolved_lang, mode)


def _bm25_stopwords(lang: str, stemmed: bool) -> frozenset[str]:
    base = _BM25_STOPWORDS_TR if lang == "tr" else _BM25_STOPWORDS_EN
    if not stemmed:
        return base
    stemmed_set: set[str] = set()
    for word in base:
        stemmed_set.update(tokenize_text(word, lang=lang, stemmed=True))
    return frozenset(stemmed_set)


def _filter_bm25_tokens(tokens: list[str], stopwords: frozenset[str]) -> list[str]:
    filtered = [tok for tok in tokens if tok not in stopwords]
    return filtered if filtered else tokens


def _tokenize_for_bm25(text: str, lang: str, stemmed: bool) -> list[str]:
    if not text:
        return []
    if not (lang == "tr" and stemmed):
        return tokenize_text(text, lang=lang, stemmed=stemmed)

    # Preserve genuine Turkish 'ı' in Turkish words while ASCII-lowercasing pure-ASCII tokens
    # containing uppercase 'I' (e.g. FastAPI, API, OpenAI, NVIDIA) before Turkish Snowball stemming.
    nfkc = unicodedata.normalize("NFKC", text)
    raw_tokens = _EXACT_TOKEN_RE.findall(nfkc)
    normalized_tokens = [
        tok.lower() if (tok.isascii() and "I" in tok) else normalize_text(tok, lang="tr")
        for tok in raw_tokens
    ]
    return _stem_exact_tokens(
        [t for t in normalized_tokens if t], _STEMMERS["tr"], fold_turkish_i=False
    )


def _compute_bm25_mode(
    candidate_text: str,
    jd: JobPosting,
    pool: list[CompetingCV],
    lang: str,
    stemmed: bool,
) -> dict[str, Any]:
    mode_label = "stemmed" if stemmed else "exact"
    stopwords = _bm25_stopwords(lang, stemmed)

    jd_source = jd.raw_jd_text.strip() or " ".join(
        [jd.title, *jd.must_have_skills, *jd.nice_to_have_skills]
    )
    query_tokens = _filter_bm25_tokens(_tokenize_for_bm25(jd_source, lang=lang, stemmed=stemmed), stopwords)
    cand_tokens = _filter_bm25_tokens(_tokenize_for_bm25(candidate_text, lang=lang, stemmed=stemmed), stopwords)
    comp_tokens = [
        _filter_bm25_tokens(_tokenize_for_bm25(cv.text, lang=lang, stemmed=stemmed), stopwords)
        for cv in pool
    ]

    corpus = [cand_tokens] + comp_tokens
    total_pool = len(corpus)

    if not query_tokens or all(not doc for doc in corpus):
        return {
            "mode": mode_label,
            "rank": 1,
            "total_pool": total_pool,
            "percentile": 0.0,
            "candidate_score": 0.0,
            "top_competitor_score": 0.0,
            "top_competitor_id": pool[0].cv_id if pool else None,
            "candidate_token_count": len(cand_tokens),
        }

    bm25 = BM25Okapi(corpus)
    raw_scores = [float(val) for val in bm25.get_scores(query_tokens)]
    cand_score = raw_scores[0]
    comp_scores = raw_scores[1:]

    if comp_scores:
        best_idx = max(range(len(comp_scores)), key=lambda idx: comp_scores[idx])
        top_comp_score = comp_scores[best_idx]
        top_comp_id: str | None = pool[best_idx].cv_id
        strictly_higher = sum(1 for sc in comp_scores if sc > cand_score)
        strictly_lower = sum(1 for sc in comp_scores if sc < cand_score)
        rank = 1 + strictly_higher
        percentile = round(100.0 * strictly_lower / len(comp_scores), 2)
    else:
        top_comp_score = 0.0
        top_comp_id = None
        rank = 1
        percentile = 100.0 if cand_score > 0.0 else 0.0

    return {
        "mode": mode_label,
        "rank": rank,
        "total_pool": total_pool,
        "percentile": percentile,
        "candidate_score": round(cand_score, 4),
        "top_competitor_score": round(top_comp_score, 4),
        "top_competitor_id": top_comp_id,
        "candidate_token_count": len(cand_tokens),
    }


def _canonicalize_language(name: str) -> str:
    norm_tr = normalize_text(name, lang="tr")
    norm_en = normalize_text(name, lang="en")
    for canon, aliases in _LANGUAGE_ALIASES.items():
        if norm_tr in aliases or norm_en in aliases:
            return canon
    return norm_tr or norm_en


def _evaluate_min_experience_knockout(
    min_months: Any,
    fields: dict[str, Any],
) -> dict[str, Any]:
    if min_months is None:
        return {
            "status": "N/A",
            "required": None,
            "observed": fields.get("experience_months"),
            "reason": "No minimum experience requirement configured",
        }

    exp_months = fields.get("experience_months")
    experiences = fields.get("experiences")
    if exp_months is None:
        return {
            "status": "UNKNOWN",
            "required": min_months,
            "observed": None,
            "reason": "Experience duration missing in parsed profile fields",
        }

    months_val = int(exp_months)
    exp_list = experiences if isinstance(experiences, list) else []
    if months_val == 0 and not exp_list:
        return {
            "status": "UNKNOWN",
            "required": min_months,
            "observed": 0,
            "reason": f"No dated experience records extracted (0 months); cannot verify >= {min_months} months required",
        }

    is_intern_only = bool(exp_list) and all(
        "intern" in normalize_text(str(item.get("title") or ""), "en")
        or "staj" in normalize_text(str(item.get("title") or ""), "tr")
        for item in exp_list
        if isinstance(item, dict)
    )
    exp_desc = "extracted intern experience" if is_intern_only else "extracted experience"

    if months_val >= int(min_months):
        return {
            "status": "PASS",
            "required": min_months,
            "observed": months_val,
            "reason": f"{months_val} months {exp_desc} >= {min_months} months required",
        }
    return {
        "status": "FAIL",
        "required": min_months,
        "observed": months_val,
        "reason": f"{months_val} months {exp_desc} < {min_months} months required",
    }


def _evaluate_degree_knockout(
    requires_degree: Any,
    fields: dict[str, Any],
) -> dict[str, Any]:
    if not requires_degree:
        return {
            "status": "N/A",
            "required": bool(requires_degree) if requires_degree is not None else None,
            "observed": fields.get("education"),
            "reason": "No degree requirement configured",
        }

    education = fields.get("education")
    if not isinstance(education, list) or not education:
        return {
            "status": "UNKNOWN",
            "required": True,
            "observed": [],
            "reason": "No education entries extracted from parsed profile",
        }

    degrees = [
        str(entry.get("degree") or "").strip()
        for entry in education
        if isinstance(entry, dict) and str(entry.get("degree") or "").strip()
    ]
    if not degrees:
        return {
            "status": "UNKNOWN",
            "required": True,
            "observed": education,
            "reason": "Education records extracted without degree names",
        }

    has_formal_degree = False
    for deg in degrees:
        norm_tr = normalize_text(deg, lang="tr")
        norm_folded = norm_tr.replace("ı", "i")
        if _DEGREE_MARKER_RE.search(norm_tr) or _DEGREE_MARKER_RE.search(norm_folded):
            has_formal_degree = True
            break

    if has_formal_degree:
        return {
            "status": "PASS",
            "required": True,
            "observed": degrees,
            "reason": f"Degree extracted: {degrees[0]}",
        }
    return {
        "status": "FAIL",
        "required": True,
        "observed": degrees,
        "reason": f"No recognized academic degree marker in extracted education entry: {degrees[0]}",
    }


def _evaluate_languages_knockout(
    required_languages: Any,
    fields: dict[str, Any],
) -> dict[str, Any]:
    if not required_languages:
        return {
            "status": "N/A",
            "required": [],
            "observed": fields.get("languages"),
            "reason": "No language requirement configured",
        }

    req_list = [str(item).strip() for item in required_languages if str(item).strip()]
    ext_langs = fields.get("languages")
    if not isinstance(ext_langs, list) or not ext_langs:
        return {
            "status": "UNKNOWN",
            "required": req_list,
            "observed": [],
            "reason": f"No languages extracted from parsed profile to verify {req_list}",
        }

    observed_names = [
        str(item.get("language") or "").strip()
        for item in ext_langs
        if isinstance(item, dict) and str(item.get("language") or "").strip()
    ]
    observed_canon = {_canonicalize_language(name) for name in observed_names}
    missing = [req for req in req_list if _canonicalize_language(req) not in observed_canon]

    if not missing:
        return {
            "status": "PASS",
            "required": req_list,
            "observed": observed_names,
            "reason": f"Matched required language(s): {', '.join(req_list)}",
        }
    return {
        "status": "FAIL",
        "required": req_list,
        "observed": observed_names,
        "reason": f"Missing required language(s): {', '.join(missing)}",
    }


def _extract_location_tokens(text: str) -> tuple[set[str], set[str]]:
    folded = normalize_text(text, lang="tr").translate(_TURKISH_ASCII_TRANS)
    places: set[str] = set()
    countries: set[str] = set()
    for raw_tok in re.findall(r"[a-z0-9]+", folded):
        if len(raw_tok) < 2 or raw_tok in _LOCATION_NOISE_WORDS:
            continue
        canon = _LOCATION_ALIASES.get(raw_tok, raw_tok)
        if canon in _COUNTRY_TOKENS:
            countries.add(canon)
        else:
            places.add(canon)
    return places, countries


def _evaluate_location_knockout(
    location_req: Any,
    fields: dict[str, Any],
) -> dict[str, Any]:
    if not location_req:
        return {
            "status": "N/A",
            "required": None,
            "observed": fields.get("location"),
            "reason": "No location requirement configured",
        }

    cand_loc = fields.get("location")
    if not isinstance(cand_loc, str) or not cand_loc.strip():
        return {
            "status": "UNKNOWN",
            "required": location_req,
            "observed": None,
            "reason": f"Candidate location not extracted; cannot verify '{location_req}'",
        }

    req_tr = normalize_text(location_req, "tr")
    req_en = normalize_text(location_req, "en")
    loc_tr = normalize_text(cand_loc, "tr")
    loc_en = normalize_text(cand_loc, "en")

    cand_remote = "remote" in loc_en or "uzaktan" in loc_tr
    cand_reloc = "relocation" in loc_en or "taşınma" in loc_tr

    req_remote = "remote" in req_en or "uzaktan" in req_tr
    req_reloc = "relocation" in req_en or "taşınma" in req_tr
    req_eu_only = "remote eu" in req_en

    if req_remote and cand_remote and not req_eu_only:
        return {
            "status": "PASS",
            "required": location_req,
            "observed": cand_loc,
            "reason": f"Candidate location '{cand_loc}' supports remote work '{location_req}'",
        }
    if req_reloc and cand_reloc:
        return {
            "status": "PASS",
            "required": location_req,
            "observed": cand_loc,
            "reason": f"Candidate location '{cand_loc}' supports relocation '{location_req}'",
        }

    req_places, req_countries = _extract_location_tokens(location_req)
    loc_places, loc_countries = _extract_location_tokens(cand_loc)
    geo_overlap = (req_places & loc_places) if req_places else (req_countries & loc_countries)
    if geo_overlap:
        return {
            "status": "PASS",
            "required": location_req,
            "observed": cand_loc,
            "reason": f"Candidate location '{cand_loc}' matches '{location_req}'",
        }

    if cand_reloc or cand_remote:
        return {
            "status": "UNKNOWN",
            "required": location_req,
            "observed": cand_loc,
            "reason": f"Candidate '{cand_loc}' indicates relocation/remote openness; city or work-authorization verification required for '{location_req}'",
        }

    return {
        "status": "FAIL",
        "required": location_req,
        "observed": cand_loc,
        "reason": f"Candidate location '{cand_loc}' does not satisfy '{location_req}'",
    }


def _evaluate_knockout_rules(
    jd: JobPosting,
    fields: dict[str, Any],
) -> dict[str, Any]:
    rules = jd.knockout_rules or {}
    checks = {
        "min_experience_months": _evaluate_min_experience_knockout(
            rules.get("min_experience_months"), fields
        ),
        "requires_degree": _evaluate_degree_knockout(rules.get("requires_degree"), fields),
        "required_languages": _evaluate_languages_knockout(
            rules.get("required_languages"), fields
        ),
        "location_requirement": _evaluate_location_knockout(
            rules.get("location_requirement"), fields
        ),
    }

    statuses = [c["status"] for c in checks.values()]
    failed_reasons = [c["reason"] for c in checks.values() if c["status"] == "FAIL"]
    unknown_reasons = [c["reason"] for c in checks.values() if c["status"] == "UNKNOWN"]

    if "FAIL" in statuses:
        overall = "FAIL"
    elif "UNKNOWN" in statuses:
        overall = "UNKNOWN"
    elif all(st == "N/A" for st in statuses):
        overall = "N/A"
    else:
        overall = "PASS"

    return {
        "overall_status": overall,
        "checks": checks,
        "failed_reasons": failed_reasons,
        "unknown_reasons": unknown_reasons,
    }


def _evaluate_boolean_queries(
    queries: list[str],
    recovered_text: str,
    lang: str,
) -> dict[str, Any]:
    per_query: list[dict[str, Any]] = []
    exact_passed_count = 0
    stemmed_passed_count = 0

    for query in queries:
        exact_ok, exact_missing = evaluate_boolean_query(
            query, recovered_text, lang=lang, mode="exact"
        )
        stem_ok, stem_missing = evaluate_boolean_query(
            query, recovered_text, lang=lang, mode="stemmed_taxonomy"
        )
        if exact_ok:
            exact_passed_count += 1
        if stem_ok:
            stemmed_passed_count += 1
        per_query.append(
            {
                "query": query,
                "exact_passed": exact_ok,
                "exact_missing": exact_missing,
                "stemmed_taxonomy_passed": stem_ok,
                "stemmed_taxonomy_missing": stem_missing,
            }
        )

    total = len(per_query)
    return {
        "total_queries": total,
        "exact_passed_count": exact_passed_count,
        "stemmed_taxonomy_passed_count": stemmed_passed_count,
        "exact_pass_rate": round(exact_passed_count / total, 4) if total else 0.0,
        "stemmed_taxonomy_pass_rate": round(stemmed_passed_count / total, 4) if total else 0.0,
        "per_query": per_query,
    }


def run_lexical_and_boolean_match(
    parsed_profile: ParsedProfileResult,
    jd: JobPosting,
    competing_cvs: list[CompetingCV],
) -> dict[str, Any]:
    """Run BM25 pool ranking, Boolean search, knockouts, and taxonomy matching.

    Strictly isolated from ground truth: operates solely on ``parsed_profile.recovered_text``
    and ``parsed_profile.fields``. Language separation is enforced against ``jd.lang``.
    """
    jd_lang = _resolve_lang(jd.lang)
    pool = [cv for cv in competing_cvs if _resolve_lang(cv.lang) == jd_lang]
    if competing_cvs and not pool:
        raise ValueError(
            f"Competing CV pool contains no entries matching JD language {jd_lang!r}"
        )

    recovered_text = parsed_profile.recovered_text or ""
    bm25_results = {
        "exact": _compute_bm25_mode(recovered_text, jd, pool, jd_lang, stemmed=False),
        "stemmed": _compute_bm25_mode(recovered_text, jd, pool, jd_lang, stemmed=True),
    }
    taxonomy_hits = extract_taxonomy_hits(jd.raw_jd_text, recovered_text, lang=jd_lang)

    if jd.is_structured:
        boolean_results: dict[str, Any] | str = _evaluate_boolean_queries(
            jd.boolean_queries, recovered_text, lang=jd_lang
        )
        knockout_results: dict[str, Any] | str = _evaluate_knockout_rules(
            jd, parsed_profile.fields
        )
    else:
        boolean_results = "N/A"
        knockout_results = "N/A"

    return {
        "profile_id": parsed_profile.profile_id,
        "engine_used": parsed_profile.engine_used,
        "jd_id": jd.jd_id,
        "jd_title": jd.title,
        "lang": jd_lang,
        "is_structured": jd.is_structured,
        "bm25": bm25_results,
        "boolean_results": boolean_results,
        "knockout_results": knockout_results,
        "taxonomy_hits": taxonomy_hits,
    }


__all__ = [
    "SKILL_TAXONOMY",
    "evaluate_boolean_query",
    "extract_taxonomy_hits",
    "run_lexical_and_boolean_match",
    "tokenize_text",
]
