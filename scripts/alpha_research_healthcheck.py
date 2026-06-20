#!/usr/bin/env python3
"""Offline healthcheck for alpha research tooling.

This script does not call WorldQuant BRAIN. It checks local imports, CLI wiring,
strategy-template invariants, and core callable availability.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline healthcheck for alpha research tooling.")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    failures = []
    checks = []

    try:
        from brain_mcp import research
        from brain_mcp import research_runner
        checks.append("import brain_mcp.research")
        checks.append("import brain_mcp.research_runner")
    except Exception as exc:
        print(f"FAIL import core modules: {exc}")
        return 1

    required_runner = [
        "preflight_alpha_research_run",
        "start_alpha_research_run",
        "step_alpha_research_run",
        "get_alpha_research_run_status",
        "preview_alpha_research_batches",
        "prime_alpha_research_run",
        "import_alpha_next_batches_to_run_state",
        "prepare_alpha_seed_batches",
        "export_alpha_candidate_report",
        "export_alpha_research_progress_report",
        "control_alpha_research_run",
        "adapt_alpha_research_run",
        "run_alpha_research_autopilot",
        "run_alpha_research_campaign",
        "finalize_alpha_research_results",
        "check_alpha_research_completion_status",
        "audit_alpha_evidence_package",
        "check_alpha_submission_queue_status",
        "export_alpha_submission_report",
        "backfill_submission_checks_from_ledger",
        "backfill_datasets_from_field_catalog",
        "prepare_qualified_alphas_from_ledger",
        "submit_qualified_alphas_from_ledger",
    ]
    for name in required_runner:
        if not callable(getattr(research_runner, name, None)):
            failures.append(f"missing callable: research_runner.{name}")
        else:
            checks.append(f"callable research_runner.{name}")

    required_research = [
        "build_alpha_variants",
        "export_alpha_strategy_plan",
        "export_alpha_next_batch_plan",
        "export_alpha_next_batches",
        "audit_alpha_next_batches",
        "export_alpha_provenance_report",
        "evaluate_submission_gate",
        "audit_alpha_research_completion",
        "audit_dataset_coverage",
        "export_alpha_dataset_lineage_report",
        "diagnose_alpha_research_ledger",
        "analyze_submission_gate_failures",
        "compact_alpha_research_ledger",
        "export_qualified_alpha_csv",
        "export_alpha_completion_manifest",
        "export_alpha_submission_queue",
        "export_alpha_evidence_bundle",
    ]
    for name in required_research:
        if not callable(getattr(research, name, None)):
            failures.append(f"missing callable: research.{name}")
        else:
            checks.append(f"callable research.{name}")

    template_ids = set()
    for template in research.STRATEGY_TEMPLATES:
        template_id = template.get("id")
        expressions = template.get("variant_expressions") or []
        operators = template.get("required_operators") or []
        if not template_id:
            failures.append("template missing id")
            continue
        if template_id in template_ids:
            failures.append(f"duplicate template id: {template_id}")
        template_ids.add(template_id)
        if len(expressions) != 8:
            failures.append(f"template {template_id} has {len(expressions)} variants, expected 8")
        if not operators:
            failures.append(f"template {template_id} has no required operators")
        for expression in expressions:
            if "{field}" not in expression:
                failures.append(f"template {template_id} variant missing {{field}} placeholder: {expression}")
        checks.append(f"template {template_id}")

    matrix = research.build_alpha_variants("test_field", "field_momentum", field_type="MATRIX")
    if len(matrix.get("alpha_expressions") or []) != 8:
        failures.append("MATRIX build_alpha_variants did not return 8 expressions")

    vector = research.build_alpha_variants("test_field", "field_momentum", field_type="VECTOR")
    vector_exprs = vector.get("alpha_expressions") or []
    if len(vector_exprs) != 8:
        failures.append("VECTOR build_alpha_variants did not return 8 expressions")
    if vector_exprs and "vec_avg(test_field)" not in vector_exprs[0]:
        failures.append("VECTOR build_alpha_variants did not wrap field with vec_avg")
    if "vec_avg" not in (vector.get("required_operators") or []):
        failures.append("VECTOR build_alpha_variants missing vec_avg requirement")

    with tempfile.TemporaryDirectory() as tmpdir:
        ledger_path = Path(tmpdir) / "ledger.jsonl"
        sample_records = [
            {
                "alpha_id": "alpha_pass",
                "dataset_id": "dataset_pass",
                "datasets": ["dataset_pass"],
                "expression": "rank(test_field)",
                "expression_hash": "hash_pass",
                "source_template": "field_momentum",
                "settings": {"settingsProfile": "balanced", "field_type": "MATRIX"},
                "metrics": {"sharpe": 1.4, "fitness": 1.2, "turnover": 0.2},
                "submission_gate": {"all_passed": True, "failed_checks": []},
            },
            {
                "alpha_id": "alpha_fail_corr",
                "dataset_id": "dataset_fail",
                "datasets": ["dataset_fail"],
                "expression": "-rank(test_field)",
                "expression_hash": "hash_fail_corr",
                "source_template": "field_reversion",
                "settings": {"settingsProfile": "balanced", "field_type": "MATRIX"},
                "metrics": {"sharpe": 1.3, "fitness": 1.1, "turnover": 0.2},
                "submission_gate": {"all_passed": False, "failed_checks": ["prod_correlation"]},
            },
            {
                "alpha_id": "alpha_low",
                "dataset_id": "dataset_low",
                "datasets": ["dataset_low"],
                "expression": "ts_mean(test_field, 20)",
                "expression_hash": "hash_low",
                "source_template": "field_persistence",
                "settings": {"settingsProfile": "balanced", "field_type": "MATRIX"},
                "metrics": {"sharpe": 0.4, "fitness": 0.5, "turnover": 0.1},
                "submission_gate": {"all_passed": False, "failed_checks": ["sharpe"]},
            },
        ]
        ledger_path.write_text(
            "\n".join(json.dumps(record, sort_keys=True) for record in sample_records) + "\n",
            encoding="utf-8",
        )
        gate_diagnosis = research.analyze_submission_gate_failures(
            min_sharpe=1.0,
            ledger_path=str(ledger_path),
            min_records=1,
        )
        if gate_diagnosis.get("categories", {}).get("sharpe_qualified_records") != 2:
            failures.append("gate diagnosis did not count the expected Sharpe-qualified sample records")
        if gate_diagnosis.get("categories", {}).get("submission_passed") != 1:
            failures.append("gate diagnosis did not count the expected sample submission pass")
        if not gate_diagnosis.get("avoid_datasets"):
            failures.append("gate diagnosis did not surface avoid_datasets from sample failures")
        checks.append("offline submission gate diagnosis")

        manifest_path = Path(tmpdir) / "completion_manifest.json"
        manifest_result = research.export_alpha_completion_manifest(
            output_path=str(manifest_path),
            min_sharpe=1.0,
            target_count=1,
            ledger_path=str(ledger_path),
        )
        manifest = manifest_result.get("manifest") or {}
        if manifest_result.get("achieved") is not True:
            failures.append("completion manifest did not mark the one passing sample alpha as achieved")
        if manifest.get("blockers"):
            failures.append("completion manifest reported blockers despite target_count=1 being achieved")
        if not manifest.get("non_counted_rejections"):
            failures.append("completion manifest did not preserve non-counted rejection evidence")
        checks.append("offline completion manifest")

        queue_path = Path(tmpdir) / "submission_queue.json"
        queue_result = research.export_alpha_submission_queue(
            output_path=str(queue_path),
            min_sharpe=1.0,
            target_count=1,
            ledger_path=str(ledger_path),
        )
        if queue_result.get("achieved") is not True:
            failures.append("submission queue did not mark the one passing sample alpha as achieved")
        if queue_result.get("queue_count") != 1:
            failures.append("submission queue did not include exactly one sample alpha")
        checks.append("offline submission queue")

        catalog_path = Path(tmpdir) / "field_catalog.jsonl"
        catalog_path.write_text(
            json.dumps({"field_id": "test_field", "dataset_id": "dataset_pass"}, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        lineage_result = research.export_alpha_dataset_lineage_report(
            output_path=str(Path(tmpdir) / "dataset_lineage.json"),
            markdown_path=str(Path(tmpdir) / "dataset_lineage.md"),
            ledger_path=str(ledger_path),
            catalog_path=str(catalog_path),
            target_count=1,
        )
        if lineage_result.get("counted_count") != 1:
            failures.append("dataset lineage report did not count the sample qualified alpha")
        if lineage_result.get("missing_dataset_count") != 0:
            failures.append("dataset lineage report incorrectly marked sample alpha as missing dataset evidence")
        checks.append("offline dataset lineage report")

        prepared = research_runner.prepare_qualified_alphas_from_ledger(
            ledger_path=str(ledger_path),
            queue_path=str(queue_path),
            max_records=1,
            apply_changes=False,
        )
        if prepared.get("selection_source") != "submission_queue":
            failures.append("prepare-qualified did not prefer submission queue when present")
        if prepared.get("prepared_count") != 1:
            failures.append("prepare-qualified did not prepare exactly one queued sample alpha")

        submitted = research_runner.submit_qualified_alphas_from_ledger(
            ledger_path=str(ledger_path),
            queue_path=str(queue_path),
            submission_log_path=str(Path(tmpdir) / "submission_log.jsonl"),
            max_records=1,
            apply_submit=False,
        )
        if submitted.get("selection_source") != "submission_queue":
            failures.append("submit-qualified did not prefer submission queue when present")
        if submitted.get("candidate_count") != 1:
            failures.append("submit-qualified did not produce exactly one queued dry-run candidate")

        submitted_log = Path(tmpdir) / "submitted_log.jsonl"
        submitted_log.write_text(
            json.dumps({"alpha_id": "alpha_pass", "status": "submitted"}, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        skipped_submit = research_runner.submit_qualified_alphas_from_ledger(
            ledger_path=str(ledger_path),
            queue_path=str(queue_path),
            submission_log_path=str(submitted_log),
            max_records=1,
            apply_submit=False,
        )
        if skipped_submit.get("candidate_count") != 0:
            failures.append("submit-qualified did not skip alpha already marked submitted in log")
        if skipped_submit.get("already_submitted_count") != 1:
            failures.append("submit-qualified did not count already-submitted alpha from log")
        submission_status = research_runner.check_alpha_submission_queue_status(
            queue_path=str(queue_path),
            submission_log_path=str(submitted_log),
            target_count=1,
        )
        if submission_status.get("complete") is not True:
            failures.append("submission-status did not mark logged queued sample alpha as complete")
        if submission_status.get("submitted_count") != 1:
            failures.append("submission-status did not count one submitted sample alpha")
        submission_report = research_runner.export_alpha_submission_report(
            output_path=str(Path(tmpdir) / "submission_report.json"),
            markdown_path=str(Path(tmpdir) / "submission_report.md"),
            queue_path=str(queue_path),
            submission_log_path=str(submitted_log),
            target_count=1,
        )
        if submission_report.get("complete") is not True:
            failures.append("submission report did not mark logged queued sample alpha as complete")
        if not submission_report.get("markdown_path"):
            failures.append("submission report did not write a markdown report path")
        checks.append("offline queue-backed prepare/submit")

    cli_path = ROOT / "scripts" / "alpha_research_runner.py"
    if not cli_path.exists():
        failures.append("missing CLI script: scripts/alpha_research_runner.py")
    else:
        checks.append("CLI script exists")
        cli_text = cli_path.read_text(encoding="utf-8")
        required_cli_commands = [
            "start",
            "step",
            "status",
            "preview",
            "prime",
            "candidate-report",
            "progress",
            "control",
            "preflight",
            "audit",
            "gate-diagnose",
            "manifest",
            "queue",
            "dataset-lineage",
            "diagnose",
            "adapt",
            "backfill-checks",
            "finalize",
            "completion-status",
            "evidence-audit",
            "campaign",
            "prepare-qualified",
            "submit-qualified",
            "submission-status",
            "submission-report",
            "autopilot",
        ]
        for command in required_cli_commands:
            if f'"{command}"' not in cli_text:
                failures.append(f"CLI command not wired: {command}")
            else:
                checks.append(f"CLI command {command}")
        for option in (
            "--require-submitted",
            "--submission-log-path",
            "--markdown-path",
            "next-plan",
            "next-batches",
            "next-batches-audit",
            "import-next-batches",
            "prepare-seed-batches",
            "provenance-report",
            "--plan-path",
            "--plan-markdown-path",
            "--batch-path",
            "--batch-markdown-path",
            "--audit-path",
            "--audit-markdown-path",
            "--require-audit-pass",
            "--require-seed-audit-pass",
            "--allow-unsupported-operators",
            "--allow-missing-operator-catalog",
            "--skip-import",
            "--append",
            "--allow-audit-fail-import",
            "--require-field-id",
            "--require-batch-id",
            "--require-multisimulation-id",
            "--replace",
            "--keep-cursor",
            "--operators-path",
            "--exclude-unsupported-operators",
            "--expected-variants",
            "--require-operator-catalog",
            "--field-catalog-path",
            "--max-per-dataset",
            "--max-per-template",
            "--min-priority-score",
            "--max-low-priority-skips",
            "--dataset-lineage-path",
            "--dataset-lineage-markdown-path",
            "--provenance-path",
            "--provenance-markdown-path",
            "--submission-report-path",
            "--submission-report-markdown-path",
        ):
            if option not in cli_text:
                failures.append(f"CLI option not wired: {option}")
            else:
                checks.append(f"CLI option {option}")

    if args.verbose:
        for check in checks:
            print(f"OK {check}")

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1

    print(f"OK alpha research healthcheck passed ({len(checks)} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
