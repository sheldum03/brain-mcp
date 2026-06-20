from typing import Any, Dict, List, Optional

from app import mcp
from brain_mcp.research import (
    analyze_submission_gate_failures as analyze_gate_failures_impl,
    audit_alpha_research_completion as audit_completion_impl,
    audit_dataset_coverage as audit_dataset_coverage_impl,
    build_alpha_variants as build_variants_impl,
    compact_alpha_research_ledger as compact_ledger_impl,
    diagnose_alpha_research_ledger as diagnose_ledger_impl,
    evaluate_submission_gate,
    export_alpha_completion_manifest as export_manifest_impl,
    export_alpha_dataset_lineage_report as export_dataset_lineage_impl,
    export_alpha_evidence_bundle as export_evidence_impl,
    export_alpha_provenance_report as export_provenance_impl,
    export_alpha_submission_queue as export_queue_impl,
    export_alpha_strategy_plan as export_strategy_plan_impl,
    export_alpha_research_report as export_report_impl,
    export_qualified_alpha_csv as export_csv_impl,
    propose_research_strategies,
    record_alpha_candidate as record_candidate_impl,
    record_multisimulation_results as record_multisim_impl,
    summarize_alpha_ledger as summarize_ledger_impl,
)
from brain_mcp.research_runner import (
    adapt_alpha_research_run as adapt_run_impl,
    audit_alpha_evidence_package as audit_evidence_package_impl,
    backfill_datasets_from_field_catalog as backfill_datasets_impl,
    backfill_submission_checks_from_ledger as backfill_checks_impl,
    check_alpha_research_completion_status as completion_status_impl,
    check_alpha_submission_queue_status as submission_queue_status_impl,
    control_alpha_research_run as control_run_impl,
    export_alpha_candidate_report as candidate_report_impl,
    export_alpha_submission_report as submission_report_impl,
    export_alpha_research_progress_report as export_progress_report_impl,
    finalize_alpha_research_results as finalize_results_impl,
    get_alpha_research_run_status as get_run_status_impl,
    import_alpha_next_batches_to_run_state as import_next_batches_impl,
    import_existing_multisimulations as import_multisim_impl,
    import_existing_user_alphas as import_existing_impl,
    prepare_alpha_seed_batches as prepare_seed_batches_impl,
    prepare_qualified_alphas_from_ledger as prepare_qualified_impl,
    prime_alpha_research_run as prime_run_impl,
    preview_alpha_research_batches as preview_batches_impl,
    preflight_alpha_research_run as preflight_impl,
    run_alpha_research_campaign as campaign_impl,
    run_alpha_research_autopilot as autopilot_impl,
    start_alpha_research_run as start_run_impl,
    step_alpha_research_run as step_run_impl,
    submit_qualified_alphas_from_ledger as submit_qualified_impl,
)
from error_handler import handle_tool_error


@mcp.tool()
def propose_alpha_research_strategies(
    dataset_id: str = "",
    field_ids: Optional[List[str]] = None,
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
) -> Dict[str, Any]:
    """Propose reusable alpha research templates for one dataset/field set."""
    try:
        return propose_research_strategies(
            dataset_id=dataset_id,
            field_ids=field_ids,
            region=region,
            universe=universe,
            delay=delay,
        )
    except Exception as e:
        return handle_tool_error(e, context="propose_alpha_research_strategies")


@mcp.tool()
def export_alpha_strategy_plan(
    output_path: str = "alpha_research/alpha_strategy_plan.md",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    data_types: Optional[List[str]] = None,
    dataset_search_terms: Optional[List[str]] = None,
    target_count: int = 100,
    min_sharpe: float = 1.0,
    settings_profile: str = "conservative",
) -> Dict[str, Any]:
    """Export a Markdown alpha research strategy plan."""
    try:
        return export_strategy_plan_impl(
            output_path=output_path,
            region=region,
            universe=universe,
            delay=delay,
            data_types=data_types,
            dataset_search_terms=dataset_search_terms,
            target_count=target_count,
            min_sharpe=min_sharpe,
            settings_profile=settings_profile,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_strategy_plan")


@mcp.tool()
def build_alpha_variants(
    field_id: str,
    strategy_id: str = "field_momentum",
    dataset_id: str = "",
    field_type: str = "MATRIX",
    max_variants: int = 8,
) -> Dict[str, Any]:
    """Build up to 8 FASTEXPR variants for create_multiSim."""
    try:
        return build_variants_impl(
            field_id=field_id,
            strategy_id=strategy_id,
            dataset_id=dataset_id,
            field_type=field_type,
            max_variants=max_variants,
        )
    except Exception as e:
        return handle_tool_error(e, context="build_alpha_variants")


@mcp.tool()
def record_alpha_candidate(
    alpha_id: str = "",
    expression: str = "",
    dataset_id: str = "",
    details: Optional[Dict[str, Any]] = None,
    settings: Optional[Dict[str, Any]] = None,
    source_template: str = "",
    submission_check: Optional[Dict[str, Any]] = None,
    ledger_path: Optional[str] = None,
    include_raw: bool = False,
) -> Dict[str, Any]:
    """Record one alpha candidate and its dataset in the research ledger."""
    try:
        return record_candidate_impl(
            alpha_id=alpha_id,
            expression=expression,
            dataset_id=dataset_id,
            details=details,
            settings=settings,
            source_template=source_template,
            submission_check=submission_check,
            ledger_path=ledger_path,
            include_raw=include_raw,
        )
    except Exception as e:
        return handle_tool_error(e, context="record_alpha_candidate")


@mcp.tool()
def record_multisimulation_results(
    multisimulation_result: Dict[str, Any],
    dataset_id: str = "",
    expressions: Optional[List[str]] = None,
    settings: Optional[Dict[str, Any]] = None,
    source_template: str = "",
    submission_checks_by_alpha_id: Optional[Dict[str, Any]] = None,
    ledger_path: Optional[str] = None,
    include_raw: bool = False,
) -> Dict[str, Any]:
    """Record all successful alpha candidates from a get_multisimulation_result payload."""
    try:
        return record_multisim_impl(
            multisimulation_result=multisimulation_result,
            dataset_id=dataset_id,
            expressions=expressions,
            settings=settings,
            source_template=source_template,
            submission_checks_by_alpha_id=submission_checks_by_alpha_id,
            ledger_path=ledger_path,
            include_raw=include_raw,
        )
    except Exception as e:
        return handle_tool_error(e, context="record_multisimulation_results")


@mcp.tool()
def summarize_alpha_research_ledger(
    min_sharpe: float = 1.0,
    target_count: int = 100,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Summarize progress toward finding target_count alphas above min_sharpe."""
    try:
        return summarize_ledger_impl(
            min_sharpe=min_sharpe,
            target_count=target_count,
            ledger_path=ledger_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="summarize_alpha_research_ledger")


@mcp.tool()
def audit_alpha_research_completion(
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    max_examples: int = 20,
) -> Dict[str, Any]:
    """Audit whether the ledger proves the 100-alpha research objective is complete."""
    try:
        return audit_completion_impl(
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
            max_examples=max_examples,
        )
    except Exception as e:
        return handle_tool_error(e, context="audit_alpha_research_completion")


@mcp.tool()
def export_alpha_research_report(
    output_path: str = "alpha_research/qualified_alpha_report.md",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a Markdown report of qualified alphas and dataset coverage."""
    try:
        return export_report_impl(
            output_path=output_path,
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_research_report")


@mcp.tool()
def export_qualified_alpha_csv(
    output_path: str = "alpha_research/qualified_alphas.csv",
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export qualified alpha records to CSV."""
    try:
        return export_csv_impl(
            output_path=output_path,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_qualified_alpha_csv")


@mcp.tool()
def export_alpha_evidence_bundle(
    output_path: str = "alpha_research/qualified_alpha_evidence.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export machine-readable evidence for qualified alphas."""
    try:
        return export_evidence_impl(
            output_path=output_path,
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_evidence_bundle")


@mcp.tool()
def export_alpha_completion_manifest(
    output_path: str = "alpha_research/completion_manifest.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    max_blocker_examples: int = 50,
) -> Dict[str, Any]:
    """Export completion evidence and blockers for the 100-alpha objective."""
    try:
        return export_manifest_impl(
            output_path=output_path,
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
            max_blocker_examples=max_blocker_examples,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_completion_manifest")


@mcp.tool()
def export_alpha_submission_queue(
    output_path: str = "alpha_research/submission_queue.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    max_per_dataset: int = 25,
    max_per_template: int = 40,
) -> Dict[str, Any]:
    """Export the fixed queue of qualified alphas intended for submission."""
    try:
        return export_queue_impl(
            output_path=output_path,
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
            max_per_dataset=max_per_dataset,
            max_per_template=max_per_template,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_submission_queue")


@mcp.tool()
def audit_alpha_dataset_coverage(
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    min_alpha_per_dataset: int = 1,
) -> Dict[str, Any]:
    """Audit dataset coverage for qualified alphas."""
    try:
        return audit_dataset_coverage_impl(
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            ledger_path=ledger_path,
            min_alpha_per_dataset=min_alpha_per_dataset,
        )
    except Exception as e:
        return handle_tool_error(e, context="audit_alpha_dataset_coverage")


@mcp.tool()
def export_alpha_dataset_lineage_report(
    output_path: str = "alpha_research/dataset_lineage.json",
    markdown_path: Optional[str] = "alpha_research/dataset_lineage.md",
    ledger_path: Optional[str] = None,
    catalog_path: str = "alpha_research/field_catalog.jsonl",
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    target_count: int = 100,
) -> Dict[str, Any]:
    """Export dataset evidence and inference status for qualified alpha records."""
    try:
        return export_dataset_lineage_impl(
            output_path=output_path,
            markdown_path=markdown_path,
            ledger_path=ledger_path,
            catalog_path=catalog_path,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            target_count=target_count,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_dataset_lineage_report")


@mcp.tool()
def diagnose_alpha_research_ledger(
    min_sharpe: float = 1.0,
    ledger_path: Optional[str] = None,
    target_count: int = 100,
) -> Dict[str, Any]:
    """Diagnose ledger bottlenecks and recommend next research actions."""
    try:
        return diagnose_ledger_impl(
            min_sharpe=min_sharpe,
            ledger_path=ledger_path,
            target_count=target_count,
        )
    except Exception as e:
        return handle_tool_error(e, context="diagnose_alpha_research_ledger")


@mcp.tool()
def compact_alpha_research_ledger(
    ledger_path: Optional[str] = None,
    output_path: str = "alpha_research/ledger.compacted.jsonl",
) -> Dict[str, Any]:
    """Write a de-duplicated research ledger copy, keeping strongest records."""
    try:
        return compact_ledger_impl(
            ledger_path=ledger_path,
            output_path=output_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="compact_alpha_research_ledger")


@mcp.tool()
def evaluate_alpha_submission_gate(
    details: Dict[str, Any],
    min_sharpe: float = 1.58,
    min_fitness: float = 1.0,
    min_turnover: float = 0.01,
    max_turnover: float = 0.70,
    max_correlation: float = 0.70,
) -> Dict[str, Any]:
    """Evaluate known submission gates from an alpha details payload."""
    try:
        return evaluate_submission_gate(
            details=details,
            min_sharpe=min_sharpe,
            min_fitness=min_fitness,
            min_turnover=min_turnover,
            max_turnover=max_turnover,
            max_correlation=max_correlation,
        )
    except Exception as e:
        return handle_tool_error(e, context="evaluate_alpha_submission_gate")


@mcp.tool()
def analyze_submission_gate_failures(
    min_sharpe: float = 1.0,
    ledger_path: Optional[str] = None,
    min_records: int = 3,
    max_examples: int = 20,
) -> Dict[str, Any]:
    """Analyze submission-gate failure risk by dataset, template, profile, and field type."""
    try:
        return analyze_gate_failures_impl(
            min_sharpe=min_sharpe,
            ledger_path=ledger_path,
            min_records=min_records,
            max_examples=max_examples,
        )
    except Exception as e:
        return handle_tool_error(e, context="analyze_submission_gate_failures")


@mcp.tool()
def start_alpha_research_run(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    dataset_ids: Optional[List[str]] = None,
    dataset_search_terms: Optional[List[str]] = None,
    field_search_terms: Optional[List[str]] = None,
    strategy_ids: Optional[List[str]] = None,
    target_count: int = 100,
    min_sharpe: float = 1.0,
    neutralization: str = "INDUSTRY",
    decay: float = 2.0,
    truncation: float = 0.01,
    settings_profile: str = "balanced",
    data_type: str = "MATRIX",
    data_types: Optional[List[str]] = None,
    max_datasets: int = 30,
    max_fields_per_dataset: int = 50,
    datafield_page_limit: int = 50,
    max_datafield_pages_per_dataset: int = 3,
    max_new_batches_per_run: Optional[int] = None,
    run_submission_checks: bool = True,
    submission_check_min_sharpe: Optional[float] = None,
    ledger_path: Optional[str] = None,
    state_path: Optional[str] = None,
    overwrite: bool = False,
) -> Dict[str, Any]:
    """Start a resumable campaign to find and record Sharpe-qualified alphas."""
    try:
        return start_run_impl(
            instrument_type=instrument_type,
            region=region,
            universe=universe,
            delay=delay,
            dataset_ids=dataset_ids,
            dataset_search_terms=dataset_search_terms,
            field_search_terms=field_search_terms,
            strategy_ids=strategy_ids,
            target_count=target_count,
            min_sharpe=min_sharpe,
            neutralization=neutralization,
            decay=decay,
            truncation=truncation,
            settings_profile=settings_profile,
            data_type=data_type,
            data_types=data_types,
            max_datasets=max_datasets,
            max_fields_per_dataset=max_fields_per_dataset,
            datafield_page_limit=datafield_page_limit,
            max_datafield_pages_per_dataset=max_datafield_pages_per_dataset,
            max_new_batches_per_run=max_new_batches_per_run,
            run_submission_checks=run_submission_checks,
            submission_check_min_sharpe=submission_check_min_sharpe,
            ledger_path=ledger_path,
            state_path=state_path,
            overwrite=overwrite,
        )
    except Exception as e:
        return handle_tool_error(e, context="start_alpha_research_run")


@mcp.tool()
def preflight_alpha_research_run(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    dataset_ids: Optional[List[str]] = None,
    dataset_search_terms: Optional[List[str]] = None,
    field_search_terms: Optional[List[str]] = None,
    data_types: Optional[List[str]] = None,
    strategy_ids: Optional[List[str]] = None,
    max_dataset_checks: int = 5,
    field_limit: int = 20,
) -> Dict[str, Any]:
    """Check whether the requested alpha research configuration is runnable."""
    try:
        return preflight_impl(
            instrument_type=instrument_type,
            region=region,
            universe=universe,
            delay=delay,
            dataset_ids=dataset_ids,
            dataset_search_terms=dataset_search_terms,
            field_search_terms=field_search_terms,
            data_types=data_types,
            strategy_ids=strategy_ids,
            max_dataset_checks=max_dataset_checks,
            field_limit=field_limit,
        )
    except Exception as e:
        return handle_tool_error(e, context="preflight_alpha_research_run")


@mcp.tool()
def step_alpha_research_run(
    max_new_batches: int = 1,
    poll_existing: bool = True,
    max_pending_batches: int = 5,
    pending_timeout_minutes: float = 45.0,
    min_priority_score: Optional[int] = None,
    max_low_priority_skips: int = 20,
    require_seed_audit_pass: bool = False,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Advance the campaign by polling pending simulations and submitting new batches."""
    try:
        return step_run_impl(
            max_new_batches=max_new_batches,
            poll_existing=poll_existing,
            max_pending_batches=max_pending_batches,
            pending_timeout_minutes=pending_timeout_minutes,
            min_priority_score=min_priority_score,
            max_low_priority_skips=max_low_priority_skips,
            require_seed_audit_pass=require_seed_audit_pass,
            state_path=state_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="step_alpha_research_run")


@mcp.tool()
def get_alpha_research_run_status(state_path: Optional[str] = None) -> Dict[str, Any]:
    """Return current resumable alpha research run status."""
    try:
        return get_run_status_impl(state_path=state_path)
    except Exception as e:
        return handle_tool_error(e, context="get_alpha_research_run_status")


@mcp.tool()
def preview_alpha_research_batches(
    max_batches: int = 10,
    state_path: Optional[str] = None,
    output_path: Optional[str] = None,
    include_expressions: bool = True,
) -> Dict[str, Any]:
    """Preview upcoming research batches from local state without API calls."""
    try:
        return preview_batches_impl(
            max_batches=max_batches,
            state_path=state_path,
            output_path=output_path,
            include_expressions=include_expressions,
        )
    except Exception as e:
        return handle_tool_error(e, context="preview_alpha_research_batches")


@mcp.tool()
def prime_alpha_research_run(
    state_path: Optional[str] = None,
    max_field_candidate_count: int = 200,
    max_discovery_rounds: int = 20,
    refresh_operator_cache: bool = False,
) -> Dict[str, Any]:
    """Populate local run state with operators, datasets, and fields without submitting simulations."""
    try:
        return prime_run_impl(
            state_path=state_path,
            max_field_candidate_count=max_field_candidate_count,
            max_discovery_rounds=max_discovery_rounds,
            refresh_operator_cache=refresh_operator_cache,
        )
    except Exception as e:
        return handle_tool_error(e, context="prime_alpha_research_run")


@mcp.tool()
def export_alpha_candidate_report(
    output_path: str = "alpha_research/candidate_report.json",
    state_path: Optional[str] = None,
    preview_batches: int = 100,
    min_priority_score: int = 50,
) -> Dict[str, Any]:
    """Export a local candidate-pool report from run state and preview scoring."""
    try:
        return candidate_report_impl(
            output_path=output_path,
            state_path=state_path,
            preview_batches=preview_batches,
            min_priority_score=min_priority_score,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_candidate_report")


@mcp.tool()
def export_alpha_research_progress_report(
    output_path: str = "alpha_research/progress_report.json",
    state_path: Optional[str] = None,
    ledger_path: Optional[str] = None,
    max_preview_batches: int = 5,
) -> Dict[str, Any]:
    """Export a local progress report with blockers and recommended next commands."""
    try:
        return export_progress_report_impl(
            output_path=output_path,
            state_path=state_path,
            ledger_path=ledger_path,
            max_preview_batches=max_preview_batches,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_research_progress_report")


@mcp.tool()
def control_alpha_research_run(
    action: str,
    state_path: Optional[str] = None,
    reason: str = "",
) -> Dict[str, Any]:
    """Pause, resume, stop, or reactivate a resumable alpha research run."""
    try:
        return control_run_impl(
            action=action,
            state_path=state_path,
            reason=reason,
        )
    except Exception as e:
        return handle_tool_error(e, context="control_alpha_research_run")


@mcp.tool()
def adapt_alpha_research_run(
    state_path: Optional[str] = None,
    reset_candidates: bool = True,
) -> Dict[str, Any]:
    """Apply ledger diagnostics to the next alpha research run step."""
    try:
        return adapt_run_impl(
            state_path=state_path,
            reset_candidates=reset_candidates,
        )
    except Exception as e:
        return handle_tool_error(e, context="adapt_alpha_research_run")


@mcp.tool()
def import_existing_user_alphas(
    stage: str = "IS",
    page_limit: int = 100,
    max_pages: int = 5,
    order: Optional[str] = "-dateCreated",
    hidden: Optional[bool] = None,
    min_sharpe_for_submission_check: float = 1.0,
    run_submission_checks: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Import existing account alphas into the research ledger."""
    try:
        return import_existing_impl(
            stage=stage,
            page_limit=page_limit,
            max_pages=max_pages,
            order=order,
            hidden=hidden,
            min_sharpe_for_submission_check=min_sharpe_for_submission_check,
            run_submission_checks=run_submission_checks,
            ledger_path=ledger_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="import_existing_user_alphas")


@mcp.tool()
def import_existing_multisimulations(
    simulation_ids: List[str],
    dataset_id: str = "",
    source_template: str = "external_multisimulation",
    ledger_path: str = "alpha_research/ledger.jsonl",
    run_submission_checks: bool = True,
    submission_check_min_sharpe: float = 1.0,
) -> Dict[str, Any]:
    """Import completed results from existing multisimulation ids/locations into the ledger."""
    try:
        return import_multisim_impl(
            simulation_ids=simulation_ids,
            dataset_id=dataset_id,
            source_template=source_template,
            ledger_path=ledger_path,
            run_submission_checks=run_submission_checks,
            submission_check_min_sharpe=submission_check_min_sharpe,
        )
    except Exception as e:
        return handle_tool_error(e, context="import_existing_multisimulations")


@mcp.tool()
def backfill_submission_checks_from_ledger(
    ledger_path: str = "alpha_research/ledger.jsonl",
    output_path: str = "alpha_research/ledger.checked.jsonl",
    min_sharpe: float = 1.0,
    max_records: int = 200,
    require_missing_only: bool = True,
) -> Dict[str, Any]:
    """Fetch submission checks for Sharpe-qualified ledger records."""
    try:
        return backfill_checks_impl(
            ledger_path=ledger_path,
            output_path=output_path,
            min_sharpe=min_sharpe,
            max_records=max_records,
            require_missing_only=require_missing_only,
        )
    except Exception as e:
        return handle_tool_error(e, context="backfill_submission_checks_from_ledger")


@mcp.tool()
def backfill_datasets_from_field_catalog(
    ledger_path: str = "alpha_research/ledger.jsonl",
    catalog_path: str = "alpha_research/field_catalog.jsonl",
    output_path: str = "alpha_research/ledger.datasets.jsonl",
) -> Dict[str, Any]:
    """Fill missing ledger dataset evidence by matching expressions to the local field catalog."""
    try:
        return backfill_datasets_impl(
            ledger_path=ledger_path,
            catalog_path=catalog_path,
            output_path=output_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="backfill_datasets_from_field_catalog")


@mcp.tool()
def finalize_alpha_research_results(
    ledger_path: str = "alpha_research/ledger.jsonl",
    checked_path: str = "alpha_research/ledger.checked.jsonl",
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    report_path: str = "alpha_research/qualified_alpha_report.md",
    csv_path: str = "alpha_research/qualified_alphas.csv",
    evidence_path: str = "alpha_research/qualified_alpha_evidence.json",
    manifest_path: str = "alpha_research/completion_manifest.json",
    queue_path: str = "alpha_research/submission_queue.json",
    dataset_lineage_path: str = "alpha_research/dataset_lineage.json",
    dataset_lineage_markdown_path: str = "alpha_research/dataset_lineage.md",
    provenance_path: str = "alpha_research/alpha_provenance.json",
    provenance_markdown_path: str = "alpha_research/alpha_provenance.md",
    submission_report_path: str = "alpha_research/submission_report.json",
    submission_report_markdown_path: str = "alpha_research/submission_report.md",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    completion_marker_path: str = "alpha_research/COMPLETED.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    max_backfill_records: int = 300,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    skip_backfill: bool = False,
) -> Dict[str, Any]:
    """Create the final checked, compacted, audited alpha research deliverables."""
    try:
        return finalize_results_impl(
            ledger_path=ledger_path,
            checked_path=checked_path,
            final_ledger_path=final_ledger_path,
            report_path=report_path,
            csv_path=csv_path,
            evidence_path=evidence_path,
            manifest_path=manifest_path,
            queue_path=queue_path,
            dataset_lineage_path=dataset_lineage_path,
            dataset_lineage_markdown_path=dataset_lineage_markdown_path,
            provenance_path=provenance_path,
            provenance_markdown_path=provenance_markdown_path,
            submission_report_path=submission_report_path,
            submission_report_markdown_path=submission_report_markdown_path,
            submission_log_path=submission_log_path,
            completion_marker_path=completion_marker_path,
            min_sharpe=min_sharpe,
            target_count=target_count,
            max_backfill_records=max_backfill_records,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            skip_backfill=skip_backfill,
        )
    except Exception as e:
        return handle_tool_error(e, context="finalize_alpha_research_results")


@mcp.tool()
def check_alpha_research_completion_status(
    completion_marker_path: str = "alpha_research/COMPLETED.json",
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    manifest_path: str = "alpha_research/completion_manifest.json",
    queue_path: str = "alpha_research/submission_queue.json",
    dataset_lineage_path: str = "alpha_research/dataset_lineage.json",
    provenance_path: str = "alpha_research/alpha_provenance.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    require_submitted: bool = False,
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
) -> Dict[str, Any]:
    """Check whether local marker, manifest, and final ledger prove objective completion."""
    try:
        return completion_status_impl(
            completion_marker_path=completion_marker_path,
            final_ledger_path=final_ledger_path,
            manifest_path=manifest_path,
            queue_path=queue_path,
            dataset_lineage_path=dataset_lineage_path,
            provenance_path=provenance_path,
            submission_log_path=submission_log_path,
            require_submitted=require_submitted,
            min_sharpe=min_sharpe,
            target_count=target_count,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
        )
    except Exception as e:
        return handle_tool_error(e, context="check_alpha_research_completion_status")


@mcp.tool()
def export_alpha_provenance_report(
    output_path: str = "alpha_research/alpha_provenance.json",
    markdown_path: str = "alpha_research/alpha_provenance.md",
    ledger_path: Optional[str] = None,
    target_count: int = 100,
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    require_field_id: bool = False,
    require_batch_id: bool = False,
    require_multisimulation_id: bool = False,
) -> Dict[str, Any]:
    """Export qualified-alpha provenance coverage report."""
    try:
        return export_provenance_impl(
            output_path=output_path,
            markdown_path=markdown_path,
            ledger_path=ledger_path,
            target_count=target_count,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            require_field_id=require_field_id,
            require_batch_id=require_batch_id,
            require_multisimulation_id=require_multisimulation_id,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_provenance_report")


@mcp.tool()
def export_alpha_next_batch_plan(
    output_path: str = "alpha_research/next_batch_plan.json",
    markdown_path: str = "alpha_research/next_batch_plan.md",
    ledger_path: str = "",
    field_catalog_path: str = "alpha_research/field_catalog.jsonl",
    operators_path: str = "alpha_research/operators.json",
    exclude_unsupported_operators: bool = False,
    target_count: int = 100,
    min_sharpe: float = 1.0,
    max_datasets: int = 12,
    max_templates: int = 8,
    max_fields: int = 40,
) -> Dict[str, Any]:
    """Export an offline next-batch priority plan from ledger and field catalog evidence."""
    try:
        from brain_mcp.research import export_alpha_next_batch_plan as export_next_plan_impl

        return export_next_plan_impl(
            output_path=output_path,
            markdown_path=markdown_path,
            ledger_path=ledger_path or None,
            field_catalog_path=field_catalog_path,
            operators_path=operators_path,
            exclude_unsupported_operators=exclude_unsupported_operators,
            target_count=target_count,
            min_sharpe=min_sharpe,
            max_datasets=max_datasets,
            max_templates=max_templates,
            max_fields=max_fields,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_next_batch_plan")


@mcp.tool()
def export_alpha_next_batches(
    plan_path: str = "alpha_research/next_batch_plan.json",
    output_path: str = "alpha_research/next_batches.json",
    markdown_path: str = "alpha_research/next_batches.md",
    max_batches: int = 20,
    max_variants: int = 8,
) -> Dict[str, Any]:
    """Build concrete alpha-expression batches from next-plan output."""
    try:
        from brain_mcp.research import export_alpha_next_batches as export_next_batches_impl

        return export_next_batches_impl(
            plan_path=plan_path,
            output_path=output_path,
            markdown_path=markdown_path,
            max_batches=max_batches,
            max_variants=max_variants,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_next_batches")


@mcp.tool()
def audit_alpha_next_batches(
    batch_path: str = "alpha_research/next_batches.json",
    output_path: str = "alpha_research/next_batches_audit.json",
    markdown_path: str = "alpha_research/next_batches_audit.md",
    operators_path: str = "alpha_research/operators.json",
    expected_variants: int = 8,
    require_operator_catalog: bool = False,
) -> Dict[str, Any]:
    """Audit generated next-batches before live simulation."""
    try:
        from brain_mcp.research import audit_alpha_next_batches as audit_next_batches_impl

        return audit_next_batches_impl(
            batch_path=batch_path,
            output_path=output_path,
            markdown_path=markdown_path,
            operators_path=operators_path,
            expected_variants=expected_variants,
            require_operator_catalog=require_operator_catalog,
        )
    except Exception as e:
        return handle_tool_error(e, context="audit_alpha_next_batches")


@mcp.tool()
def import_alpha_next_batches_to_run_state(
    batch_path: str = "alpha_research/next_batches.json",
    audit_path: str = "alpha_research/next_batches_audit.json",
    require_audit_pass: bool = False,
    state_path: Optional[str] = None,
    append: bool = True,
    reset_cursor: bool = True,
    max_batches: Optional[int] = None,
) -> Dict[str, Any]:
    """Import next-batches as priority seed batches for subsequent step/campaign runs."""
    try:
        return import_next_batches_impl(
            batch_path=batch_path,
            audit_path=audit_path,
            require_audit_pass=require_audit_pass,
            state_path=state_path,
            append=append,
            reset_cursor=reset_cursor,
            max_batches=max_batches,
        )
    except Exception as e:
        return handle_tool_error(e, context="import_alpha_next_batches_to_run_state")


@mcp.tool()
def prepare_alpha_seed_batches(
    state_path: Optional[str] = None,
    ledger_path: Optional[str] = None,
    field_catalog_path: str = "alpha_research/field_catalog.jsonl",
    operators_path: str = "alpha_research/operators.json",
    plan_output_path: str = "alpha_research/next_batch_plan.json",
    plan_markdown_path: str = "alpha_research/next_batch_plan.md",
    batch_output_path: str = "alpha_research/next_batches.json",
    batch_markdown_path: str = "alpha_research/next_batches.md",
    audit_output_path: str = "alpha_research/next_batches_audit.json",
    audit_markdown_path: str = "alpha_research/next_batches_audit.md",
    target_count: int = 100,
    min_sharpe: float = 1.0,
    max_datasets: int = 12,
    max_templates: int = 8,
    max_fields: int = 40,
    max_batches: int = 20,
    max_variants: int = 8,
    exclude_unsupported_operators: bool = True,
    require_operator_catalog: bool = True,
    import_to_state: bool = True,
    replace_seed_queue: bool = True,
    reset_cursor: bool = True,
    require_audit_pass: bool = True,
) -> Dict[str, Any]:
    """Build, audit, and optionally import seed batches for the live runner."""
    try:
        return prepare_seed_batches_impl(
            state_path=state_path,
            ledger_path=ledger_path,
            field_catalog_path=field_catalog_path,
            operators_path=operators_path,
            plan_output_path=plan_output_path,
            plan_markdown_path=plan_markdown_path,
            batch_output_path=batch_output_path,
            batch_markdown_path=batch_markdown_path,
            audit_output_path=audit_output_path,
            audit_markdown_path=audit_markdown_path,
            target_count=target_count,
            min_sharpe=min_sharpe,
            max_datasets=max_datasets,
            max_templates=max_templates,
            max_fields=max_fields,
            max_batches=max_batches,
            max_variants=max_variants,
            exclude_unsupported_operators=exclude_unsupported_operators,
            require_operator_catalog=require_operator_catalog,
            import_to_state=import_to_state,
            replace_seed_queue=replace_seed_queue,
            reset_cursor=reset_cursor,
            require_audit_pass=require_audit_pass,
        )
    except Exception as e:
        return handle_tool_error(e, context="prepare_alpha_seed_batches")


@mcp.tool()
def audit_alpha_evidence_package(
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    report_path: str = "alpha_research/qualified_alpha_report.md",
    csv_path: str = "alpha_research/qualified_alphas.csv",
    evidence_path: str = "alpha_research/qualified_alpha_evidence.json",
    manifest_path: str = "alpha_research/completion_manifest.json",
    queue_path: str = "alpha_research/submission_queue.json",
    dataset_lineage_path: str = "alpha_research/dataset_lineage.json",
    dataset_lineage_markdown_path: str = "alpha_research/dataset_lineage.md",
    provenance_path: str = "alpha_research/alpha_provenance.json",
    provenance_markdown_path: str = "alpha_research/alpha_provenance.md",
    submission_report_path: str = "alpha_research/submission_report.json",
    submission_report_markdown_path: str = "alpha_research/submission_report.md",
    target_count: int = 100,
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
) -> Dict[str, Any]:
    """Audit final local evidence package file presence and count consistency."""
    try:
        return audit_evidence_package_impl(
            final_ledger_path=final_ledger_path,
            report_path=report_path,
            csv_path=csv_path,
            evidence_path=evidence_path,
            manifest_path=manifest_path,
            queue_path=queue_path,
            dataset_lineage_path=dataset_lineage_path,
            dataset_lineage_markdown_path=dataset_lineage_markdown_path,
            provenance_path=provenance_path,
            provenance_markdown_path=provenance_markdown_path,
            submission_report_path=submission_report_path,
            submission_report_markdown_path=submission_report_markdown_path,
            target_count=target_count,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
        )
    except Exception as e:
        return handle_tool_error(e, context="audit_alpha_evidence_package")


@mcp.tool()
def prepare_qualified_alphas_from_ledger(
    ledger_path: str = "alpha_research/ledger.final.jsonl",
    queue_path: Optional[str] = "alpha_research/submission_queue.json",
    min_sharpe: float = 1.0,
    max_records: int = 100,
    require_submission_pass: bool = True,
    name_prefix: str = "WQResearch",
    tag_prefix: str = "alpha_research",
    color: Optional[str] = None,
    apply_changes: bool = False,
) -> Dict[str, Any]:
    """Prepare qualified alphas with names/tags; dry-run unless apply_changes=True."""
    try:
        return prepare_qualified_impl(
            ledger_path=ledger_path,
            queue_path=queue_path,
            min_sharpe=min_sharpe,
            max_records=max_records,
            require_submission_pass=require_submission_pass,
            name_prefix=name_prefix,
            tag_prefix=tag_prefix,
            color=color,
            apply_changes=apply_changes,
        )
    except Exception as e:
        return handle_tool_error(e, context="prepare_qualified_alphas_from_ledger")


@mcp.tool()
def submit_qualified_alphas_from_ledger(
    ledger_path: str = "alpha_research/ledger.final.jsonl",
    queue_path: Optional[str] = "alpha_research/submission_queue.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    min_sharpe: float = 1.0,
    max_records: int = 100,
    require_submission_pass: bool = True,
    apply_submit: bool = False,
    force_resubmit: bool = False,
) -> Dict[str, Any]:
    """Submit qualified alphas from final ledger; dry-run unless apply_submit=True."""
    try:
        return submit_qualified_impl(
            ledger_path=ledger_path,
            queue_path=queue_path,
            submission_log_path=submission_log_path,
            min_sharpe=min_sharpe,
            max_records=max_records,
            require_submission_pass=require_submission_pass,
            apply_submit=apply_submit,
            force_resubmit=force_resubmit,
        )
    except Exception as e:
        return handle_tool_error(e, context="submit_qualified_alphas_from_ledger")


@mcp.tool()
def check_alpha_submission_queue_status(
    queue_path: str = "alpha_research/submission_queue.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    target_count: int = 100,
) -> Dict[str, Any]:
    """Compare the fixed submission queue with the submission attempt log."""
    try:
        return submission_queue_status_impl(
            queue_path=queue_path,
            submission_log_path=submission_log_path,
            target_count=target_count,
        )
    except Exception as e:
        return handle_tool_error(e, context="check_alpha_submission_queue_status")


@mcp.tool()
def export_alpha_submission_report(
    output_path: str = "alpha_research/submission_report.json",
    markdown_path: Optional[str] = "alpha_research/submission_report.md",
    queue_path: str = "alpha_research/submission_queue.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    target_count: int = 100,
) -> Dict[str, Any]:
    """Export machine-readable and Markdown reports comparing queue and submission log."""
    try:
        return submission_report_impl(
            output_path=output_path,
            markdown_path=markdown_path,
            queue_path=queue_path,
            submission_log_path=submission_log_path,
            target_count=target_count,
        )
    except Exception as e:
        return handle_tool_error(e, context="export_alpha_submission_report")


@mcp.tool()
def run_alpha_research_campaign(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    dataset_ids: Optional[List[str]] = None,
    dataset_search_terms: Optional[List[str]] = None,
    field_search_terms: Optional[List[str]] = None,
    data_types: Optional[List[str]] = None,
    strategy_ids: Optional[List[str]] = None,
    target_count: int = 100,
    min_sharpe: float = 1.0,
    settings_profile: str = "conservative",
    max_iterations: int = 50,
    max_new_batches: int = 1,
    max_pending_batches: int = 5,
    pending_timeout_minutes: float = 45.0,
    min_priority_score: Optional[int] = None,
    max_low_priority_skips: int = 20,
    require_seed_audit_pass: bool = False,
    adapt_every: int = 5,
    sleep_seconds: float = 30.0,
    import_existing_pages: int = 5,
    max_datasets: int = 30,
    max_fields_per_dataset: int = 50,
    datafield_page_limit: int = 50,
    max_datafield_pages_per_dataset: int = 3,
    max_new_batches_per_run: Optional[int] = None,
    state_path: Optional[str] = None,
    ledger_path: str = "alpha_research/ledger.jsonl",
    overwrite_state: bool = False,
    continue_on_preflight_failure: bool = False,
) -> Dict[str, Any]:
    """Run preflight, start, autopilot, and finalize as one bounded campaign."""
    try:
        return campaign_impl(
            instrument_type=instrument_type,
            region=region,
            universe=universe,
            delay=delay,
            dataset_ids=dataset_ids,
            dataset_search_terms=dataset_search_terms,
            field_search_terms=field_search_terms,
            data_types=data_types,
            strategy_ids=strategy_ids,
            target_count=target_count,
            min_sharpe=min_sharpe,
            settings_profile=settings_profile,
            max_iterations=max_iterations,
            max_new_batches=max_new_batches,
            max_pending_batches=max_pending_batches,
            pending_timeout_minutes=pending_timeout_minutes,
            min_priority_score=min_priority_score,
            max_low_priority_skips=max_low_priority_skips,
            require_seed_audit_pass=require_seed_audit_pass,
            adapt_every=adapt_every,
            sleep_seconds=sleep_seconds,
            import_existing_pages=import_existing_pages,
            max_datasets=max_datasets,
            max_fields_per_dataset=max_fields_per_dataset,
            datafield_page_limit=datafield_page_limit,
            max_datafield_pages_per_dataset=max_datafield_pages_per_dataset,
            max_new_batches_per_run=max_new_batches_per_run,
            state_path=state_path,
            ledger_path=ledger_path,
            overwrite_state=overwrite_state,
            continue_on_preflight_failure=continue_on_preflight_failure,
        )
    except Exception as e:
        return handle_tool_error(e, context="run_alpha_research_campaign")


@mcp.tool()
def run_alpha_research_autopilot(
    max_iterations: int = 20,
    max_new_batches: int = 1,
    max_pending_batches: int = 5,
    pending_timeout_minutes: float = 45.0,
    min_priority_score: Optional[int] = None,
    max_low_priority_skips: int = 20,
    require_seed_audit_pass: bool = False,
    sleep_seconds: float = 0.0,
    adapt_every: int = 5,
    import_existing_first: bool = True,
    import_existing_pages: int = 2,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a bounded alpha research loop until audit passes or iteration limit is reached."""
    try:
        return autopilot_impl(
            max_iterations=max_iterations,
            max_new_batches=max_new_batches,
            max_pending_batches=max_pending_batches,
            pending_timeout_minutes=pending_timeout_minutes,
            min_priority_score=min_priority_score,
            max_low_priority_skips=max_low_priority_skips,
            require_seed_audit_pass=require_seed_audit_pass,
            sleep_seconds=sleep_seconds,
            adapt_every=adapt_every,
            import_existing_first=import_existing_first,
            import_existing_pages=import_existing_pages,
            state_path=state_path,
        )
    except Exception as e:
        return handle_tool_error(e, context="run_alpha_research_autopilot")
