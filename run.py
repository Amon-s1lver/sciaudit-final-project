"""Run SciAudit retrieval or one of the model-based methods."""

import argparse
import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

from src.agent import retrieval_log, run_agent
from src.paper_loader import load_inputs, paper_for_input, validate_schema
from src.retrieval import retrieve


def _require_modules(*names):
    missing = []
    for name in names:
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as error:
            if error.name != name:
                raise
            missing.append(name)
    if missing:
        raise ValueError(f"Team integration pending: {', '.join(missing)}")


def _check_prediction(prediction, item, paper):
    validate_schema("prediction", prediction)
    if prediction["instance_id"] != item["instance_id"]:
        raise ValueError("prediction instance_id differs from input")
    unknown = set(prediction["predicted_eids"]) - {block["bid"] for block in paper["blocks"]}
    if unknown:
        raise ValueError(f"unknown predicted_eids: {', '.join(sorted(unknown))}")


def _write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # A failed run cannot silently leave a partial result at the requested path.
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            for record in records:
                file.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run(args):
    inputs = load_inputs(args.input)
    if not inputs:
        raise ValueError(f"{args.input}: no claims")
    if args.top_k < 1 or args.context_chars < 1:
        raise ValueError("--top-k and --context-chars must be positive")
    log_path = args.log or Path("logs") / f"{args.output.stem}.{args.method}.jsonl"
    if args.output.resolve() == args.input.resolve():
        raise ValueError("--output must differ from --input")
    if args.method != "retrieval" and log_path.resolve() in {
        args.input.resolve(), args.output.resolve()
    }:
        raise ValueError("--log must differ from --input and --output")

    if args.method != "retrieval":
        if args.method == "agent":
            _require_modules("src.verification", "src.self_check")
        _require_modules("src.llm_client")
        from src.llm_client import create_client

        model = create_client()
    if args.method == "baseline":
        from src.baseline import run_baseline

    papers, predictions, logs = {}, [], []
    for item in inputs:
        instance_id = item["instance_id"]
        try:
            paper = paper_for_input(item, papers)
            if args.method == "retrieval":
                hits = retrieve(paper, item["claim"]["text"], top_k=args.top_k)
                predictions.append({"instance_id": instance_id, "candidates": retrieval_log(hits)})
                continue
            if args.method == "agent":
                prediction, trace = run_agent(item, paper, model, top_k=args.top_k)
                configuration = {"top_k": args.top_k}
            else:
                prediction, trace = run_baseline(
                    item, paper, model, context_chars=args.context_chars
                )
                configuration = {"context_chars": args.context_chars}
            _check_prediction(prediction, item, paper)
        except (OSError, RuntimeError, ValueError) as error:
            raise ValueError(f"{instance_id}: {error}") from error
        predictions.append(prediction)
        logs.append({
            "instance_id": instance_id,
            "method": args.method,
            "model": os.getenv("SCIAUDIT_MODEL"),
            "configuration": configuration,
            "trace": trace,
        })
    if args.method != "retrieval":
        _write_jsonl(log_path, logs)
    _write_jsonl(args.output, predictions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("retrieval", "baseline", "agent"), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--context-chars", type=int, default=220_000)
    try:
        run(parser.parse_args())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
