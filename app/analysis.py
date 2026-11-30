import re
from collections import Counter

from app.models import Paper

ANALYSIS_LABEL = "Demo heuristics · not AI"
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z][a-z-]{2,}", re.IGNORECASE)
_STOP_WORDS = {
    "about", "across", "after", "also", "among", "been", "before", "between",
    "both", "based", "could", "data", "demo", "does", "each", "fictional",
    "from", "have", "illustrative", "into", "more", "most", "much", "must",
    "only", "other", "over", "paper", "researchlens", "result", "sample",
    "results", "same", "such", "than", "that", "their", "there", "these",
    "they", "this", "through", "under", "using", "were", "what", "when",
    "where", "which", "while", "with", "within", "without", "would",
}


def summarize_abstract(abstract: str) -> str:
    """Return a short extractive preview; this is not generated AI analysis."""
    sentences = [part.strip() for part in _SENTENCE_BOUNDARY.split(abstract) if part.strip()]
    summary = " ".join(sentences[:2]) or abstract.strip()
    if len(summary) > 360:
        summary = summary[:357].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return summary


def extract_keywords(title: str, abstract: str, limit: int = 5) -> list[str]:
    words = _WORD.findall(f"{title} {abstract}")
    counts = Counter(
        word.lower()
        for word in words
        if word.lower() not in _STOP_WORDS and len(word) > 3
    )
    return [word for word, _ in counts.most_common(limit)]


def enrich_paper(paper: Paper) -> Paper:
    return paper.model_copy(
        update={
            "summary": summarize_abstract(paper.abstract),
            "keywords": extract_keywords(paper.title, paper.abstract),
            "analysis_label": ANALYSIS_LABEL,
        }
    )
