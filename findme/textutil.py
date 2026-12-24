"""Bilingual text normalisation, keyword extraction and TF-IDF cosine similarity.

No heavyweight NLP dependency is required. The tokeniser handles English,
French and Arabic script (including removing Arabic diacritics and normalising
alef/ya/ta-marbuta variants).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Iterable

_ARABIC_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED]")
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ\u0600-\u06FF]+|\d+", re.UNICODE)

EN_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "between", "by",
    "can", "could", "did", "do", "does", "doing", "for", "from", "had", "has",
    "have", "having", "he", "her", "here", "hers", "herself", "him", "himself",
    "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just",
    "may", "me", "might", "more", "most", "must", "my", "myself", "no", "nor",
    "not", "of", "off", "on", "once", "only", "or", "other", "our", "ours",
    "ourselves", "out", "over", "own", "same", "she", "should", "so", "some",
    "such", "than", "that", "the", "their", "theirs", "them", "themselves",
    "then", "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "we", "were", "what", "when", "where",
    "which", "while", "who", "whom", "why", "will", "with", "would", "you",
    "your", "yours", "yourself", "yourselves", "based", "study", "paper",
    "article", "research", "results", "conclusion", "background", "objective",
    "objectives", "method", "methods", "methodology", "aim", "aims", "using",
    "used", "use", "also", "however", "therefore", "within", "across", "among",
    "during", "after", "before", "both", "each", "new", "one", "two", "three",
    "four", "five", "analysis", "analytical", "data", "approach", "finding",
    "findings", "significant", "associated", "association", "purpose",
}

FR_STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "de", "du", "dans", "et", "en", "sur",
    "pour", "par", "avec", "sans", "au", "aux", "ce", "cet", "cette", "ces",
    "est", "sont", "été", "être", "qui", "que", "quoi", "dont", "où", "mais",
    "ou", "donc", "or", "ni", "car", "ne", "pas", "plus", "moins", "se", "sa",
    "son", "ses", "leur", "leurs", "nous", "vous", "ils", "elles", "entre",
    "comme", "tout", "tous", "toute", "toutes", "étude", "recherche",
}

AR_STOPWORDS = {
    "في", "من", "إلى", "الى", "على", "عن", "مع", "هذا", "هذه", "ذلك", "تلك",
    "التي", "الذي", "الذين", "اللاتي", "كما", "أن", "إن", "كان", "كانت", "يكون",
    "هو", "هي", "هم", "هن", "نحن", "أنا", "أنت", "قد", "لقد", "لا", "لم", "لن",
    "ما", "ماذا", "حيث", "بين", "بعد", "قبل", "عند", "كل", "بعض", "غير", "أو",
    "او", "ثم", "حتى", "إذا", "اذا", "إذ", "لدى", "وفق", "خلال", "حول", "ضد",
    "دون", "سوى", "نحو", "منذ", "أي", "اي", "فيه", "فيها", "عليه", "عليها",
    "إليه", "إليها", "منه", "منها", "له", "لها", "بها", "به", "و", "ف", "ب",
    "ل", "ك", "دراسة", "البحث", "بحث", "مقال", "مقالة", "نتائج", "النتائج",
    "الهدف", "أهداف", "منهج", "منهجية", "المنهج", "المقدمة", "الخاتمة",
}

STOPWORDS = EN_STOPWORDS | FR_STOPWORDS | AR_STOPWORDS


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _ARABIC_DIACRITICS.sub("", text)
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    text = text.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    text = text.replace("ة", "ه")
    return text.lower()


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    tokens = _TOKEN_RE.findall(normalize_text(text))
    tokens = [t for t in tokens if len(t) > 1 or t.isdigit()]
    if keep_stopwords:
        return tokens
    return [t for t in tokens if t not in STOPWORDS]


def extract_terms(text: str, top_n: int = 12) -> list[str]:
    """Return frequent meaningful unigrams/bigrams in first-seen order."""

    tokens = tokenize(text)
    if not tokens:
        return []
    counts = Counter(tokens)
    for a, b in zip(tokens, tokens[1:]):
        counts[f"{a} {b}"] += 1
    # Prefer unigrams and bigrams that appear more than once, then frequency.
    ranked = sorted(
        counts.items(),
        key=lambda kv: (kv[1] * (1.6 if " " in kv[0] else 1.0), len(kv[0])),
        reverse=True,
    )
    result: list[str] = []
    for term, count in ranked:
        if count < 2 and len(result) >= max(4, top_n // 2):
            break
        if term not in result:
            result.append(term)
        if len(result) >= top_n:
            break
    return result


def _features(text: str) -> list[str]:
    tokens = tokenize(text)
    features = list(tokens)
    for a, b in zip(tokens, tokens[1:]):
        features.append(f"{a} {b}")
    return features


def tfidf_cosine(query: str, documents: list[str]) -> list[float]:
    """Compute TF-IDF cosine similarity of ``query`` against each document."""

    q_feats = _features(query)
    doc_feats = [_features(doc) for doc in documents]
    if not q_feats or not doc_feats:
        return [0.0 for _ in documents]

    df: Counter[str] = Counter()
    for feats in doc_feats:
        for term in set(feats):
            df[term] += 1

    n_docs = len(documents) + 1  # treat query as one extra document
    idf = {
        term: math.log((n_docs + 1) / (count + 1)) + 1.0
        for term, count in df.items()
    }

    def vectorize(feats: list[str]) -> dict[str, float]:
        counts = Counter(feats)
        return {
            term: (1.0 + math.log(count)) * idf.get(term, math.log(n_docs + 1) + 1.0)
            for term, count in counts.items()
        }

    q_vec = vectorize(q_feats)
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
    sims: list[float] = []
    for feats in doc_feats:
        d_vec = vectorize(feats)
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
        dot = sum(q_vec.get(t, 0.0) * v for t, v in d_vec.items() if t in q_vec)
        sims.append(dot / (q_norm * d_norm))
    return sims


def overlap_terms(query_terms: Iterable[str], reference_text: str, limit: int = 10) -> list[str]:
    ref = normalize_text(reference_text)
    ref_tokens = set(tokenize(reference_text, keep_stopwords=True))
    hits: list[str] = []
    for term in query_terms:
        norm = normalize_text(term)
        if not norm:
            continue
        if " " in norm:
            if norm in ref:
                hits.append(term)
        elif norm in ref_tokens:
            hits.append(term)
        if len(hits) >= limit:
            break
    return hits


def slugify(text: str, max_len: int = 60) -> str:
    text = normalize_text(text)
    text = re.sub(r"[^a-z0-9\u0600-\u06FF]+", "-", text).strip("-")
    if not text:
        return "manuscript"
    return text[:max_len].strip("-") or "manuscript"


def truncate(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"
