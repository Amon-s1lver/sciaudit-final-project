import hashlib
import io
import json
import shutil
import subprocess
import sys
import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from run import run
from scripts.check_submission import check_submission
from scripts.score import metrics, robustness
from scripts.prepare_papers import load_sources
from src.agent import run_agent
from src.baseline import run_baseline
from src.browser_client import BrowserClient, PendingResponse
from src.paper_loader import load_inputs, load_paper, read_jsonl
from src.validation import validate_file


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "data" / "examples"


class PaperSourceTests(unittest.TestCase):
    def test_current_and_frozen_extractor_settings_are_selected_separately(self):
        current = [{"paper_id": p, "extractor": "pdftotext 25.03.0"} for p in ("5", "8", "26")]
        frozen = [dict(row, extractor="pdftotext 23.13.0") for row in current]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sources.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in current), encoding="utf-8")
            with patch("scripts.prepare_papers.SOURCES", path):
                self.assertEqual(load_sources(), {row["paper_id"]: row for row in current})
                response = subprocess.CompletedProcess([], 0, stdout="\n".join(map(json.dumps, frozen)))
                with patch("scripts.prepare_papers.subprocess.run", return_value=response):
                    self.assertEqual(load_sources("54b5a89"), {row["paper_id"]: row for row in frozen})

    def test_invalid_or_unavailable_source_revisions_fail_explicitly(self):
        with patch("scripts.prepare_papers.subprocess.run") as call:
            for revision in ("main", "abc123:path", "--help", ""):
                with self.subTest(revision=revision), self.assertRaisesRegex(ValueError, "commit hash"):
                    load_sources(revision)
            call.assert_not_called()
        with patch("scripts.prepare_papers.subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")):
            with self.assertRaisesRegex(ValueError, "cannot read paper sources"):
                load_sources("deadbee")


class ScriptedModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def __call__(self, system, user):
        self.requests.append(json.loads(user))
        try:
            return next(self.responses)
        except StopIteration:
            raise AssertionError("Unexpected extra model request") from None


def write_jsonl(path, *records):
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


class ModelPipelineTests(unittest.TestCase):
    def setUp(self):
        self.item, = load_inputs(EXAMPLES / "inputs.jsonl")
        self.paper = load_paper(EXAMPLES / "SYNTH_P01.json")
        self.prediction, = read_jsonl(EXAMPLES / "llm_raw.jsonl")

    def test_baseline_sends_one_request_with_full_paper_when_it_fits(self):
        model = ScriptedModel(self.prediction)
        prediction, trace = run_baseline(self.item, self.paper, model, context_chars=10_000)

        self.assertEqual(prediction, self.prediction)
        self.assertEqual(len(model.requests), 1)
        self.assertEqual(model.requests[0]["claim"], self.item["claim"]["text"])
        self.assertEqual(model.requests[0]["blocks"], self.paper["blocks"])
        self.assertFalse(trace["truncated"])

    def test_baseline_truncates_at_first_block_that_does_not_fit(self):
        first, second, third = self.paper["blocks"][:3]
        second = dict(second, text="Long text " * 200)
        paper = dict(self.paper, blocks=[first, second, third])
        budget = len(json.dumps([first, third]))
        model = ScriptedModel(dict(self.prediction, predicted_eids=[first["bid"]]))

        _, trace = run_baseline(self.item, paper, model, context_chars=budget)

        self.assertEqual(len(model.requests), 1)
        self.assertEqual(model.requests[0]["blocks"], [first])
        self.assertEqual(trace["included_bids"], [first["bid"]])
        self.assertTrue(trace["truncated"])
        with self.assertRaisesRegex(ValueError, "evidence was not supplied"):
            run_baseline(
                self.item, paper, ScriptedModel(self.prediction), context_chars=budget
            )

    def test_agent_self_check_corrects_draft_on_wrong_number(self):
        item = dict(self.item, claim=dict(
            self.item["claim"], text="Method Z achieves 92.0% accuracy on Dataset A."
        ))
        draft = dict(self.prediction, rationale_short="The table confirms 92.0%.")
        corrected = dict(
            draft, verdict="contradicted", issue_tags=["numerical_inconsistency"],
            rationale_short="Table 1 reports 82.0%, not 92.0%.",
        )
        reason = "The draft copied the claim's number instead of the table's number."
        model = ScriptedModel(
            {"query_terms": "Dataset A accuracy Table 1"},
            draft,
            {"prediction": corrected, "reason": reason},
        )

        prediction, trace = run_agent(item, self.paper, model, top_k=2)

        self.assertEqual(len(model.requests), 3)
        analysis, verification, self_check = model.requests
        self.assertEqual(analysis, {"claim": item["claim"]["text"]})
        self.assertLessEqual(len(verification["blocks"]), 2)
        evidence = {block["bid"]: block["text"] for block in verification["blocks"]}
        self.assertIn("82.0%", evidence["b003"])
        self.assertEqual(self_check["blocks"], verification["blocks"])
        self.assertEqual(self_check["draft"], draft)
        self.assertEqual(prediction, corrected)
        self.assertEqual(trace["draft"], draft)
        self.assertEqual(trace["self_check_reason"], reason)
        self.assertEqual(trace["final"], corrected)

    def test_invalid_or_missing_predictions_are_rejected(self):
        cases = [
            (dict(self.prediction, predicted_eids=["unknown"]), "unknown predicted_eids"),
            (dict(self.prediction, instance_id="wrong"), "instance_id"),
            (dict(self.prediction, predicted_eids=["b003", "b003"]), "predicted_eids"),
            ({}, "required property"),
        ]
        for prediction, message in cases:
            with self.subTest(prediction=prediction):
                with self.assertRaisesRegex(ValueError, message):
                    run_baseline(
                        self.item, self.paper, ScriptedModel(prediction), context_chars=10_000
                    )

    def test_agent_requires_analysis_and_self_check_model_data(self):
        with self.assertRaisesRegex(ValueError, "query_terms"):
            run_agent(self.item, self.paper, ScriptedModel({}))
        model = ScriptedModel({"query_terms": "Dataset A"}, self.prediction, {})
        with self.assertRaisesRegex(ValueError, "Self-check"):
            run_agent(self.item, self.paper, model)
        self.assertEqual(len(model.requests), 3)


class ScoringTests(unittest.TestCase):
    def test_metrics_use_id_matches_and_micro_evidence_counts(self):
        gold = {
            "first": {"verdict": "warranted", "supporting_eids": ["a", "b", "c"]},
            "second": {"verdict": "contradicted", "supporting_eids": ["d"]},
        }
        predictions = {
            "second": {"verdict": "insufficient", "predicted_eids": ["x"]},
            "first": {"verdict": "warranted", "predicted_eids": ["a", "x"]},
        }

        result = metrics(gold, predictions)

        self.assertEqual(result["evidence_micro_precision"],
                         {"numerator": 1, "denominator": 3, "value": 1 / 3})
        self.assertEqual(result["evidence_micro_recall"],
                         {"numerator": 1, "denominator": 4, "value": 1 / 4})
        self.assertEqual(result["verdict_accuracy"],
                         {"numerator": 1, "denominator": 2, "value": 1 / 2})
        confusion = result["confusion_gold_rows_predicted_columns"]
        self.assertEqual(
            {(g, p): n for g, row in confusion.items() for p, n in row.items() if n},
            {("warranted", "warranted"): 1, ("contradicted", "insufficient"): 1},
        )
        with self.assertRaisesRegex(ValueError, "missing IDs"):
            metrics(gold, {"first": predictions["first"], "wrong": predictions["second"]})

    def test_metrics_report_undefined_evidence_ratios(self):
        result = metrics(
            {"item": {"verdict": "insufficient", "supporting_eids": []}},
            {"item": {"verdict": "insufficient", "predicted_eids": []}},
        )
        undefined = {"numerator": 0, "denominator": 0, "value": None}
        self.assertEqual(result["evidence_micro_precision"], undefined)
        self.assertEqual(result["evidence_micro_recall"], undefined)
        self.assertEqual(result["verdict_accuracy"]["value"], 1)

    def test_robustness_agreement_can_be_perfect_with_wrong_verdicts(self):
        original = {"original": {"verdict": "warranted", "predicted_eids": ["a", "b"]}}
        variants = {"variant": {"verdict": "warranted", "predicted_eids": ["b", "a"]}}
        gold = {"original": {"verdict": "overclaimed", "supporting_eids": ["a"]}}
        row = {
            "source_instance_id": "original", "variant_instance_id": "variant",
            "transformation": "evidence_order", "semantic_equivalence_checked": True,
            "checked_by": "student_02",
        }
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.jsonl"
            write_jsonl(manifest, row)
            score = robustness(original, variants, manifest, gold)
            self.assertEqual(score["status"], "reviewed")
            result = score["transformations"]["evidence_order"]
            self.assertEqual(result["verdict_agreement"]["value"], 1)
            self.assertEqual(result["exact_evidence_agreement"]["value"], 1)
            self.assertEqual(result["accuracy_before"]["value"], 0)
            self.assertEqual(result["accuracy_after"]["value"], 0)

            with self.assertRaisesRegex(ValueError, "missing prediction"):
                robustness(original, {"wrong": variants["variant"]}, manifest)
            with self.assertRaisesRegex(ValueError, "extra IDs"):
                robustness(original, dict(variants, extra=variants["variant"]), manifest)
            for change in ({"semantic_equivalence_checked": False}, {"checked_by": ""}):
                with self.subTest(change=change):
                    write_jsonl(manifest, dict(row, **change))
                    with self.assertRaisesRegex(ValueError, "recorded human check"):
                        robustness(original, variants, manifest)
                    exploratory = robustness(original, variants, manifest, allow_unreviewed=True)
                    self.assertEqual(exploratory["status"], "exploratory_unreviewed")
                    self.assertEqual(exploratory["reviewed_variants"]["value"], 0)
                    self.assertNotIn(
                        "accuracy_before", exploratory["transformations"]["evidence_order"]
                    )


class BrowserExchangeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.exchange = Path(directory.name) / "exchange.jsonl"

    def test_pending_prompts_are_exported_once_and_replayed_with_provenance(self):
        system, user = "Return a JSON object.", '{"claim": "Sample claim."}'
        model = BrowserClient(self.exchange, "example-model")
        for _ in range(2):
            with self.assertRaises(PendingResponse):
                model(system, user)
        model.export_pending()
        row, = read_jsonl(self.exchange)
        self.assertEqual(row["model"], "example-model")
        self.assertEqual((row["system"], row["user"]), (system, user))
        self.assertIsNone(row["response"])

        waiting = BrowserClient(self.exchange, "example-model")
        with self.assertRaises(PendingResponse):
            waiting(system, user)
        waiting.export_pending()
        self.assertEqual(list(read_jsonl(self.exchange)), [row])

        response = {"query_terms": "sample"}
        executor = {"name": "example-browser"}
        write_jsonl(self.exchange, dict(row, response=response, executor=executor))
        completed = BrowserClient(self.exchange, "example-model")
        self.assertEqual(completed(system, user), response)
        call, = completed.calls
        self.assertEqual(call["request_id"], row["id"])
        self.assertEqual(call["executor"], executor)
        self.assertRegex(call["response_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(completed.exchange_sha256(), r"^[0-9a-f]{64}$")

    def test_exchange_change_during_export_preserves_original_edit(self):
        model = BrowserClient(self.exchange, "example-model")
        with self.assertRaises(PendingResponse):
            model("system", "planned prompt")
        concurrent = BrowserClient(self.exchange, "example-model")
        with self.assertRaises(PendingResponse):
            concurrent("system", "other prompt")
        concurrent.export_pending()
        edited = self.exchange.read_bytes()

        with self.assertRaisesRegex(ValueError, "exchange changed"):
            model.export_pending()
        self.assertEqual(self.exchange.read_bytes(), edited)

    def test_edited_prompt_cannot_replay_response_for_old_prompt(self):
        model = BrowserClient(self.exchange, "example-model")
        with self.assertRaises(PendingResponse):
            model("system", "original prompt")
        model.export_pending()
        row, = read_jsonl(self.exchange)
        write_jsonl(self.exchange, dict(row, user="edited prompt", response={"answer": True}))
        with self.assertRaisesRegex(ValueError, "request ID does not match"):
            BrowserClient(self.exchange, "example-model")

    def test_agent_resumes_each_stage_and_writes_only_the_completed_run(self):
        output = self.exchange.with_name("predictions.jsonl")
        log = self.exchange.with_name("log.jsonl")
        args = Namespace(
            method="agent", backend="browser", model="example-model",
            input=EXAMPLES / "inputs.jsonl", output=output, log=log,
            exchange=self.exchange, top_k=8, context_chars=10_000,
        )
        prediction, = read_jsonl(EXAMPLES / "agent_raw.jsonl")
        responses = (
            {"query_terms": "Dataset A accuracy"},
            prediction,
            {"prediction": prediction, "reason": "Table 1 reports the stated number."},
        )
        for stage, response in enumerate(responses, 1):
            with self.subTest(stage=stage):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(run(args), 2)
                self.assertFalse(output.exists())
                self.assertFalse(log.exists())
                rows = list(read_jsonl(self.exchange))
                self.assertEqual(len(rows), stage)
                self.assertIsNone(rows[-1]["response"])
                rows[-1]["response"] = response
                write_jsonl(self.exchange, *rows)

        self.assertEqual(run(args), 0)
        self.assertEqual(list(read_jsonl(output)), [prediction])
        run_log, claim_log = read_jsonl(log)
        self.assertEqual(run_log["api_requests"], 0)
        self.assertEqual(run_log["exchange_replays"], 3)
        self.assertEqual(run_log["output"]["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertEqual([call["request_id"] for call in claim_log["calls"]],
                         [row["id"] for row in rows])


class ValidationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        for example in EXAMPLES.glob("*.jsonl"):
            if ".example." not in example.name:
                shutil.copyfile(example, self.data / example.name)
        item, = load_inputs(self.data / "inputs.jsonl")
        article = self.data / "paper.json"
        shutil.copyfile(EXAMPLES / "SYNTH_P01.json", article)
        write_jsonl(self.data / "inputs.jsonl", dict(item, article_path=str(article)))

    def test_validator_rejects_duplicate_and_unknown_instance_ids(self):
        inputs = self.data / "inputs.jsonl"
        predictions = self.data / "llm_raw.jsonl"
        item, = load_inputs(inputs)
        prediction, = read_jsonl(predictions)
        cases = (
            ("prediction", predictions, [prediction, prediction], "duplicate instance_id"),
            ("prediction", predictions, [dict(prediction, instance_id="wrong")], "missing IDs"),
            ("input", inputs, [item, item], "duplicate instance_id"),
        )
        for kind, path, records, diagnostic in cases:
            with self.subTest(kind=kind, diagnostic=diagnostic):
                write_jsonl(path, *records)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_file(kind, path, inputs)

    def test_validate_cli_exit_status_and_diagnostic(self):
        inputs = self.data / "inputs.jsonl"
        predictions = self.data / "llm_raw.jsonl"
        command = [
            sys.executable, str(ROOT / "scripts" / "validate.py"),
            "--kind", "prediction", "--path", str(predictions), "--inputs", str(inputs),
        ]

        result = subprocess.run(command, cwd=self.data, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK:", result.stdout)

        prediction, = read_jsonl(predictions)
        cases = (
            (dict(prediction, predicted_eids=["unknown"]), "unknown predicted_eids"),
            (dict(prediction, confidence=float("nan")), "non-finite JSON number"),
        )
        for invalid, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                write_jsonl(predictions, invalid)
                result = subprocess.run(
                    command, cwd=self.data, capture_output=True, text=True, timeout=30
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(diagnostic, result.stderr)

        predictions.write_text('{"human_minutes": 1e999}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Out of range float values"):
            list(read_jsonl(predictions))

    def test_score_cli_groups_by_declared_paper_id(self):
        command = [
            sys.executable, str(ROOT / "scripts" / "score.py"),
            "--gold", str(self.data / "final_annotations.jsonl"),
            "--pred", str(self.data / "llm_raw.jsonl"),
            "--inputs", str(self.data / "inputs.jsonl"),
        ]

        result = subprocess.run(command, cwd=self.data, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        score = json.loads(result.stdout)
        self.assertEqual(score["by_paper"], {"SYNTH_P01": score["overall"]})

    def test_complete_submission_passes(self):
        self.assertEqual(check_submission(self.data, min_papers=1, min_claims=1), [])

    def test_submission_requires_independent_source_checked_review(self):
        reviews = self.data / "reviews.jsonl"
        review, = read_jsonl(reviews)
        for change in ({"reviewer_id": review["author_id"]}, {"source_checked": False}):
            with self.subTest(change=change):
                write_jsonl(reviews, dict(review, **change))
                errors = check_submission(self.data, min_papers=1, min_claims=1)
                self.assertTrue(
                    any("review must be independent and checked against the source" in error
                        for error in errors),
                    errors,
                )

    def test_submission_reports_missing_claim(self):
        (self.data / "agent_raw.jsonl").write_text("", encoding="utf-8")
        errors = check_submission(self.data, min_papers=1, min_claims=1)
        self.assertIn("agent_raw.jsonl: missing IDs ['demo_01']", errors)


if __name__ == "__main__":
    unittest.main()
