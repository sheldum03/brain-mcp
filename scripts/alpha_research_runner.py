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
    backfill_datasets_from_field_catalog,
    backfill_submission_checks_from_ledger,
    check_alpha_research_completion_status,
    finalize_alpha_research_results,
    get_alpha_research_run_status,
    import_existing_multisimulations,
    import_existing_user_alphas,
    prepare_qualified_alphas_from_ledger,
    preflight_alpha_research_run,
    run_alpha_research_campaign,
    run_alpha_research_autopilot,
    start_alpha_research_run,
    step_alpha_research_run,
    submit_qualified_alphas_from_ledger,
)
from brain_mcp.research import (
    audit_alpha_research_completion,
    audit_dataset_coverage,
    compact_alpha_research_ledger,
    diagnose_alpha_research_ledger,
    export_alpha_evidence_bundle,
    export_alpha_strategy_plan,
    export_alpha_research_report,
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
    step.add_argument("--no-poll", action="store_true")
    step.add_argument("--state-path")

    status = subparsers.add_parser("status", help="Print compact run status.")
    status.add_argument("--state-path")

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
    completion_status.add_argument("--min-sharpe", type=float, default=1.0)
    completion_status.add_argument("--target-count", type=int, default=100)
    completion_status.add_argument("--allow-unpassed-submission", action="store_true")
    completion_status.add_argument("--allow-duplicate-expression", action="store_true")

    prepare = subparsers.add_parser("prepare-qualified", help="Dry-run or apply names/tags to qualified alphas.")
    prepare.add_argument("--ledger-path", default="alpha_research/ledger.final.jsonl")
    prepare.add_argument("--min-sharpe", type=float, default=1.0)
    prepare.add_argument("--max-records", type=int, default=100)
    prepare.add_argument("--allow-unpassed-submission", action="store_true")
    prepare.add_argument("--name-prefix", default="WQResearch")
    prepare.add_argument("--tag-prefix", default="alpha_research")
    prepare.add_argument("--color")
    prepare.add_argument("--apply", action="store_true")

    submit = subparsers.add_parser("submit-qualified", help="Dry-run or submit qualified alphas from final ledger.")
    submit.add_argument("--ledger-path", default="alpha_research/ledger.final.jsonl")
    submit.add_argument("--min-sharpe", type=float, default=1.0)
    submit.add_argument("--max-records", type=int, default=100)
    submit.add_argument("--allow-unpassed-submission", action="store_true")
    submit.add_argument("--apply", action="store_true")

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
            state_path=args.state_path,
        )
    elif args.command == "status":
        result = get_alpha_research_run_status(state_path=args.state_path)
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
                min_sharpe=args.min_sharpe,
                target_count=args.target_count,
                require_submission_pass=not args.allow_unpassed_submission,
                require_unique_expression=not args.allow_duplicate_expression,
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
                min_sharpe=args.min_sharpe,
                max_records=args.max_records,
                require_submission_pass=not args.allow_unpassed_submission,
                apply_submit=args.apply,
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
