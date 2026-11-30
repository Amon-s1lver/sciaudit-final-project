"""Wire the separate analysis, retrieval, verification and self-check stages."""

from src.retrieval import retrieve


def retrieval_log(hits):
    return [{"bid": hit["block"]["bid"], "score": hit["score"]} for hit in hits]


def run_agent(item, paper, model, *, top_k=8):
    from src.self_check import self_check
    from src.verification import analyze_claim, verify_claim

    claim = item["claim"]["text"]
    query_terms = analyze_claim(claim, model)
    if not isinstance(query_terms, str):
        raise ValueError("analyze_claim must return a string of search terms")
    hits = retrieve(paper, f"{claim} {query_terms}", top_k=top_k)
    candidates = [hit["block"] for hit in hits]
    draft = verify_claim(item, paper, candidates, model)
    prediction, reason = self_check(item, paper, candidates, draft, model)
    return prediction, {
        "query_terms": query_terms,
        "candidates": retrieval_log(hits),
        "draft": draft,
        "self_check_reason": reason,
        "final": prediction,
    }
