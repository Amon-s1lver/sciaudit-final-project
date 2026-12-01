"""Deterministic BM25 search over all blocks of a paper."""

import re
import unicodedata
from collections import Counter
from math import log1p

TOKEN = re.compile(r"[+-]?\d+(?:[.,]\d+)?%?|[^\W\d_]+", re.UNICODE)


def _tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u2212", "-")
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    return TOKEN.findall(text)


def retrieve(paper, query, *, top_k=8):
    """Return [{'block': original_block, 'score': float}, ...] in BM25 order."""
    if top_k < 1:
        raise ValueError("top_k must be positive")

    blocks = paper["blocks"]
    terms = set(_tokens(query))
    documents = [
        Counter(_tokens(" ".join(block.get(field, "") for field in ("section", "label", "text"))))
        for block in blocks
    ]
    lengths = [sum(document.values()) for document in documents]
    if not documents or not sum(lengths) or not terms:
        return []

    average_length = sum(lengths) / len(documents)
    frequencies = Counter(term for document in documents for term in document.keys() & terms)
    idf = {
        term: log1p((len(documents) - count + 0.5) / (count + 0.5))
        for term, count in sorted(frequencies.items())
    }

    candidates = []
    for block, document, length in zip(blocks, documents, lengths):
        normalization = 1.5 * (0.25 + 0.75 * length / average_length)
        score = sum(
            weight * document[term] * 2.5 / (document[term] + normalization)
            for term, weight in idf.items()
            if term in document
        )
        if score > 0:
            candidates.append({"block": block, "score": score})
    candidates.sort(key=lambda hit: (-hit["score"], hit["block"]["bid"]))
    return candidates[:top_k]
