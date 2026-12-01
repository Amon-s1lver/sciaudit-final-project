"""Prepare two separate perturbations for four claims from each development paper."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.paper_loader import ROOT, load_inputs, paper_for_input, read_jsonl

PARAPHRASES = {
    "5_01": "On NQ, context utilisation after fine-tuning Qwen 7B is comparable to that of Regular Qwen 32B.",
    "5_02": "For conflicting CounterFact contexts, applicable models below the ceiling attain BCU near 1.0 with Prompting, PH3 +context or Fine-tuning.",
    "5_03": "In the model-averaged results, PH3 +context has higher BCU than Regular on conflicting contexts and lower BCU on irrelevant contexts.",
    "5_04": "Qwen 32B with Prompting lies on the CounterFact Pareto frontier at faithfulness 100.0 and robustness 80.67.",
    "8_01": "In MME-CoT Table 2, Kimi k1.5 has the top CoT quality F1 score of 64.2, compared with GPT-4o's 64.0.",
    "8_02": "On the CoT quality F1 metric, QVQ-72B scores 62.0 versus 56.2 for Qwen2-VL-72B, a gain of 5.8 percentage points.",
    "8_03": "Kimi k1.5 leads overall CoT precision at 92.0, whereas GPT-4o has higher overall recall than Kimi k1.5, 51.2 versus 49.3.",
    "8_04": "Reflection quality in Table 2 is 72.2 for Kimi k1.5, 61.7 for QVQ-72B and 60.6 for Virgo-72B.",
}


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=True, allow_nan=False) + "\n" for row in rows),
                    encoding="utf-8", newline="\n")


def prepare(inputs_path, output_dir):
    originals = {item["instance_id"]: item for item in load_inputs(inputs_path)}
    ids = [f"{pid}_{number:02d}" for pid in ("5", "8") for number in range(1, 5)]
    missing = set(ids) - set(originals)
    if missing:
        raise ValueError(f"missing development claims: {sorted(missing)}")
    manifest_path = output_dir / "manifest.jsonl"
    existing = list(read_jsonl(manifest_path)) if manifest_path.exists() else []
    papers, variant_papers, inputs, manifest, paper_outputs = {}, {}, [], [], {}
    for iid in ids:
        original = originals[iid]
        pid = original["paper_id"]
        paper = paper_for_input(original, papers)
        if pid not in variant_papers:
            changed = json.loads(json.dumps(paper))
            for block in changed["blocks"]:
                before = block["text"]
                block["text"] = "\n" + before.replace("\r\n", "\n").replace("\n", "\n\n") + "\n"
                if before.split() != block["text"].split():
                    raise ValueError("formatting changed non-whitespace tokens")
            path = output_dir / "papers" / f"{pid}_format.json"
            paper_outputs[path] = changed
            variant_papers[pid] = path.resolve().relative_to(ROOT).as_posix()
        for kind in ("claim_paraphrase", "article_format"):
            item = json.loads(json.dumps(original))
            item["instance_id"] = iid + ("_paraphrase" if kind == "claim_paraphrase" else "_format")
            if kind == "claim_paraphrase":
                item["claim"]["text"] = PARAPHRASES[iid]
            else:
                item["article_path"] = variant_papers[pid]
            inputs.append(item)
            manifest.append({
                "source_instance_id": iid, "variant_instance_id": item["instance_id"],
                "transformation": kind, "semantic_equivalence_checked": False,
                "checked_by": None,
            })
    if existing:
        def identity(row):
            return (row["source_instance_id"], row["variant_instance_id"], row["transformation"])
        if sorted(map(identity, existing)) != sorted(map(identity, manifest)):
            raise ValueError("existing manifest describes other variants; use a new --output-dir")
    input_path = output_dir / "inputs.jsonl"
    if input_path.exists() and input_path.read_text(encoding="utf-8").strip():
        if list(read_jsonl(input_path)) != inputs:
            raise ValueError("existing variant inputs differ; use a new --output-dir")
    for path, paper in paper_outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(paper, ensure_ascii=True, indent=2) + "\n",
                        encoding="utf-8", newline="\n")
    write_jsonl(input_path, inputs)
    if not existing:
        write_jsonl(manifest_path, manifest)
    return len(inputs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=ROOT / "data/submission/inputs.jsonl")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/robustness")
    args = parser.parse_args()
    try:
        count = prepare(args.inputs, args.output_dir)
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Prepared {count} variants. Human equivalence checks are still required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
