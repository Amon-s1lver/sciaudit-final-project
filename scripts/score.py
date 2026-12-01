"""Score raw predictions against agreed annotations; optionally compare variants."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.paper_loader import load_inputs, read_jsonl
from src.validation import indexed_records, match_ids

VERDICTS = ("warranted", "overclaimed", "contradicted", "insufficient")


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def metrics(gold, predictions):
    match_ids(gold, predictions, "predictions")
    tp = predicted = relevant = correct = 0
    confusion = {g: {p: 0 for p in VERDICTS} for g in VERDICTS}
    for iid, annotation in gold.items():
        pred = predictions[iid]
        expected, actual = set(annotation["supporting_eids"]), set(pred["predicted_eids"])
        tp += len(expected & actual)
        predicted += len(actual)
        relevant += len(expected)
        correct += pred["verdict"] == annotation["verdict"]
        confusion[annotation["verdict"]][pred["verdict"]] += 1
    return {"claims": len(gold), "evidence_micro_precision": ratio(tp, predicted),
            "evidence_micro_recall": ratio(tp, relevant), "verdict_accuracy": ratio(correct, len(gold)),
            "confusion_gold_rows_predicted_columns": confusion}


def corrections(raw, corrected):
    match_ids(raw, corrected, "corrected annotations")
    return {
        "claims": len(raw),
        "changed_verdicts": sum(raw[i]["verdict"] != c["verdict"] for i, c in corrected.items()),
        "changed_evidence": sum(set(raw[i]["predicted_eids"]) != set(c["supporting_eids"])
                                for i, c in corrected.items()),
        "human_minutes": sum(c["human_minutes"] for c in corrected.values()),
    }


def robustness(original, variants, manifest, gold=None, *, allow_unreviewed=False):
    rows = list(read_jsonl(manifest))
    if not rows:
        raise ValueError("robustness manifest is empty")
    groups = {}
    seen = set()
    reviewed = 0
    for row in rows:
        source, variant = row["source_instance_id"], row["variant_instance_id"]
        kind = row["transformation"]
        if kind not in {"claim_paraphrase", "article_format", "evidence_order"}:
            raise ValueError(f"unknown transformation {kind}")
        if variant in seen or source == variant:
            raise ValueError(f"duplicate or unchanged variant ID: {variant}")
        seen.add(variant)
        checked = row.get("semantic_equivalence_checked") is True and bool(row.get("checked_by"))
        reviewed += checked
        if not checked and not allow_unreviewed:
            raise ValueError(f"{variant}: semantic equivalence needs a recorded human check")
        if source not in original or variant not in variants:
            raise ValueError(f"missing prediction for {source} or {variant}")
        groups.setdefault(kind, []).append((source, variant))
    match_ids(seen, variants, "variant predictions")
    result = {"status": "reviewed" if reviewed == len(rows) else "exploratory_unreviewed",
              "reviewed_variants": ratio(reviewed, len(rows)), "transformations": {}}
    for kind, pairs in groups.items():
        if len({s for s, _ in pairs}) != len(pairs):
            raise ValueError(f"{kind}: duplicate source claims")
        entry = {
            "verdict_agreement": ratio(sum(original[s]["verdict"] == variants[v]["verdict"]
                                           for s, v in pairs), len(pairs)),
            "exact_evidence_agreement": ratio(sum(set(original[s]["predicted_eids"]) ==
                                                  set(variants[v]["predicted_eids"])
                                                  for s, v in pairs), len(pairs)),
        }
        if gold is not None:
            missing = {s for s, _ in pairs} - set(gold)
            if missing:
                raise ValueError(f"missing gold annotations: {sorted(missing)}")
            entry["accuracy_before"] = ratio(sum(original[s]["verdict"] == gold[s]["verdict"]
                                                  for s, _ in pairs), len(pairs))
            entry["accuracy_after"] = ratio(sum(variants[v]["verdict"] == gold[s]["verdict"]
                                                 for s, v in pairs), len(pairs))
        result["transformations"][kind] = entry
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path)
    parser.add_argument("--inputs", type=Path, help="Use actual paper_id values for per-paper metrics")
    parser.add_argument("--pred", type=Path, required=True)
    parser.add_argument("--corrected", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--variants", type=Path)
    parser.add_argument("--allow-unreviewed", action="store_true",
                        help="Label unreviewed variant comparisons as exploratory")
    args = parser.parse_args()
    if bool(args.manifest) != bool(args.variants) or not (args.gold or args.manifest):
        parser.error("provide --gold or both --manifest and --variants")
    try:
        pred = indexed_records(args.pred, "prediction")
        gold = indexed_records(args.gold, "student_annotation") if args.gold else None
        if gold and any(a["method"] != "final" or a["review_status"] not in {"agreed", "resolved"}
                        or not a["reviewer_id"] or a["reviewer_id"] == a["annotator_id"]
                        for a in gold.values()):
            raise ValueError("gold requires final, independently reviewed, agreed/resolved annotations")
        result = {"zero_denominator": "value is null when denominator is zero"}
        if args.manifest:
            variants = indexed_records(args.variants, "prediction")
            result["robustness"] = robustness(pred, variants, args.manifest, gold,
                                               allow_unreviewed=args.allow_unreviewed)
        elif gold is not None:
            result["overall"] = metrics(gold, pred)
            if args.inputs:
                inputs = {item["instance_id"]: item for item in load_inputs(args.inputs)}
                match_ids(gold, inputs, "inputs")
                result["by_paper"] = {}
                for paper_id in sorted({item["paper_id"] for item in inputs.values()}):
                    subset = {i: a for i, a in gold.items() if inputs[i]["paper_id"] == paper_id}
                    result["by_paper"][paper_id] = metrics(subset, {i: pred[i] for i in subset})
        if args.corrected:
            corrected = indexed_records(args.corrected, "student_annotation")
            if any(a["method"] not in {"llm_corrected", "agent_corrected"} for a in corrected.values()):
                raise ValueError("--corrected requires corrected annotations")
            result["corrections"] = corrections(pred, corrected)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
