"""Read the project formats and resolve claims to their full articles."""

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def _reject_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


@lru_cache(maxsize=None)
def _validator(schema_name):
    path = ROOT / "schemas" / f"{schema_name}.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def validate_schema(schema_name, record):
    error = next(_validator(schema_name).iter_errors(record), None)
    if error is not None:
        field = ".".join(map(str, error.absolute_path)) or "<root>"
        raise ValueError(f"{schema_name}.{field}: {error.message}")


def load_paper(path):
    path = ROOT / path
    paper = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)
    validate_schema("paper", paper)
    ids = {block["bid"] for block in paper["blocks"]}
    if len(ids) != len(paper["blocks"]):
        raise ValueError(f"{path}: duplicate bid")
    return paper


def read_jsonl(path):
    with Path(path).open(encoding="utf-8-sig") as file:
        for line_number, line in enumerate(file, 1):
            if line.strip():
                try:
                    record = json.loads(line, parse_constant=_reject_constant)
                    json.dumps(record, allow_nan=False)
                except json.JSONDecodeError as error:
                    raise ValueError(f"{path}:{line_number}: {error.msg}") from error
                except ValueError as error:
                    raise ValueError(f"{path}:{line_number}: {error}") from error
                if not isinstance(record, dict):
                    raise ValueError(f"{path}:{line_number}: expected a JSON object")
                yield record


def load_inputs(path):
    inputs = []
    ids = set()
    for item in read_jsonl(path):
        validate_schema("claim_input", item)
        instance_id = item["instance_id"]
        if instance_id in ids:
            raise ValueError(f"{path}: duplicate instance_id {instance_id}")
        ids.add(instance_id)
        inputs.append(item)
    return inputs


def paper_for_input(item, papers):
    path = (ROOT / item["article_path"]).resolve()
    if path not in papers:
        papers[path] = load_paper(path)
    paper = papers[path]
    if paper["paper_id"] != item["paper_id"]:
        raise ValueError(f"{item['instance_id']}: paper_id does not match {path}")
    return paper
