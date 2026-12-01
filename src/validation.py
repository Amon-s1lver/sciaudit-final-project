"""Shared checks for model outputs and complete annotation files."""

import json

from src.paper_loader import load_inputs, load_paper, paper_for_input, read_jsonl, validate_schema


def check_prediction(prediction, item, paper, *, allowed_bids=None):
    json.dumps(prediction, allow_nan=False)
    validate_schema("prediction", prediction)
    if prediction["instance_id"] != item["instance_id"]:
        raise ValueError("prediction instance_id differs from input")
    known = {block["bid"] for block in paper["blocks"]}
    unknown = set(prediction["predicted_eids"]) - known
    if unknown:
        raise ValueError(f"unknown predicted_eids: {', '.join(sorted(unknown))}")
    if allowed_bids is not None:
        unavailable = set(prediction["predicted_eids"]) - allowed_bids
        if unavailable:
            raise ValueError(f"evidence was not supplied to the model: {', '.join(sorted(unavailable))}")
    return prediction


def indexed_records(path, schema):
    records = {}
    for record in read_jsonl(path):
        validate_schema(schema, record)
        iid = record["instance_id"]
        if iid in records:
            raise ValueError(f"{path}: duplicate instance_id {iid}")
        records[iid] = record
    if not records:
        raise ValueError(f"{path}: no records")
    return records


def match_ids(expected, actual, label):
    missing, extra = set(expected) - set(actual), set(actual) - set(expected)
    if missing or extra:
        raise ValueError(f"{label}: missing IDs {sorted(missing)}; extra IDs {sorted(extra)}")


def validate_file(kind, path, inputs_path=None):
    if kind == "paper":
        return len(load_paper(path)["blocks"])
    if kind == "input":
        items = load_inputs(path)
        if not items:
            raise ValueError(f"{path}: no claims")
        papers = {}
        for item in items:
            paper_for_input(item, papers)
        return len(items)
    if not inputs_path:
        raise ValueError("prediction validation requires --inputs")
    inputs = {item["instance_id"]: item for item in load_inputs(inputs_path)}
    predictions = indexed_records(path, "prediction")
    match_ids(inputs, predictions, str(path))
    papers = {}
    for iid, prediction in predictions.items():
        check_prediction(prediction, inputs[iid], paper_for_input(inputs[iid], papers))
    return len(predictions)
