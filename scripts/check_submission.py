"""Report missing claims, invalid evidence and incomplete independent reviews."""

import argparse
from collections import Counter
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.paper_loader import load_inputs, paper_for_input, read_jsonl
from src.validation import check_prediction, indexed_records, match_ids

FILES = {
    "manual.jsonl": ("student_annotation", "manual"),
    "llm_raw.jsonl": ("prediction", None),
    "agent_raw.jsonl": ("prediction", None),
    "llm_corrected.jsonl": ("student_annotation", "llm_corrected"),
    "agent_corrected.jsonl": ("student_annotation", "agent_corrected"),
    "reviews.jsonl": ("review", None),
    "final_annotations.jsonl": ("student_annotation", "final"),
}


def check_submission(data_dir, *, min_papers=3, min_claims=6):
    errors = []
    try:
        items = load_inputs(data_dir / "inputs.jsonl")
        if not items:
            raise ValueError("inputs.jsonl: no claims")
    except (OSError, ValueError) as error:
        return [str(error)]
    inputs = {item["instance_id"]: item for item in items}
    counts = Counter(item["paper_id"] for item in items)
    if len(counts) < min_papers:
        errors.append(f"need at least {min_papers} papers; got {len(counts)}")
    for pid, count in sorted(counts.items()):
        if count < min_claims:
            errors.append(f"paper {pid}: need {min_claims} claims; got {count}")
    papers, loaded = {}, {}
    for iid, item in inputs.items():
        try:
            loaded[iid] = paper_for_input(item, papers)
        except (OSError, ValueError) as error:
            errors.append(f"{iid}: {error}")
    try:
        sources = list(read_jsonl(data_dir / "paper_sources.jsonl"))
        ids = [row["paper_id"] for row in sources]
        if len(ids) != len(set(ids)):
            raise ValueError("paper_sources.jsonl: duplicate paper_id")
        match_ids(counts, ids, "paper sources")
        if any(not row.get("title") or not row.get("source") for row in sources):
            raise ValueError("paper sources require title and source")
    except (OSError, ValueError, KeyError) as error:
        errors.append(str(error))
    records = {}
    for filename, (schema, method) in FILES.items():
        try:
            rows = indexed_records(data_dir / filename, schema)
            records[filename] = rows
            match_ids(inputs, rows, filename)
        except (OSError, ValueError) as error:
            errors.append(str(error))
            if filename not in records:
                errors.append(f"{filename}: missing IDs {sorted(inputs)}")
            continue
        for iid, row in rows.items():
            try:
                if method and row["method"] != method:
                    raise ValueError(f"method must be {method}")
                paper = loaded.get(iid)
                if paper is not None:
                    if schema == "prediction":
                        check_prediction(row, inputs[iid], paper)
                    else:
                        field = "suggested_eids" if schema == "review" else "supporting_eids"
                        unknown = set(row.get(field, [])) - {b["bid"] for b in paper["blocks"]}
                        if unknown:
                            raise ValueError(f"unknown evidence {sorted(unknown)}")
                if schema == "review":
                    if row["author_id"] == row["reviewer_id"] or not row["source_checked"]:
                        raise ValueError("review must be independent and checked against the source")
                elif method == "final":
                    if row["review_status"] not in {"agreed", "resolved"}:
                        raise ValueError("final annotation is not agreed/resolved")
                    if not row["reviewer_id"] or row["annotator_id"] == row["reviewer_id"]:
                        raise ValueError("final annotation requires an independent reviewer")
            except ValueError as error:
                errors.append(f"{filename}/{iid}: {error}")
    for iid in inputs:
        manual = records.get("manual.jsonl", {}).get(iid)
        review = records.get("reviews.jsonl", {}).get(iid)
        final = records.get("final_annotations.jsonl", {}).get(iid)
        if manual and review and manual["annotator_id"] != review["author_id"]:
            errors.append(f"{iid}: review author differs from manual annotator")
        if final and review:
            if final["reviewer_id"] != review["reviewer_id"] or final["annotator_id"] != review["author_id"]:
                errors.append(f"{iid}: final participants differ from review")
            if not review["agreed"] and final["review_status"] != "resolved":
                errors.append(f"{iid}: disputed review requires a resolved final annotation")
        for filename, raw_name in [("llm_corrected.jsonl", "llm_raw.jsonl"),
                                   ("agent_corrected.jsonl", "agent_raw.jsonl")]:
            corrected = records.get(filename, {}).get(iid)
            raw = records.get(raw_name, {}).get(iid)
            if corrected and raw:
                changed = (corrected["verdict"] != raw["verdict"] or
                           set(corrected["supporting_eids"]) != set(raw["predicted_eids"]))
                if changed and not corrected["changes_from_raw"]:
                    errors.append(f"{filename}/{iid}: changed result needs changes_from_raw")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/submission"))
    args = parser.parse_args()
    errors = check_submission(args.data_dir)
    if errors:
        print("Submission incomplete:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("OK: complete submission with independent reviews")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
