"""One model request using a prefix of whole paper blocks."""

import json

from src.validation import check_prediction
from src.verification import PREDICTION_RULE


def run_baseline(item, paper, model, *, context_chars):
    if context_chars < 1:
        raise ValueError("context_chars must be positive")
    included = []
    for block in paper["blocks"]:
        candidate = json.dumps(included + [block], ensure_ascii=True)
        if len(candidate) > context_chars:
            break
        included.append(block)
    context = json.dumps(included, ensure_ascii=True)
    if len(context) > context_chars:
        raise ValueError("context_chars is too small even for an empty block list")
    prediction = model(PREDICTION_RULE, json.dumps({
        "instance_id": item["instance_id"], "claim": item["claim"]["text"],
        "blocks": included,
    }, ensure_ascii=True))
    check_prediction(prediction, item, paper, allowed_bids={b["bid"] for b in included})
    return prediction, {
        "included_bids": [b["bid"] for b in included],
        "total_blocks": len(paper["blocks"]),
        "context_chars": len(context),
        "truncated": len(included) < len(paper["blocks"]),
        "model_calls": 1,
    }
