#!/usr/bin/env python3
"""CLI wrapper for the resumable alpha research runner."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain_mcp.client import brain_client
from brain_mcp.research_runner import (
    adapt_alpha_research_run,
    audit_alpha_evidence_package,
    backfill_datasets_from_field_catalog,
    backfill_submission_checks_from_ledger,
    check_alpha_research_completion_status,
    check_alpha_submission_queue_status,
    control_alpha_research_run,
    export_alpha_candidate_report,
    export_alpha_submission_report,
    export_alpha_research_progress_report,
    finalize_alpha_research_results,
    get_alpha_research_run_status,
    import_alpha_next_batches_to_run_state,
    import_existing_multisimulations,
    import_existing_user_alphas,
    prepare_alpha_seed_batches,
    prepare_qualified_alphas_from_ledger,
    prime_alpha_research_run,
    preview_alpha_research_batches,
    preflight_alpha_research_run,
    run_alpha_research_campaign,
    run_alpha_research_autopilot,
    start_alpha_research_run,
    step_alpha_research_run,
    submit_qualified_alphas_from_ledger,
)
from brain_mcp.research import (
    analyze_submission_gate_failures,
    audit_alpha_research_completion,
    audit_dataset_coverage,
    compact_alpha_research_ledger,
    diagnose_alpha_research_ledger,
    export_alpha_completion_manifest,
    export_alpha_dataset_lineage_report,
    export_alpha_evidence_bundle,
    export_alpha_strategy_plan,
    export_alpha_research_report,
    export_alpha_provenance_report,
    export_alpha_submission_queue,
    export_qualified_alpha_csv,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a resumable WorldQuant BRAIN alpha research campaign.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    start = subparsers.add_parser("start", help="Create a new research run state.")
    start.add_argument("--region", default="USA")
    start.add_argument("--universe", default="TOP3000")
    start.add_argument("--delay", type=int, default=1)
    start.add_argument("--dataset-id", action="append", dest="dataset_ids")
    start.add_argument("--dataset-search", action="append", dest="dataset_search_terms")
    start.add_argument("--field-search", action="append", dest="field_search_terms")
    start.add_argument("--strategy", action="append", dest="strategy_ids")
    start.add_argument("--target-count", type=int, default=100)
    start.add_argument("--min-sharpe", type=float, default=1.0)
    start.add_argument("--neutralization", default="INDUSTRY")
    start.add_argument("--decay", type=float, default=2.0)
    start.add_argument("--truncation", type=float, default=0.01)
    start.add_argument("--settings-profile", default="balanced", choices=["balanced", "conservative", "low_turnover", "diversified"])
    start.add_argument("--data-type", action="append", dest="data_types")
    start.add_argument("--max-datasets", type=int, default=30)
    start.add_argument("--max-fields-per-dataset", type=int, default=50)
    start.add_argument("--datafield-page-limit", type=int, default=50)
    start.add_argument("--max-datafield-pages-per-dataset", type=int, default=3)
    start.add_argument("--max-new-batches-per-run", type=int)
    start.add_argument("--ledger-path")
    start.add_argument("--state-path")
    start.add_argument("--overwrite", action="store_true")
    start.add_argument("--skip-submission-checks", action="store_true")
    start.add_argument("--submission-check-min-sharpe", type=float)

    step = subparsers.add_parser("step", help="Poll existing batches and submit bounded new batches.")
    step.add_argument("--max-new-batches", type=int, default=1)
    step.add_argument("--max-pending-batches", type=int, default=5)
    step.add_argument("--pending-timeout-minutes", type=float, default=45.0)
    step.add_argument("--min-priority-score", type=int)
    step.add_argument("--max-low-priority-skips", type=int, default=20)
    step.add_argument("--require-seed-audit-pass", action="store_true")
    step.add_argument("--no-poll", action="store_true")
    step.add_argument("--state-path")

    status = subparsers.add_parser("status", help="Print compact run status.")
    status.add_argument("--state-path")

    preview = subparsers.add_parser("preview", help="Preview upcoming batches from local run state without API calls.")
    preview.add_argument("--max-batches", type=int, default=10)
    preview.add_argument("--state-path")
    preview.add_argument("--output-path")
    preview.add_argument("--no-expressions", action="store_true")

    prime = subparsers.add_parser("prime", help="Populate run state with operators/datasets/fields without submissions.")
    prime.add_argument("--state-path")
    prime.add_argument("--max-field-candidate-count", type=int, default=200)
    prime.add_argument("--max-discovery-rounds", type=int, default=20)
    prime.add_argument("--refresh-operator-cache", action="store_true")

    candidate_report = subparsers.add_parser("candidate-report", help="Export local candidate-pool coverage and risk report.")
    candidate_report.add_argument("--output-path", default="alpha_research/candidate_report.json")
    candidate_report.add_argument("--state-path")
    candidate_report.add_argument("--preview-batches", type=int, default=100)
    candidate_report.add_argument("--min-priority-score", type=int, default=50)

    progress = subparsers.add_parser("progress", help="Export local progress report with recommended next commands.")
    progress.add_argument("--output-path", default="alpha_research/progress_report.json")
    progress.add_argument("--state-path")
    progress.add_argument("--ledger-path")
    progress.add_argument("--max-preview-batches", type=int, default=5)

    control = subparsers.add_parser("control", help="Pause, resume, stop, or reactivate a research run.")
    control.add_argument("action", choices=["pause", "resume", "stop", "reactivate"])
    control.add_argument("--state-path")
    control.add_argument("--reason", default="")

    preflight = subparsers.add_parser("preflight", help="Check settings, operators, datasets, and fields before running.")
    preflight.add_argument("--region", default="USA")
    preflight.add_argument("--universe", default="TOP3000")
    preflight.add_argument("--delay", type=int, default=1)
    preflight.add_argument("--dataset-id", action="append", dest="dataset_ids")
    preflight.add_argument("--dataset-search", action="append", dest="dataset_search_terms")
    preflight.add_argument("--field-search", action="append", dest="field_search_terms")
    preflight.add_argument("--data-type", action="append", dest="data_types")
    preflight.add_argument("--strategy", action="append", dest="strategy_ids")
    preflight.add_argument("--max-dataset-checks", type=int, default=5)
    preflight.add_argument("--field-limit", type=int, default=20)

    plan = subparsers.add_parser("plan", help="Export a Markdown strategy plan.")
    plan.add_argument("--output-path", default="alpha_research/alpha_strategy_plan.md")
    plan.add_argument("--region", default="USA")
    plan.add_argument("--universe", default="TOP3000")
    plan.add_argument("--delay", type=int, default=1)
    plan.add_argument("--data-type", action="append", dest="data_types")
    plan.add_argument("--dataset-search", action="append", dest="dataset_search_terms")
    plan.add_argument("--target-count", type=int, default=100)
    plan.add_argument("--min-sharpe", type=float, default=1.0)
    plan.add_argument("--settings-profile", default="conservative", choices=["balanced", "conservative", "low_turnover", "diversified"])

    audit = subparsers.add_parser("audit", help="Audit whether the ledger proves completion.")
    audit.add_argument("--ledger-path")
    audit.add_argument("--target-count", type=int, default=100)
    audit.add_argument("--min-sharpe", type=float, default=1.0)
    audit.add_argument("--allow-unpassed-submission", action="store_true")
    audit.add_argument("--allow-duplicate-expression", action="store_true")
    audit.add_argument("--max-examples", type=int, default=20)

    gate_diagnose = subparsers.add_parser("gate-diagnose", help="Analyze submission-gate failure risk in the ledger.")
    gate_diagnose.add_argument("--ledger-path")
    gate_diagnose.add_argument("--min-sharpe", type=float, default=1.0)
    gate_diagnose.add_argument("--min-records", type=int, default=3)
    gate_diagnose.add_argument("--max-examples", type=int, default=20)

    report = subparsers.add_parser("report", help="Export a Markdown completion report.")
    report.add_argument("--output-path", default="alpha_research/qualified_alpha_report.md")
    report.add_argument("--ledger-path")
    report.add_argument("--target-count", type=int, default=100)
    report.add_argument("--min-sharpe", type=float, default=1.0)
    report.add_argument("--allow-unpassed-submission", action="store_true")
    report.add_argument("--allow-duplicate-expression", action="store_true")

    evidence = subparsers.add_parser("evidence", help="Export machine-readable qualified-alpha evidence JSON.")
    evidence.add_argument("--output-path", default="alpha_research/qualified_alpha_evidence.json")
    evidence.add_argument("--ledger-path")
    evidence.add_argument("--target-count", type=int, default=100)
    evidence.add_argument("--min-sharpe", type=float, default=1.0)
    evidence.add_argument("--allow-unpassed-submission", action="store_true")
    evidence.add_argument("--allow-duplicate-expression", action="store_true")

    manifest = subparsers.add_parser("manifest", help="Export completion evidence and blocker manifest JSON.")
    manifest.add_argument("--output-path", default="alpha_research/completion_manifest.json")
    manifest.add_argument("--ledger-path")
    manifest.add_argument("--target-count", type=int, default=100)
    manifest.add_argument("--min-sharpe", type=float, default=1.0)
    manifest.add_argument("--allow-unpassed-submission", action="store_true")
    manifest.add_argument("--allow-duplicate-expression", action="store_true")
    manifest.add_argument("--max-blocker-examples", type=int, default=50)

    queue = subparsers.add_parser("queue", help="Export fixed submission queue JSON from qualified ledger records.")
    queue.add_argument("--output-path", default="alpha_research/submission_queue.json")
    queue.add_argument("--ledger-path")
    queue.add_argument("--target-count", type=int, default=100)
    queue.add_argument("--min-sharpe", type=float, default=1.0)
    queue.add_argument("--allow-unpassed-submission", action="store_true")
    queue.add_argument("--allow-duplicate-expression", action="store_true")
    queue.add_argument("--max-per-dataset", type=int, default=25)
    queue.add_argument("--max-per-template", type=int, default=40)

    csv_export = subparsers.add_parser("csv", help="Export qualified alphas to CSV.")
    csv_export.add_argument("--output-path", default="alpha_research/qualified_alphas.csv")
    csv_export.add_argument("--ledger-path")
    csv_export.add_argument("--min-sharpe", type=float, default=1.0)
    csv_export.add_argument("--allow-unpassed-submission", action="store_true")
    csv_export.add_argument("--allow-duplicate-expression", action="store_true")

    coverage = subparsers.add_parser("coverage", help="Audit dataset coverage among qualified alphas.")
    coverage.add_argument("--ledger-path")
    coverage.add_argument("--min-sharpe", type=float, default=1.0)
    coverage.add_argument("--allow-unpassed-submission", action="store_true")
    coverage.add_argument("--allow-duplicate-expression", action="store_true")
    coverage.add_argument("--min-alpha-per-dataset", type=int, default=1)

    dataset_lineage = subparsers.add_parser("dataset-lineage", help="Export dataset evidence lineage report.")
    dataset_lineage.add_argument("--output-path", default="alpha_research/dataset_lineage.json")
    dataset_lineage.add_argument("--markdown-path", default="alpha_research/dataset_lineage.md")
    dataset_lineage.add_argument("--ledger-path")
    dataset_lineage.add_argument("--catalog-path", default="alpha_research/field_catalog.jsonl")
    dataset_lineage.add_argument("--target-count", type=int, default=100)
    dataset_lineage.add_argument("--min-sharpe", type=float, default=1.0)
    dataset_lineage.add_argument("--allow-unpassed-submission", action="store_true")

    provenance_report = subparsers.add_parser("provenance-report", help="Export qualified-alpha provenance coverage report.")
    provenance_report.add_argument("--output-path", default="alpha_research/alpha_provenance.json")
    provenance_report.add_argument("--markdown-path", default="alpha_research/alpha_provenance.md")
    provenance_report.add_argument("--ledger-path")
    provenance_report.add_argument("--target-count", type=int, default=100)
    provenance_report.add_argument("--min-sharpe", type=float, default=1.0)
    provenance_report.add_argument("--allow-unpassed-submission", action="store_true")
    provenance_report.add_argument("--allow-duplicate-expression", action="store_true")
    provenance_report.add_argument("--require-field-id", action="store_true")
    provenance_report.add_argument("--require-batch-id", action="store_true")
    provenance_report.add_argument("--require-multisimulation-id", action="store_true")

    compact = subparsers.add_parser("compact", help="Write a de-duplicated ledger copy.")
    compact.add_argument("--ledger-path")
    compact.add_argument("--output-path", default="alpha_research/ledger.compacted.jsonl")

    diagnose = subparsers.add_parser("diagnose", help="Diagnose ledger bottlenecks and recommend next actions.")
    diagnose.add_argument("--ledger-path")
    diagnose.add_argument("--target-count", type=int, default=100)
    diagnose.add_argument("--min-sharpe", type=float, default=1.0)

    adapt = subparsers.add_parser("adapt", help="Apply diagnostics to reorder the next research run.")
    adapt.add_argument("--state-path")
    adapt.add_argument("--keep-candidates", action="store_true")

    import_existing = subparsers.add_parser("import-existing", help="Import existing account alphas into the research ledger.")
    import_existing.add_argument("--stage", default="IS", choices=["IS", "OS"])
    import_existing.add_argument("--page-limit", type=int, default=100)
    import_existing.add_argument("--max-pages", type=int, default=5)
    import_existing.add_argument("--order", default="-dateCreated")
    import_existing.add_argument("--hidden", choices=["true", "false"])
    import_existing.add_argument("--min-sharpe-for-submission-check", type=float, default=1.0)
    import_existing.add_argument("--skip-submission-checks", action="store_true")
    import_existing.add_argument("--ledger-path")

    import_multisim = subparsers.add_parser("import-multisim", help="Import completed results from existing multisimulation IDs.")
    import_multisim.add_argument("--simulation-id", action="append", dest="simulation_ids", required=True)
    import_multisim.add_argument("--dataset-id", default="")
    import_multisim.add_argument("--source-template", default="external_multisimulation")
    import_multisim.add_argument("--ledger-path", default="alpha_research/ledger.jsonl")
    import_multisim.add_argument("--skip-submission-checks", action="store_true")
    import_multisim.add_argument("--submission-check-min-sharpe", type=float, default=1.0)

    backfill = subparsers.add_parser("backfill-checks", help="Fetch missing submission checks for Sharpe-qualified ledger records.")
    backfill.add_argument("--ledger-path", default="alpha_research/ledger.jsonl")
    backfill.add_argument("--output-path", default="alpha_research/ledger.checked.jsonl")
    backfill.add_argument("--min-sharpe", type=float, default=1.0)
    backfill.add_argument("--max-records", type=int, default=200)
    backfill.add_argument("--force", action="store_true")

    backfill_datasets = subparsers.add_parser("backfill-datasets", help="Infer missing datasets from expressions and field catalog.")
    backfill_datasets.add_argument("--ledger-path", default="alpha_research/ledger.jsonl")
    backfill_datasets.add_argument("--catalog-path", default="alpha_research/field_catalog.jsonl")
    backfill_datasets.add_argument("--output-path", default="alpha_research/ledger.datasets.jsonl")

    finalize = subparsers.add_parser("finalize", help="Backfill, compact, audit, and export final deliverables.")
    finalize.add_argument("--ledger-path", default="alpha_research/ledger.jsonl")
    finalize.add_argument("--checked-path", default="alpha_research/ledger.checked.jsonl")
    finalize.add_argument("--final-ledger-path", default="alpha_research/ledger.final.jsonl")
    finalize.add_argument("--report-path", default="alpha_research/qualified_alpha_report.md")
    finalize.add_argument("--csv-path", default="alpha_research/qualified_alphas.csv")
    finalize.add_argument("--evidence-path", default="alpha_research/qualified_alpha_evidence.json")
    finalize.add_argument("--manifest-path", default="alpha_research/completion_manifest.json")
    finalize.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    finalize.add_argument("--dataset-lineage-path", default="alpha_research/dataset_lineage.json")
    finalize.add_argument("--dataset-lineage-markdown-path", default="alpha_research/dataset_lineage.md")
    finalize.add_argument("--provenance-path", default="alpha_research/alpha_provenance.json")
    finalize.add_argument("--provenance-markdown-path", default="alpha_research/alpha_provenance.md")
    finalize.add_argument("--submission-report-path", default="alpha_research/submission_report.json")
    finalize.add_argument("--submission-report-markdown-path", default="alpha_research/submission_report.md")
    finalize.add_argument("--submission-log-path", default="alpha_research/submission_log.jsonl")
    finalize.add_argument("--completion-marker-path", default="alpha_research/COMPLETED.json")
    finalize.add_argument("--min-sharpe", type=float, default=1.0)
    finalize.add_argument("--target-count", type=int, default=100)
    finalize.add_argument("--max-backfill-records", type=int, default=300)
    finalize.add_argument("--allow-unpassed-submission", action="store_true")
    finalize.add_argument("--allow-duplicate-expression", action="store_true")
    finalize.add_argument("--skip-backfill", action="store_true")

    completion_status = subparsers.add_parser("completion-status", help="Check whether marker and final ledger prove completion.")
    completion_status.add_argument("--completion-marker-path", default="alpha_research/COMPLETED.json")
    completion_status.add_argument("--final-ledger-path", default="alpha_research/ledger.final.jsonl")
    completion_status.add_argument("--manifest-path", default="alpha_research/completion_manifest.json")
    completion_status.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    completion_status.add_argument("--dataset-lineage-path", default="alpha_research/dataset_lineage.json")
    completion_status.add_argument("--provenance-path", default="alpha_research/alpha_provenance.json")
    completion_status.add_argument("--submission-log-path", default="alpha_research/submission_log.jsonl")
    completion_status.add_argument("--require-submitted", action="store_true")
    completion_status.add_argument("--min-sharpe", type=float, default=1.0)
    completion_status.add_argument("--target-count", type=int, default=100)
    completion_status.add_argument("--allow-unpassed-submission", action="store_true")
    completion_status.add_argument("--allow-duplicate-expression", action="store_true")

    next_plan = subparsers.add_parser("next-plan", help="Export an offline next-batch priority plan from ledger and field catalog evidence.")
    next_plan.add_argument("--output-path", default="alpha_research/next_batch_plan.json")
    next_plan.add_argument("--markdown-path", default="alpha_research/next_batch_plan.md")
    next_plan.add_argument("--ledger-path", default=None)
    next_plan.add_argument("--field-catalog-path", default="alpha_research/field_catalog.jsonl")
    next_plan.add_argument("--operators-path", default="alpha_research/operators.json")
    next_plan.add_argument("--exclude-unsupported-operators", action="store_true")
    next_plan.add_argument("--target-count", type=int, default=100)
    next_plan.add_argument("--min-sharpe", type=float, default=1.0)
    next_plan.add_argument("--max-datasets", type=int, default=12)
    next_plan.add_argument("--max-templates", type=int, default=8)
    next_plan.add_argument("--max-fields", type=int, default=40)

    next_batches = subparsers.add_parser("next-batches", help="Build concrete alpha-expression batches from next-plan output.")
    next_batches.add_argument("--plan-path", default="alpha_research/next_batch_plan.json")
    next_batches.add_argument("--output-path", default="alpha_research/next_batches.json")
    next_batches.add_argument("--markdown-path", default="alpha_research/next_batches.md")
    next_batches.add_argument("--max-batches", type=int, default=20)
    next_batches.add_argument("--max-variants", type=int, default=8)

    next_batches_audit = subparsers.add_parser("next-batches-audit", help="Audit generated next-batches before live simulation.")
    next_batches_audit.add_argument("--batch-path", default="alpha_research/next_batches.json")
    next_batches_audit.add_argument("--output-path", default="alpha_research/next_batches_audit.json")
    next_batches_audit.add_argument("--markdown-path", default="alpha_research/next_batches_audit.md")
    next_batches_audit.add_argument("--operators-path", default="alpha_research/operators.json")
    next_batches_audit.add_argument("--expected-variants", type=int, default=8)
    next_batches_audit.add_argument("--require-operator-catalog", action="store_true")

    import_next_batches = subparsers.add_parser("import-next-batches", help="Import next-batches as priority seed batches for step/campaign.")
    import_next_batches.add_argument("--batch-path", default="alpha_research/next_batches.json")
    import_next_batches.add_argument("--audit-path", default="alpha_research/next_batches_audit.json")
    import_next_batches.add_argument("--require-audit-pass", action="store_true")
    import_next_batches.add_argument("--state-path")
    import_next_batches.add_argument("--replace", action="store_true")
    import_next_batches.add_argument("--keep-cursor", action="store_true")
    import_next_batches.add_argument("--max-batches", type=int)

    prepare_seed_batches = subparsers.add_parser("prepare-seed-batches", help="Build, audit, and import priority seed batches for live runner.")
    prepare_seed_batches.add_argument("--state-path")
    prepare_seed_batches.add_argument("--ledger-path")
    prepare_seed_batches.add_argument("--field-catalog-path", default="alpha_research/field_catalog.jsonl")
    prepare_seed_batches.add_argument("--operators-path", default="alpha_research/operators.json")
    prepare_seed_batches.add_argument("--plan-path", default="alpha_research/next_batch_plan.json")
    prepare_seed_batches.add_argument("--plan-markdown-path", default="alpha_research/next_batch_plan.md")
    prepare_seed_batches.add_argument("--batch-path", default="alpha_research/next_batches.json")
    prepare_seed_batches.add_argument("--batch-markdown-path", default="alpha_research/next_batches.md")
    prepare_seed_batches.add_argument("--audit-path", default="alpha_research/next_batches_audit.json")
    prepare_seed_batches.add_argument("--audit-markdown-path", default="alpha_research/next_batches_audit.md")
    prepare_seed_batches.add_argument("--target-count", type=int, default=100)
    prepare_seed_batches.add_argument("--min-sharpe", type=float, default=1.0)
    prepare_seed_batches.add_argument("--max-datasets", type=int, default=12)
    prepare_seed_batches.add_argument("--max-templates", type=int, default=8)
    prepare_seed_batches.add_argument("--max-fields", type=int, default=40)
    prepare_seed_batches.add_argument("--max-batches", type=int, default=20)
    prepare_seed_batches.add_argument("--max-variants", type=int, default=8)
    prepare_seed_batches.add_argument("--allow-unsupported-operators", action="store_true")
    prepare_seed_batches.add_argument("--allow-missing-operator-catalog", action="store_true")
    prepare_seed_batches.add_argument("--skip-import", action="store_true")
    prepare_seed_batches.add_argument("--append", action="store_true")
    prepare_seed_batches.add_argument("--keep-cursor", action="store_true")
    prepare_seed_batches.add_argument("--allow-audit-fail-import", action="store_true")

    evidence_audit = subparsers.add_parser("evidence-audit", help="Audit final evidence package files and counts.")
    evidence_audit.add_argument("--final-ledger-path", default="alpha_research/ledger.final.jsonl")
    evidence_audit.add_argument("--report-path", default="alpha_research/qualified_alpha_report.md")
    evidence_audit.add_argument("--csv-path", default="alpha_research/qualified_alphas.csv")
    evidence_audit.add_argument("--evidence-path", default="alpha_research/qualified_alpha_evidence.json")
    evidence_audit.add_argument("--manifest-path", default="alpha_research/completion_manifest.json")
    evidence_audit.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    evidence_audit.add_argument("--dataset-lineage-path", default="alpha_research/dataset_lineage.json")
    evidence_audit.add_argument("--dataset-lineage-markdown-path", default="alpha_research/dataset_lineage.md")
    evidence_audit.add_argument("--provenance-path", default="alpha_research/alpha_provenance.json")
    evidence_audit.add_argument("--provenance-markdown-path", default="alpha_research/alpha_provenance.md")
    evidence_audit.add_argument("--submission-report-path", default="alpha_research/submission_report.json")
    evidence_audit.add_argument("--submission-report-markdown-path", default="alpha_research/submission_report.md")
    evidence_audit.add_argument("--target-count", type=int, default=100)
    evidence_audit.add_argument("--min-sharpe", type=float, default=1.0)
    evidence_audit.add_argument("--allow-unpassed-submission", action="store_true")

    prepare = subparsers.add_parser("prepare-qualified", help="Dry-run or apply names/tags to qualified alphas.")
    prepare.add_argument("--ledger-path", default="alpha_research/ledger.final.jsonl")
    prepare.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    prepare.add_argument("--min-sharpe", type=float, default=1.0)
    prepare.add_argument("--max-records", type=int, default=100)
    prepare.add_argument("--allow-unpassed-submission", action="store_true")
    prepare.add_argument("--name-prefix", default="WQResearch")
    prepare.add_argument("--tag-prefix", default="alpha_research")
    prepare.add_argument("--color")
    prepare.add_argument("--apply", action="store_true")

    submit = subparsers.add_parser("submit-qualified", help="Dry-run or submit qualified alphas from queue/final ledger.")
    submit.add_argument("--ledger-path", default="alpha_research/ledger.final.jsonl")
    submit.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    submit.add_argument("--submission-log-path", default="alpha_research/submission_log.jsonl")
    submit.add_argument("--min-sharpe", type=float, default=1.0)
    submit.add_argument("--max-records", type=int, default=100)
    submit.add_argument("--allow-unpassed-submission", action="store_true")
    submit.add_argument("--apply", action="store_true")
    submit.add_argument("--force-resubmit", action="store_true")

    submit_status = subparsers.add_parser("submission-status", help="Compare submission queue with submission log.")
    submit_status.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    submit_status.add_argument("--submission-log-path", default="alpha_research/submission_log.jsonl")
    submit_status.add_argument("--target-count", type=int, default=100)

    submit_report = subparsers.add_parser("submission-report", help="Export submission queue/log status report JSON.")
    submit_report.add_argument("--output-path", default="alpha_research/submission_report.json")
    submit_report.add_argument("--markdown-path", default="alpha_research/submission_report.md")
    submit_report.add_argument("--queue-path", default="alpha_research/submission_queue.json")
    submit_report.add_argument("--submission-log-path", default="alpha_research/submission_log.jsonl")
    submit_report.add_argument("--target-count", type=int, default=100)

    campaign = subparsers.add_parser("campaign", help="Run preflight, start, autopilot, and finalize.")
    campaign.add_argument("--region", default="USA")
    campaign.add_argument("--universe", default="TOP3000")
    campaign.add_argument("--delay", type=int, default=1)
    campaign.add_argument("--dataset-id", action="append", dest="dataset_ids")
    campaign.add_argument("--dataset-search", action="append", dest="dataset_search_terms")
    campaign.add_argument("--field-search", action="append", dest="field_search_terms")
    campaign.add_argument("--data-type", action="append", dest="data_types")
    campaign.add_argument("--strategy", action="append", dest="strategy_ids")
    campaign.add_argument("--target-count", type=int, default=100)
    campaign.add_argument("--min-sharpe", type=float, default=1.0)
    campaign.add_argument("--settings-profile", default="conservative", choices=["balanced", "conservative", "low_turnover", "diversified"])
    campaign.add_argument("--max-iterations", type=int, default=50)
    campaign.add_argument("--max-new-batches", type=int, default=1)
    campaign.add_argument("--max-pending-batches", type=int, default=5)
    campaign.add_argument("--pending-timeout-minutes", type=float, default=45.0)
    campaign.add_argument("--min-priority-score", type=int)
    campaign.add_argument("--max-low-priority-skips", type=int, default=20)
    campaign.add_argument("--require-seed-audit-pass", action="store_true")
    campaign.add_argument("--adapt-every", type=int, default=5)
    campaign.add_argument("--sleep-seconds", type=float, default=30.0)
    campaign.add_argument("--import-existing-pages", type=int, default=5)
    campaign.add_argument("--max-datasets", type=int, default=30)
    campaign.add_argument("--max-fields-per-dataset", type=int, default=50)
    campaign.add_argument("--datafield-page-limit", type=int, default=50)
    campaign.add_argument("--max-datafield-pages-per-dataset", type=int, default=3)
    campaign.add_argument("--max-new-batches-per-run", type=int)
    campaign.add_argument("--state-path")
    campaign.add_argument("--ledger-path", default="alpha_research/ledger.jsonl")
    campaign.add_argument("--overwrite-state", action="store_true")
    campaign.add_argument("--continue-on-preflight-failure", action="store_true")

    autopilot = subparsers.add_parser("autopilot", help="Run a bounded loop of import, step, adapt, and audit.")
    autopilot.add_argument("--max-iterations", type=int, default=20)
    autopilot.add_argument("--max-new-batches", type=int, default=1)
    autopilot.add_argument("--max-pending-batches", type=int, default=5)
    autopilot.add_argument("--pending-timeout-minutes", type=float, default=45.0)
    autopilot.add_argument("--min-priority-score", type=int)
    autopilot.add_argument("--max-low-priority-skips", type=int, default=20)
    autopilot.add_argument("--require-seed-audit-pass", action="store_true")
    autopilot.add_argument("--sleep-seconds", type=float, default=0.0)
    autopilot.add_argument("--adapt-every", type=int, default=5)
    autopilot.add_argument("--skip-import-existing", action="store_true")
    autopilot.add_argument("--import-existing-pages", type=int, default=2)
    autopilot.add_argument("--state-path")

    args = parser.parse_args()
    _authenticate_from_env_if_present()

    if args.command == "start":
        result = start_alpha_research_run(
            region=args.region,
            universe=args.universe,
            delay=args.delay,
            dataset_ids=args.dataset_ids,
            dataset_search_terms=args.dataset_search_terms,
            field_search_terms=args.field_search_terms,
            strategy_ids=args.strategy_ids,
            target_count=args.target_count,
            min_sharpe=args.min_sharpe,
            neutralization=args.neutralization,
            decay=args.decay,
            truncation=args.truncation,
            settings_profile=args.settings_profile,
            data_type=(args.data_types or ["MATRIX"])[0],
            data_types=args.data_types or ["MATRIX", "VECTOR"],
            max_datasets=args.max_datasets,
            max_fields_per_dataset=args.max_fields_per_dataset,
            datafield_page_limit=args.datafield_page_limit,
            max_datafield_pages_per_dataset=args.max_datafield_pages_per_dataset,
            max_new_batches_per_run=args.max_new_batches_per_run,
            run_submission_checks=not args.skip_submission_checks,
            submission_check_min_sharpe=args.submission_check_min_sharpe,
            ledger_path=args.ledger_path,
            state_path=args.state_path,
            overwrite=args.overwrite,
        )
    elif args.command == "step":
        result = step_alpha_research_run(
            max_new_batches=args.max_new_batches,
            poll_existing=not args.no_poll,
            max_pending_batches=args.max_pending_batches,
            pending_timeout_minutes=args.pending_timeout_minutes,
            min_priority_score=args.min_priority_score,
            max_low_priority_skips=args.max_low_priority_skips,
            require_seed_audit_pass=args.require_seed_audit_pass,
            state_path=args.state_path,
        )
    elif args.command == "status":
        result = get_alpha_research_run_status(state_path=args.state_path)
    elif args.command == "preview":
        result = preview_alpha_research_batches(
            max_batches=args.max_batches,
            state_path=args.state_path,
            output_path=args.output_path,
            include_expressions=not args.no_expressions,
        )
    elif args.command == "prime":
        result = prime_alpha_research_run(
            state_path=args.state_path,
            max_field_candidate_count=args.max_field_candidate_count,
            max_discovery_rounds=args.max_discovery_rounds,
            refresh_operator_cache=args.refresh_operator_cache,
        )
    elif args.command == "candidate-report":
        result = export_alpha_candidate_report(
            output_path=args.output_path,
            state_path=args.state_path,
            preview_batches=args.preview_batches,
            min_priority_score=args.min_priority_score,
        )
    elif args.command == "progress":
        result = export_alpha_research_progress_report(
            output_path=args.output_path,
            state_path=args.state_path,
            ledger_path=args.ledger_path,
            max_preview_batches=args.max_preview_batches,
        )
    elif args.command == "control":
        result = control_alpha_research_run(
            action=args.action,
            state_path=args.state_path,
            reason=args.reason,
        )
    elif args.command == "preflight":
        result = preflight_alpha_research_run(
            region=args.region,
            universe=args.universe,
            delay=args.delay,
            dataset_ids=args.dataset_ids,
            dataset_search_terms=args.dataset_search_terms,
            field_search_terms=args.field_search_terms,
            data_types=args.data_types or ["MATRIX", "VECTOR"],
            strategy_ids=args.strategy_ids,
            max_dataset_checks=args.max_dataset_checks,
            field_limit=args.field_limit,
        )
    elif args.command == "plan":
        result = export_alpha_strategy_plan(
            output_path=args.output_path,
            region=args.region,
            universe=args.universe,
            delay=args.delay,
            data_types=args.data_types or ["MATRIX", "VECTOR"],
            dataset_search_terms=args.dataset_search_terms,
            target_count=args.target_count,
            min_sharpe=args.min_sharpe,
            settings_profile=args.settings_profile,
        )
    elif args.command == "audit":
        result = audit_alpha_research_completion(
            min_sharpe=args.min_sharpe,
            target_count=args.target_count,
            require_submission_pass=not args.allow_unpassed_submission,
            require_unique_expression=not args.allow_duplicate_expression,
            ledger_path=args.ledger_path,
            max_examples=args.max_examples,
        )
    elif args.command == "gate-diagnose":
        result = analyze_submission_gate_failures(
            min_sharpe=args.min_sharpe,
            ledger_path=args.ledger_path,
            min_records=args.min_records,
            max_examples=args.max_examples,
        )
    else:
        if args.command == "report":
            result = export_alpha_research_report(
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
            )
        elif args.command == "evidence":
            result = export_alpha_evidence_bundle(
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
            )
        elif args.command == "manifest":
            result = export_alpha_completion_manifest(
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
                max_blocker_examples=args.max_blocker_examples,
            )
        elif args.command == "queue":
            result = export_alpha_submission_queue(
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
                max_per_dataset=args.max_per_dataset,
                max_per_template=args.max_per_template,
            )
        elif args.command == "csv":
            result = export_qualified_alpha_csv(
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
            )
        elif args.command == "coverage":
            result = audit_dataset_coverage(
                min_sharpe=args.min_sharpe,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                ledger_path=args.ledger_path,
                min_alpha_per_dataset=args.min_alpha_per_dataset,
            )
        elif args.command == "dataset-lineage":
            result = export_alpha_dataset_lineage_report(
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                ledger_path=args.ledger_path,
                catalog_path=args.catalog_path,
                min_sharpe=args.min_sharpe,
                require_submission_pass=not args.allow_unpassed_submission,
                target_count=args.target_count,
            )
        elif args.command == "provenance-report":
            result = export_alpha_provenance_report(
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                ledger_path=args.ledger_path,
                target_count=args.target_count,
                min_sharpe=args.min_sharpe,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                require_field_id=args.require_field_id,
                require_batch_id=args.require_batch_id,
                require_multisimulation_id=args.require_multisimulation_id,
            )
        elif args.command == "compact":
            result = compact_alpha_research_ledger(
                ledger_path=args.ledger_path,
                output_path=args.output_path,
            )
        elif args.command == "diagnose":
            result = diagnose_alpha_research_ledger(
                min_sharpe=args.min_sharpe,
                ledger_path=args.ledger_path,
                target_count=args.target_count,
            )
        elif args.command == "adapt":
            result = adapt_alpha_research_run(
                state_path=args.state_path,
                reset_candidates=not args.keep_candidates,
            )
        elif args.command == "autopilot":
            result = run_alpha_research_autopilot(
                max_iterations=args.max_iterations,
                max_new_batches=args.max_new_batches,
                max_pending_batches=args.max_pending_batches,
                pending_timeout_minutes=args.pending_timeout_minutes,
                min_priority_score=args.min_priority_score,
                max_low_priority_skips=args.max_low_priority_skips,
                require_seed_audit_pass=args.require_seed_audit_pass,
                sleep_seconds=args.sleep_seconds,
                adapt_every=args.adapt_every,
                import_existing_first=not args.skip_import_existing,
                import_existing_pages=args.import_existing_pages,
                state_path=args.state_path,
            )
        elif args.command == "backfill-checks":
            result = backfill_submission_checks_from_ledger(
                ledger_path=args.ledger_path,
                output_path=args.output_path,
                min_sharpe=args.min_sharpe,
                max_records=args.max_records,
                require_missing_only=not args.force,
            )
        elif args.command == "backfill-datasets":
            result = backfill_datasets_from_field_catalog(
                ledger_path=args.ledger_path,
                catalog_path=args.catalog_path,
                output_path=args.output_path,
            )
        elif args.command == "finalize":
            result = finalize_alpha_research_results(
                ledger_path=args.ledger_path,
                checked_path=args.checked_path,
                final_ledger_path=args.final_ledger_path,
                report_path=args.report_path,
                csv_path=args.csv_path,
                evidence_path=args.evidence_path,
                manifest_path=args.manifest_path,
                queue_path=args.queue_path,
                dataset_lineage_path=args.dataset_lineage_path,
                dataset_lineage_markdown_path=args.dataset_lineage_markdown_path,
                provenance_path=args.provenance_path,
                provenance_markdown_path=args.provenance_markdown_path,
                submission_report_path=args.submission_report_path,
                submission_report_markdown_path=args.submission_report_markdown_path,
                submission_log_path=args.submission_log_path,
                completion_marker_path=args.completion_marker_path,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                max_backfill_records=args.max_backfill_records,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
                skip_backfill=args.skip_backfill,
            )
        elif args.command == "completion-status":
            result = check_alpha_research_completion_status(
                completion_marker_path=args.completion_marker_path,
                final_ledger_path=args.final_ledger_path,
                manifest_path=args.manifest_path,
                queue_path=args.queue_path,
                dataset_lineage_path=args.dataset_lineage_path,
                provenance_path=args.provenance_path,
                submission_log_path=args.submission_log_path,
                require_submitted=args.require_submitted,
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
            )
        elif args.command == "next-plan":
            from brain_mcp.research import export_alpha_next_batch_plan

            result = export_alpha_next_batch_plan(
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                ledger_path=args.ledger_path,
                field_catalog_path=args.field_catalog_path,
                operators_path=args.operators_path,
                exclude_unsupported_operators=args.exclude_unsupported_operators,
                target_count=args.target_count,
                min_sharpe=args.min_sharpe,
                max_datasets=args.max_datasets,
                max_templates=args.max_templates,
                max_fields=args.max_fields,
            )
        elif args.command == "next-batches":
            from brain_mcp.research import export_alpha_next_batches

            result = export_alpha_next_batches(
                plan_path=args.plan_path,
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                max_batches=args.max_batches,
                max_variants=args.max_variants,
            )
        elif args.command == "next-batches-audit":
            from brain_mcp.research import audit_alpha_next_batches

            result = audit_alpha_next_batches(
                batch_path=args.batch_path,
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                operators_path=args.operators_path,
                expected_variants=args.expected_variants,
                require_operator_catalog=args.require_operator_catalog,
            )
        elif args.command == "import-next-batches":
            result = import_alpha_next_batches_to_run_state(
                batch_path=args.batch_path,
                audit_path=args.audit_path,
                require_audit_pass=args.require_audit_pass,
                state_path=args.state_path,
                append=not args.replace,
                reset_cursor=not args.keep_cursor,
                max_batches=args.max_batches,
            )
        elif args.command == "prepare-seed-batches":
            result = prepare_alpha_seed_batches(
                state_path=args.state_path,
                ledger_path=args.ledger_path,
                field_catalog_path=args.field_catalog_path,
                operators_path=args.operators_path,
                plan_output_path=args.plan_path,
                plan_markdown_path=args.plan_markdown_path,
                batch_output_path=args.batch_path,
                batch_markdown_path=args.batch_markdown_path,
                audit_output_path=args.audit_path,
                audit_markdown_path=args.audit_markdown_path,
                target_count=args.target_count,
                min_sharpe=args.min_sharpe,
                max_datasets=args.max_datasets,
                max_templates=args.max_templates,
                max_fields=args.max_fields,
                max_batches=args.max_batches,
                max_variants=args.max_variants,
                exclude_unsupported_operators=not args.allow_unsupported_operators,
                require_operator_catalog=not args.allow_missing_operator_catalog,
                import_to_state=not args.skip_import,
                replace_seed_queue=not args.append,
                reset_cursor=not args.keep_cursor,
                require_audit_pass=not args.allow_audit_fail_import,
            )
        elif args.command == "evidence-audit":
            result = audit_alpha_evidence_package(
                final_ledger_path=args.final_ledger_path,
                report_path=args.report_path,
                csv_path=args.csv_path,
                evidence_path=args.evidence_path,
                manifest_path=args.manifest_path,
                queue_path=args.queue_path,
                dataset_lineage_path=args.dataset_lineage_path,
                dataset_lineage_markdown_path=args.dataset_lineage_markdown_path,
                provenance_path=args.provenance_path,
                provenance_markdown_path=args.provenance_markdown_path,
                submission_report_path=args.submission_report_path,
                submission_report_markdown_path=args.submission_report_markdown_path,
                target_count=args.target_count,
                min_sharpe=args.min_sharpe,
                require_submission_pass=not args.allow_unpassed_submission,
            )
        elif args.command == "campaign":
            result = run_alpha_research_campaign(
                region=args.region,
                universe=args.universe,
                delay=args.delay,
                dataset_ids=args.dataset_ids,
                dataset_search_terms=args.dataset_search_terms,
                field_search_terms=args.field_search_terms,
                data_types=args.data_types or ["MATRIX", "VECTOR"],
                strategy_ids=args.strategy_ids,
                target_count=args.target_count,
                min_sharpe=args.min_sharpe,
                settings_profile=args.settings_profile,
                max_iterations=args.max_iterations,
                max_new_batches=args.max_new_batches,
                max_pending_batches=args.max_pending_batches,
                pending_timeout_minutes=args.pending_timeout_minutes,
                min_priority_score=args.min_priority_score,
                max_low_priority_skips=args.max_low_priority_skips,
                require_seed_audit_pass=args.require_seed_audit_pass,
                adapt_every=args.adapt_every,
                sleep_seconds=args.sleep_seconds,
                import_existing_pages=args.import_existing_pages,
                max_datasets=args.max_datasets,
                max_fields_per_dataset=args.max_fields_per_dataset,
                datafield_page_limit=args.datafield_page_limit,
                max_datafield_pages_per_dataset=args.max_datafield_pages_per_dataset,
                max_new_batches_per_run=args.max_new_batches_per_run,
                state_path=args.state_path,
                ledger_path=args.ledger_path,
                overwrite_state=args.overwrite_state,
                continue_on_preflight_failure=args.continue_on_preflight_failure,
            )
        elif args.command == "prepare-qualified":
            result = prepare_qualified_alphas_from_ledger(
                ledger_path=args.ledger_path,
                queue_path=args.queue_path,
                min_sharpe=args.min_sharpe,
                max_records=args.max_records,
                require_submission_pass=not args.allow_unpassed_submission,
                name_prefix=args.name_prefix,
                tag_prefix=args.tag_prefix,
                color=args.color,
                apply_changes=args.apply,
            )
        elif args.command == "submit-qualified":
            result = submit_qualified_alphas_from_ledger(
                ledger_path=args.ledger_path,
                queue_path=args.queue_path,
                submission_log_path=args.submission_log_path,
                min_sharpe=args.min_sharpe,
                max_records=args.max_records,
                require_submission_pass=not args.allow_unpassed_submission,
                apply_submit=args.apply,
                force_resubmit=args.force_resubmit,
            )
        elif args.command == "submission-status":
            result = check_alpha_submission_queue_status(
                queue_path=args.queue_path,
                submission_log_path=args.submission_log_path,
                target_count=args.target_count,
            )
        elif args.command == "submission-report":
            result = export_alpha_submission_report(
                output_path=args.output_path,
                markdown_path=args.markdown_path,
                queue_path=args.queue_path,
                submission_log_path=args.submission_log_path,
                target_count=args.target_count,
            )
        elif args.command == "import-multisim":
            result = import_existing_multisimulations(
                simulation_ids=args.simulation_ids,
                dataset_id=args.dataset_id,
                source_template=args.source_template,
                ledger_path=args.ledger_path,
                run_submission_checks=not args.skip_submission_checks,
                submission_check_min_sharpe=args.submission_check_min_sharpe,
            )
        else:
            hidden = None
            if args.hidden == "true":
                hidden = True
            elif args.hidden == "false":
                hidden = False
            result = import_existing_user_alphas(
                stage=args.stage,
                page_limit=args.page_limit,
                max_pages=args.max_pages,
                order=args.order,
                hidden=hidden,
                min_sharpe_for_submission_check=args.min_sharpe_for_submission_check,
                run_submission_checks=not args.skip_submission_checks,
                ledger_path=args.ledger_path,
            )

    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    return 0 if not isinstance(result, dict) or not result.get("error") else 1


def _authenticate_from_env_if_present() -> None:
    email = os.environ.get("BRAIN_EMAIL")
    password = os.environ.get("BRAIN_PASSWORD")
    if email and password:
        brain_client.authenticate(email, password)


if __name__ == "__main__":
    raise SystemExit(main())
