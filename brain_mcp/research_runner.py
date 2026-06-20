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
    analyze_submission_gate_failures,
    audit_alpha_next_batches,
    audit_alpha_research_completion,
    build_alpha_variants,
    compact_alpha_research_ledger,
    diagnose_alpha_research_ledger,
    export_alpha_completion_manifest,
    export_alpha_dataset_lineage_report,
    export_alpha_next_batch_plan,
    export_alpha_next_batches,
    export_alpha_provenance_report,
    export_alpha_research_report,
    export_alpha_evidence_bundle,
    export_alpha_submission_queue,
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
        "seed_batches": [],
        "seed_cursor": 0,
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
    min_priority_score: Optional[int] = None,
    max_low_priority_skips: int = 20,
    require_seed_audit_pass: bool = False,
    state_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Advance a research run by polling and optionally submitting new batches."""
    path = _resolve_state_path(state_path)
    state = _load_state(path)
    config = state["config"]

    actions: List[Dict[str, Any]] = []
    status = state.get("status")
    if status == "paused":
        return {
            "success": False,
            "error": "Run is paused. Use control_alpha_research_run(action='resume') before stepping.",
            "state": _public_state(state),
        }
    if status == "stopped":
        return {
            "success": False,
            "error": "Run is stopped. Use control_alpha_research_run(action='reactivate') before stepping.",
            "state": _public_state(state),
        }
    if status not in ("active", "target_reached"):
        return {"success": False, "error": f"Run is not active: {status}", "state": _public_state(state)}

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

    if require_seed_audit_pass:
        seed_gate = _seed_audit_gate_status(state)
        if not seed_gate.get("passed"):
            action = {
                "type": "seed_audit_gate",
                "success": False,
                "error": "Seed audit gate failed; refusing to submit seed batches.",
                "seed_gate": seed_gate,
            }
            actions.append(action)
            _log_event(state, "seed_audit_gate_failed", action)
            state["updated_at"] = _now()
            _save_state(path, state)
            summary = summarize_alpha_ledger(
                min_sharpe=float(config["min_sharpe"]),
                target_count=int(config["target_count"]),
                ledger_path=config.get("ledger_path"),
            )
            return {
                "success": False,
                "state_path": str(path),
                "actions": actions,
                "summary": summary,
                "state": _public_state(state),
            }

    submitted = 0
    low_priority_skips = 0
    while submitted < effective_new_batches:
        candidate = _next_batch_candidate(state)
        if candidate.get("error"):
            actions.append({"type": "candidate_error", **candidate})
            _log_event(state, "candidate_error", candidate)
            break
        if min_priority_score is not None:
            priority_score = int(candidate.get("priority_score") or 0)
            if priority_score < int(min_priority_score):
                low_priority_skips += 1
                skip_action = {
                    "type": "skip_low_priority",
                    "key": candidate.get("key"),
                    "dataset_id": candidate.get("dataset_id"),
                    "field_id": candidate.get("field_id"),
                    "strategy_id": candidate.get("strategy_id"),
                    "priority_score": priority_score,
                    "min_priority_score": int(min_priority_score),
                    "risk_flags": candidate.get("risk_flags", []),
                    "priority_reasons": candidate.get("priority_reasons", []),
                }
                actions.append(skip_action)
                _record_failed_batch(
                    state,
                    candidate,
                    f"Skipped by min_priority_score={int(min_priority_score)}; priority_score={priority_score}",
                )
                _log_event(state, "skip_low_priority", skip_action)
                if low_priority_skips >= max_low_priority_skips:
                    actions.append({
                        "type": "throttle",
                        "reason": "Maximum low-priority skip limit reached.",
                        "max_low_priority_skips": max_low_priority_skips,
                    })
                    break
                continue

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
        "seed_batch_count": len(state.get("seed_batches", [])),
        "seed_cursor": state.get("seed_cursor", 0),
        "seed_audit_passed": (state.get("seed_audit_status") or {}).get("passed"),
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


def preview_alpha_research_batches(
    max_batches: int = 10,
    state_path: Optional[str] = None,
    output_path: Optional[str] = None,
    include_expressions: bool = True,
) -> Dict[str, Any]:
    """Preview upcoming alpha research batches from local run state without API calls."""
    path = _resolve_state_path(state_path)
    if not path.exists():
        return {"success": False, "error": f"Research run state not found: {path}", "state_path": str(path)}

    state = _load_state(path)
    config = state.get("config") or {}
    fields = list(state.get("field_candidates") or [])
    strategies = list(config.get("strategy_ids") or DEFAULT_STRATEGY_IDS)
    if max_batches <= 0:
        return {"success": False, "error": "max_batches must be positive", "state_path": str(path)}
    seed_has_remaining = int(state.get("seed_cursor") or 0) < len(state.get("seed_batches") or [])
    if not fields and not seed_has_remaining:
        return {
            "success": True,
            "state_path": str(path),
            "generated_count": 0,
            "batches": [],
            "skipped": [],
            "reason": "No local field_candidates are available. Run a bounded step/preflight discovery before previewing batches.",
            "state": _public_state(state),
        }

    submitted = set(state.get("submitted_keys") or [])
    planned_keys = set()
    score_context = _preview_score_context(
        ledger_path=config.get("ledger_path"),
        min_sharpe=float(config.get("min_sharpe", 1.0)),
    )
    batches: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    seed_preview = _preview_seed_batch_candidates(
        state=state,
        submitted=submitted,
        planned_keys=planned_keys,
        max_batches=max_batches,
        include_expressions=include_expressions,
    )
    batches.extend(seed_preview["batches"])
    skipped.extend(seed_preview["skipped"])
    field_index = int(state.get("field_cursor") or 0)
    strategy_index = int(state.get("strategy_cursor") or 0)

    while field_index < len(fields) and len(batches) < max_batches:
        field = fields[field_index]
        local_strategy_index = strategy_index if field_index == int(state.get("field_cursor") or 0) else 0
        while local_strategy_index < len(strategies) and len(batches) < max_batches:
            strategy_id = strategies[local_strategy_index]
            local_strategy_index += 1
            key = _batch_key(field.get("dataset_id", ""), field.get("field_id", ""), strategy_id)
            if key in submitted or key in planned_keys:
                skipped.append({"key": key, "reason": "already_submitted_or_planned"})
                continue
            if _candidate_is_blacklisted(state, field, strategy_id):
                skipped.append({"key": key, "reason": "blacklisted_failure_pattern"})
                continue

            variants = build_alpha_variants(
                field_id=field.get("field_id", ""),
                strategy_id=strategy_id,
                dataset_id=field.get("dataset_id", ""),
                field_type=field.get("type") or "MATRIX",
                max_variants=8,
            )
            if variants.get("error"):
                skipped.append({"key": key, "reason": "variant_error", "error": variants.get("error")})
                continue

            expressions = variants.get("alpha_expressions") or []
            if len(expressions) != 8:
                skipped.append({"key": key, "reason": "invalid_variant_count", "variant_count": len(expressions)})
                continue

            duplicate_hashes = _duplicate_expression_hashes(state, expressions)
            if duplicate_hashes:
                skipped.append({
                    "key": key,
                    "reason": "duplicate_expression",
                    "duplicate_hashes": duplicate_hashes[:5],
                })
                continue

            local_operator_names = set(state.get("operator_names") or [])
            missing_operators = [
                name for name in variants.get("required_operators", [])
                if local_operator_names and name not in local_operator_names
            ]
            if missing_operators:
                skipped.append({
                    "key": key,
                    "reason": "missing_operators",
                    "missing_operators": missing_operators,
                })
                continue

            score = _score_preview_candidate(
                context=score_context,
                field=field,
                strategy_id=strategy_id,
                field_type=field.get("type") or "",
                operator_cache_available=bool(local_operator_names),
            )
            planned_keys.add(key)
            item = {
                "order": len(batches) + 1,
                "key": key,
                "dataset_id": field.get("dataset_id", ""),
                "field_id": field.get("field_id", ""),
                "field_name": field.get("name", ""),
                "field_type": field.get("type") or "",
                "strategy_id": strategy_id,
                "expression_count": len(expressions),
                "required_operators": variants.get("required_operators", []),
                "operator_check": "checked_local_cache" if local_operator_names else "skipped_no_local_operator_cache",
                "priority_score": score["score"],
                "priority_reasons": score["reasons"],
                "risk_flags": score["risk_flags"],
                "settings_profile": config.get("settings_profile", "balanced"),
                "reason": "next_unsubmitted_non_blacklisted_non_duplicate_candidate",
            }
            if include_expressions:
                item["expressions"] = expressions
            batches.append(item)

        field_index += 1
        strategy_index = 0

    result = {
        "success": True,
        "state_path": str(path),
        "output_path": output_path,
        "generated_count": len(batches),
        "requested_count": max_batches,
        "batches": batches,
        "skipped": skipped[:100],
        "state": _public_state(state),
    }
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return result


def prime_alpha_research_run(
    state_path: Optional[str] = None,
    max_field_candidate_count: int = 200,
    max_discovery_rounds: int = 20,
    refresh_operator_cache: bool = False,
) -> Dict[str, Any]:
    """Populate local run state with operators, datasets, and fields without submitting simulations."""
    path = _resolve_state_path(state_path)
    if not path.exists():
        return {"success": False, "error": f"Research run state not found: {path}", "state_path": str(path)}

    state = _load_state(path)
    actions: List[Dict[str, Any]] = []
    if refresh_operator_cache:
        state.pop("operator_names", None)

    before_operator_count = len(state.get("operator_names") or [])
    operator_names = _available_operator_names(state)
    actions.append({
        "type": "operator_cache",
        "before_count": before_operator_count,
        "after_count": len(operator_names),
        "refreshed": refresh_operator_cache,
    })

    before_dataset_count = len(state.get("datasets") or [])
    _ensure_datasets(state)
    actions.append({
        "type": "dataset_discovery",
        "before_count": before_dataset_count,
        "after_count": len(state.get("datasets") or []),
    })

    previous_field_count = len(state.get("field_candidates") or [])
    rounds = 0
    while len(state.get("field_candidates") or []) < max_field_candidate_count and rounds < max_discovery_rounds:
        before_round_count = len(state.get("field_candidates") or [])
        before_dataset_cursor = int(state.get("dataset_cursor") or 0)
        _ensure_field_candidates(state)
        rounds += 1
        after_round_count = len(state.get("field_candidates") or [])
        after_dataset_cursor = int(state.get("dataset_cursor") or 0)
        if after_round_count == before_round_count and after_dataset_cursor == before_dataset_cursor:
            break

    state["updated_at"] = _now()
    _log_event(state, "prime", {
        "actions": actions,
        "field_candidates_before": previous_field_count,
        "field_candidates_after": len(state.get("field_candidates") or []),
        "rounds": rounds,
    })
    _save_state(path, state)
    return {
        "success": True,
        "state_path": str(path),
        "actions": actions,
        "operator_count": len(state.get("operator_names") or []),
        "dataset_count": len(state.get("datasets") or []),
        "field_candidate_count": len(state.get("field_candidates") or []),
        "field_candidates_added": len(state.get("field_candidates") or []) - previous_field_count,
        "rounds": rounds,
        "state": _public_state(state),
    }


def import_alpha_next_batches_to_run_state(
    batch_path: str = "alpha_research/next_batches.json",
    audit_path: str = "alpha_research/next_batches_audit.json",
    require_audit_pass: bool = False,
    state_path: Optional[str] = None,
    append: bool = True,
    reset_cursor: bool = True,
    max_batches: Optional[int] = None,
) -> Dict[str, Any]:
    """Import offline next-batches as priority seeds for subsequent live step/campaign runs."""
    path = _resolve_state_path(state_path)
    if not path.exists():
        return {"success": False, "error": f"Research run state not found: {path}", "state_path": str(path)}
    batch_file = Path(batch_path)
    if not batch_file.exists():
        return {
            "success": False,
            "error": f"Next batches file not found: {batch_file}",
            "suggested_command": "python scripts/alpha_research_runner.py next-batches",
        }
    try:
        payload = json.loads(batch_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"success": False, "error": f"Invalid next batches JSON: {exc}", "batch_path": str(batch_file)}

    audit_file = Path(audit_path)
    audit_status = _load_next_batches_audit_status(audit_file)
    if require_audit_pass and not audit_status.get("passed"):
        return {
            "success": False,
            "error": "Next batches audit has not passed.",
            "batch_path": str(batch_file),
            "audit_path": str(audit_file),
            "audit_status": audit_status,
            "suggested_command": "python scripts/alpha_research_runner.py next-batches-audit --require-operator-catalog",
        }

    state = _load_state(path)
    imported = []
    skipped = []
    existing_keys = {str(item.get("key") or "") for item in (state.get("seed_batches") or [])}
    limit = max_batches if max_batches is not None and max_batches >= 0 else None
    for batch in payload.get("batches") or []:
        if limit is not None and len(imported) >= limit:
            break
        dataset_id = str(batch.get("dataset_id") or "").strip()
        field_id = str(batch.get("field_id") or "").strip()
        strategy_id = str(batch.get("strategy_id") or "").strip()
        field_type = str(batch.get("field_type") or "MATRIX").strip() or "MATRIX"
        expressions = [str(item).strip() for item in (batch.get("alpha_expressions") or batch.get("expressions") or []) if str(item).strip()]
        key = str(batch.get("key") or "").strip() or _batch_key(dataset_id, field_id, strategy_id)
        if not dataset_id or not field_id or not strategy_id:
            skipped.append({"batch_id": batch.get("batch_id"), "reason": "missing_dataset_field_or_strategy"})
            continue
        if len(expressions) != 8:
            skipped.append({"batch_id": batch.get("batch_id"), "key": key, "reason": "expected_8_expressions", "expression_count": len(expressions)})
            continue
        if append and key in existing_keys:
            skipped.append({"batch_id": batch.get("batch_id"), "key": key, "reason": "already_seeded"})
            continue
        imported.append({
            "seed_batch_id": batch.get("batch_id") or f"seed_{len(imported) + 1:06d}",
            "key": key,
            "dataset_id": dataset_id,
            "field_id": field_id,
            "field_name": batch.get("field_name", ""),
            "field_type": field_type,
            "strategy_id": strategy_id,
            "strategy_name": batch.get("strategy_name", ""),
            "priority_score": batch.get("priority_score"),
            "priority_reasons": batch.get("source_reasons") or batch.get("priority_reasons") or ["imported_next_batches"],
            "risk_flags": batch.get("risk_flags") or [],
            "required_operators": batch.get("required_operators") or [],
            "expressions": expressions,
            "imported_at": _now(),
            "source_batch_path": str(batch_file),
        })
        existing_keys.add(key)

    state["seed_batches"] = (list(state.get("seed_batches") or []) + imported) if append else imported
    if reset_cursor:
        state["seed_cursor"] = 0
    else:
        state.setdefault("seed_cursor", 0)
    state["seed_audit_status"] = {
        "audit_path": str(audit_file),
        "require_audit_pass": require_audit_pass,
        "checked_at": _now(),
        "status": audit_status,
        "passed": audit_status.get("passed") is True,
    }
    state["updated_at"] = _now()
    _log_event(state, "import_next_batches", {
        "batch_path": str(batch_file),
        "audit_path": str(audit_file),
        "require_audit_pass": require_audit_pass,
        "audit_passed": audit_status.get("passed"),
        "append": append,
        "reset_cursor": reset_cursor,
        "imported_count": len(imported),
        "skipped_count": len(skipped),
    })
    _save_state(path, state)
    return {
        "success": True,
        "state_path": str(path),
        "batch_path": str(batch_file),
        "audit_path": str(audit_file),
        "require_audit_pass": require_audit_pass,
        "audit_status": audit_status,
        "append": append,
        "reset_cursor": reset_cursor,
        "imported_count": len(imported),
        "skipped_count": len(skipped),
        "seed_batch_count": len(state.get("seed_batches") or []),
        "seed_cursor": state.get("seed_cursor", 0),
        "imported": imported,
        "skipped": skipped,
        "state": _public_state(state),
    }


def _load_next_batches_audit_status(audit_file: Path) -> Dict[str, Any]:
    if not audit_file.exists():
        return {
            "exists": False,
            "passed": False,
            "reason": "audit_file_missing",
        }
    try:
        payload = json.loads(audit_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {
            "exists": True,
            "passed": False,
            "reason": "invalid_audit_json",
            "error": str(exc),
        }
    passed = payload.get("passed") is True
    return {
        "exists": True,
        "passed": passed,
        "reason": "passed" if passed else "audit_not_passed",
        "generated_at": payload.get("generated_at"),
        "batch_count": payload.get("batch_count"),
        "passed_batch_count": payload.get("passed_batch_count"),
        "expression_count": payload.get("expression_count"),
        "issue_counts": payload.get("issue_counts") or {},
    }


def _seed_audit_gate_status(state: Dict[str, Any]) -> Dict[str, Any]:
    seeds = list(state.get("seed_batches") or [])
    cursor = int(state.get("seed_cursor") or 0)
    remaining = max(len(seeds) - cursor, 0)
    audit_status = state.get("seed_audit_status") or {}
    passed = audit_status.get("passed") is True
    if remaining <= 0:
        return {
            "passed": True,
            "reason": "no_remaining_seed_batches",
            "seed_batch_count": len(seeds),
            "seed_cursor": cursor,
            "remaining_seed_batches": remaining,
            "seed_audit_status": audit_status,
        }
    return {
        "passed": passed,
        "reason": "seed_audit_passed" if passed else "remaining_seed_batches_without_passed_audit",
        "seed_batch_count": len(seeds),
        "seed_cursor": cursor,
        "remaining_seed_batches": remaining,
        "seed_audit_status": audit_status,
    }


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
    plan = export_alpha_next_batch_plan(
        output_path=plan_output_path,
        markdown_path=plan_markdown_path,
        ledger_path=ledger_path,
        field_catalog_path=field_catalog_path,
        operators_path=operators_path,
        exclude_unsupported_operators=exclude_unsupported_operators,
        target_count=target_count,
        min_sharpe=min_sharpe,
        max_datasets=max_datasets,
        max_templates=max_templates,
        max_fields=max_fields,
    )
    if not plan.get("success"):
        return {
            "success": False,
            "stage": "next_plan",
            "plan": plan,
            "suggested_command": "python scripts/alpha_research_runner.py prime",
        }

    batches = export_alpha_next_batches(
        plan_path=plan_output_path,
        output_path=batch_output_path,
        markdown_path=batch_markdown_path,
        max_batches=max_batches,
        max_variants=max_variants,
    )
    if not batches.get("success"):
        return {
            "success": False,
            "stage": "next_batches",
            "plan": plan,
            "batches": batches,
        }

    audit = audit_alpha_next_batches(
        batch_path=batch_output_path,
        output_path=audit_output_path,
        markdown_path=audit_markdown_path,
        operators_path=operators_path,
        expected_variants=max_variants,
        require_operator_catalog=require_operator_catalog,
    )
    import_result: Dict[str, Any] = {"skipped": True, "reason": "import_to_state_false"}
    if import_to_state:
        if require_audit_pass and audit.get("passed") is not True:
            import_result = {
                "success": False,
                "skipped": True,
                "reason": "audit_not_passed",
                "suggested_command": "python scripts/alpha_research_runner.py next-batches-audit --require-operator-catalog",
            }
        else:
            import_result = import_alpha_next_batches_to_run_state(
                batch_path=batch_output_path,
                audit_path=audit_output_path,
                require_audit_pass=require_audit_pass,
                state_path=state_path,
                append=not replace_seed_queue,
                reset_cursor=reset_cursor,
                max_batches=max_batches,
            )

    success = bool(plan.get("success"))
    success = success and bool(batches.get("success"))
    success = success and bool(audit.get("success"))
    success = success and (not require_audit_pass or audit.get("passed") is True)
    success = success and (not import_to_state or import_result.get("success") is True)
    return {
        "success": success,
        "stage": "complete" if success else "blocked",
        "state_path": str(_resolve_state_path(state_path)),
        "plan": plan,
        "batches": batches,
        "audit": audit,
        "import": import_result,
        "next_command": "python scripts/alpha_research_runner.py preview && python scripts/alpha_research_runner.py step --max-new-batches 1 --require-seed-audit-pass",
    }


def export_alpha_candidate_report(
    output_path: str = "alpha_research/candidate_report.json",
    state_path: Optional[str] = None,
    preview_batches: int = 100,
    min_priority_score: int = 50,
) -> Dict[str, Any]:
    """Export a local candidate-pool report from run state and preview scoring."""
    path = _resolve_state_path(state_path)
    if not path.exists():
        return {"success": False, "error": f"Research run state not found: {path}", "state_path": str(path)}

    state = _load_state(path)
    fields = state.get("field_candidates") or []
    datasets: Dict[str, Dict[str, Any]] = {}
    field_types: Dict[str, int] = {}
    for field in fields:
        dataset_id = str(field.get("dataset_id") or "")
        field_type = str(field.get("type") or "unknown")
        item = datasets.setdefault(dataset_id, {"field_count": 0, "field_types": {}})
        item["field_count"] += 1
        item["field_types"][field_type] = item["field_types"].get(field_type, 0) + 1
        field_types[field_type] = field_types.get(field_type, 0) + 1

    preview = preview_alpha_research_batches(
        max_batches=preview_batches,
        state_path=str(path),
        include_expressions=False,
    )
    preview_items = preview.get("batches") or []
    score_buckets = {"high": 0, "medium": 0, "low": 0}
    risk_flags: Dict[str, int] = {}
    template_counts: Dict[str, int] = {}
    dataset_preview_counts: Dict[str, int] = {}
    for item in preview_items:
        score = int(item.get("priority_score") or 0)
        if score >= 70:
            score_buckets["high"] += 1
        elif score >= min_priority_score:
            score_buckets["medium"] += 1
        else:
            score_buckets["low"] += 1
        dataset_id = str(item.get("dataset_id") or "")
        dataset_preview_counts[dataset_id] = dataset_preview_counts.get(dataset_id, 0) + 1
        template = str(item.get("strategy_id") or "unknown")
        template_counts[template] = template_counts.get(template, 0) + 1
        for flag in item.get("risk_flags") or []:
            risk_flags[flag] = risk_flags.get(flag, 0) + 1

    recommendations = []
    if not fields:
        recommendations.append({
            "action": "prime",
            "reason": "No local field candidates are available.",
            "command": "python scripts/alpha_research_runner.py prime --max-field-candidate-count 200",
        })
    if score_buckets["high"] == 0 and preview_items:
        recommendations.append({
            "action": "adapt_or_prime",
            "reason": "No high-priority preview batches are available.",
            "command": "python scripts/alpha_research_runner.py adapt",
        })
    if risk_flags.get("operator_cache_missing"):
        recommendations.append({
            "action": "refresh_operator_cache",
            "reason": "Preview scoring could not check operator availability from local cache.",
            "command": "python scripts/alpha_research_runner.py prime --refresh-operator-cache",
        })
    if len(datasets) < 5 and fields:
        recommendations.append({
            "action": "increase_dataset_diversity",
            "reason": "Candidate fields are concentrated in fewer than 5 datasets.",
            "command": "python scripts/alpha_research_runner.py start --overwrite --data-type MATRIX --data-type VECTOR",
        })

    report = {
        "generated_at": _now(),
        "state_path": str(path),
        "field_candidate_count": len(fields),
        "dataset_count": len(datasets),
        "field_types": field_types,
        "datasets": datasets,
        "preview_requested": preview_batches,
        "preview_generated": len(preview_items),
        "min_priority_score": min_priority_score,
        "score_buckets": score_buckets,
        "risk_flags": dict(sorted(risk_flags.items(), key=lambda item: (-item[1], item[0]))),
        "template_preview_counts": dict(sorted(template_counts.items(), key=lambda item: (-item[1], item[0]))),
        "dataset_preview_counts": dict(sorted(dataset_preview_counts.items(), key=lambda item: (-item[1], item[0]))),
        "preview": preview_items,
        "recommendations": recommendations,
    }
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "success": True,
        "report_path": str(out),
        "field_candidate_count": len(fields),
        "dataset_count": len(datasets),
        "preview_generated": len(preview_items),
        "score_buckets": score_buckets,
        "recommendations": recommendations,
        "report": report,
    }


def export_alpha_research_progress_report(
    output_path: str = "alpha_research/progress_report.json",
    state_path: Optional[str] = None,
    ledger_path: Optional[str] = None,
    max_preview_batches: int = 5,
) -> Dict[str, Any]:
    """Export a local progress report with blockers and recommended next commands."""
    path = _resolve_state_path(state_path)
    state_exists = path.exists()
    state: Dict[str, Any] = {}
    config: Dict[str, Any] = {}
    if state_exists:
        state = _load_state(path)
        config = state.get("config") or {}

    resolved_ledger = ledger_path or config.get("ledger_path") or "alpha_research/ledger.jsonl"
    min_sharpe = float(config.get("min_sharpe", 1.0))
    target_count = int(config.get("target_count", 100))
    require_submission_pass = bool(config.get("require_submission_pass", True))

    status = get_alpha_research_run_status(state_path=str(path)) if state_exists else {
        "exists": False,
        "state_path": str(path),
    }
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=True,
        ledger_path=resolved_ledger,
    )
    diagnosis = diagnose_alpha_research_ledger(
        min_sharpe=min_sharpe,
        ledger_path=resolved_ledger,
        target_count=target_count,
    )
    gate_diagnosis = analyze_submission_gate_failures(
        min_sharpe=min_sharpe,
        ledger_path=resolved_ledger,
    )
    preview: Dict[str, Any] = {"success": False, "reason": "No run state exists."}
    if state_exists:
        preview = preview_alpha_research_batches(
            max_batches=max_preview_batches,
            state_path=str(path),
            include_expressions=False,
        )

    next_actions = _progress_next_actions(
        state_exists=state_exists,
        status=status,
        audit=audit,
        diagnosis=diagnosis,
        gate_diagnosis=gate_diagnosis,
        preview=preview,
        state_path=str(path),
        ledger_path=resolved_ledger,
    )
    report = {
        "generated_at": _now(),
        "state_path": str(path),
        "ledger_path": resolved_ledger,
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "complete": bool(audit.get("achieved")),
        "status": status,
        "audit": audit,
        "diagnosis": {
            "categories": diagnosis.get("categories"),
            "recommendations": diagnosis.get("recommendations"),
            "top_submission_failures": diagnosis.get("submission_failures"),
        },
        "submission_gate": {
            "categories": gate_diagnosis.get("categories"),
            "submission_failure_reasons": gate_diagnosis.get("submission_failure_reasons"),
            "prefer_datasets": gate_diagnosis.get("prefer_datasets"),
            "avoid_datasets": gate_diagnosis.get("avoid_datasets"),
            "prefer_templates": gate_diagnosis.get("prefer_templates"),
            "avoid_templates": gate_diagnosis.get("avoid_templates"),
            "recommendations": gate_diagnosis.get("recommendations"),
        },
        "preview": {
            "success": preview.get("success"),
            "generated_count": preview.get("generated_count", 0),
            "reason": preview.get("reason"),
            "batches": preview.get("batches", []),
            "skipped": preview.get("skipped", []),
        },
        "next_actions": next_actions,
    }

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "success": True,
        "report_path": str(out),
        "complete": report["complete"],
        "qualified_count": audit.get("qualified_count", 0),
        "remaining_to_target": audit.get("remaining_to_target", target_count),
        "next_actions": next_actions,
        "report": report,
    }


def control_alpha_research_run(
    action: str,
    state_path: Optional[str] = None,
    reason: str = "",
) -> Dict[str, Any]:
    """Pause, resume, stop, or reactivate a resumable alpha research run."""
    path = _resolve_state_path(state_path)
    state = _load_state(path)
    normalized = action.strip().lower()
    valid_actions = {"pause", "resume", "stop", "reactivate"}
    if normalized not in valid_actions:
        return {
            "success": False,
            "error": f"Unsupported action: {action}",
            "valid_actions": sorted(valid_actions),
            "state": _public_state(state),
        }

    previous = state.get("status") or "unknown"
    new_status = previous
    if normalized == "pause":
        if previous == "stopped":
            return {
                "success": False,
                "error": "Stopped runs cannot be paused. Use action='reactivate' first.",
                "state": _public_state(state),
            }
        if previous != "target_reached":
            new_status = "paused"
    elif normalized == "resume":
        if previous != "paused":
            return {
                "success": False,
                "error": f"Only paused runs can be resumed; current status is {previous}.",
                "state": _public_state(state),
            }
        new_status = "active"
    elif normalized == "stop":
        if previous != "target_reached":
            new_status = "stopped"
    elif normalized == "reactivate":
        if previous not in ("paused", "stopped"):
            return {
                "success": False,
                "error": f"Only paused or stopped runs can be reactivated; current status is {previous}.",
                "state": _public_state(state),
            }
        new_status = "active"

    now = _now()
    state["status"] = new_status
    state["updated_at"] = now
    state.setdefault("control_history", []).append({
        "action": normalized,
        "previous_status": previous,
        "new_status": new_status,
        "reason": reason,
        "timestamp": now,
    })
    _log_event(state, "run_control", {
        "action": normalized,
        "previous_status": previous,
        "new_status": new_status,
        "reason": reason,
    })
    _save_state(path, state)
    return {
        "success": True,
        "action": normalized,
        "previous_status": previous,
        "new_status": new_status,
        "state_path": str(path),
        "state": _public_state(state),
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
    from brain_mcp.research import analyze_submission_gate_failures
    gate_diagnosis = analyze_submission_gate_failures(
        min_sharpe=float(config.get("min_sharpe", 1.0)),
        ledger_path=config.get("ledger_path"),
    )
    diagnosis["submission_gate_diagnosis"] = gate_diagnosis
    diagnosis["recommendations"] = list(diagnosis.get("recommendations") or []) + list(
        gate_diagnosis.get("recommendations") or []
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

        elif action in ("reduce_turnover", "increase_activity"):
            old = config.get("settings_profile", "balanced")
            suggested = recommendation.get("suggested_profile") or old
            config["settings_profile"] = suggested
            applied.append({"action": action, "from": old, "to": suggested})

        elif action in ("exploit_datasets",):
            dataset_ids = recommendation.get("dataset_ids") or []
            if dataset_ids:
                _prioritize_datasets(state, dataset_ids)
                applied.append({"action": action, "dataset_ids": dataset_ids})

        elif action == "exploit_submission_pass_rates":
            dataset_ids = recommendation.get("prefer_datasets") or []
            strategy_ids = recommendation.get("prefer_templates") or []
            if dataset_ids:
                _prioritize_datasets(state, dataset_ids)
            if strategy_ids:
                _prioritize_strategies(state, strategy_ids)
            if dataset_ids or strategy_ids:
                applied.append({
                    "action": action,
                    "dataset_ids": dataset_ids,
                    "strategy_ids": strategy_ids,
                })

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
    manifest = export_alpha_completion_manifest(
        output_path=manifest_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    queue = export_alpha_submission_queue(
        output_path=queue_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    dataset_lineage = export_alpha_dataset_lineage_report(
        output_path=dataset_lineage_path,
        markdown_path=dataset_lineage_markdown_path,
        ledger_path=final_ledger_path,
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        target_count=target_count,
    )
    provenance = export_alpha_provenance_report(
        output_path=provenance_path,
        markdown_path=provenance_markdown_path,
        ledger_path=final_ledger_path,
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
    )
    submission_report = export_alpha_submission_report(
        output_path=submission_report_path,
        markdown_path=submission_report_markdown_path,
        queue_path=queue_path,
        submission_log_path=submission_log_path,
        target_count=target_count,
    )
    completion_marker = {}
    if audit.get("achieved") is True:
        completion_marker = _write_completion_marker(
            completion_marker_path=completion_marker_path,
            final_ledger_path=final_ledger_path,
            report_path=report_path,
            csv_path=csv_path,
            evidence_path=evidence_path,
            manifest_path=manifest_path,
            queue_path=queue_path,
            dataset_lineage_path=dataset_lineage_path,
            provenance_path=provenance_path,
            submission_report_path=submission_report_path,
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
        "manifest": manifest,
        "queue": queue,
        "dataset_lineage": dataset_lineage,
        "provenance": provenance,
        "submission_report": submission_report,
        "completion_marker": completion_marker,
        "final_ledger_path": final_ledger_path,
    }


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
    """Check whether local marker, manifest, and final ledger prove completion."""
    marker_path = Path(completion_marker_path)
    marker = {}
    marker_exists = marker_path.exists()
    if marker_exists:
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            marker = {"error": f"Invalid completion marker JSON: {exc}"}

    resolved_manifest_path = marker.get("manifest_path") or manifest_path
    manifest_file = Path(resolved_manifest_path)
    manifest = {}
    manifest_exists = manifest_file.exists()
    if manifest_exists:
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            manifest = {"error": f"Invalid completion manifest JSON: {exc}"}

    resolved_queue_path = marker.get("queue_path") or queue_path
    queue_file = Path(resolved_queue_path)
    queue = {}
    queue_exists = queue_file.exists()
    if queue_exists:
        try:
            queue = json.loads(queue_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            queue = {"error": f"Invalid submission queue JSON: {exc}"}

    resolved_dataset_lineage_path = marker.get("dataset_lineage_path") or dataset_lineage_path
    dataset_lineage_file = Path(resolved_dataset_lineage_path)
    dataset_lineage = {}
    dataset_lineage_exists = dataset_lineage_file.exists()
    if dataset_lineage_exists:
        try:
            dataset_lineage = json.loads(dataset_lineage_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            dataset_lineage = {"error": f"Invalid dataset lineage JSON: {exc}"}

    resolved_provenance_path = marker.get("provenance_path") or provenance_path
    provenance_file = Path(resolved_provenance_path)
    provenance = {}
    provenance_exists = provenance_file.exists()
    if provenance_exists:
        try:
            provenance = json.loads(provenance_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            provenance = {"error": f"Invalid provenance JSON: {exc}"}

    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=final_ledger_path,
    )
    try:
        manifest_qualified_count = int(manifest.get("qualified_count") or 0)
    except (TypeError, ValueError):
        manifest_qualified_count = 0
    try:
        manifest_target_count = int(manifest.get("requirements", {}).get("target_count") or manifest.get("target_count") or 0)
    except (TypeError, ValueError):
        manifest_target_count = 0
    try:
        manifest_remaining = int(manifest.get("remaining_to_target") or 0)
    except (TypeError, ValueError):
        manifest_remaining = target_count
    manifest_ok = bool(
        manifest_exists
        and manifest.get("achieved") is True
        and manifest_qualified_count >= target_count
        and manifest_target_count == target_count
        and manifest_remaining == 0
    )
    try:
        queue_count = int(queue.get("queue_count") or 0)
    except (TypeError, ValueError):
        queue_count = 0
    try:
        queue_target_count = int(queue.get("target_count") or 0)
    except (TypeError, ValueError):
        queue_target_count = 0
    try:
        queue_remaining = int(queue.get("remaining_to_target") or 0)
    except (TypeError, ValueError):
        queue_remaining = target_count
    queue_ok = bool(
        queue_exists
        and queue.get("achieved") is True
        and queue_count >= target_count
        and queue_target_count == target_count
        and queue_remaining == 0
    )
    try:
        dataset_lineage_counted = int(dataset_lineage.get("counted_count") or 0)
    except (TypeError, ValueError):
        dataset_lineage_counted = 0
    try:
        dataset_lineage_target = int(dataset_lineage.get("target_count") or 0)
    except (TypeError, ValueError):
        dataset_lineage_target = 0
    try:
        dataset_lineage_missing = int(dataset_lineage.get("missing_dataset_count") or 0)
    except (TypeError, ValueError):
        dataset_lineage_missing = target_count
    dataset_lineage_ok = bool(
        dataset_lineage_exists
        and dataset_lineage_counted >= target_count
        and dataset_lineage_target == target_count
        and dataset_lineage_missing == 0
    )
    try:
        provenance_qualified_count = int(provenance.get("qualified_count") or 0)
    except (TypeError, ValueError):
        provenance_qualified_count = 0
    try:
        provenance_target_count = int(provenance.get("target_count") or 0)
    except (TypeError, ValueError):
        provenance_target_count = 0
    provenance_ok = bool(
        provenance_exists
        and not provenance.get("error")
        and provenance.get("provenance_complete") is True
        and provenance_qualified_count >= target_count
        and provenance_target_count == target_count
    )
    submission_status: Dict[str, Any] = {}
    submission_ok = True
    if require_submitted:
        submission_status = check_alpha_submission_queue_status(
            queue_path=resolved_queue_path,
            submission_log_path=submission_log_path,
            target_count=target_count,
        )
        submission_ok = bool(submission_status.get("complete") is True)
    complete = bool(
        marker_exists
        and marker.get("achieved") is True
        and audit.get("achieved") is True
        and manifest_ok
        and queue_ok
        and dataset_lineage_ok
        and provenance_ok
        and submission_ok
    )
    missing = []
    if not marker_exists:
        missing.append("completion_marker")
    if not manifest_exists:
        missing.append("completion_manifest")
    if not queue_exists:
        missing.append("submission_queue")
    if not dataset_lineage_exists:
        missing.append("dataset_lineage")
    if not provenance_exists:
        missing.append("provenance_report")
    if audit.get("achieved") is not True:
        missing.append("passing_final_ledger_audit")
    if manifest_exists and not manifest_ok:
        missing.append("passing_completion_manifest")
    if queue_exists and not queue_ok:
        missing.append("passing_submission_queue")
    if dataset_lineage_exists and not dataset_lineage_ok:
        missing.append("passing_dataset_lineage")
    if provenance_exists and not provenance_ok:
        missing.append("passing_provenance_report")
    if require_submitted and not submission_ok:
        missing.append("passing_submission_log")

    return {
        "success": True,
        "complete": complete,
        "missing": missing,
        "completion_marker_path": completion_marker_path,
        "completion_marker_exists": marker_exists,
        "completion_marker": marker,
        "manifest_path": resolved_manifest_path,
        "manifest_exists": manifest_exists,
        "manifest": manifest,
        "manifest_ok": manifest_ok,
        "queue_path": resolved_queue_path,
        "queue_exists": queue_exists,
        "queue": queue,
        "queue_ok": queue_ok,
        "dataset_lineage_path": resolved_dataset_lineage_path,
        "dataset_lineage_exists": dataset_lineage_exists,
        "dataset_lineage": dataset_lineage,
        "dataset_lineage_ok": dataset_lineage_ok,
        "provenance_path": resolved_provenance_path,
        "provenance_exists": provenance_exists,
        "provenance": provenance,
        "provenance_ok": provenance_ok,
        "submission_log_path": submission_log_path,
        "require_submitted": require_submitted,
        "submission_ok": submission_ok,
        "submission_status": submission_status,
        "final_ledger_path": final_ledger_path,
        "audit": audit,
    }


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
    """Audit local final evidence package files and key count consistency."""
    paths = {
        "final_ledger": final_ledger_path,
        "report": report_path,
        "csv": csv_path,
        "evidence": evidence_path,
        "manifest": manifest_path,
        "queue": queue_path,
        "dataset_lineage": dataset_lineage_path,
        "dataset_lineage_markdown": dataset_lineage_markdown_path,
        "provenance": provenance_path,
        "provenance_markdown": provenance_markdown_path,
        "submission_report": submission_report_path,
        "submission_report_markdown": submission_report_markdown_path,
    }
    missing_files = [name for name, item in paths.items() if not Path(item).exists()]
    invalid_files: List[Dict[str, Any]] = []
    payloads: Dict[str, Any] = {}
    for name in ("evidence", "manifest", "queue", "dataset_lineage", "provenance", "submission_report"):
        path = Path(paths[name])
        if not path.exists():
            continue
        try:
            payloads[name] = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            invalid_files.append({"name": name, "path": str(path), "error": str(exc)})

    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=True,
        ledger_path=final_ledger_path,
    )
    mismatches = []
    expected_qualified = int(audit.get("qualified_count") or 0)
    checks = {
        "evidence": payloads.get("evidence", {}).get("evidence_count"),
        "manifest": payloads.get("manifest", {}).get("qualified_count"),
        "queue": payloads.get("queue", {}).get("queue_count"),
        "dataset_lineage": payloads.get("dataset_lineage", {}).get("counted_count"),
    }
    for name, value in checks.items():
        if value is None:
            continue
        try:
            count = int(value)
        except (TypeError, ValueError):
            mismatches.append({"name": name, "reason": "non_integer_count", "value": value})
            continue
        if count < target_count and expected_qualified >= target_count:
            mismatches.append({
                "name": name,
                "reason": "count_below_target",
                "count": count,
                "target_count": target_count,
            })

    manifest = payloads.get("manifest") or {}
    queue = payloads.get("queue") or {}
    lineage = payloads.get("dataset_lineage") or {}
    if manifest and manifest.get("achieved") is not True:
        mismatches.append({"name": "manifest", "reason": "manifest_not_achieved"})
    if queue and queue.get("achieved") is not True:
        mismatches.append({"name": "queue", "reason": "queue_not_achieved"})
    if lineage and int(lineage.get("missing_dataset_count") or 0) != 0:
        mismatches.append({
            "name": "dataset_lineage",
            "reason": "missing_dataset_evidence",
            "missing_dataset_count": lineage.get("missing_dataset_count"),
        })

    complete = bool(
        not missing_files
        and not invalid_files
        and not mismatches
        and audit.get("achieved") is True
    )
    next_commands = []
    if missing_files or invalid_files or mismatches:
        next_commands.append("python scripts/alpha_research_runner.py finalize")
        next_commands.append("python scripts/alpha_research_runner.py completion-status")

    return {
        "success": True,
        "complete": complete,
        "paths": paths,
        "missing_files": missing_files,
        "invalid_files": invalid_files,
        "mismatches": mismatches,
        "audit": audit,
        "next_commands": next_commands,
    }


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
    """Prepare qualified alphas with names/tags for review or later submission."""
    queue_records, using_queue = _records_from_submission_queue(queue_path)
    records = queue_records if using_queue else _read_jsonl_local(Path(ledger_path))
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
            "queue_rank": record.get("queue_rank"),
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
        "queue_path": queue_path,
        "selection_source": "submission_queue" if using_queue else "ledger",
        "apply_changes": apply_changes,
        "prepared_count": len(prepared),
        "skipped_count": skipped,
        "prepared": prepared,
    }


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
    """Submit qualified alphas from a final ledger; dry-run unless apply_submit=True."""
    queue_records, using_queue = _records_from_submission_queue(queue_path)
    records = queue_records if using_queue else _read_jsonl_local(Path(ledger_path))
    candidates: List[Dict[str, Any]] = []
    skipped = 0
    already_submitted = 0
    seen_alpha_ids = set()
    submitted_alpha_ids = set() if force_resubmit else _successful_submission_alpha_ids(Path(submission_log_path))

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
        if alpha_id in submitted_alpha_ids:
            already_submitted += 1
            continue

        item = {
            "alpha_id": alpha_id,
            "queue_rank": record.get("queue_rank"),
            "dataset": _first_dataset(record),
            "template": str(record.get("source_template") or "unknown"),
            "sharpe": sharpe,
            "submitted": False,
        }
        if apply_submit:
            from brain_mcp.client import brain_client

            brain_client.ensure_authenticated()
            log_entry = {
                "attempted_at": _now(),
                "alpha_id": alpha_id,
                "queue_rank": record.get("queue_rank"),
                "dataset": item["dataset"],
                "template": item["template"],
                "sharpe": sharpe,
                "submission_log_path": submission_log_path,
            }
            try:
                result = brain_client.submit_alpha(alpha_id)
                success = not (isinstance(result, dict) and result.get("error"))
                item["submitted"] = success
                item["result"] = result
                log_entry["status"] = "submitted" if success else "error"
                log_entry["result"] = result
                if success:
                    submitted_alpha_ids.add(alpha_id)
                else:
                    item["error"] = result.get("error") if isinstance(result, dict) else "submit_alpha returned an error"
            except Exception as exc:
                item["submitted"] = False
                item["error"] = str(exc)
                log_entry["status"] = "error"
                log_entry["error"] = str(exc)
            _append_jsonl_local(Path(submission_log_path), [log_entry])
        candidates.append(item)

    return {
        "success": True,
        "ledger_path": ledger_path,
        "queue_path": queue_path,
        "submission_log_path": submission_log_path,
        "selection_source": "submission_queue" if using_queue else "ledger",
        "apply_submit": apply_submit,
        "force_resubmit": force_resubmit,
        "candidate_count": len(candidates),
        "skipped_count": skipped,
        "already_submitted_count": already_submitted,
        "candidates": candidates,
    }


def check_alpha_submission_queue_status(
    queue_path: str = "alpha_research/submission_queue.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    target_count: int = 100,
) -> Dict[str, Any]:
    """Compare the fixed submission queue with the submission attempt log."""
    queue_records, queue_exists = _records_from_submission_queue(queue_path)
    if not queue_exists:
        return {
            "success": False,
            "error": f"Submission queue not found or invalid: {queue_path}",
            "queue_path": queue_path,
            "submission_log_path": submission_log_path,
        }

    logs = _read_jsonl_local(Path(submission_log_path))
    latest_by_alpha: Dict[str, Dict[str, Any]] = {}
    attempt_counts: Dict[str, int] = {}
    for entry in logs:
        alpha_id = str(entry.get("alpha_id") or "").strip()
        if not alpha_id:
            continue
        attempt_counts[alpha_id] = attempt_counts.get(alpha_id, 0) + 1
        latest_by_alpha[alpha_id] = entry

    submitted = []
    failed = []
    pending = []
    for record in queue_records:
        alpha_id = str(record.get("alpha_id") or "").strip()
        latest = latest_by_alpha.get(alpha_id)
        item = {
            "alpha_id": alpha_id,
            "queue_rank": record.get("queue_rank"),
            "dataset": _first_dataset(record),
            "template": str(record.get("source_template") or "unknown"),
            "sharpe": (record.get("metrics") or {}).get("sharpe"),
            "attempt_count": attempt_counts.get(alpha_id, 0),
        }
        if not latest:
            pending.append(item)
            continue
        status = latest.get("status")
        item["last_status"] = status
        item["last_attempted_at"] = latest.get("attempted_at")
        if status == "submitted":
            submitted.append(item)
        else:
            item["error"] = latest.get("error") or latest.get("result")
            failed.append(item)

    complete = bool(
        len(queue_records) >= target_count
        and len(submitted) >= target_count
        and not failed
        and not pending
    )
    next_actions = []
    if complete:
        next_actions.append({
            "action": "completion_status",
            "reason": "Submission queue has enough successful submission log entries.",
            "command": "python scripts/alpha_research_runner.py completion-status",
        })
    elif failed or pending:
        next_actions.append({
            "action": "resume_submit",
            "reason": "Submit pending or previously failed queued alpha ids.",
            "command": (
                "python scripts/alpha_research_runner.py submit-qualified --apply "
                f"--queue-path {queue_path} --submission-log-path {submission_log_path}"
            ),
        })

    return {
        "success": True,
        "complete": complete,
        "queue_path": queue_path,
        "submission_log_path": submission_log_path,
        "target_count": target_count,
        "queue_count": len(queue_records),
        "submitted_count": len(submitted),
        "failed_count": len(failed),
        "pending_count": len(pending),
        "submitted": submitted,
        "failed": failed,
        "pending": pending,
        "next_actions": next_actions,
    }


def export_alpha_submission_report(
    output_path: str = "alpha_research/submission_report.json",
    markdown_path: Optional[str] = "alpha_research/submission_report.md",
    queue_path: str = "alpha_research/submission_queue.json",
    submission_log_path: str = "alpha_research/submission_log.jsonl",
    target_count: int = 100,
) -> Dict[str, Any]:
    """Export reports comparing queue and submission log."""
    status = check_alpha_submission_queue_status(
        queue_path=queue_path,
        submission_log_path=submission_log_path,
        target_count=target_count,
    )
    report = {
        "generated_at": _now(),
        "queue_path": queue_path,
        "submission_log_path": submission_log_path,
        "target_count": target_count,
        "status": status,
    }
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    written_markdown_path = ""
    if markdown_path:
        md_path = Path(markdown_path)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(_submission_report_markdown(report), encoding="utf-8")
        written_markdown_path = str(md_path)
    return {
        "success": True,
        "report_path": str(path),
        "markdown_path": written_markdown_path,
        "complete": status.get("complete", False),
        "submitted_count": status.get("submitted_count", 0),
        "failed_count": status.get("failed_count", 0),
        "pending_count": status.get("pending_count", 0),
        "report": report,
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
        min_priority_score=min_priority_score,
        max_low_priority_skips=max_low_priority_skips,
        require_seed_audit_pass=require_seed_audit_pass,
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
    min_priority_score: Optional[int] = None,
    max_low_priority_skips: int = 20,
    require_seed_audit_pass: bool = False,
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
    if state.get("status") in ("paused", "stopped"):
        actions.append({
            "type": "control_stop",
            "iteration": 0,
            "status": state.get("status"),
            "reason": f"Autopilot did not start because run status is {state.get('status')}.",
        })
        _log_event(state, "autopilot_control_stop", actions[-1])
        return {
            "success": True,
            "state_path": str(path),
            "iterations_requested": max_iterations,
            "actions": actions,
            "final_status": get_alpha_research_run_status(state_path=str(path)),
            "exports": {},
        }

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
        loop_state = _load_state(path)
        loop_status = loop_state.get("status")
        if loop_status in ("paused", "stopped"):
            actions.append({
                "type": "control_stop",
                "iteration": iteration,
                "status": loop_status,
                "reason": f"Autopilot stopped because run status is {loop_status}.",
            })
            _log_event(loop_state, "autopilot_control_stop", actions[-1])
            final_status = get_alpha_research_run_status(state_path=str(path))
            break

        step_result = step_alpha_research_run(
            max_new_batches=max_new_batches,
            poll_existing=True,
            max_pending_batches=max_pending_batches,
            pending_timeout_minutes=pending_timeout_minutes,
            min_priority_score=min_priority_score,
            max_low_priority_skips=max_low_priority_skips,
            require_seed_audit_pass=require_seed_audit_pass,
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
        if step_result.get("success") is False:
            break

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
        "success": (final_status or {}).get("success") is not False,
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
    record_settings = {
        **(batch.get("settings") or {}),
        "batch_id": batch.get("batch_id", ""),
        "batch_key": batch.get("key", ""),
        "batch_source": batch.get("source", ""),
        "seed_batch_id": batch.get("seed_batch_id", ""),
        "dataset_id": batch.get("dataset_id", ""),
        "field_id": batch.get("field_id", ""),
        "field_name": batch.get("field_name", ""),
        "field_type": batch.get("field_type", ""),
        "strategy_id": batch.get("strategy_id", ""),
        "multisimulation_id": batch.get("multisimulation_id", ""),
        "multisimulation_location": batch.get("multisimulation_location", ""),
    }
    record_result = record_multisimulation_results(
        multisimulation_result=result_payload,
        dataset_id=batch.get("dataset_id", ""),
        expressions=batch.get("expressions", []),
        settings=record_settings,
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
    config = state["config"]
    strategies = config.get("strategy_ids") or DEFAULT_STRATEGY_IDS
    submitted = set(state.get("submitted_keys", []))
    seed_candidate = _next_seed_batch_candidate(state, submitted)
    if seed_candidate:
        return seed_candidate
    _ensure_datasets(state)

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

            score_context = _preview_score_context(
                ledger_path=(state.get("config") or {}).get("ledger_path"),
                min_sharpe=float((state.get("config") or {}).get("min_sharpe", 1.0)),
            )
            score = _score_preview_candidate(
                context=score_context,
                field=field,
                strategy_id=strategy_id,
                field_type=field.get("type") or "",
                operator_cache_available=bool(state.get("operator_names")),
            )
            return {
                "key": key,
                "dataset_id": field.get("dataset_id", ""),
                "field_id": field.get("field_id", ""),
                "field_name": field.get("name", ""),
                "field_type": field.get("type") or "",
                "strategy_id": strategy_id,
                "expressions": expressions,
                "required_operators": variants.get("required_operators", []),
                "priority_score": score["score"],
                "priority_reasons": score["reasons"],
                "risk_flags": score["risk_flags"],
            }

        state["field_cursor"] += 1
        state["strategy_cursor"] = 0


def _preview_seed_batch_candidates(
    state: Dict[str, Any],
    submitted: set,
    planned_keys: set,
    max_batches: int,
    include_expressions: bool,
) -> Dict[str, Any]:
    seeds = list(state.get("seed_batches") or [])
    cursor = int(state.get("seed_cursor") or 0)
    batches: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    planned_expression_hashes = set()
    while cursor < len(seeds) and len(batches) < max_batches:
        seed = seeds[cursor]
        cursor += 1
        dataset_id = str(seed.get("dataset_id") or "").strip()
        field_id = str(seed.get("field_id") or "").strip()
        strategy_id = str(seed.get("strategy_id") or "").strip()
        field_type = str(seed.get("field_type") or "MATRIX").strip() or "MATRIX"
        expressions = [str(item).strip() for item in (seed.get("expressions") or seed.get("alpha_expressions") or []) if str(item).strip()]
        key = str(seed.get("key") or "").strip() or _batch_key(dataset_id, field_id, strategy_id)
        if not key or key in submitted or key in planned_keys:
            skipped.append({"key": key, "reason": "seed_already_submitted_or_planned", "source": "seed_batch"})
            continue
        if not dataset_id or not field_id or not strategy_id:
            skipped.append({"key": key, "reason": "seed_missing_dataset_field_or_strategy", "source": "seed_batch"})
            continue
        field = {
            "dataset_id": dataset_id,
            "field_id": field_id,
            "name": seed.get("field_name", ""),
            "type": field_type,
        }
        if _candidate_is_blacklisted(state, field, strategy_id):
            skipped.append({"key": key, "reason": "seed_blacklisted_failure_pattern", "source": "seed_batch"})
            continue
        if len(expressions) != 8:
            skipped.append({
                "key": key,
                "reason": "seed_invalid_expression_count",
                "expression_count": len(expressions),
                "source": "seed_batch",
            })
            continue
        expression_hashes = [expression_fingerprint(expression) for expression in expressions]
        duplicate_hashes = _duplicate_expression_hashes(state, expressions)
        duplicate_hashes.extend(sorted(set(expression_hashes) & planned_expression_hashes))
        duplicate_hashes = sorted(set(duplicate_hashes))
        if duplicate_hashes:
            skipped.append({
                "key": key,
                "reason": "seed_duplicate_expression",
                "duplicate_hashes": duplicate_hashes[:5],
                "source": "seed_batch",
            })
            continue
        planned_keys.add(key)
        planned_expression_hashes.update(expression_hashes)
        item = {
            "order": len(batches) + 1,
            "key": key,
            "dataset_id": dataset_id,
            "field_id": field_id,
            "field_name": seed.get("field_name", ""),
            "field_type": field_type,
            "strategy_id": strategy_id,
            "expression_count": len(expressions),
            "required_operators": seed.get("required_operators") or [],
            "operator_check": "seed_batch_prescreened",
            "priority_score": _seed_priority_score(seed.get("priority_score")),
            "priority_reasons": seed.get("priority_reasons") or ["seed_batch"],
            "risk_flags": seed.get("risk_flags") or [],
            "settings_profile": (state.get("config") or {}).get("settings_profile", "balanced"),
            "reason": "imported_seed_batch_priority_candidate",
            "source": "seed_batch",
            "seed_batch_id": seed.get("seed_batch_id"),
        }
        if include_expressions:
            item["expressions"] = expressions
        batches.append(item)
    return {"batches": batches, "skipped": skipped}


def _next_seed_batch_candidate(state: Dict[str, Any], submitted: set) -> Optional[Dict[str, Any]]:
    seeds = list(state.get("seed_batches") or [])
    cursor = int(state.get("seed_cursor") or 0)
    while cursor < len(seeds):
        seed = seeds[cursor]
        state["seed_cursor"] = cursor + 1
        cursor += 1
        dataset_id = str(seed.get("dataset_id") or "").strip()
        field_id = str(seed.get("field_id") or "").strip()
        strategy_id = str(seed.get("strategy_id") or "").strip()
        field_type = str(seed.get("field_type") or "MATRIX").strip() or "MATRIX"
        expressions = [str(item).strip() for item in (seed.get("expressions") or seed.get("alpha_expressions") or []) if str(item).strip()]
        key = str(seed.get("key") or "").strip() or _batch_key(dataset_id, field_id, strategy_id)
        if not key or key in submitted:
            continue
        field = {
            "dataset_id": dataset_id,
            "field_id": field_id,
            "name": seed.get("field_name", ""),
            "type": field_type,
        }
        if _candidate_is_blacklisted(state, field, strategy_id):
            state.setdefault("submitted_keys", []).append(key)
            submitted.add(key)
            state.setdefault("failed_batches", []).append({
                "key": key,
                "dataset_id": dataset_id,
                "field_id": field_id,
                "field_type": field_type,
                "strategy_id": strategy_id,
                "failed_at": _now(),
                "error": "Skipped blacklisted seed failure pattern",
                "source": "seed_batch",
            })
            continue
        if len(expressions) != 8:
            state.setdefault("submitted_keys", []).append(key)
            submitted.add(key)
            state.setdefault("failed_batches", []).append({
                "key": key,
                "dataset_id": dataset_id,
                "field_id": field_id,
                "field_type": field_type,
                "strategy_id": strategy_id,
                "failed_at": _now(),
                "error": f"Seed batch must contain exactly 8 expressions; got {len(expressions)}",
                "source": "seed_batch",
            })
            continue
        duplicate_hashes = _duplicate_expression_hashes(state, expressions)
        if duplicate_hashes:
            state.setdefault("submitted_keys", []).append(key)
            submitted.add(key)
            state.setdefault("failed_batches", []).append({
                "key": key,
                "dataset_id": dataset_id,
                "field_id": field_id,
                "field_type": field_type,
                "strategy_id": strategy_id,
                "failed_at": _now(),
                "error": "Skipped duplicate seed expressions",
                "duplicate_expression_hashes": duplicate_hashes,
                "source": "seed_batch",
            })
            continue
        return {
            "key": key,
            "dataset_id": dataset_id,
            "field_id": field_id,
            "field_name": seed.get("field_name", ""),
            "field_type": field_type,
            "strategy_id": strategy_id,
            "expressions": expressions,
            "priority_score": _seed_priority_score(seed.get("priority_score")),
            "priority_reasons": seed.get("priority_reasons") or ["seed_batch"],
            "risk_flags": seed.get("risk_flags") or [],
            "source": "seed_batch",
            "seed_batch_id": seed.get("seed_batch_id"),
            "required_operators": seed.get("required_operators") or [],
        }
    return None


def _seed_priority_score(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 100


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
        "dataset_id": candidate.get("dataset_id", ""),
        "field_id": candidate.get("field_id", ""),
        "field_name": candidate.get("field_name", ""),
        "field_type": candidate.get("field_type", ""),
        "source": candidate.get("source", "cursor"),
        "seed_batch_id": candidate.get("seed_batch_id", ""),
        "seed_audit_passed": (state.get("seed_audit_status") or {}).get("passed"),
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
        "source": candidate.get("source", "cursor"),
        "seed_batch_id": candidate.get("seed_batch_id", ""),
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
        "source": candidate.get("source", "cursor"),
        "seed_batch_id": candidate.get("seed_batch_id", ""),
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


def _progress_next_actions(
    state_exists: bool,
    status: Dict[str, Any],
    audit: Dict[str, Any],
    diagnosis: Dict[str, Any],
    gate_diagnosis: Dict[str, Any],
    preview: Dict[str, Any],
    state_path: str,
    ledger_path: str,
) -> List[Dict[str, Any]]:
    actions: List[Dict[str, Any]] = []
    if audit.get("achieved") is True:
        actions.append({
            "priority": 1,
            "action": "finalize",
            "reason": "Ledger audit already has enough qualified alphas.",
            "command": f"python scripts/alpha_research_runner.py finalize --ledger-path {ledger_path}",
        })
        actions.append({
            "priority": 2,
            "action": "completion_status",
            "reason": "Verify marker, final ledger, and manifest after finalize.",
            "command": "python scripts/alpha_research_runner.py completion-status",
        })
        actions.append({
            "priority": 3,
            "action": "submit_qualified",
            "reason": "Submit or dry-run submit the final qualified alpha set.",
            "command": "python scripts/alpha_research_runner.py submit-qualified",
        })
        actions.append({
            "priority": 4,
            "action": "submission_status",
            "reason": "Compare the fixed submission queue with the submission attempt log.",
            "command": "python scripts/alpha_research_runner.py submission-status",
        })
        actions.append({
            "priority": 5,
            "action": "submission_report",
            "reason": "Write JSON and Markdown submission audit reports for handoff.",
            "command": "python scripts/alpha_research_runner.py submission-report",
        })
        return actions

    if not state_exists:
        actions.append({
            "priority": 1,
            "action": "start",
            "reason": "No resumable run state exists.",
            "command": "python scripts/alpha_research_runner.py start --target-count 100 --min-sharpe 1.0 --data-type MATRIX --data-type VECTOR",
        })
        actions.append({
            "priority": 2,
            "action": "import_existing",
            "reason": "Seed the ledger with existing account alphas before new submissions.",
            "command": "python scripts/alpha_research_runner.py import-existing --stage IS --max-pages 5",
        })
        return actions

    run_status = status.get("status")
    if run_status == "paused":
        actions.append({
            "priority": 1,
            "action": "resume",
            "reason": "Run is paused; step/autopilot will not submit new simulations.",
            "command": f"python scripts/alpha_research_runner.py control resume --state-path {state_path}",
        })
    elif run_status == "stopped":
        actions.append({
            "priority": 1,
            "action": "reactivate",
            "reason": "Run is stopped; reactivate before continuing.",
            "command": f"python scripts/alpha_research_runner.py control reactivate --state-path {state_path}",
        })

    rejected = audit.get("rejected_counts") or {}
    if rejected.get("submission_not_passed"):
        actions.append({
            "priority": 2,
            "action": "gate_diagnose",
            "reason": "Some Sharpe-qualified records are blocked by submission gates.",
            "command": f"python scripts/alpha_research_runner.py gate-diagnose --ledger-path {ledger_path}",
        })
    if rejected.get("missing_dataset"):
        actions.append({
            "priority": 2,
            "action": "backfill_datasets",
            "reason": "Some records are missing dataset evidence.",
            "command": f"python scripts/alpha_research_runner.py backfill-datasets --ledger-path {ledger_path}",
        })
    if rejected.get("missing_or_low_sharpe") or rejected.get("missing_alpha_id"):
        actions.append({
            "priority": 3,
            "action": "continue_search",
            "reason": "More completed simulations are needed to produce qualified alpha records.",
            "command": "python scripts/alpha_research_runner.py step --max-new-batches 1 --max-pending-batches 5",
        })

    gate_recommendations = gate_diagnosis.get("recommendations") or []
    if gate_recommendations:
        actions.append({
            "priority": 3,
            "action": "adapt",
            "reason": "Diagnostics produced search-order or settings recommendations.",
            "command": f"python scripts/alpha_research_runner.py adapt --state-path {state_path}",
            "recommendations": gate_recommendations[:5],
        })

    pending = int(status.get("pending_batches") or 0)
    if pending:
        actions.append({
            "priority": 4,
            "action": "poll_pending",
            "reason": "Pending multisimulations exist; poll before submitting too many new batches.",
            "command": f"python scripts/alpha_research_runner.py step --max-new-batches 0 --state-path {state_path}",
        })

    if preview.get("generated_count", 0):
        actions.append({
            "priority": 5,
            "action": "preview_then_step",
            "reason": "There are locally previewable next batches.",
            "command": f"python scripts/alpha_research_runner.py preview --max-batches 10 --state-path {state_path}",
        })
    else:
        actions.append({
            "priority": 5,
            "action": "discover_or_submit",
            "reason": "No local preview batches are available; a bounded step can discover fields or submit the next batch.",
            "command": f"python scripts/alpha_research_runner.py step --max-new-batches 1 --max-pending-batches 5 --state-path {state_path}",
        })

    actions.append({
        "priority": 6,
        "action": "manifest",
        "reason": "Keep a current machine-readable blocker manifest while progressing toward completion.",
        "command": f"python scripts/alpha_research_runner.py manifest --ledger-path {ledger_path}",
    })
    return sorted(actions, key=lambda item: int(item.get("priority") or 999))


def _submission_report_markdown(report: Dict[str, Any]) -> str:
    status = report.get("status") or {}
    lines = [
        "# Alpha Submission Report",
        "",
        f"- Generated at: {report.get('generated_at')}",
        f"- Queue: {report.get('queue_path')}",
        f"- Submission log: {report.get('submission_log_path')}",
        f"- Complete: {status.get('complete')}",
        f"- Submitted: {status.get('submitted_count', 0)} / {status.get('target_count', report.get('target_count'))}",
        f"- Failed: {status.get('failed_count', 0)}",
        f"- Pending: {status.get('pending_count', 0)}",
        "",
    ]

    next_actions = status.get("next_actions") or []
    if next_actions:
        lines.extend(["## Next actions", ""])
        for action in next_actions:
            lines.append(f"- {action.get('action')}: {action.get('reason')}")
            if action.get("command"):
                lines.append(f"  - Command: `{action.get('command')}`")
        lines.append("")

    for section, records in (
        ("Failed", status.get("failed") or []),
        ("Pending", status.get("pending") or []),
        ("Submitted", status.get("submitted") or []),
    ):
        lines.extend([f"## {section}", ""])
        if not records:
            lines.extend(["None.", ""])
            continue
        lines.extend([
            "| Rank | Alpha ID | Dataset | Sharpe | Attempts | Last status |",
            "|---:|---|---|---:|---:|---|",
        ])
        for item in records:
            lines.append(
                "| {rank} | {alpha_id} | {dataset} | {sharpe} | {attempts} | {status} |".format(
                    rank=item.get("queue_rank") or "",
                    alpha_id=item.get("alpha_id") or "",
                    dataset=item.get("dataset") or "",
                    sharpe=item.get("sharpe") or "",
                    attempts=item.get("attempt_count") or 0,
                    status=item.get("last_status") or "",
                )
            )
        lines.append("")

    return "\n".join(lines)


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


def _records_from_submission_queue(queue_path: Optional[str]) -> Tuple[List[Dict[str, Any]], bool]:
    if not queue_path:
        return [], False
    path = Path(queue_path)
    if not path.exists():
        return [], False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return [], False

    records = []
    for item in payload.get("queue") or []:
        alpha_id = str(item.get("alpha_id") or "").strip()
        if not alpha_id:
            continue
        records.append({
            "alpha_id": alpha_id,
            "queue_rank": item.get("rank"),
            "dataset_id": item.get("dataset_id"),
            "datasets": item.get("datasets") or [],
            "expression_hash": item.get("expression_hash"),
            "source_template": item.get("source_template"),
            "settings": {
                "settings_profile": item.get("settings_profile"),
            },
            "metrics": item.get("metrics") or {},
            "submission_gate": {
                "all_passed": bool(item.get("submission_passed")),
                "failed_checks": [] if item.get("submission_passed") else ["queue_submission_not_passed"],
            },
        })
    return records, True


def _preview_score_context(ledger_path: Optional[str], min_sharpe: float) -> Dict[str, Any]:
    records = _read_jsonl_local(Path(ledger_path or "alpha_research/ledger.jsonl"))
    dataset_stats: Dict[str, Dict[str, Any]] = {}
    template_stats: Dict[str, Dict[str, Any]] = {}

    def update(bucket: Dict[str, Dict[str, Any]], key: str, sharpe: Optional[float], passed: bool) -> None:
        if not key:
            return
        item = bucket.setdefault(key, {"total": 0, "qualified": 0, "passed": 0, "sharpe_sum": 0.0, "sharpe_count": 0})
        item["total"] += 1
        if sharpe is not None:
            item["sharpe_sum"] += sharpe
            item["sharpe_count"] += 1
            if sharpe > min_sharpe:
                item["qualified"] += 1
        if passed:
            item["passed"] += 1

    for record in records:
        metrics = record.get("metrics") or {}
        sharpe = _preview_float(metrics.get("sharpe"))
        passed = _record_passed_locally(record)
        for dataset in record.get("datasets") or [record.get("dataset_id")]:
            update(dataset_stats, str(dataset or ""), sharpe, passed)
        update(template_stats, str(record.get("source_template") or "unknown"), sharpe, passed)

    return {
        "dataset_stats": dataset_stats,
        "template_stats": template_stats,
        "record_count": len(records),
    }


def _score_preview_candidate(
    context: Dict[str, Any],
    field: Dict[str, Any],
    strategy_id: str,
    field_type: str,
    operator_cache_available: bool,
) -> Dict[str, Any]:
    score = 50
    reasons: List[str] = []
    risk_flags: List[str] = []

    dataset_id = str(field.get("dataset_id") or "")
    dataset_stats = (context.get("dataset_stats") or {}).get(dataset_id, {})
    template_stats = (context.get("template_stats") or {}).get(strategy_id, {})

    score, reasons, risk_flags = _apply_preview_stat_score(score, reasons, risk_flags, dataset_stats, "dataset")
    score, reasons, risk_flags = _apply_preview_stat_score(score, reasons, risk_flags, template_stats, "template")

    if str(field_type or "").upper() == "VECTOR":
        score -= 3
        risk_flags.append("vector_field_requires_vec_avg")

    if not operator_cache_available:
        score -= 5
        risk_flags.append("operator_cache_missing")

    if not dataset_stats:
        risk_flags.append("dataset_no_local_history")
    if not template_stats:
        risk_flags.append("template_no_local_history")

    return {
        "score": max(0, min(100, int(score))),
        "reasons": reasons,
        "risk_flags": risk_flags,
    }


def _apply_preview_stat_score(
    score: int,
    reasons: List[str],
    risk_flags: List[str],
    stats: Dict[str, Any],
    label: str,
) -> Tuple[int, List[str], List[str]]:
    total = int(stats.get("total") or 0)
    passed = int(stats.get("passed") or 0)
    qualified = int(stats.get("qualified") or 0)
    sharpe_count = int(stats.get("sharpe_count") or 0)
    avg_sharpe = float(stats.get("sharpe_sum") or 0.0) / sharpe_count if sharpe_count else None

    if total >= 3 and passed == 0:
        score -= 15
        risk_flags.append(f"{label}_no_submission_passes_after_history")
    if passed >= 2:
        score += 15
        reasons.append(f"{label}_has_multiple_submission_passes")
    if qualified >= 3:
        score += 10
        reasons.append(f"{label}_has_multiple_sharpe_qualified_records")
    if avg_sharpe is not None and avg_sharpe > 1.0:
        score += 5
        reasons.append(f"{label}_average_sharpe_above_1")
    if total >= 5 and qualified == 0:
        score -= 10
        risk_flags.append(f"{label}_history_low_sharpe")
    return score, reasons, risk_flags


def _preview_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _successful_submission_alpha_ids(path: Path) -> set:
    records = _read_jsonl_local(path)
    alpha_ids = set()
    for record in records:
        if record.get("status") == "submitted":
            alpha_id = str(record.get("alpha_id") or "").strip()
            if alpha_id:
                alpha_ids.add(alpha_id)
    return alpha_ids


def _append_jsonl_local(path: Path, records: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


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
    manifest_path: str,
    queue_path: str,
    dataset_lineage_path: str,
    provenance_path: str,
    submission_report_path: str,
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
        "manifest_path": manifest_path,
        "queue_path": queue_path,
        "dataset_lineage_path": dataset_lineage_path,
        "provenance_path": provenance_path,
        "submission_report_path": submission_report_path,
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
        "seed_batch_count": len(state.get("seed_batches", [])),
        "seed_cursor": state.get("seed_cursor", 0),
        "seed_audit_passed": (state.get("seed_audit_status") or {}).get("passed"),
        "pending_batches": len(state.get("pending_batches", [])),
        "completed_batches": len(state.get("completed_batches", [])),
        "failed_batches": len(state.get("failed_batches", [])),
        "submitted_key_count": len(state.get("submitted_keys", [])),
        "failure_pattern_count": len(state.get("failure_patterns", {})),
        "blacklisted_pattern_count": len(state.get("blacklisted_patterns", [])),
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
