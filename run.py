"""Run SciAudit retrieval or one of the model-based methods."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _label(path):
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hashes(paths):
    return {_label(path): _hash(path) for path in sorted(paths)}


def _source_paths():
    code = [ROOT / "run.py", ROOT / "requirements.txt", *ROOT.glob("src/**/*.py")]
    schemas = list(ROOT.glob("schemas/*.schema.json"))
    return code, schemas


def _git_state():
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=normal"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return {"head": None, "dirty": None}
    return {"head": head, "dirty": bool(status)}


def _jsonl_bytes(records):
    return "".join(
        json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n" for record in records
    ).encode("utf-8")


def _write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(contents)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run(args):
    started = time.monotonic()
    started_at = datetime.now(timezone.utc).isoformat()
    if args.top_k < 1 or args.context_chars < 1:
        raise ValueError("--top-k and --context-chars must be positive")

    backend = args.backend
    if args.method == "retrieval":
        if backend != "api" or args.model is not None or args.exchange is not None:
            raise ValueError("--backend, --model and --exchange apply to baseline and agent")
        backend = None
    exchange_backend = backend in {"browser", "exchange"}
    if exchange_backend != (args.exchange is not None):
        raise ValueError("--exchange is required for browser and exchange backends and applies only to them")

    input_path = args.input.resolve()
    output_path = args.output.resolve()
    log_path = (args.log or Path("logs") / f"{args.output.stem}.{args.method}.jsonl").resolve()
    exchange_path = args.exchange.resolve() if exchange_backend else None
    destinations = [output_path, log_path]
    if exchange_path is not None:
        destinations.append(exchange_path)

    code, schemas = _source_paths()
    protected = {input_path, *map(Path.resolve, code), *map(Path.resolve, schemas)}
    if len(set(destinations)) != len(destinations) or protected.intersection(destinations):
        raise ValueError("--output, --log and --exchange must be distinct from each other and from input and source files")
    git = _git_state()
    before = {
        "code": _hashes(code),
        "schemas": _hashes(schemas),
        "input": _hashes([input_path]),
    }

    from src.agent import retrieval_log, run_agent
    from src.browser_client import BrowserClient, PendingResponse
    from src.paper_loader import load_inputs, paper_for_input
    from src.retrieval import retrieve
    from src.validation import check_prediction

    inputs = load_inputs(input_path)
    if not inputs:
        raise ValueError(f"{args.input}: no claims")
    paper_paths = {(ROOT / item["article_path"]).resolve() for item in inputs}
    if paper_paths.intersection(destinations):
        raise ValueError("--output, --log and --exchange must differ from paper files")
    before["papers"] = _hashes(paper_paths)

    model = None
    if exchange_backend:
        label = (args.model if args.model is not None else os.getenv("SCIAUDIT_MODEL", "")).strip()
        if not label:
            raise ValueError("Set --model or SCIAUDIT_MODEL for the exchange")
        model = BrowserClient(exchange_path, label)
    elif backend == "api":
        from src.llm_client import create_client

        model = create_client(args.model)
    if args.method == "baseline":
        from src.baseline import run_baseline

        configuration = {"context_chars": args.context_chars}
    else:
        configuration = {"top_k": args.top_k}

    papers, predictions, logs = {}, [], []
    pending_claims = 0
    for item in inputs:
        instance_id = item["instance_id"]
        first_call = len(model.calls) if model is not None else 0
        try:
            paper = paper_for_input(item, papers)
            if args.method == "retrieval":
                hits = retrieve(paper, item["claim"]["text"], top_k=args.top_k)
                trace = {"candidates": retrieval_log(hits)}
                prediction = {"instance_id": instance_id, **trace}
            else:
                if args.method == "agent":
                    prediction, trace = run_agent(item, paper, model, top_k=args.top_k)
                else:
                    prediction, trace = run_baseline(
                        item, paper, model, context_chars=args.context_chars
                    )
                check_prediction(prediction, item, paper)
        except PendingResponse:
            pending_claims += 1
            continue
        except (OSError, RuntimeError, ValueError) as error:
            raise ValueError(f"{instance_id}: {error}") from error
        if exchange_backend:
            trace.pop("model_calls", None)
        predictions.append(prediction)
        logs.append({
            "record_type": "claim",
            "instance_id": instance_id,
            "method": args.method,
            "model": model.model if model is not None else None,
            "configuration": configuration,
            "calls": model.calls[first_call:] if model is not None else [],
            "trace": trace,
        })

    code, schemas = _source_paths()
    after = {
        "code": _hashes(code),
        "schemas": _hashes(schemas),
        "input": _hashes([input_path]),
        "papers": _hashes(paper_paths),
    }
    if before != after:
        changed = ", ".join(group for group in before if before[group] != after[group])
        raise ValueError(f"Files changed during the run: {changed}")
    if pending_claims:
        model.export_pending()
        print(
            f"Pending {len(model.pending)} exchange requests across {pending_claims} claims. "
            f"Fill their response fields in {exchange_path} and rerun.",
            file=sys.stderr,
        )
        return 2

    exchange = None
    if exchange_backend:
        exchange = {"path": _label(exchange_path), "sha256": model.exchange_sha256()}
    output = _jsonl_bytes(predictions)
    metadata = {
        "record_type": "run",
        "method": args.method,
        "backend": backend,
        "requested_model": model.model if model is not None else None,
        "temperature": model.temperature if model is not None else None,
        "seed": model.seed if model is not None else None,
        "configuration": configuration,
        "started_at_utc": started_at,
        "duration_seconds": round(time.monotonic() - started, 6),
        "git": git,
        "versions": {"python": platform.python_version(), "jsonschema": version("jsonschema")},
        "sha256_before": before,
        "sha256_after": after,
        "output": {"path": _label(output_path), "sha256": hashlib.sha256(output).hexdigest()},
        "exchange": exchange,
        "api_requests": len(model.calls) if backend == "api" else 0,
        "exchange_replays": len(model.calls) if exchange_backend else 0,
        "unique_exchange_responses": (
            len({call["request_id"] for call in model.calls}) if exchange_backend else 0
        ),
    }
    _write(log_path, _jsonl_bytes([metadata, *logs]))
    _write(output_path, output)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("retrieval", "baseline", "agent"), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--context-chars", type=int, default=220_000)
    parser.add_argument("--backend", choices=("api", "browser", "exchange"), default="api")
    parser.add_argument("--model")
    parser.add_argument("--exchange", type=Path)
    try:
        return run(parser.parse_args())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
