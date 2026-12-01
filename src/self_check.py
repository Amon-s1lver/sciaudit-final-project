"""Check references and ask the model to reconsider the preliminary decision."""

import json

from src.validation import check_prediction
from src.verification import PREDICTION_RULE


def self_check(item, paper, candidates, draft, model):
    allowed = {block["bid"] for block in candidates}
    check_prediction(draft, item, paper, allowed_bids=allowed)
    result = model(
        PREDICTION_RULE + ' Independently reconsider the draft against the supplied evidence. '
        'Return {"prediction": <the prediction object>, "reason": "why it changed or stayed"}.',
        json.dumps({"instance_id": item["instance_id"], "claim": item["claim"]["text"],
                    "blocks": candidates, "draft": draft}, ensure_ascii=True),
    )
    prediction, reason = result.get("prediction"), result.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Self-check must explain its decision")
    check_prediction(prediction, item, paper, allowed_bids=allowed)
    return prediction, reason
