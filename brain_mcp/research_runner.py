"""Resumable alpha research runner for BRAIN simulations.

The runner advances in small steps:
- poll pending multisimulations;
- record completed alpha results into the ledger;
- submit a bounded number of new 8-expression batches.

This avoids one long blocking process while still supporting a long campaign toward
100 Sharpe-qualified alphas.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from brain_mcp.research import (
    STRATEGY_TEMPLATES,
    audit_alpha_research_completion,
    build_alpha_variants,
    compact_alpha_research_ledger,
    diagnose_alpha_research_ledger,
    export_alpha_research_report,
    export_alpha_evidence_bundle,
    export_qualified_alpha_csv,
    expression_fingerprint,
    extract_alpha_metrics,
    record_alpha_candidate,
    record_multisimulation_results,
    summarize_alpha_ledger,
)


DEFAULT_STATE_PATH = Path("alpha_research") / "run_state.json"
DEFAULT_FIELD_CATALOG_PATH = Path("alpha_research") / "field_catalog.jsonl"
DEFAULT_EVENT_LOG_PATH = Path("alpha_research") / "events.jsonl"
DEFAULT_STRATEGY_IDS = [
    "field_momentum",
    "field_reversion",
    "field_acceleration",
    "field_persistence",
    "field_vol_adjusted",
    "field_short_long_spread",
    "field_rank_spread",
    "field_signal_to_noise",
    "field_volatility_regime",
    "field_smoothed_reversal",
]
DEFAULT_DATASET_SEARCH_TERMS = [
    "analyst",
    "fundamental",
    "earnings",
    "estimate",
    "sentiment",
    "news",
    "short",
    "institution",
]
DEFAULT_FIELD_SEARCH_TERMS = ["", "value", "growth", "estimate", "revision", "surprise"]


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
    """Check whether a research configuration has enough platform support to run."""
    from brain_mcp.client import brain_client

    brain_client.ensure_authenticated()
    data_types = data_types or ["MATRIX", "VECTOR"]
    dataset_search_terms = dataset_search_terms or DEFAULT_DATASET_SEARCH_TERMS
    field_search_terms = field_search_terms or DEFAULT_FIELD_SEARCH_TERMS
    strategy_ids = strategy_ids or DEFAULT_STRATEGY_IDS

    warnings: List[str] = []
    errors: List[str] = []

    options = brain_client.get_platform_setting_options()
    combo_ok = _settings_combo_supported(options, instrument_type, region, universe, delay)
    if not combo_ok:
        errors.append(
            f"Unsupported or unconfirmed settings: {instrument_type}/{region}/delay={delay}/{universe}"
        )

    operator_names = _operator_names_from_response(brain_client.get_operators())
    required_operators = _required_operators_for_strategies(strategy_ids, data_types)
    missing_operators = sorted([op for op in required_operators if op not in operator_names])
    if missing_operators:
        warnings.append(f"Some strategy operators are unavailable: {', '.join(missing_operators)}")

    datasets = _preflight_datasets(
        brain_client=brain_client,
        dataset_ids=dataset_ids or [],
        dataset_search_terms=dataset_search_terms,
        instrument_type=instrument_type,
        region=region,
        universe=universe,
        delay=delay,
        max_dataset_checks=max_dataset_checks,
    )
    if not datasets:
        errors.append("No datasets found for the requested configuration.")

    field_checks = []
    total_fields = 0
    for dataset in datasets[:max_dataset_checks]:
        dataset_id = dataset.get("id")
        dataset_total = 0
        per_type: Dict[str, int] = {}
        for field_type in data_types:
            type_total = 0
            for search in field_search_terms:
                response = brain_client.get_datafields(
                    instrument_type=instrument_type,
                    region=region,
                    delay=delay,
                    universe=universe,
                    dataset_id=dataset_id,
                    data_type=field_type,
                    search=search or None,
                    limit=field_limit,
                    offset=0,
                )
                count = len(_items(response))
                type_total += count
                if count:
                    break
            per_type[field_type] = type_total
            dataset_total += type_total
        total_fields += dataset_total
        field_checks.append({
            "dataset_id": dataset_id,
            "dataset_name": dataset.get("name") or dataset_id,
            "field_count_sample": dataset_total,
            "field_counts_by_type": per_type,
        })

    if total_fields == 0:
        errors.append("No datafields found in sampled datasets.")

    readiness = not errors and bool(datasets) and total_fields > 0
    suggestions = []
    if not readiness:
        suggestions.append("Run get_platform_setting_options and adjust region/universe/delay.")
        suggestions.append("Try explicit --dataset-id values from get_datasets.")
    if missing_operators:
        suggestions.append("Drop strategy templates requiring unavailable operators or use MATRIX-only fields.")
    if total_fields < max(8, len(datasets)):
        suggestions.append("Increase --max-datafield-pages-per-dataset or broaden --field-search terms.")

    return {
        "ready": readiness,
        "errors": errors,
        "warnings": warnings,
        "suggestions": suggestions,
        "settings_supported": combo_ok,
        "settings": {
            "instrument_type": instrument_type,
            "region": region,
            "universe": universe,
            "delay": delay,
            "data_types": data_types,
        },
        "operator_count": len(operator_names),
        "required_operators": sorted(required_operators),
        "missing_operators": missing_operators,
        "dataset_count_sample": len(datasets),
        "datasets_sample": datasets,
        "field_count_sample": total_fields,
        "field_checks": field_checks,
    }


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
    pasteurization: str = "ON",
    unit_handling: str = "VERIFY",
    nan_handling: str = "OFF",
    max_trade: str = "OFF",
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
    """Create a resumable research run state."""
    path = _resolve_state_path(state_path)
    if path.exists() and not overwrite:
        return {
            "success": False,
            "error": "Research run state already exists. Pass overwrite=True to replace it.",
            "state_path": str(path),
            "status": get_alpha_research_run_status(state_path=str(path)),
        }

    now = _now()
    config = {
        "instrument_type": instrument_type,
        "region": region,
        "universe": universe,
        "delay": delay,
        "dataset_ids": dataset_ids or [],
        "dataset_search_terms": dataset_search_terms or DEFAULT_DATASET_SEARCH_TERMS,
        "field_search_terms": field_search_terms or DEFAULT_FIELD_SEARCH_TERMS,
        "strategy_ids": strategy_ids or DEFAULT_STRATEGY_IDS,
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "neutralization": neutralization,
        "decay": decay,
        "truncation": truncation,
        "pasteurization": pasteurization,
        "unit_handling": unit_handling,
        "nan_handling": nan_handling,
        "max_trade": max_trade,
        "settings_profile": settings_profile,
        "data_type": data_type,
        "data_types": data_types or [data_type],
        "max_datasets": max_datasets,
        "max_fields_per_dataset": max_fields_per_dataset,
        "datafield_page_limit": datafield_page_limit,
        "max_datafield_pages_per_dataset": max_datafield_pages_per_dataset,
        "max_new_batches_per_run": max_new_batches_per_run,
        "run_submission_checks": run_submission_checks,
        "require_submission_pass": run_submission_checks,
        "submission_check_min_sharpe": min_sharpe if submission_check_min_sharpe is None else submission_check_min_sharpe,
        "ledger_path": ledger_path or "alpha_research/ledger.jsonl",
    }
    state = {
        "run_id": now.replace(":", "").replace("-", "").replace(".", ""),
        "status": "active",
        "created_at": now,
        "updated_at": now,
        "config": config,
        "datasets": [],
        "dataset_cursor": 0,
        "field_candidates": [],
        "field_cursor": 0,
        "strategy_cursor": 0,
        "submitted_keys": [],
        "pending_batches": [],
        "completed_batches": [],
        "failed_batches": [],
        "new_batches_submitted": 0,
        "event_log_path": "alpha_research/events.jsonl",
        "notes": [],
    }
    _log_event(state, "run_started", {"config": config})
    _save_state(path, state)
    return {"success": True, "state_path": str(path), "state": _public_state(state)}


def step_alpha_research_run(
    max_new_batches: int = 1,
    poll_existing: bool = True,
    max_pending_batches: int = 5,
    pending_timeout_minutes: float = 45.0,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Advance a research run by polling and optionally submitting new batches."""
    path = _resolve_state_path(state_path)
    state = _load_state(path)
    config = state["config"]

    actions: List[Dict[str, Any]] = []
    if state.get("status") not in ("active", "target_reached"):
        return {"success": False, "error": f"Run is not active: {state.get('status')}", "state": _public_state(state)}

    if poll_existing:
        poll_result = _poll_pending_batches(state, pending_timeout_minutes=pending_timeout_minutes)
        actions.extend(poll_result["actions"])
        for action in poll_result["actions"]:
            _log_event(state, "poll", action)

    summary = summarize_alpha_ledger(
        min_sharpe=float(config["min_sharpe"]),
        target_count=int(config["target_count"]),
        ledger_path=config.get("ledger_path"),
    )
    audit = audit_alpha_research_completion(
        min_sharpe=float(config["min_sharpe"]),
        target_count=int(config["target_count"]),
        require_submission_pass=bool(config.get("require_submission_pass", True)),
        ledger_path=config.get("ledger_path"),
    )
    if audit["achieved"]:
        state["status"] = "target_reached"
        state["updated_at"] = _now()
        _save_state(path, state)
        return {
            "success": True,
            "actions": actions,
            "summary": summary,
            "audit": audit,
            "state": _public_state(state),
        }

    pending_capacity = max(max_pending_batches - len(state.get("pending_batches", [])), 0)
    budget_capacity = _new_batch_budget_capacity(state)
    effective_new_batches = min(max_new_batches, pending_capacity, budget_capacity)
    if effective_new_batches <= 0 and max_new_batches > 0:
        reason = "Maximum pending batch limit reached."
        if budget_capacity <= 0:
            reason = "New batch budget reached."
        actions.append({
            "type": "throttle",
            "reason": reason,
            "pending_batches": len(state.get("pending_batches", [])),
            "max_pending_batches": max_pending_batches,
            "new_batches_submitted": state.get("new_batches_submitted", 0),
            "max_new_batches_per_run": (state.get("config") or {}).get("max_new_batches_per_run"),
        })

    submitted = 0
    while submitted < effective_new_batches:
        candidate = _next_batch_candidate(state)
        if candidate.get("error"):
            actions.append({"type": "candidate_error", **candidate})
            _log_event(state, "candidate_error", candidate)
            break

        submission = _submit_batch(state, candidate)
        actions.append(submission)
        _log_event(state, "submit", submission)
        if submission.get("success"):
            submitted += 1
            state["new_batches_submitted"] = int(state.get("new_batches_submitted") or 0) + 1
        else:
            _record_failed_batch(state, candidate, submission.get("error", "Submission failed"))

    state["updated_at"] = _now()
    _save_state(path, state)
    summary = summarize_alpha_ledger(
        min_sharpe=float(config["min_sharpe"]),
        target_count=int(config["target_count"]),
        ledger_path=config.get("ledger_path"),
    )
    audit = audit_alpha_research_completion(
        min_sharpe=float(config["min_sharpe"]),
        target_count=int(config["target_count"]),
        require_submission_pass=bool(config.get("require_submission_pass", True)),
        ledger_path=config.get("ledger_path"),
    )
    if audit["achieved"]:
        state["status"] = "target_reached"
        state["updated_at"] = _now()
        _log_event(state, "target_reached", {"audit": audit})
        _save_state(path, state)
    return {
        "success": True,
        "actions": actions,
        "summary": summary,
        "audit": audit,
        "state": _public_state(state),
    }


def get_alpha_research_run_status(state_path: Optional[str] = None) -> Dict[str, Any]:
    """Return compact research run status and ledger progress."""
    path = _resolve_state_path(state_path)
    if not path.exists():
        return {"exists": False, "state_path": str(path)}

    state = _load_state(path)
    config = state.get("config", {})
    summary = summarize_alpha_ledger(
        min_sharpe=float(config.get("min_sharpe", 1.0)),
        target_count=int(config.get("target_count", 100)),
        ledger_path=config.get("ledger_path"),
    )
    audit = audit_alpha_research_completion(
        min_sharpe=float(config.get("min_sharpe", 1.0)),
        target_count=int(config.get("target_count", 100)),
        require_submission_pass=bool(config.get("require_submission_pass", True)),
        ledger_path=config.get("ledger_path"),
    )
    return {
        "exists": True,
        "state_path": str(path),
        "run_id": state.get("run_id"),
        "status": state.get("status"),
        "updated_at": state.get("updated_at"),
        "pending_batches": len(state.get("pending_batches", [])),
        "completed_batches": len(state.get("completed_batches", [])),
        "failed_batches": len(state.get("failed_batches", [])),
        "dataset_count": len(state.get("datasets", [])),
        "field_candidate_count": len(state.get("field_candidates", [])),
        "submitted_key_count": len(state.get("submitted_keys", [])),
        "new_batches_submitted": state.get("new_batches_submitted", 0),
        "max_new_batches_per_run": (state.get("config") or {}).get("max_new_batches_per_run"),
        "event_log_path": state.get("event_log_path", "alpha_research/events.jsonl"),
        "failure_pattern_count": len(state.get("failure_patterns", {})),
        "blacklisted_pattern_count": len(state.get("blacklisted_patterns", [])),
        "top_failure_patterns": _top_failure_patterns(state),
        "summary": summary,
        "audit": audit,
    }


def adapt_alpha_research_run(
    state_path: Optional[str] = None,
    reset_candidates: bool = True,
) -> Dict[str, Any]:
    """Apply ledger diagnostics to the next run-state search order."""
    path = _resolve_state_path(state_path)
    state = _load_state(path)
    config = state["config"]
    diagnosis = diagnose_alpha_research_ledger(
        min_sharpe=float(config.get("min_sharpe", 1.0)),
        ledger_path=config.get("ledger_path"),
        target_count=int(config.get("target_count", 100)),
    )

    applied: List[Dict[str, Any]] = []
    for recommendation in diagnosis.get("recommendations", []):
        action = recommendation.get("action")
        if action == "switch_profile":
            suggested = _profile_from_recommendation(recommendation)
            if suggested:
                old = config.get("settings_profile", "balanced")
                config["settings_profile"] = suggested
                applied.append({"action": action, "from": old, "to": suggested})

        elif action == "increase_diversity":
            old = config.get("settings_profile", "balanced")
            suggested = recommendation.get("suggested_profile") or "diversified"
            config["settings_profile"] = suggested
            applied.append({"action": action, "from": old, "to": suggested})

        elif action in ("exploit_datasets",):
            dataset_ids = recommendation.get("dataset_ids") or []
            if dataset_ids:
                _prioritize_datasets(state, dataset_ids)
                applied.append({"action": action, "dataset_ids": dataset_ids})

        elif action in ("exploit_templates", "change_templates", "flip_direction"):
            strategy_ids = recommendation.get("strategy_ids") or []
            if strategy_ids:
                _prioritize_strategies(state, strategy_ids)
                applied.append({"action": action, "strategy_ids": strategy_ids})

    if reset_candidates and applied:
        state["field_candidates"] = []
        state["field_cursor"] = 0
        state["strategy_cursor"] = 0
        state["dataset_cursor"] = 0

    state["updated_at"] = _now()
    state.setdefault("notes", []).append({
        "at": _now(),
        "type": "adaptation",
        "applied": applied,
    })
    _log_event(state, "adapt", {"applied": applied})
    _save_state(path, state)
    return {
        "success": True,
        "state_path": str(path),
        "applied": applied,
        "diagnosis": diagnosis,
        "state": _public_state(state),
    }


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
    from brain_mcp.client import brain_client

    brain_client.ensure_authenticated()
    imported = 0
    skipped = 0
    errors: List[Dict[str, Any]] = []
    imported_alpha_ids: List[str] = []

    for page in range(max_pages):
        offset = page * page_limit
        response = brain_client.get_user_alphas(
            stage=stage,
            limit=page_limit,
            offset=offset,
            order=order,
            hidden=hidden,
        )
        results = _items(response)
        if not results:
            break

        for item in results:
            alpha_id = str(item.get("id") or item.get("alpha") or "").strip()
            if not alpha_id:
                skipped += 1
                continue

            try:
                details = brain_client.get_alpha_details(alpha_id)
                metrics = extract_alpha_metrics(details)
                submission_check = None
                sharpe = metrics.get("sharpe")
                if run_submission_checks and sharpe is not None and float(sharpe) > min_sharpe_for_submission_check:
                    try:
                        submission_check = brain_client.get_submission_check(alpha_id)
                    except Exception as check_error:
                        submission_check = {
                            "all_passed": False,
                            "error": str(check_error),
                        }

                record_alpha_candidate(
                    alpha_id=alpha_id,
                    details=details,
                    settings={"source_stage": stage, "imported_from": "get_user_alphas"},
                    source_template="existing_user_alpha",
                    submission_check=submission_check,
                    ledger_path=ledger_path,
                )
                imported += 1
                if len(imported_alpha_ids) < 50:
                    imported_alpha_ids.append(alpha_id)
            except Exception as exc:
                skipped += 1
                if len(errors) < 25:
                    errors.append({"alpha_id": alpha_id, "error": str(exc)})

        if len(results) < page_limit:
            break

    summary = summarize_alpha_ledger(
        min_sharpe=min_sharpe_for_submission_check,
        target_count=100,
        ledger_path=ledger_path,
    )
    return {
        "success": True,
        "stage": stage,
        "imported_count": imported,
        "skipped_count": skipped,
        "imported_alpha_ids": imported_alpha_ids,
        "errors": errors,
        "summary": summary,
    }


def import_existing_multisimulations(
    simulation_ids: List[str],
    dataset_id: str = "",
    source_template: str = "external_multisimulation",
    ledger_path: str = "alpha_research/ledger.jsonl",
    run_submission_checks: bool = True,
    submission_check_min_sharpe: float = 1.0,
) -> Dict[str, Any]:
    """Import completed results from existing multisimulation ids/locations into the ledger."""
    imported = []
    pending = []
    failed = []
    for index, simulation_id in enumerate(simulation_ids, start=1):
        batch = {
            "batch_id": f"external_{index:04d}",
            "dataset_id": dataset_id,
            "field_id": "",
            "field_name": "",
            "field_type": "",
            "strategy_id": source_template,
            "expressions": [],
            "settings": {
                "imported_from": "existing_multisimulation",
                "source_template": source_template,
            },
            "multisimulation_id": simulation_id,
            "multisimulation_location": simulation_id if str(simulation_id).startswith("http") else "",
            "submitted_at": _now(),
            "config": {"ledger_path": ledger_path},
            "run_submission_checks": run_submission_checks,
            "submission_check_min_sharpe": submission_check_min_sharpe,
        }
        result = _poll_one_batch(batch)
        row = {
            "simulation_id": simulation_id,
            "status": result.get("status"),
            "recorded_count": result.get("recorded_count", 0),
            "failed_count": result.get("failed_count", 0),
            "failure_categories": result.get("failure_categories", {}),
            "error": result.get("error"),
        }
        if result.get("status") == "completed":
            imported.append(row)
        elif result.get("status") == "running":
            pending.append(row)
        else:
            failed.append(row)

    summary = summarize_alpha_ledger(
        min_sharpe=submission_check_min_sharpe,
        target_count=100,
        ledger_path=ledger_path,
    )
    return {
        "success": True,
        "ledger_path": ledger_path,
        "imported_count": len(imported),
        "pending_count": len(pending),
        "failed_count": len(failed),
        "imported": imported,
        "pending": pending,
        "failed": failed,
        "summary": summary,
    }


def backfill_submission_checks_from_ledger(
    ledger_path: str = "alpha_research/ledger.jsonl",
    output_path: str = "alpha_research/ledger.checked.jsonl",
    min_sharpe: float = 1.0,
    max_records: int = 200,
    require_missing_only: bool = True,
) -> Dict[str, Any]:
    """Fetch submission checks for ledger records that need stronger evidence."""
    from brain_mcp.client import brain_client

    brain_client.ensure_authenticated()
    source = Path(ledger_path)
    records = _read_jsonl_local(source)
    updated_records: List[Dict[str, Any]] = []
    checked = 0
    skipped = 0
    errors: List[Dict[str, Any]] = []

    for record in records:
        updated = dict(record)
        alpha_id = str(updated.get("alpha_id") or "").strip()
        metrics = updated.get("metrics") or {}
        try:
            sharpe = float(metrics.get("sharpe"))
        except (TypeError, ValueError):
            sharpe = None

        needs_check = alpha_id and sharpe is not None and sharpe > min_sharpe
        if require_missing_only and updated.get("submission_check"):
            needs_check = False

        if needs_check and checked < max_records:
            try:
                submission_check = brain_client.get_submission_check(alpha_id)
                updated["submission_check"] = submission_check
                if isinstance(submission_check, dict) and isinstance(submission_check.get("gate_checks"), dict):
                    updated["submission_gate"] = submission_check["gate_checks"]
                checked += 1
            except Exception as exc:
                updated["submission_check"] = {
                    "all_passed": False,
                    "error": str(exc),
                }
                if len(errors) < 50:
                    errors.append({"alpha_id": alpha_id, "error": str(exc)})
        else:
            skipped += 1

        updated_records.append(updated)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _write_jsonl_local(output, updated_records)
    return {
        "success": True,
        "source_path": str(source),
        "output_path": str(output),
        "input_count": len(records),
        "checked_count": checked,
        "skipped_count": skipped,
        "error_count": len(errors),
        "errors": errors,
    }


def backfill_datasets_from_field_catalog(
    ledger_path: str = "alpha_research/ledger.jsonl",
    catalog_path: str = "alpha_research/field_catalog.jsonl",
    output_path: str = "alpha_research/ledger.datasets.jsonl",
) -> Dict[str, Any]:
    """Fill missing ledger dataset evidence by matching expression fields to a local field catalog."""
    records = _read_jsonl_local(Path(ledger_path))
    catalog = _read_field_catalog(Path(catalog_path))
    updated_records: List[Dict[str, Any]] = []
    updated_count = 0

    for record in records:
        updated = dict(record)
        existing = set(str(item) for item in (updated.get("datasets") or []) if item)
        if updated.get("dataset_id"):
            existing.add(str(updated.get("dataset_id")))

        expression = str(updated.get("expression") or "")
        inferred = _infer_datasets_from_expression(expression, catalog)
        merged = sorted(existing.union(inferred))
        if merged and merged != sorted(existing):
            updated["datasets"] = merged
            if not updated.get("dataset_id"):
                updated["dataset_id"] = merged[0]
            updated_count += 1
        updated_records.append(updated)

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _write_jsonl_local(output, updated_records)
    return {
        "success": True,
        "ledger_path": ledger_path,
        "catalog_path": catalog_path,
        "output_path": output_path,
        "input_count": len(records),
        "updated_count": updated_count,
        "catalog_field_count": len(catalog),
    }


def finalize_alpha_research_results(
    ledger_path: str = "alpha_research/ledger.jsonl",
    checked_path: str = "alpha_research/ledger.checked.jsonl",
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    report_path: str = "alpha_research/qualified_alpha_report.md",
    csv_path: str = "alpha_research/qualified_alphas.csv",
    evidence_path: str = "alpha_research/qualified_alpha_evidence.json",
    completion_marker_path: str = "alpha_research/COMPLETED.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    max_backfill_records: int = 300,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    skip_backfill: bool = False,
) -> Dict[str, Any]:
    """Create the final checked, compacted, audited deliverable package."""
    backfill_result: Dict[str, Any] = {"skipped": True}
    source_for_compaction = ledger_path
    if not skip_backfill:
        backfill_result = backfill_submission_checks_from_ledger(
            ledger_path=ledger_path,
            output_path=checked_path,
            min_sharpe=min_sharpe,
            max_records=max_backfill_records,
            require_missing_only=True,
        )
        source_for_compaction = checked_path

    compact_result = compact_alpha_research_ledger(
        ledger_path=source_for_compaction,
        output_path=final_ledger_path,
    )
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    report = export_alpha_research_report(
        output_path=report_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    csv_result = export_qualified_alpha_csv(
        output_path=csv_path,
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    evidence = export_alpha_evidence_bundle(
        output_path=evidence_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    completion_marker = {}
    if audit.get("achieved") is True:
        completion_marker = _write_completion_marker(
            completion_marker_path=completion_marker_path,
            final_ledger_path=final_ledger_path,
            report_path=report_path,
            csv_path=csv_path,
            evidence_path=evidence_path,
            audit=audit,
        )
    return {
        "success": True,
        "achieved": audit.get("achieved", False),
        "backfill": backfill_result,
        "compact": compact_result,
        "audit": audit,
        "report": report,
        "csv": csv_result,
        "evidence": evidence,
        "completion_marker": completion_marker,
        "final_ledger_path": final_ledger_path,
    }


def check_alpha_research_completion_status(
    completion_marker_path: str = "alpha_research/COMPLETED.json",
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
) -> Dict[str, Any]:
    """Check whether local evidence proves the alpha research objective complete."""
    marker_path = Path(completion_marker_path)
    marker = {}
    marker_exists = marker_path.exists()
    if marker_exists:
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            marker = {"error": f"Invalid completion marker JSON: {exc}"}

    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    complete = bool(marker_exists and marker.get("achieved") is True and audit.get("achieved") is True)
    missing = []
    if not marker_exists:
        missing.append("completion_marker")
    if audit.get("achieved") is not True:
        missing.append("passing_final_ledger_audit")

    return {
        "success": True,
        "complete": complete,
        "missing": missing,
        "completion_marker_path": completion_marker_path,
        "completion_marker_exists": marker_exists,
        "completion_marker": marker,
        "final_ledger_path": final_ledger_path,
        "audit": audit,
    }


def prepare_qualified_alphas_from_ledger(
    ledger_path: str = "alpha_research/ledger.final.jsonl",
    min_sharpe: float = 1.0,
    max_records: int = 100,
    require_submission_pass: bool = True,
    name_prefix: str = "WQResearch",
    tag_prefix: str = "alpha_research",
    color: Optional[str] = None,
    apply_changes: bool = False,
) -> Dict[str, Any]:
    """Prepare qualified alphas with names/tags for review or later submission."""
    records = _read_jsonl_local(Path(ledger_path))
    prepared: List[Dict[str, Any]] = []
    skipped = 0
    seen_alpha_ids = set()

    for record in records:
        if len(prepared) >= max_records:
            break
        alpha_id = str(record.get("alpha_id") or "").strip()
        if not alpha_id or alpha_id in seen_alpha_ids:
            skipped += 1
            continue
        seen_alpha_ids.add(alpha_id)

        metrics = record.get("metrics") or {}
        try:
            sharpe = float(metrics.get("sharpe"))
        except (TypeError, ValueError):
            skipped += 1
            continue
        if sharpe <= min_sharpe:
            skipped += 1
            continue
        if require_submission_pass and not _record_passed_locally(record):
            skipped += 1
            continue

        dataset = _first_dataset(record)
        template = str(record.get("source_template") or "unknown")
        safe_dataset = _safe_label(dataset or "dataset")
        safe_template = _safe_label(template)
        name = f"{name_prefix}_{safe_dataset}_{safe_template}_{sharpe:.2f}"[:80]
        tags = [
            tag_prefix,
            f"{tag_prefix}:qualified",
            f"{tag_prefix}:sharpe_gt_{str(min_sharpe).replace('.', '_')}",
        ]
        if dataset:
            tags.append(f"dataset:{dataset}"[:64])
        if template:
            tags.append(f"template:{template}"[:64])

        combo_desc = (
            f"Qualified alpha from automated research ledger. "
            f"Dataset={dataset}; Template={template}; Sharpe={sharpe:.4f}; "
            f"ExpressionHash={record.get('expression_hash') or ''}"
        )
        prepared_item = {
            "alpha_id": alpha_id,
            "name": name,
            "tags": tags,
            "color": color,
            "dataset": dataset,
            "template": template,
            "sharpe": sharpe,
            "applied": False,
        }

        if apply_changes:
            from brain_mcp.client import brain_client

            brain_client.ensure_authenticated()
            result = brain_client.set_alpha_properties(
                alpha_id=alpha_id,
                name=name,
                color=color,
                tags=tags,
                selection_desc="None",
                combo_desc=combo_desc,
            )
            prepared_item["applied"] = True
            prepared_item["result"] = result

        prepared.append(prepared_item)

    return {
        "success": True,
        "ledger_path": ledger_path,
        "apply_changes": apply_changes,
        "prepared_count": len(prepared),
        "skipped_count": skipped,
        "prepared": prepared,
    }


def submit_qualified_alphas_from_ledger(
    ledger_path: str = "alpha_research/ledger.final.jsonl",
    min_sharpe: float = 1.0,
    max_records: int = 100,
    require_submission_pass: bool = True,
    apply_submit: bool = False,
) -> Dict[str, Any]:
    """Submit qualified alphas from a final ledger; dry-run unless apply_submit=True."""
    records = _read_jsonl_local(Path(ledger_path))
    candidates: List[Dict[str, Any]] = []
    skipped = 0
    seen_alpha_ids = set()

    for record in records:
        if len(candidates) >= max_records:
            break
        alpha_id = str(record.get("alpha_id") or "").strip()
        if not alpha_id or alpha_id in seen_alpha_ids:
            skipped += 1
            continue
        seen_alpha_ids.add(alpha_id)

        metrics = record.get("metrics") or {}
        try:
            sharpe = float(metrics.get("sharpe"))
        except (TypeError, ValueError):
            skipped += 1
            continue
        if sharpe <= min_sharpe:
            skipped += 1
            continue
        if require_submission_pass and not _record_passed_locally(record):
            skipped += 1
            continue

        item = {
            "alpha_id": alpha_id,
            "dataset": _first_dataset(record),
            "template": str(record.get("source_template") or "unknown"),
            "sharpe": sharpe,
            "submitted": False,
        }
        if apply_submit:
            from brain_mcp.client import brain_client

            brain_client.ensure_authenticated()
            result = brain_client.submit_alpha(alpha_id)
            item["submitted"] = True
            item["result"] = result
        candidates.append(item)

    return {
        "success": True,
        "ledger_path": ledger_path,
        "apply_submit": apply_submit,
        "candidate_count": len(candidates),
        "skipped_count": skipped,
        "candidates": candidates,
    }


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
    checked_path: str = "alpha_research/ledger.checked.jsonl",
    final_ledger_path: str = "alpha_research/ledger.final.jsonl",
    report_path: str = "alpha_research/qualified_alpha_report.md",
    csv_path: str = "alpha_research/qualified_alphas.csv",
    overwrite_state: bool = False,
    continue_on_preflight_failure: bool = False,
) -> Dict[str, Any]:
    """Run the bounded full campaign: preflight, start, autopilot, finalize."""
    data_types = data_types or ["MATRIX", "VECTOR"]
    preflight = preflight_alpha_research_run(
        instrument_type=instrument_type,
        region=region,
        universe=universe,
        delay=delay,
        dataset_ids=dataset_ids,
        dataset_search_terms=dataset_search_terms,
        field_search_terms=field_search_terms,
        data_types=data_types,
        strategy_ids=strategy_ids,
    )
    if not preflight.get("ready") and not continue_on_preflight_failure:
        _log_event({"event_log_path": str(DEFAULT_EVENT_LOG_PATH)}, "campaign_preflight_failed", {"preflight": preflight})
        return {
            "success": False,
            "stage": "preflight",
            "message": "Preflight failed; campaign did not start.",
            "preflight": preflight,
        }

    start = start_alpha_research_run(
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
        settings_profile=settings_profile,
        data_type=data_types[0],
        data_types=data_types,
        max_datasets=max_datasets,
        max_fields_per_dataset=max_fields_per_dataset,
        datafield_page_limit=datafield_page_limit,
        max_datafield_pages_per_dataset=max_datafield_pages_per_dataset,
        max_new_batches_per_run=max_new_batches_per_run,
        ledger_path=ledger_path,
        state_path=state_path,
        overwrite=overwrite_state,
    )
    _log_event({"event_log_path": str(DEFAULT_EVENT_LOG_PATH)}, "campaign_start", {"start": start})

    autopilot = run_alpha_research_autopilot(
        max_iterations=max_iterations,
        max_new_batches=max_new_batches,
        max_pending_batches=max_pending_batches,
        pending_timeout_minutes=pending_timeout_minutes,
        sleep_seconds=sleep_seconds,
        adapt_every=adapt_every,
        import_existing_first=True,
        import_existing_pages=import_existing_pages,
        state_path=state_path,
    )
    _log_event({"event_log_path": str(DEFAULT_EVENT_LOG_PATH)}, "campaign_autopilot", {"achieved": (autopilot.get("final_status") or {}).get("audit", {}).get("achieved")})

    finalize = finalize_alpha_research_results(
        ledger_path=ledger_path,
        checked_path=checked_path,
        final_ledger_path=final_ledger_path,
        report_path=report_path,
        csv_path=csv_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=True,
        require_unique_expression=True,
    )
    _log_event({"event_log_path": str(DEFAULT_EVENT_LOG_PATH)}, "campaign_finalize", {"achieved": finalize.get("achieved")})

    return {
        "success": True,
        "achieved": bool((finalize.get("audit") or {}).get("achieved")),
        "preflight": preflight,
        "start": start,
        "autopilot": autopilot,
        "finalize": finalize,
    }


def run_alpha_research_autopilot(
    max_iterations: int = 20,
    max_new_batches: int = 1,
    max_pending_batches: int = 5,
    pending_timeout_minutes: float = 45.0,
    sleep_seconds: float = 0.0,
    adapt_every: int = 5,
    import_existing_first: bool = True,
    import_existing_pages: int = 2,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a bounded research loop until audit passes or iteration limit is reached."""
    import time

    path = _resolve_state_path(state_path)
    if not path.exists():
        start_alpha_research_run(state_path=str(path))

    state = _load_state(path)
    config = state.get("config", {})
    actions: List[Dict[str, Any]] = []

    if import_existing_first:
        for stage in ("IS", "OS"):
            try:
                imported = import_existing_user_alphas(
                    stage=stage,
                    max_pages=import_existing_pages,
                    min_sharpe_for_submission_check=float(config.get("min_sharpe", 1.0)),
                    ledger_path=config.get("ledger_path"),
                )
                actions.append({
                    "type": "import_existing",
                    "stage": stage,
                    "imported_count": imported.get("imported_count", 0),
                    "skipped_count": imported.get("skipped_count", 0),
                })
                _log_event(state, "import_existing", actions[-1])
            except Exception as exc:
                actions.append({
                    "type": "import_existing",
                    "stage": stage,
                    "error": str(exc),
                })
                _log_event(state, "import_existing_error", actions[-1])

    pre_status = get_alpha_research_run_status(state_path=str(path))
    if (pre_status.get("audit") or {}).get("achieved") is True:
        exports = _export_completion_artifacts(config)
        return {
            "success": True,
            "state_path": str(path),
            "iterations_requested": max_iterations,
            "actions": actions,
            "final_status": pre_status,
            "exports": exports,
        }

    final_status: Dict[str, Any] = {}
    for iteration in range(1, max_iterations + 1):
        step_result = step_alpha_research_run(
            max_new_batches=max_new_batches,
            poll_existing=True,
            max_pending_batches=max_pending_batches,
            pending_timeout_minutes=pending_timeout_minutes,
            state_path=str(path),
        )
        audit = step_result.get("audit") or {}
        actions.append({
            "type": "iteration",
            "iteration": iteration,
            "step_actions": step_result.get("actions", []),
            "qualified_count": audit.get("qualified_count"),
            "achieved": audit.get("achieved"),
        })
        _log_event(state, "autopilot_iteration", actions[-1])
        final_status = step_result

        if audit.get("achieved") is True:
            break

        if adapt_every > 0 and iteration % adapt_every == 0:
            adaptation = adapt_alpha_research_run(state_path=str(path))
            actions.append({
                "type": "adapt",
                "iteration": iteration,
                "applied": adaptation.get("applied", []),
            })
            _log_event(state, "autopilot_adapt", actions[-1])

        if sleep_seconds > 0 and iteration < max_iterations:
            time.sleep(sleep_seconds)

    status = get_alpha_research_run_status(state_path=str(path))
    exports = _export_completion_artifacts(config) if (status.get("audit") or {}).get("achieved") is True else {}
    return {
        "success": True,
        "state_path": str(path),
        "iterations_requested": max_iterations,
        "actions": actions,
        "final_status": status,
        "last_step_result": final_status,
        "exports": exports,
    }


def _poll_pending_batches(state: Dict[str, Any], pending_timeout_minutes: float = 45.0) -> Dict[str, Any]:
    remaining = []
    actions = []
    for batch in state.get("pending_batches", []):
        if _batch_is_stale(batch, pending_timeout_minutes):
            state.setdefault("failed_batches", []).append({
                **batch,
                "failed_at": _now(),
                "error": f"Pending batch exceeded {pending_timeout_minutes} minutes",
            })
            actions.append({
                "type": "poll",
                "batch_id": batch.get("batch_id"),
                "status": "failed",
                "error": f"Pending batch exceeded {pending_timeout_minutes} minutes",
            })
            continue
        result = _poll_one_batch(batch)
        _record_batch_failures(state, batch, result)
        actions.append({
            "type": "poll",
            "batch_id": batch.get("batch_id"),
            "status": result.get("status"),
            "recorded_count": result.get("recorded_count", 0),
            "failed_count": result.get("failed_count", 0),
            "failure_categories": result.get("failure_categories", {}),
            "error": result.get("error"),
        })

        if result.get("status") == "completed":
            state.setdefault("completed_batches", []).append({
                **batch,
                "completed_at": _now(),
                "recorded_count": result.get("recorded_count", 0),
            })
        elif result.get("status") == "failed":
            state.setdefault("failed_batches", []).append({
                **batch,
                "failed_at": _now(),
                "error": result.get("error", "Unknown polling failure"),
            })
        else:
            remaining.append(batch)

    state["pending_batches"] = remaining
    return {"actions": actions}


def _poll_one_batch(batch: Dict[str, Any]) -> Dict[str, Any]:
    from brain_mcp.client import brain_client

    brain_client.ensure_authenticated()
    location = batch.get("multisimulation_location") or batch.get("multisimulation_id")
    if not location:
        return {"status": "failed", "error": "Batch missing multisimulation location"}
    if not str(location).startswith("http"):
        location = f"{brain_client.base_url}/simulations/{location}"

    response = brain_client.session.get(location)
    if response.status_code != 200:
        error = f"HTTP {response.status_code}: {response.text[:300]}"
        return {
            "status": "running" if response.status_code in (202, 429) else "failed",
            "error": error,
            "failure_categories": {_classify_simulation_error(error): 1},
            "failed_count": 1,
        }

    data = response.json() if response.text else {}
    children = data.get("children") or []
    if not children:
        return {"status": "running"}

    alpha_results = []
    submission_checks_by_alpha_id: Dict[str, Any] = {}
    pending = 0
    failed = 0
    failure_categories: Dict[str, int] = {}
    for child in children:
        child_url = child if str(child).startswith("http") else f"{brain_client.base_url}/simulations/{child}"
        child_resp = brain_client.session.get(child_url)
        if child_resp.status_code != 200:
            failed += 1
            error = f"HTTP {child_resp.status_code}: {child_resp.text[:300]}"
            category = _classify_simulation_error(error)
            failure_categories[category] = failure_categories.get(category, 0) + 1
            alpha_results.append({"location": child_url, "error": error, "error_category": category})
            continue

        retry_after = _retry_after_value(child_resp.headers.get("Retry-After", 0))
        if retry_after and retry_after > 0:
            pending += 1
            continue

        child_data = child_resp.json() if child_resp.text else {}
        alpha_id = child_data.get("alpha")
        if not alpha_id:
            failed += 1
            error = child_data.get("error") or child_data.get("message") or "No alpha id in completed child"
            category = _classify_simulation_error(str(error))
            failure_categories[category] = failure_categories.get(category, 0) + 1
            alpha_results.append({
                "location": child_url,
                "error": str(error),
                "error_category": category,
                "raw": child_data,
            })
            continue

        detail_resp = brain_client.session.get(f"{brain_client.base_url}/alphas/{alpha_id}")
        if detail_resp.status_code == 200:
            details = detail_resp.json() if detail_resp.text else {}
            if _should_run_submission_check(batch, details):
                try:
                    submission_checks_by_alpha_id[alpha_id] = brain_client.get_submission_check(alpha_id)
                except Exception as check_error:
                    submission_checks_by_alpha_id[alpha_id] = {
                        "all_passed": False,
                        "error": str(check_error),
                    }
            alpha_results.append({
                "alpha_id": alpha_id,
                "location": child_url,
                "details": details,
            })
        else:
            failed += 1
            error = f"Alpha details HTTP {detail_resp.status_code}: {detail_resp.text[:300]}"
            category = _classify_simulation_error(error)
            failure_categories[category] = failure_categories.get(category, 0) + 1
            alpha_results.append({"alpha_id": alpha_id, "location": child_url, "error": error, "error_category": category})

    if pending:
        return {"status": "running"}

    result_payload = {
        "success": True,
        "simulation_id": batch.get("multisimulation_id", ""),
        "alpha_results": alpha_results,
        "completed_count": len([item for item in alpha_results if "error" not in item]),
        "failed_count": failed,
    }
    record_result = record_multisimulation_results(
        multisimulation_result=result_payload,
        dataset_id=batch.get("dataset_id", ""),
        expressions=batch.get("expressions", []),
        settings=batch.get("settings", {}),
        source_template=batch.get("strategy_id", ""),
        submission_checks_by_alpha_id=submission_checks_by_alpha_id,
        ledger_path=(batch.get("config") or {}).get("ledger_path"),
    )
    return {
        "status": "completed",
        "recorded_count": record_result.get("recorded_count", 0),
        "failed_count": failed,
        "failure_categories": failure_categories,
    }


def _next_batch_candidate(state: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_datasets(state)
    config = state["config"]
    strategies = config.get("strategy_ids") or DEFAULT_STRATEGY_IDS
    submitted = set(state.get("submitted_keys", []))

    while True:
        _ensure_field_candidates(state)
        fields = state.get("field_candidates", [])
        if state.get("field_cursor", 0) >= len(fields):
            return {"error": "No more field candidates available. Add dataset_ids/search terms or increase limits."}

        field = fields[state["field_cursor"]]
        while state.get("strategy_cursor", 0) < len(strategies):
            strategy_id = strategies[state["strategy_cursor"]]
            state["strategy_cursor"] += 1
            key = _batch_key(field.get("dataset_id", ""), field.get("field_id", ""), strategy_id)
            if key in submitted:
                continue
            if _candidate_is_blacklisted(state, field, strategy_id):
                state.setdefault("submitted_keys", []).append(key)
                state.setdefault("failed_batches", []).append({
                    "key": key,
                    "dataset_id": field.get("dataset_id", ""),
                    "field_id": field.get("field_id", ""),
                    "field_type": field.get("type", ""),
                    "strategy_id": strategy_id,
                    "failed_at": _now(),
                    "error": "Skipped blacklisted field/template combination after repeated failures",
                })
                submitted.add(key)
                continue

            variants = build_alpha_variants(
                field_id=field.get("field_id", ""),
                strategy_id=strategy_id,
                dataset_id=field.get("dataset_id", ""),
                field_type=field.get("type") or "MATRIX",
                max_variants=8,
            )
            if variants.get("error"):
                return variants
            expressions = variants.get("alpha_expressions", [])
            if len(expressions) != 8:
                return {"error": "Variant builder must return exactly 8 expressions", "variant_count": len(expressions)}
            duplicate_hashes = _duplicate_expression_hashes(state, expressions)
            if duplicate_hashes:
                state.setdefault("submitted_keys", []).append(key)
                state.setdefault("failed_batches", []).append({
                    "key": key,
                    "dataset_id": field.get("dataset_id", ""),
                    "field_id": field.get("field_id", ""),
                    "strategy_id": strategy_id,
                    "failed_at": _now(),
                    "error": f"Duplicate expressions skipped: {', '.join(duplicate_hashes[:5])}",
                })
                submitted.add(key)
                continue
            missing_operators = _missing_operators(state, variants.get("required_operators", []))
            if missing_operators:
                state.setdefault("submitted_keys", []).append(key)
                state.setdefault("failed_batches", []).append({
                    "key": key,
                    "dataset_id": field.get("dataset_id", ""),
                    "field_id": field.get("field_id", ""),
                    "strategy_id": strategy_id,
                    "failed_at": _now(),
                    "error": f"Required operators unavailable: {', '.join(missing_operators)}",
                })
                submitted.add(key)
                continue

            return {
                "key": key,
                "dataset_id": field.get("dataset_id", ""),
                "field_id": field.get("field_id", ""),
                "field_name": field.get("name", ""),
                "field_type": field.get("type") or "",
                "strategy_id": strategy_id,
                "expressions": expressions,
                "required_operators": variants.get("required_operators", []),
            }

        state["field_cursor"] += 1
        state["strategy_cursor"] = 0


def _ensure_datasets(state: Dict[str, Any]) -> None:
    if state.get("datasets"):
        return

    from brain_mcp.client import brain_client

    config = state["config"]
    datasets = []
    if config.get("dataset_ids"):
        datasets = [{"id": dataset_id, "name": dataset_id} for dataset_id in config["dataset_ids"]]
    else:
        for search in config.get("dataset_search_terms") or [""]:
            response = brain_client.get_datasets(
                instrument_type=config["instrument_type"],
                region=config["region"],
                delay=config["delay"],
                universe=config["universe"],
                search=search or None,
            )
            for item in _items(response):
                dataset_id = str(item.get("id") or "").strip()
                if dataset_id:
                    datasets.append({"id": dataset_id, "name": item.get("name") or dataset_id})
            if len(_dedupe_by_id(datasets)) >= int(config.get("max_datasets", 30)):
                break

    state["datasets"] = _dedupe_by_id(datasets)[: int(config.get("max_datasets", 30))]


def _ensure_field_candidates(state: Dict[str, Any]) -> None:
    if state.get("field_cursor", 0) < len(state.get("field_candidates", [])):
        return

    from brain_mcp.client import brain_client

    config = state["config"]
    datasets = state.get("datasets", [])
    max_fields = int(config.get("max_fields_per_dataset", 50))
    page_limit = int(config.get("datafield_page_limit", 50))
    max_pages = int(config.get("max_datafield_pages_per_dataset", 3))
    data_types = config.get("data_types") or [config.get("data_type", "MATRIX")]
    while state.get("dataset_cursor", 0) < len(datasets):
        dataset = datasets[state["dataset_cursor"]]
        state["dataset_cursor"] += 1
        found = []
        for data_type in data_types:
            for search in config.get("field_search_terms") or [""]:
                for page in range(max_pages):
                    response = brain_client.get_datafields(
                        instrument_type=config["instrument_type"],
                        region=config["region"],
                        delay=config["delay"],
                        universe=config["universe"],
                        dataset_id=dataset.get("id"),
                        data_type=data_type,
                        search=search or None,
                        limit=page_limit,
                        offset=page * page_limit,
                    )
                    page_items = _items(response)
                    for item in page_items:
                        field_id = str(item.get("id") or "").strip()
                        if field_id:
                            found.append({
                                "dataset_id": dataset.get("id"),
                                "field_id": field_id,
                                "name": item.get("name") or field_id,
                                "type": item.get("type") or data_type,
                            })
                    if len(_dedupe_fields(found)) >= max_fields:
                        break
                    if len(page_items) < page_limit:
                        break
                if len(_dedupe_fields(found)) >= max_fields:
                    break
            if len(_dedupe_fields(found)) >= max_fields:
                break
        unique = _dedupe_fields(found)[:max_fields]
        if unique:
            _append_field_catalog(DEFAULT_FIELD_CATALOG_PATH, unique)
            state.setdefault("field_candidates", []).extend(unique)
            return


def _submit_batch(state: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
    from brain_mcp.client import brain_client

    config = state["config"]
    brain_client.ensure_authenticated()
    profile = _simulation_settings_profile(config.get("settings_profile", "balanced"))
    settings = {
        "instrumentType": config["instrument_type"],
        "region": config["region"],
        "universe": config["universe"],
        "delay": config["delay"],
        "decay": profile.get("decay", config["decay"]),
        "neutralization": profile.get("neutralization", config["neutralization"]),
        "truncation": profile.get("truncation", config["truncation"]),
        "pasteurization": profile.get("pasteurization", config["pasteurization"]),
        "unitHandling": profile.get("unit_handling", config["unit_handling"]),
        "nanHandling": profile.get("nan_handling", config["nan_handling"]),
        "language": "FASTEXPR",
        "visualization": False,
        "testPeriod": "P0Y0M",
        "maxTrade": profile.get("max_trade", config["max_trade"]),
    }
    record_settings = {
        **settings,
        "settings_profile": config.get("settings_profile", "balanced"),
        "field_type": candidate.get("field_type", ""),
    }
    payload = [
        {
            "type": "REGULAR",
            "settings": settings,
            "regular": expression,
        }
        for expression in candidate["expressions"]
    ]

    response = brain_client.session.post(f"{brain_client.base_url}/simulations", json=payload)
    if response.status_code != 201:
        return {
            "type": "submit",
            "success": False,
            "key": candidate["key"],
            "error": f"Failed to create multisimulation. HTTP {response.status_code}: {response.text[:300]}",
        }

    location = response.headers.get("Location", "")
    if location.startswith("/"):
        location = f"{brain_client.base_url}{location}"
    multisimulation_id = location.rstrip("/").split("/")[-1] if location else ""
    batch = {
        "batch_id": f"batch_{len(state.get('submitted_keys', [])) + 1:06d}",
        "key": candidate["key"],
        "dataset_id": candidate["dataset_id"],
        "field_id": candidate["field_id"],
        "field_name": candidate.get("field_name", ""),
        "field_type": candidate.get("field_type", ""),
        "strategy_id": candidate["strategy_id"],
        "expressions": candidate["expressions"],
        "settings": record_settings,
        "multisimulation_id": multisimulation_id,
        "multisimulation_location": location,
        "submitted_at": _now(),
        "config": {"ledger_path": config.get("ledger_path")},
        "run_submission_checks": config.get("run_submission_checks", True),
        "submission_check_min_sharpe": config.get("submission_check_min_sharpe", config.get("min_sharpe", 1.0)),
    }
    state.setdefault("submitted_keys", []).append(candidate["key"])
    _remember_expression_hashes(state, candidate["expressions"])
    state.setdefault("pending_batches", []).append(batch)
    return {
        "type": "submit",
        "success": True,
        "batch_id": batch["batch_id"],
        "key": candidate["key"],
        "dataset_id": candidate["dataset_id"],
        "field_id": candidate["field_id"],
        "strategy_id": candidate["strategy_id"],
        "multisimulation_id": multisimulation_id,
        "multisimulation_location": location,
    }


def _record_failed_batch(state: Dict[str, Any], candidate: Dict[str, Any], error: str) -> None:
    state.setdefault("submitted_keys", []).append(candidate.get("key", ""))
    _remember_expression_hashes(state, candidate.get("expressions", []))
    state.setdefault("failed_batches", []).append({
        "key": candidate.get("key", ""),
        "dataset_id": candidate.get("dataset_id", ""),
        "field_id": candidate.get("field_id", ""),
        "strategy_id": candidate.get("strategy_id", ""),
        "failed_at": _now(),
        "error": error,
    })


def _new_batch_budget_capacity(state: Dict[str, Any]) -> int:
    config = state.get("config") or {}
    budget = config.get("max_new_batches_per_run")
    if budget is None:
        return 10**9
    try:
        budget_int = int(budget)
    except (TypeError, ValueError):
        return 10**9
    if budget_int <= 0:
        return 0
    used = int(state.get("new_batches_submitted") or 0)
    return max(budget_int - used, 0)


def _record_batch_failures(state: Dict[str, Any], batch: Dict[str, Any], result: Dict[str, Any]) -> None:
    categories = result.get("failure_categories") or {}
    if not categories:
        return

    failure_patterns = state.setdefault("failure_patterns", {})
    blacklisted = set(state.get("blacklisted_patterns") or [])
    for category, count in categories.items():
        key = _failure_pattern_key(batch, category)
        current = int(failure_patterns.get(key, 0)) + int(count or 0)
        failure_patterns[key] = current
        if current >= 2:
            blacklisted.add(key)
    state["blacklisted_patterns"] = sorted(blacklisted)


def _candidate_is_blacklisted(state: Dict[str, Any], field: Dict[str, Any], strategy_id: str) -> bool:
    blacklisted = set(state.get("blacklisted_patterns") or [])
    if not blacklisted:
        return False
    probe_batch = {
        "dataset_id": field.get("dataset_id", ""),
        "field_id": field.get("field_id", ""),
        "field_type": field.get("type", ""),
        "strategy_id": strategy_id,
    }
    for category in ("operator", "syntax", "field", "unit", "permission", "unknown"):
        if _failure_pattern_key(probe_batch, category) in blacklisted:
            return True
    return False


def _failure_pattern_key(batch: Dict[str, Any], category: str) -> str:
    return "|".join([
        str(batch.get("dataset_id") or ""),
        str(batch.get("field_id") or ""),
        str(batch.get("field_type") or ""),
        str(batch.get("strategy_id") or ""),
        str(category or "unknown"),
    ])


def _top_failure_patterns(state: Dict[str, Any], limit: int = 10) -> List[Dict[str, Any]]:
    patterns = state.get("failure_patterns") or {}
    rows = []
    for key, count in sorted(patterns.items(), key=lambda item: int(item[1]), reverse=True)[:limit]:
        parts = str(key).split("|")
        rows.append({
            "dataset_id": parts[0] if len(parts) > 0 else "",
            "field_id": parts[1] if len(parts) > 1 else "",
            "field_type": parts[2] if len(parts) > 2 else "",
            "strategy_id": parts[3] if len(parts) > 3 else "",
            "category": parts[4] if len(parts) > 4 else "unknown",
            "count": count,
            "blacklisted": key in set(state.get("blacklisted_patterns") or []),
        })
    return rows


def _classify_simulation_error(error: str) -> str:
    text = str(error or "").lower()
    if "operator" in text or "unknown function" in text or "function" in text:
        return "operator"
    if "syntax" in text or "parse" in text or "unexpected" in text:
        return "syntax"
    if "field" in text or "data field" in text or "not found" in text:
        return "field"
    if "unit" in text or "incompatible" in text:
        return "unit"
    if "permission" in text or "forbidden" in text or "unauthorized" in text or "403" in text or "401" in text:
        return "permission"
    if "nan" in text or "null" in text:
        return "nan"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "limit" in text or "429" in text or "rate" in text:
        return "rate_limit"
    return "unknown"


def _items(response: Any) -> List[Dict[str, Any]]:
    if isinstance(response, dict):
        for key in ("results", "data", "items", "operators"):
            value = response.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if isinstance(response.get("records"), list):
            return [item for item in response["records"] if isinstance(item, dict)]
    if isinstance(response, list):
        return [item for item in response if isinstance(item, dict)]
    return []


def _settings_combo_supported(
    options: Dict[str, Any],
    instrument_type: str,
    region: str,
    universe: str,
    delay: int,
) -> bool:
    rows = options.get("instrument_options") if isinstance(options, dict) else []
    if not isinstance(rows, list) or not rows:
        return False
    for row in rows:
        if row.get("InstrumentType") != instrument_type:
            continue
        if row.get("Region") != region:
            continue
        if str(row.get("Delay")) != str(delay):
            continue
        universes = row.get("Universe") or []
        if universe in universes:
            return True
    return False


def _operator_names_from_response(response: Any) -> set:
    names = set()
    for item in _items(response):
        name = item.get("name") or item.get("id") or item.get("operator")
        if not name:
            continue
        status = str(item.get("status") or item.get("permission") or "ENABLED").upper()
        if "DISABLED" in status or "UNAVAILABLE" in status:
            continue
        names.add(str(name))
    return names


def _required_operators_for_strategies(strategy_ids: List[str], data_types: List[str]) -> set:
    required = set()
    strategy_set = set(strategy_ids)
    for template in STRATEGY_TEMPLATES:
        if template.get("id") in strategy_set:
            required.update(template.get("required_operators") or [])
    if any(str(item).upper() == "VECTOR" for item in data_types):
        required.add("vec_avg")
    return required


def _preflight_datasets(
    brain_client: Any,
    dataset_ids: List[str],
    dataset_search_terms: List[str],
    instrument_type: str,
    region: str,
    universe: str,
    delay: int,
    max_dataset_checks: int,
) -> List[Dict[str, Any]]:
    if dataset_ids:
        return [{"id": dataset_id, "name": dataset_id} for dataset_id in dataset_ids[:max_dataset_checks]]

    datasets: List[Dict[str, Any]] = []
    for search in dataset_search_terms:
        response = brain_client.get_datasets(
            instrument_type=instrument_type,
            region=region,
            delay=delay,
            universe=universe,
            search=search or None,
        )
        for item in _items(response):
            dataset_id = str(item.get("id") or "").strip()
            if dataset_id:
                datasets.append({"id": dataset_id, "name": item.get("name") or dataset_id})
        datasets = _dedupe_by_id(datasets)
        if len(datasets) >= max_dataset_checks:
            break
    return datasets[:max_dataset_checks]


def _should_run_submission_check(batch: Dict[str, Any], details: Dict[str, Any]) -> bool:
    if not batch.get("run_submission_checks", True):
        return False
    threshold = float(batch.get("submission_check_min_sharpe", 1.0))
    sharpe = extract_alpha_metrics(details).get("sharpe")
    return sharpe is not None and float(sharpe) > threshold


def _missing_operators(state: Dict[str, Any], required_operators: List[str]) -> List[str]:
    names = _available_operator_names(state)
    if not names:
        return []
    return [name for name in required_operators if name not in names]


def _available_operator_names(state: Dict[str, Any]) -> set:
    if "operator_names" in state:
        return set(state.get("operator_names") or [])

    from brain_mcp.client import brain_client

    response = brain_client.get_operators()
    names = set()
    for item in _items(response):
        name = item.get("name") or item.get("id") or item.get("operator")
        if not name:
            continue
        status = str(item.get("status") or item.get("permission") or "ENABLED").upper()
        if "DISABLED" in status or "UNAVAILABLE" in status:
            continue
        names.add(str(name))
    state["operator_names"] = sorted(names)
    return names


def _retry_after_value(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _batch_is_stale(batch: Dict[str, Any], pending_timeout_minutes: float) -> bool:
    if pending_timeout_minutes <= 0:
        return False
    submitted_at = batch.get("submitted_at")
    if not submitted_at:
        return False
    try:
        submitted = datetime.fromisoformat(str(submitted_at).replace("Z", "+00:00"))
        age_seconds = (datetime.now(timezone.utc) - submitted).total_seconds()
        return age_seconds > pending_timeout_minutes * 60.0
    except Exception:
        return False


def _duplicate_expression_hashes(state: Dict[str, Any], expressions: List[str]) -> List[str]:
    seen = set(state.get("submitted_expression_hashes") or [])
    seen.update(_ledger_expression_hashes((state.get("config") or {}).get("ledger_path")))
    duplicates = []
    for expression in expressions:
        expr_hash = expression_fingerprint(expression)
        if expr_hash and expr_hash in seen:
            duplicates.append(expr_hash)
    return duplicates


def _remember_expression_hashes(state: Dict[str, Any], expressions: List[str]) -> None:
    hashes = set(state.get("submitted_expression_hashes") or [])
    for expression in expressions:
        expr_hash = expression_fingerprint(expression)
        if expr_hash:
            hashes.add(expr_hash)
    state["submitted_expression_hashes"] = sorted(hashes)


def _ledger_expression_hashes(ledger_path: Optional[str]) -> set:
    path = Path(ledger_path or "alpha_research/ledger.jsonl")
    if not path.exists():
        return set()
    hashes = set()
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            expr_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
            if expr_hash:
                hashes.add(expr_hash)
    return hashes


def _simulation_settings_profile(name: str) -> Dict[str, Any]:
    profiles = {
        "balanced": {},
        "conservative": {
            "decay": 4.0,
            "neutralization": "INDUSTRY",
            "truncation": 0.01,
            "pasteurization": "ON",
            "unit_handling": "VERIFY",
            "nan_handling": "OFF",
            "max_trade": "OFF",
        },
        "low_turnover": {
            "decay": 6.0,
            "neutralization": "INDUSTRY",
            "truncation": 0.01,
            "pasteurization": "ON",
            "unit_handling": "VERIFY",
            "nan_handling": "OFF",
            "max_trade": "OFF",
        },
        "diversified": {
            "decay": 3.0,
            "neutralization": "SUBINDUSTRY",
            "truncation": 0.01,
            "pasteurization": "ON",
            "unit_handling": "VERIFY",
            "nan_handling": "OFF",
            "max_trade": "OFF",
        },
    }
    return profiles.get(str(name or "balanced").lower(), {})


def _profile_from_recommendation(recommendation: Dict[str, Any]) -> Optional[str]:
    command = str(recommendation.get("suggested_command") or "")
    for profile in ("low_turnover", "conservative", "diversified", "balanced"):
        if profile in command:
            return profile
    return recommendation.get("suggested_profile")


def _prioritize_datasets(state: Dict[str, Any], dataset_ids: List[str]) -> None:
    config = state["config"]
    current_config_ids = list(config.get("dataset_ids") or [])
    config["dataset_ids"] = _ordered_unique(dataset_ids + current_config_ids)

    current = list(state.get("datasets") or [])
    by_id = {item.get("id"): item for item in current if item.get("id")}
    prioritized = []
    for dataset_id in dataset_ids:
        prioritized.append(by_id.get(dataset_id) or {"id": dataset_id, "name": dataset_id})
    rest = [item for item in current if item.get("id") not in set(dataset_ids)]
    state["datasets"] = _dedupe_by_id(prioritized + rest)


def _prioritize_strategies(state: Dict[str, Any], strategy_ids: List[str]) -> None:
    config = state["config"]
    current = list(config.get("strategy_ids") or DEFAULT_STRATEGY_IDS)
    config["strategy_ids"] = _ordered_unique(strategy_ids + current)


def _ordered_unique(values: List[str]) -> List[str]:
    seen = set()
    output = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def _export_completion_artifacts(config: Dict[str, Any]) -> Dict[str, Any]:
    ledger_path = config.get("ledger_path")
    min_sharpe = float(config.get("min_sharpe", 1.0))
    target_count = int(config.get("target_count", 100))
    require_submission_pass = bool(config.get("require_submission_pass", True))
    report = export_alpha_research_report(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        ledger_path=ledger_path,
    )
    csv_result = export_qualified_alpha_csv(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        ledger_path=ledger_path,
    )
    return {
        "report": report,
        "csv": csv_result,
    }


def _read_jsonl_local(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def _write_jsonl_local(path: Path, records: Iterable[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_completion_marker(
    completion_marker_path: str,
    final_ledger_path: str,
    report_path: str,
    csv_path: str,
    evidence_path: str,
    audit: Dict[str, Any],
) -> Dict[str, Any]:
    path = Path(completion_marker_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    marker = {
        "completed_at": _now(),
        "achieved": True,
        "qualified_count": audit.get("qualified_count"),
        "target_count": audit.get("target_count"),
        "min_sharpe": audit.get("min_sharpe"),
        "require_submission_pass": audit.get("require_submission_pass"),
        "require_unique_expression": audit.get("require_unique_expression"),
        "final_ledger_path": final_ledger_path,
        "report_path": report_path,
        "csv_path": csv_path,
        "evidence_path": evidence_path,
    }
    path.write_text(json.dumps(marker, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {"path": str(path), "marker": marker}


def _log_event(state: Dict[str, Any], event_type: str, payload: Dict[str, Any]) -> None:
    path = Path(state.get("event_log_path") or DEFAULT_EVENT_LOG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "at": _now(),
        "event_type": event_type,
        "payload": payload,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def _append_field_catalog(path: Path, fields: Iterable[Dict[str, Any]]) -> None:
    existing = _read_field_catalog(path)
    changed = False
    for field in fields:
        field_id = str(field.get("field_id") or "").strip()
        dataset_id = str(field.get("dataset_id") or "").strip()
        if not field_id or not dataset_id:
            continue
        if field_id not in existing:
            existing[field_id] = {
                "field_id": field_id,
                "dataset_id": dataset_id,
                "name": field.get("name") or field_id,
                "type": field.get("type") or "",
            }
            changed = True
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_jsonl_local(path, existing.values())


def _read_field_catalog(path: Path) -> Dict[str, Dict[str, Any]]:
    records = _read_jsonl_local(path)
    catalog: Dict[str, Dict[str, Any]] = {}
    for record in records:
        field_id = str(record.get("field_id") or "").strip()
        if field_id:
            catalog[field_id] = record
    return catalog


def _infer_datasets_from_expression(expression: str, catalog: Dict[str, Dict[str, Any]]) -> List[str]:
    found = []
    padded_expression = f" {expression} "
    for field_id, record in catalog.items():
        if _expression_contains_field(padded_expression, field_id):
            dataset_id = str(record.get("dataset_id") or "").strip()
            if dataset_id:
                found.append(dataset_id)
    return sorted(set(found))


def _expression_contains_field(expression: str, field_id: str) -> bool:
    safe_chars = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
    start = 0
    while True:
        index = expression.find(field_id, start)
        if index < 0:
            return False
        before = expression[index - 1] if index > 0 else " "
        after_index = index + len(field_id)
        after = expression[after_index] if after_index < len(expression) else " "
        if before not in safe_chars and after not in safe_chars:
            return True
        start = after_index


def _record_passed_locally(record: Dict[str, Any]) -> bool:
    submission_check = record.get("submission_check")
    if isinstance(submission_check, dict) and submission_check.get("all_passed") is True:
        return True
    submission_gate = record.get("submission_gate")
    if isinstance(submission_gate, dict) and submission_gate.get("all_passed") is True:
        return True
    return False


def _first_dataset(record: Dict[str, Any]) -> str:
    datasets = record.get("datasets") or []
    if datasets:
        return str(datasets[0])
    return str(record.get("dataset_id") or "")


def _safe_label(value: str) -> str:
    text = str(value or "").strip()
    cleaned = []
    for char in text:
        if char.isalnum() or char in ("_", "-"):
            cleaned.append(char)
        else:
            cleaned.append("_")
    return "".join(cleaned).strip("_")[:32] or "unknown"


def _dedupe_by_id(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for item in items:
        item_id = item.get("id")
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        out.append(item)
    return out


def _dedupe_fields(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for item in items:
        key = (item.get("dataset_id"), item.get("field_id"))
        if not key[1] or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _batch_key(dataset_id: str, field_id: str, strategy_id: str) -> str:
    return f"{dataset_id}|{field_id}|{strategy_id}"


def _resolve_state_path(state_path: Optional[str] = None) -> Path:
    return Path(state_path) if state_path else DEFAULT_STATE_PATH


def _load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Research run state not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, ensure_ascii=False, sort_keys=True)


def _public_state(state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "run_id": state.get("run_id"),
        "status": state.get("status"),
        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
        "config": state.get("config", {}),
        "dataset_count": len(state.get("datasets", [])),
        "dataset_cursor": state.get("dataset_cursor", 0),
        "field_candidate_count": len(state.get("field_candidates", [])),
        "field_cursor": state.get("field_cursor", 0),
        "strategy_cursor": state.get("strategy_cursor", 0),
        "pending_batches": len(state.get("pending_batches", [])),
        "completed_batches": len(state.get("completed_batches", [])),
        "failed_batches": len(state.get("failed_batches", [])),
        "submitted_key_count": len(state.get("submitted_keys", [])),
        "failure_pattern_count": len(state.get("failure_patterns", {})),
        "blacklisted_pattern_count": len(state.get("blacklisted_patterns", [])),
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
