"""Alpha research planning, candidate normalization, and ledger utilities."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


DEFAULT_LEDGER_PATH = Path("alpha_research") / "ledger.jsonl"
ALLOWED_WINDOWS = [5, 22, 66, 120, 252, 504]

STRATEGY_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "field_momentum",
        "name": "Field momentum",
        "rationale": "Rank recent positive change in a single dataset field.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_rank", "ts_mean"],
        "variant_expressions": [
            "rank(ts_delta(ts_backfill({field}, 252), 5))",
            "rank(ts_delta(ts_backfill({field}, 252), 22))",
            "rank(ts_delta(ts_backfill({field}, 252), 66))",
            "rank(ts_rank(ts_delta(ts_backfill({field}, 252), 5), 66))",
            "rank(ts_rank(ts_delta(ts_backfill({field}, 252), 22), 120))",
            "rank(ts_mean(ts_delta(ts_backfill({field}, 252), 5), 22))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 5))",
            "-rank(ts_delta(ts_backfill({field}, 252), 120))",
        ],
    },
    {
        "id": "field_reversion",
        "name": "Field mean reversion",
        "rationale": "Fade stretched field values after backfilling sparse observations.",
        "required_operators": ["rank", "ts_backfill", "ts_rank", "ts_mean"],
        "variant_expressions": [
            "-rank(ts_rank(ts_backfill({field}, 252), 5))",
            "-rank(ts_rank(ts_backfill({field}, 252), 22))",
            "-rank(ts_rank(ts_backfill({field}, 252), 66))",
            "-rank(ts_rank(ts_backfill({field}, 252), 120))",
            "-rank(ts_mean(ts_rank(ts_backfill({field}, 252), 22), 5))",
            "-rank(ts_mean(ts_rank(ts_backfill({field}, 252), 66), 22))",
            "rank(ts_rank(ts_backfill({field}, 252), 252))",
            "rank(ts_mean(ts_backfill({field}, 252), 22))",
        ],
    },
    {
        "id": "field_acceleration",
        "name": "Field acceleration",
        "rationale": "Look for improvement in the short-window trend versus the medium-window trend.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_mean"],
        "variant_expressions": [
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 5), 5))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 5))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 22))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 66), 22))",
            "rank(ts_mean(ts_delta(ts_backfill({field}, 252), 5), 5))",
            "rank(ts_mean(ts_delta(ts_backfill({field}, 252), 22), 22))",
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 120), 22))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 252), 66))",
        ],
    },
    {
        "id": "field_persistence",
        "name": "Persistent signal quality",
        "rationale": "Prefer fields whose signal remains consistently ranked over longer windows.",
        "required_operators": ["rank", "ts_backfill", "ts_rank", "ts_mean"],
        "variant_expressions": [
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 22), 22))",
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 66), 22))",
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 120), 22))",
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 252), 22))",
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 22), 66))",
            "rank(ts_mean(ts_rank(ts_backfill({field}, 252), 66), 66))",
            "-rank(ts_mean(ts_rank(ts_backfill({field}, 252), 5), 22))",
            "-rank(ts_mean(ts_rank(ts_backfill({field}, 252), 22), 5))",
        ],
    },
    {
        "id": "field_vol_adjusted",
        "name": "Volatility adjusted field change",
        "rationale": "Scale field changes by their own time-series variability before ranking.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_std_dev"],
        "variant_expressions": [
            "rank(ts_delta(ts_backfill({field}, 252), 5) / ts_std_dev(ts_backfill({field}, 252), 22))",
            "rank(ts_delta(ts_backfill({field}, 252), 22) / ts_std_dev(ts_backfill({field}, 252), 66))",
            "rank(ts_delta(ts_backfill({field}, 252), 66) / ts_std_dev(ts_backfill({field}, 252), 120))",
            "-rank(ts_delta(ts_backfill({field}, 252), 5) / ts_std_dev(ts_backfill({field}, 252), 66))",
            "-rank(ts_delta(ts_backfill({field}, 252), 22) / ts_std_dev(ts_backfill({field}, 252), 120))",
            "rank(ts_delta(ts_backfill({field}, 252), 120) / ts_std_dev(ts_backfill({field}, 252), 252))",
            "rank(ts_delta(ts_backfill({field}, 252), 252) / ts_std_dev(ts_backfill({field}, 252), 504))",
            "-rank(ts_delta(ts_backfill({field}, 252), 66) / ts_std_dev(ts_backfill({field}, 252), 252))",
        ],
    },
    {
        "id": "field_short_long_spread",
        "name": "Short-long field spread",
        "rationale": "Compare short-window field averages against slower baselines.",
        "required_operators": ["rank", "ts_backfill", "ts_mean"],
        "variant_expressions": [
            "rank(ts_mean(ts_backfill({field}, 252), 5) - ts_mean(ts_backfill({field}, 252), 22))",
            "rank(ts_mean(ts_backfill({field}, 252), 5) - ts_mean(ts_backfill({field}, 252), 66))",
            "rank(ts_mean(ts_backfill({field}, 252), 22) - ts_mean(ts_backfill({field}, 252), 66))",
            "rank(ts_mean(ts_backfill({field}, 252), 22) - ts_mean(ts_backfill({field}, 252), 120))",
            "rank(ts_mean(ts_backfill({field}, 252), 66) - ts_mean(ts_backfill({field}, 252), 252))",
            "-rank(ts_mean(ts_backfill({field}, 252), 5) - ts_mean(ts_backfill({field}, 252), 22))",
            "-rank(ts_mean(ts_backfill({field}, 252), 22) - ts_mean(ts_backfill({field}, 252), 66))",
            "-rank(ts_mean(ts_backfill({field}, 252), 66) - ts_mean(ts_backfill({field}, 252), 252))",
        ],
    },
    {
        "id": "field_rank_spread",
        "name": "Rank spread across horizons",
        "rationale": "Use disagreement between short-term and long-term time-series ranks.",
        "required_operators": ["rank", "ts_backfill", "ts_rank"],
        "variant_expressions": [
            "rank(ts_rank(ts_backfill({field}, 252), 5) - ts_rank(ts_backfill({field}, 252), 22))",
            "rank(ts_rank(ts_backfill({field}, 252), 5) - ts_rank(ts_backfill({field}, 252), 66))",
            "rank(ts_rank(ts_backfill({field}, 252), 22) - ts_rank(ts_backfill({field}, 252), 66))",
            "rank(ts_rank(ts_backfill({field}, 252), 22) - ts_rank(ts_backfill({field}, 252), 120))",
            "rank(ts_rank(ts_backfill({field}, 252), 66) - ts_rank(ts_backfill({field}, 252), 252))",
            "-rank(ts_rank(ts_backfill({field}, 252), 5) - ts_rank(ts_backfill({field}, 252), 22))",
            "-rank(ts_rank(ts_backfill({field}, 252), 22) - ts_rank(ts_backfill({field}, 252), 120))",
            "-rank(ts_rank(ts_backfill({field}, 252), 66) - ts_rank(ts_backfill({field}, 252), 252))",
        ],
    },
    {
        "id": "field_signal_to_noise",
        "name": "Signal-to-noise field level",
        "rationale": "Rank smoothed field values scaled by their own historical variability.",
        "required_operators": ["rank", "ts_backfill", "ts_mean", "ts_std_dev"],
        "variant_expressions": [
            "rank(ts_mean(ts_backfill({field}, 252), 5) / ts_std_dev(ts_backfill({field}, 252), 22))",
            "rank(ts_mean(ts_backfill({field}, 252), 22) / ts_std_dev(ts_backfill({field}, 252), 66))",
            "rank(ts_mean(ts_backfill({field}, 252), 66) / ts_std_dev(ts_backfill({field}, 252), 120))",
            "rank(ts_mean(ts_backfill({field}, 252), 120) / ts_std_dev(ts_backfill({field}, 252), 252))",
            "-rank(ts_mean(ts_backfill({field}, 252), 5) / ts_std_dev(ts_backfill({field}, 252), 66))",
            "-rank(ts_mean(ts_backfill({field}, 252), 22) / ts_std_dev(ts_backfill({field}, 252), 120))",
            "rank(ts_mean(ts_backfill({field}, 252), 252) / ts_std_dev(ts_backfill({field}, 252), 504))",
            "-rank(ts_mean(ts_backfill({field}, 252), 66) / ts_std_dev(ts_backfill({field}, 252), 252))",
        ],
    },
    {
        "id": "field_volatility_regime",
        "name": "Field volatility regime",
        "rationale": "Treat instability or stability in the data field as the signal itself.",
        "required_operators": ["rank", "ts_backfill", "ts_std_dev"],
        "variant_expressions": [
            "rank(ts_std_dev(ts_backfill({field}, 252), 5))",
            "rank(ts_std_dev(ts_backfill({field}, 252), 22))",
            "rank(ts_std_dev(ts_backfill({field}, 252), 66))",
            "rank(ts_std_dev(ts_backfill({field}, 252), 120))",
            "-rank(ts_std_dev(ts_backfill({field}, 252), 5))",
            "-rank(ts_std_dev(ts_backfill({field}, 252), 22))",
            "-rank(ts_std_dev(ts_backfill({field}, 252), 66))",
            "-rank(ts_std_dev(ts_backfill({field}, 252), 252))",
        ],
    },
    {
        "id": "field_smoothed_reversal",
        "name": "Smoothed field reversal",
        "rationale": "Fade large movements in smoothed field levels to reduce turnover.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_mean"],
        "variant_expressions": [
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 5), 5))",
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 5))",
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 22))",
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 66), 22))",
            "-rank(ts_delta(ts_mean(ts_backfill({field}, 252), 120), 66))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 5), 5))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 22), 22))",
            "rank(ts_delta(ts_mean(ts_backfill({field}, 252), 66), 66))",
        ],
    },
]


def propose_research_strategies(
    dataset_id: str = "",
    field_ids: Optional[List[str]] = None,
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
) -> Dict[str, Any]:
    """Return concrete strategy templates that can be filled with BRAIN data fields."""
    field = (field_ids or ["<FIELD>"])[0]
    strategies = []
    for template in STRATEGY_TEMPLATES:
        preview = template["variant_expressions"][0].format(field=field)
        strategies.append({
            "id": template["id"],
            "name": template["name"],
            "rationale": template["rationale"],
            "required_operators": template["required_operators"],
            "preview_expression": preview,
            "variant_count": len(template["variant_expressions"]),
            "dataset_id": dataset_id,
        })

    return {
        "settings": {
            "instrument_type": "EQUITY",
            "region": region,
            "universe": universe,
            "delay": delay,
            "windows": ALLOWED_WINDOWS,
        },
        "rules": [
            "Use get_operators before simulation and drop templates with unavailable operators.",
            "Use get_datafields and fill one real field at a time; do not mix datasets in one alpha.",
            "Submit exactly 8 variants per multisimulation batch.",
            "Use visualization=false for faster BRAIN simulations.",
            "Record every completed alpha with its dataset_id in alpha_research/ledger.jsonl.",
        ],
        "strategies": strategies,
    }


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
    """Export a Markdown strategy plan before running the research campaign."""
    data_types = data_types or ["MATRIX", "VECTOR"]
    dataset_search_terms = dataset_search_terms or [
        "analyst",
        "fundamental",
        "earnings",
        "estimate",
        "sentiment",
        "news",
        "short",
        "institution",
    ]
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Alpha Research Strategy Plan",
        "",
        f"- Generated at: {datetime.now(timezone.utc).isoformat()}",
        f"- Target: {target_count} unique alphas with Sharpe > {min_sharpe}",
        "- Submission evidence: required before final count",
        f"- Region: {region}",
        f"- Universe: {universe}",
        f"- Delay: {delay}",
        f"- Data types: {', '.join(data_types)}",
        f"- Initial settings profile: {settings_profile}",
        "",
        "## Dataset discovery directions",
        "",
    ]
    for term in dataset_search_terms:
        lines.append(f"- Search datasets for `{term}`")

    lines.extend([
        "",
        "## Strategy template families",
        "",
        "| Strategy ID | Name | Rationale | Operators | Variants |",
        "|---|---|---|---|---:|",
    ])
    for template in STRATEGY_TEMPLATES:
        lines.append(
            "| {id} | {name} | {rationale} | {operators} | {variants} |".format(
                id=template["id"],
                name=template["name"],
                rationale=template["rationale"],
                operators=", ".join(template.get("required_operators") or []),
                variants=len(template.get("variant_expressions") or []),
            )
        )

    lines.extend([
        "",
        "## Execution protocol",
        "",
        "1. Run preflight before submitting simulations.",
        "2. Import existing IS and OS alphas to seed the ledger.",
        "3. Run bounded autopilot batches with at most 5 pending multisimulations.",
        "4. Diagnose and adapt every few iterations.",
        "5. Backfill submission checks before final audit.",
        "6. Finalize to produce checked/final ledger, report, and CSV.",
        "",
        "## Recommended command",
        "",
        "```text",
        (
            "python scripts/alpha_research_runner.py campaign "
            f"--target-count {target_count} --min-sharpe {min_sharpe} "
            + " ".join(f"--data-type {item}" for item in data_types)
            + f" --settings-profile {settings_profile} --max-iterations 50 "
            "--max-new-batches 1 --max-pending-batches 5 --sleep-seconds 30"
        ),
        "```",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "success": True,
        "strategy_plan_path": str(path),
        "strategy_count": len(STRATEGY_TEMPLATES),
        "target_count": target_count,
        "min_sharpe": min_sharpe,
    }


def build_alpha_variants(
    field_id: str,
    strategy_id: str = "field_momentum",
    dataset_id: str = "",
    field_type: str = "MATRIX",
    max_variants: int = 8,
) -> Dict[str, Any]:
    """Build up to 8 alpha expressions from a template and one field."""
    template = next((item for item in STRATEGY_TEMPLATES if item["id"] == strategy_id), None)
    if template is None:
        valid_ids = [item["id"] for item in STRATEGY_TEMPLATES]
        return {"error": f"Unknown strategy_id '{strategy_id}'", "valid_strategy_ids": valid_ids}

    if not field_id or field_id == "<FIELD>":
        return {"error": "field_id must be a concrete BRAIN data field id"}

    field_expression = _field_expression(field_id, field_type)
    required_operators = list(template["required_operators"])
    if str(field_type or "").upper() == "VECTOR":
        required_operators = _ordered_unique(required_operators + ["vec_avg"])

    variants = []
    for expression_template in template["variant_expressions"][:max_variants]:
        variants.append(expression_template.format(field=field_expression))

    return {
        "strategy_id": strategy_id,
        "strategy_name": template["name"],
        "dataset_id": dataset_id,
        "field_id": field_id,
        "field_type": field_type,
        "variant_count": len(variants),
        "required_operators": required_operators,
        "alpha_expressions": variants,
    }


def evaluate_submission_gate(
    details: Dict[str, Any],
    min_sharpe: float = 1.58,
    min_fitness: float = 1.0,
    min_turnover: float = 0.01,
    max_turnover: float = 0.70,
    max_correlation: float = 0.70,
) -> Dict[str, Any]:
    """Evaluate known submission gates from an alpha details payload."""
    metrics = extract_alpha_metrics(details)
    checks = {
        "sharpe": _gt(metrics.get("sharpe"), min_sharpe),
        "fitness": _gt(metrics.get("fitness"), min_fitness),
        "turnover": _between(metrics.get("turnover"), min_turnover, max_turnover),
        "margin": _gt(metrics.get("margin"), 0.10) if metrics.get("margin") is not None else None,
        "prod_correlation": _lt(metrics.get("prod_correlation"), max_correlation),
        "self_correlation": _lt(metrics.get("self_correlation"), max_correlation),
    }
    all_passed = all(value is True for value in checks.values())
    missing = [key for key, value in checks.items() if value is None]
    failed = [key for key, value in checks.items() if value is False]
    return {
        "all_passed": all_passed,
        "checks": checks,
        "missing_checks": missing,
        "failed_checks": failed,
        "metrics": metrics,
    }


def extract_alpha_metrics(details: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    """Extract common alpha metrics from several BRAIN response shapes."""
    details = _unwrap_details(details or {})
    is_block = details.get("is") or details.get("inSample") or details.get("isStats") or {}
    checks = details.get("checks") or details.get("submissionChecks") or {}
    correlations = details.get("correlation_checks") or details.get("correlations") or {}

    return {
        "sharpe": _first_float(details, is_block, "sharpe"),
        "fitness": _first_float(details, is_block, "fitness"),
        "turnover": _normalize_turnover(_first_float(details, is_block, "turnover")),
        "margin": _first_float(details, is_block, "margin"),
        "returns": _first_float(details, is_block, "returns"),
        "drawdown": _first_float(details, is_block, "drawdown"),
        "prod_correlation": _extract_correlation(correlations, checks, "prod"),
        "self_correlation": _extract_correlation(correlations, checks, "self"),
    }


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
    """Append one normalized alpha candidate record to the JSONL ledger."""
    details = _unwrap_details(details or {})
    resolved_alpha_id = alpha_id or str(details.get("id") or "")
    resolved_expression = expression or extract_expression(details)
    gate = _normalize_submission_gate(details, submission_check)
    datasets = sorted(set(_compact([dataset_id] + extract_datasets(details))))

    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "alpha_id": resolved_alpha_id,
        "dataset_id": dataset_id,
        "datasets": datasets,
        "expression": resolved_expression,
        "expression_hash": expression_fingerprint(resolved_expression),
        "settings": settings or {},
        "source_template": source_template,
        "metrics": extract_alpha_metrics(details),
        "submission_gate": gate,
    }
    if submission_check:
        record["submission_check"] = submission_check
    if include_raw:
        record["raw_details"] = details

    path = _resolve_ledger_path(ledger_path)
    _append_jsonl(path, [record])
    return {"success": True, "ledger_path": str(path), "record": record}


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
    """Normalize and append all successful alpha results from a multisimulation."""
    alpha_results = multisimulation_result.get("alpha_results") or []
    records = []
    for index, item in enumerate(alpha_results):
        if not isinstance(item, dict) or item.get("error"):
            continue

        details = _unwrap_details(item.get("details") or item)
        expression = ""
        if expressions and index < len(expressions):
            expression = expressions[index]
        if not expression:
            expression = extract_expression(details)

        alpha_id = item.get("alpha_id") or details.get("id") or ""
        submission_check = (submission_checks_by_alpha_id or {}).get(alpha_id)
        record = {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "alpha_id": alpha_id,
            "dataset_id": dataset_id,
            "datasets": sorted(set(_compact([dataset_id] + extract_datasets(details)))),
            "expression": expression,
            "expression_hash": expression_fingerprint(expression),
            "settings": settings or {},
            "source_template": source_template,
            "metrics": extract_alpha_metrics(details),
            "submission_gate": _normalize_submission_gate(details, submission_check),
            "simulation_location": item.get("location", ""),
        }
        if submission_check:
            record["submission_check"] = submission_check
        if include_raw:
            record["raw_details"] = details
        records.append(record)

    path = _resolve_ledger_path(ledger_path)
    if records:
        _append_jsonl(path, records)

    return {
        "success": True,
        "ledger_path": str(path),
        "recorded_count": len(records),
        "skipped_count": len(alpha_results) - len(records),
        "records": records,
    }


def summarize_alpha_ledger(
    min_sharpe: float = 1.0,
    target_count: int = 100,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Summarize ledger progress toward a target number of Sharpe-qualified alphas."""
    path = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(path)
    qualified = [
        record for record in records
        if (record.get("metrics") or {}).get("sharpe") is not None
        and float((record.get("metrics") or {}).get("sharpe")) > min_sharpe
    ]

    datasets: Dict[str, int] = {}
    for record in qualified:
        record_datasets = record.get("datasets") or [record.get("dataset_id")]
        for dataset in _compact(record_datasets):
            datasets[dataset] = datasets.get(dataset, 0) + 1

    top = sorted(
        qualified,
        key=lambda item: float((item.get("metrics") or {}).get("sharpe") or 0.0),
        reverse=True,
    )[:20]

    return {
        "ledger_path": str(path),
        "total_records": len(records),
        "qualified_count": len(qualified),
        "target_count": target_count,
        "remaining_to_target": max(target_count - len(qualified), 0),
        "min_sharpe": min_sharpe,
        "datasets": datasets,
        "top_alpha_ids": [
            {
                "alpha_id": item.get("alpha_id"),
                "dataset_id": item.get("dataset_id"),
                "sharpe": (item.get("metrics") or {}).get("sharpe"),
                "fitness": (item.get("metrics") or {}).get("fitness"),
            }
            for item in top
        ],
    }


def audit_alpha_research_completion(
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    max_examples: int = 20,
) -> Dict[str, Any]:
    """Audit whether the ledger proves the research objective is complete."""
    path = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(path)
    qualified: List[Dict[str, Any]] = []
    rejected: Dict[str, int] = {
        "missing_alpha_id": 0,
        "missing_expression": 0,
        "missing_dataset": 0,
        "missing_or_low_sharpe": 0,
        "submission_not_passed": 0,
        "duplicate_alpha_id": 0,
        "duplicate_expression": 0,
    }
    examples: Dict[str, List[Dict[str, Any]]] = {key: [] for key in rejected}
    seen_alpha_ids = set()
    seen_expression_hashes = set()

    for record in records:
        reason = _qualification_failure_reason(
            record=record,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            seen_alpha_ids=seen_alpha_ids,
            seen_expression_hashes=seen_expression_hashes,
        )
        alpha_id = str(record.get("alpha_id") or "").strip()
        if reason:
            rejected[reason] += 1
            if len(examples[reason]) < max_examples:
                examples[reason].append(_compact_audit_record(record, reason))
            continue

        seen_alpha_ids.add(alpha_id)
        expression_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
        if expression_hash:
            seen_expression_hashes.add(expression_hash)
        qualified.append(record)

    datasets: Dict[str, int] = {}
    for record in qualified:
        for dataset in _compact(record.get("datasets") or [record.get("dataset_id")]):
            datasets[dataset] = datasets.get(dataset, 0) + 1

    qualified_sorted = sorted(
        qualified,
        key=lambda item: float((item.get("metrics") or {}).get("sharpe") or 0.0),
        reverse=True,
    )
    achieved = len(qualified_sorted) >= target_count

    return {
        "achieved": achieved,
        "ledger_path": str(path),
        "total_records": len(records),
        "qualified_count": len(qualified_sorted),
        "target_count": target_count,
        "remaining_to_target": max(target_count - len(qualified_sorted), 0),
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "require_unique_expression": require_unique_expression,
        "dataset_count": len(datasets),
        "datasets": datasets,
        "rejected_counts": rejected,
        "rejected_examples": examples,
        "qualified_alpha_ids": [
            {
                "alpha_id": record.get("alpha_id"),
                "dataset_id": record.get("dataset_id"),
                "datasets": record.get("datasets") or [],
                "sharpe": (record.get("metrics") or {}).get("sharpe"),
                "fitness": (record.get("metrics") or {}).get("fitness"),
                "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
                "submission_passed": _record_submission_passed(record),
            }
            for record in qualified_sorted[: max(target_count, max_examples)]
        ],
    }


def export_alpha_research_report(
    output_path: str = "alpha_research/qualified_alpha_report.md",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a Markdown report with objective status, datasets, and qualified alphas."""
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
        max_examples=10,
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Alpha Research Completion Report",
        "",
        f"- Generated at: {datetime.now(timezone.utc).isoformat()}",
        f"- Ledger: {audit['ledger_path']}",
        f"- Achieved: {audit['achieved']}",
        f"- Qualified count: {audit['qualified_count']} / {audit['target_count']}",
        f"- Minimum Sharpe: {audit['min_sharpe']}",
        f"- Require submission pass: {audit['require_submission_pass']}",
        f"- Require unique expression: {audit['require_unique_expression']}",
        f"- Dataset count: {audit['dataset_count']}",
        "",
        "## Dataset coverage",
        "",
        "| Dataset | Qualified alpha count |",
        "|---|---:|",
    ]
    for dataset, count in sorted(audit["datasets"].items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"| {dataset} | {count} |")

    lines.extend([
        "",
        "## Qualified alphas",
        "",
        "| Alpha ID | Dataset | Sharpe | Fitness | Submission passed |",
        "|---|---|---:|---:|---|",
    ])
    for record in audit["qualified_alpha_ids"]:
        dataset = record.get("dataset_id") or ", ".join(record.get("datasets") or [])
        lines.append(
            "| {alpha_id} | {dataset} | {sharpe} | {fitness} | {passed} |".format(
                alpha_id=record.get("alpha_id") or "",
                dataset=dataset,
                sharpe=record.get("sharpe"),
                fitness=record.get("fitness"),
                passed=record.get("submission_passed"),
            )
        )

    lines.extend([
        "",
        "## Rejection counts",
        "",
        "| Reason | Count |",
        "|---|---:|",
    ])
    for reason, count in audit["rejected_counts"].items():
        lines.append(f"| {reason} | {count} |")

    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return {"success": True, "report_path": str(path), "audit": audit}


def export_qualified_alpha_csv(
    output_path: str = "alpha_research/qualified_alphas.csv",
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export qualified alpha records to CSV for spreadsheet review."""
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "alpha_id",
        "dataset_id",
        "datasets",
        "sharpe",
        "fitness",
        "turnover",
        "margin",
        "submission_passed",
        "source_template",
        "expression",
        "expression_hash",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            metrics = record.get("metrics") or {}
            writer.writerow({
                "alpha_id": record.get("alpha_id"),
                "dataset_id": record.get("dataset_id"),
                "datasets": ",".join(record.get("datasets") or []),
                "sharpe": metrics.get("sharpe"),
                "fitness": metrics.get("fitness"),
                "turnover": metrics.get("turnover"),
                "margin": metrics.get("margin"),
                "submission_passed": _record_submission_passed(record),
                "source_template": record.get("source_template"),
                "expression": record.get("expression"),
                "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
            })
    return {"success": True, "csv_path": str(path), "qualified_count": len(records)}


def export_alpha_evidence_bundle(
    output_path: str = "alpha_research/qualified_alpha_evidence.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Export machine-readable evidence for every counted qualified alpha."""
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    evidence = []
    for record in records[:target_count]:
        evidence.append({
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": record.get("datasets") or [],
            "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
            "expression": record.get("expression"),
            "metrics": record.get("metrics") or {},
            "submission_gate": record.get("submission_gate") or {},
            "submission_check": record.get("submission_check") or {},
            "source_template": record.get("source_template"),
            "settings": record.get("settings") or {},
            "recorded_at": record.get("recorded_at"),
        })

    bundle = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_path": str(_resolve_ledger_path(ledger_path)),
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "require_unique_expression": require_unique_expression,
        "achieved": audit.get("achieved", False),
        "qualified_count": audit.get("qualified_count", 0),
        "audit": audit,
        "evidence_count": len(evidence),
        "evidence": evidence,
    }
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "success": True,
        "evidence_path": str(path),
        "achieved": bundle["achieved"],
        "evidence_count": len(evidence),
    }


def audit_dataset_coverage(
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    min_alpha_per_dataset: int = 1,
) -> Dict[str, Any]:
    """Audit dataset coverage among qualified alpha records."""
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    datasets: Dict[str, Dict[str, Any]] = {}
    for record in records:
        for dataset in _compact(record.get("datasets") or [record.get("dataset_id")]):
            entry = datasets.setdefault(dataset, {"count": 0, "alpha_ids": []})
            entry["count"] += 1
            entry["alpha_ids"].append(record.get("alpha_id"))

    thin = {
        dataset: entry
        for dataset, entry in datasets.items()
        if entry["count"] < min_alpha_per_dataset
    }
    return {
        "qualified_count": len(records),
        "dataset_count": len(datasets),
        "min_alpha_per_dataset": min_alpha_per_dataset,
        "datasets": datasets,
        "thin_datasets": thin,
    }


def diagnose_alpha_research_ledger(
    min_sharpe: float = 1.0,
    ledger_path: Optional[str] = None,
    target_count: int = 100,
) -> Dict[str, Any]:
    """Diagnose research ledger bottlenecks and recommend next search actions."""
    path = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(path)
    total = len(records)
    categories = {
        "qualified_sharpe": 0,
        "submission_passed": 0,
        "missing_dataset": 0,
        "missing_metrics": 0,
        "negative_sharpe": 0,
        "low_sharpe": 0,
        "low_fitness": 0,
        "high_turnover": 0,
        "low_turnover": 0,
        "submission_failed": 0,
    }
    dataset_stats: Dict[str, Dict[str, Any]] = {}
    template_stats: Dict[str, Dict[str, Any]] = {}
    profile_stats: Dict[str, Dict[str, Any]] = {}
    field_type_stats: Dict[str, Dict[str, Any]] = {}
    submission_failures: Dict[str, int] = {}

    for record in records:
        metrics = record.get("metrics") or {}
        sharpe = _to_float(metrics.get("sharpe"))
        fitness = _to_float(metrics.get("fitness"))
        turnover = _normalize_turnover(_to_float(metrics.get("turnover")))
        has_dataset = bool(_compact(record.get("datasets") or [record.get("dataset_id")]))
        if not has_dataset:
            categories["missing_dataset"] += 1
        if sharpe is None:
            categories["missing_metrics"] += 1
        elif sharpe > min_sharpe:
            categories["qualified_sharpe"] += 1
        elif sharpe < 0:
            categories["negative_sharpe"] += 1
        else:
            categories["low_sharpe"] += 1

        if fitness is not None and fitness < 1.0:
            categories["low_fitness"] += 1
        if turnover is not None and turnover > 0.70:
            categories["high_turnover"] += 1
        if turnover is not None and turnover < 0.01:
            categories["low_turnover"] += 1

        if _record_submission_passed(record):
            categories["submission_passed"] += 1
        else:
            categories["submission_failed"] += 1
            for failure in _submission_failure_reasons(record):
                submission_failures[failure] = submission_failures.get(failure, 0) + 1

        for dataset in _compact(record.get("datasets") or [record.get("dataset_id")]):
            _update_performance_stats(dataset_stats, dataset, sharpe, fitness, turnover, _record_submission_passed(record))

        template = str(record.get("source_template") or "unknown")
        _update_performance_stats(template_stats, template, sharpe, fitness, turnover, _record_submission_passed(record))

        settings = record.get("settings") or {}
        profile = str(settings.get("settingsProfile") or settings.get("settings_profile") or "unknown")
        _update_performance_stats(profile_stats, profile, sharpe, fitness, turnover, _record_submission_passed(record))

        field_type = str(settings.get("field_type") or "unknown")
        _update_performance_stats(field_type_stats, field_type, sharpe, fitness, turnover, _record_submission_passed(record))

    qualified_remaining = max(target_count - categories["qualified_sharpe"], 0)
    recommendations = _diagnostic_recommendations(
        total=total,
        categories=categories,
        submission_failures=submission_failures,
        dataset_stats=dataset_stats,
        template_stats=template_stats,
        qualified_remaining=qualified_remaining,
    )
    return {
        "ledger_path": str(path),
        "total_records": total,
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "remaining_by_sharpe_only": qualified_remaining,
        "categories": categories,
        "submission_failures": submission_failures,
        "dataset_stats": _finalize_performance_stats(dataset_stats),
        "template_stats": _finalize_performance_stats(template_stats),
        "profile_stats": _finalize_performance_stats(profile_stats),
        "field_type_stats": _finalize_performance_stats(field_type_stats),
        "recommendations": recommendations,
    }


def compact_alpha_research_ledger(
    ledger_path: Optional[str] = None,
    output_path: str = "alpha_research/ledger.compacted.jsonl",
) -> Dict[str, Any]:
    """Write a de-duplicated research ledger copy, keeping strongest records."""
    source = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(source)
    compacted: Dict[str, Dict[str, Any]] = {}
    for record in records:
        expression = record.get("expression") or ""
        expression_hash = record.get("expression_hash") or expression_fingerprint(expression)
        if expression_hash and not record.get("expression_hash"):
            record = {**record, "expression_hash": expression_hash}

        key = str(record.get("alpha_id") or "").strip() or expression_hash or expression
        if not key:
            continue

        previous = compacted.get(key)
        if previous is None or _record_quality_score(record) > _record_quality_score(previous):
            compacted[key] = record

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _write_jsonl(output, compacted.values())
    return {
        "success": True,
        "source_path": str(source),
        "output_path": str(output),
        "input_count": len(records),
        "output_count": len(compacted),
        "removed_count": max(len(records) - len(compacted), 0),
    }


def extract_expression(details: Dict[str, Any]) -> str:
    """Best-effort extraction of the FASTEXPR code from alpha details."""
    details = _unwrap_details(details)
    regular = details.get("regular")
    if isinstance(regular, dict):
        return str(regular.get("code") or regular.get("expression") or "")
    if isinstance(regular, str):
        return regular
    code = details.get("code") or details.get("expression")
    return str(code or "")


def expression_fingerprint(expression: str) -> str:
    """Return a stable fingerprint for expression-level de-duplication."""
    normalized = " ".join(str(expression or "").split()).lower()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _field_expression(field_id: str, field_type: str) -> str:
    normalized_type = str(field_type or "MATRIX").upper()
    if normalized_type == "VECTOR":
        return f"vec_avg({field_id})"
    return field_id


def _ordered_unique(values: List[str]) -> List[str]:
    seen = set()
    output = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def extract_datasets(details: Dict[str, Any]) -> List[str]:
    """Best-effort extraction of dataset ids from alpha details."""
    details = _unwrap_details(details)
    datasets = []
    for key in ("dataset", "dataSet", "datasetId", "dataSetId"):
        value = details.get(key)
        if isinstance(value, str):
            datasets.append(value)
        elif isinstance(value, dict):
            datasets.append(str(value.get("id") or ""))

    for field_key in ("dataFields", "fields"):
        values = details.get(field_key) or []
        if isinstance(values, list):
            for value in values:
                if isinstance(value, dict):
                    dataset = value.get("dataset") or value.get("dataSet") or {}
                    if isinstance(dataset, dict):
                        datasets.append(str(dataset.get("id") or ""))
                    elif isinstance(dataset, str):
                        datasets.append(dataset)

    return _compact(datasets)


def _normalize_submission_gate(
    details: Dict[str, Any],
    submission_check: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if isinstance(submission_check, dict):
        if isinstance(submission_check.get("gate_checks"), dict):
            return submission_check["gate_checks"]
        if isinstance(submission_check.get("submission_gate"), dict):
            return submission_check["submission_gate"]
        if "all_passed" in submission_check and "checks" in submission_check:
            return submission_check
    return evaluate_submission_gate(details)


def _qualification_failure_reason(
    record: Dict[str, Any],
    min_sharpe: float,
    require_submission_pass: bool,
    require_unique_expression: bool,
    seen_alpha_ids: set,
    seen_expression_hashes: set,
) -> Optional[str]:
    alpha_id = str(record.get("alpha_id") or "").strip()
    if not alpha_id:
        return "missing_alpha_id"
    if alpha_id in seen_alpha_ids:
        return "duplicate_alpha_id"
    if not str(record.get("expression") or "").strip():
        return "missing_expression"
    expression_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
    if require_unique_expression and expression_hash in seen_expression_hashes:
        return "duplicate_expression"
    if not _compact(record.get("datasets") or [record.get("dataset_id")]):
        return "missing_dataset"

    sharpe = _to_float((record.get("metrics") or {}).get("sharpe"))
    if sharpe is None or sharpe <= min_sharpe:
        return "missing_or_low_sharpe"

    if require_submission_pass and not _record_submission_passed(record):
        return "submission_not_passed"
    return None


def _qualified_records(
    min_sharpe: float,
    require_submission_pass: bool,
    require_unique_expression: bool,
    ledger_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    records = _read_jsonl(_resolve_ledger_path(ledger_path))
    qualified = []
    seen_alpha_ids = set()
    seen_expression_hashes = set()
    for record in records:
        reason = _qualification_failure_reason(
            record=record,
            min_sharpe=min_sharpe,
            require_submission_pass=require_submission_pass,
            require_unique_expression=require_unique_expression,
            seen_alpha_ids=seen_alpha_ids,
            seen_expression_hashes=seen_expression_hashes,
        )
        if reason:
            continue
        seen_alpha_ids.add(str(record.get("alpha_id") or "").strip())
        expression_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
        if expression_hash:
            seen_expression_hashes.add(expression_hash)
        qualified.append(record)
    return sorted(
        qualified,
        key=lambda item: float((item.get("metrics") or {}).get("sharpe") or 0.0),
        reverse=True,
    )


def _record_submission_passed(record: Dict[str, Any]) -> bool:
    submission_check = record.get("submission_check")
    if isinstance(submission_check, dict) and submission_check.get("all_passed") is True:
        return True

    gate = record.get("submission_gate")
    if isinstance(gate, dict) and gate.get("all_passed") is True:
        return True
    return False


def _compact_audit_record(record: Dict[str, Any], reason: str) -> Dict[str, Any]:
    return {
        "reason": reason,
        "alpha_id": record.get("alpha_id"),
        "dataset_id": record.get("dataset_id"),
        "datasets": record.get("datasets") or [],
        "sharpe": (record.get("metrics") or {}).get("sharpe"),
        "fitness": (record.get("metrics") or {}).get("fitness"),
        "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
        "submission_passed": _record_submission_passed(record),
    }


def _record_quality_score(record: Dict[str, Any]) -> float:
    metrics = record.get("metrics") or {}
    sharpe = _to_float(metrics.get("sharpe")) or -999.0
    fitness = _to_float(metrics.get("fitness")) or 0.0
    score = sharpe * 100.0 + fitness
    if _record_submission_passed(record):
        score += 10000.0
    if _compact(record.get("datasets") or [record.get("dataset_id")]):
        score += 1000.0
    if record.get("expression"):
        score += 100.0
    return score


def _submission_failure_reasons(record: Dict[str, Any]) -> List[str]:
    reasons: List[str] = []
    gate = record.get("submission_gate") or {}
    if isinstance(gate, dict):
        failed_checks = gate.get("failed_checks") or []
        missing_checks = gate.get("missing_checks") or []
        reasons.extend(str(item) for item in failed_checks)
        reasons.extend(f"missing_{item}" for item in missing_checks)

    submission_check = record.get("submission_check") or {}
    if isinstance(submission_check, dict):
        if submission_check.get("error"):
            reasons.append("submission_check_error")
        checks = submission_check.get("correlation_checks") or {}
        if isinstance(checks, dict) and checks.get("all_passed") is False:
            reasons.append("correlation")

    return reasons or ["unknown"]


def _update_performance_stats(
    stats: Dict[str, Dict[str, Any]],
    key: str,
    sharpe: Optional[float],
    fitness: Optional[float],
    turnover: Optional[float],
    submission_passed: bool,
) -> None:
    entry = stats.setdefault(key, {
        "attempts": 0,
        "qualified_sharpe": 0,
        "submission_passed": 0,
        "sum_sharpe": 0.0,
        "sum_fitness": 0.0,
        "sum_turnover": 0.0,
        "count_sharpe": 0,
        "count_fitness": 0,
        "count_turnover": 0,
        "best_sharpe": None,
    })
    entry["attempts"] += 1
    if sharpe is not None:
        entry["sum_sharpe"] += sharpe
        entry["count_sharpe"] += 1
        entry["best_sharpe"] = sharpe if entry["best_sharpe"] is None else max(entry["best_sharpe"], sharpe)
        if sharpe > 1.0:
            entry["qualified_sharpe"] += 1
    if fitness is not None:
        entry["sum_fitness"] += fitness
        entry["count_fitness"] += 1
    if turnover is not None:
        entry["sum_turnover"] += turnover
        entry["count_turnover"] += 1
    if submission_passed:
        entry["submission_passed"] += 1


def _finalize_performance_stats(stats: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    finalized: Dict[str, Dict[str, Any]] = {}
    for key, entry in stats.items():
        attempts = max(int(entry.get("attempts") or 0), 1)
        finalized[key] = {
            "attempts": entry.get("attempts", 0),
            "qualified_sharpe": entry.get("qualified_sharpe", 0),
            "submission_passed": entry.get("submission_passed", 0),
            "qualified_rate": entry.get("qualified_sharpe", 0) / attempts,
            "submission_pass_rate": entry.get("submission_passed", 0) / attempts,
            "avg_sharpe": _safe_average(entry, "sum_sharpe", "count_sharpe"),
            "avg_fitness": _safe_average(entry, "sum_fitness", "count_fitness"),
            "avg_turnover": _safe_average(entry, "sum_turnover", "count_turnover"),
            "best_sharpe": entry.get("best_sharpe"),
        }
    return dict(sorted(
        finalized.items(),
        key=lambda item: (item[1]["qualified_sharpe"], item[1]["best_sharpe"] or -999),
        reverse=True,
    ))


def _safe_average(entry: Dict[str, Any], sum_key: str, count_key: str) -> Optional[float]:
    count = int(entry.get(count_key) or 0)
    if count <= 0:
        return None
    return float(entry.get(sum_key) or 0.0) / count


def _diagnostic_recommendations(
    total: int,
    categories: Dict[str, int],
    submission_failures: Dict[str, int],
    dataset_stats: Dict[str, Dict[str, Any]],
    template_stats: Dict[str, Dict[str, Any]],
    qualified_remaining: int,
) -> List[Dict[str, Any]]:
    recommendations: List[Dict[str, Any]] = []
    if total == 0:
        recommendations.append({
            "priority": "high",
            "action": "start_runner",
            "reason": "No alpha records exist yet.",
            "suggested_command": "python scripts/alpha_research_runner.py start --settings-profile conservative",
        })
        return recommendations

    if qualified_remaining > 0:
        recommendations.append({
            "priority": "high",
            "action": "continue_search",
            "reason": f"{qualified_remaining} more Sharpe-qualified records are needed.",
            "suggested_command": "python scripts/alpha_research_runner.py step --max-new-batches 1",
        })

    if categories["high_turnover"] / max(total, 1) > 0.25:
        recommendations.append({
            "priority": "high",
            "action": "switch_profile",
            "reason": "High turnover is common; increase decay and use the low_turnover profile.",
            "suggested_command": "python scripts/alpha_research_runner.py start --settings-profile low_turnover --overwrite",
        })

    if categories["low_fitness"] / max(total, 1) > 0.40:
        recommendations.append({
            "priority": "medium",
            "action": "change_templates",
            "reason": "Fitness is weak; prioritize persistent and volatility-adjusted field templates.",
            "strategy_ids": ["field_persistence", "field_vol_adjusted", "field_acceleration"],
        })

    if categories["negative_sharpe"] > categories["qualified_sharpe"]:
        recommendations.append({
            "priority": "medium",
            "action": "flip_direction",
            "reason": "Negative Sharpe count exceeds qualified Sharpe count; include inverted expressions and re-test promising datasets.",
            "strategy_ids": ["field_reversion", "field_momentum"],
        })

    if submission_failures.get("correlation", 0) > 0 or submission_failures.get("prod_correlation", 0) > 0:
        recommendations.append({
            "priority": "high",
            "action": "increase_diversity",
            "reason": "Correlation failures exist; expand datasets and switch templates before reusing the same field family.",
            "suggested_profile": "diversified",
        })

    best_datasets = _best_stat_keys(dataset_stats, limit=5)
    if best_datasets:
        recommendations.append({
            "priority": "medium",
            "action": "exploit_datasets",
            "reason": "Some datasets already show better hit rates; allocate more batches there.",
            "dataset_ids": best_datasets,
        })

    best_templates = _best_stat_keys(template_stats, limit=3)
    if best_templates:
        recommendations.append({
            "priority": "medium",
            "action": "exploit_templates",
            "reason": "Some templates already show better hit rates; prioritize them in the next run.",
            "strategy_ids": best_templates,
        })

    return recommendations


def _best_stat_keys(stats: Dict[str, Dict[str, Any]], limit: int) -> List[str]:
    finalized = _finalize_performance_stats(stats)
    out = []
    for key, entry in finalized.items():
        if key == "unknown":
            continue
        if entry.get("qualified_sharpe", 0) > 0 or (entry.get("best_sharpe") or -999) > 0.5:
            out.append(key)
        if len(out) >= limit:
            break
    return out


def _resolve_ledger_path(ledger_path: Optional[str] = None) -> Path:
    return Path(ledger_path) if ledger_path else DEFAULT_LEDGER_PATH


def _append_jsonl(path: Path, records: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_jsonl(path: Path, records: Iterable[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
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


def _unwrap_details(details: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(details, dict) and isinstance(details.get("details"), dict):
        return details["details"]
    return details if isinstance(details, dict) else {}


def _first_float(*dicts_and_names: Any) -> Optional[float]:
    names = ("sharpe", "fitness", "turnover", "margin", "returns", "drawdown")
    if dicts_and_names and isinstance(dicts_and_names[-1], str):
        names = (dicts_and_names[-1],)
        dicts = dicts_and_names[:-1]
    else:
        dicts = dicts_and_names

    for data in dicts:
        if not isinstance(data, dict):
            continue
        for name in names:
            for key in (name, name.lower(), name.upper(), _camel(name)):
                if key in data:
                    value = _to_float(data.get(key))
                    if value is not None:
                        return value
    return None


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace("%", "")
        if not cleaned:
            return None
        try:
            number = float(cleaned)
            return number / 100.0 if "%" in value else number
        except ValueError:
            return None
    return None


def _normalize_turnover(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return value / 100.0 if value > 1.0 else value


def _extract_correlation(
    correlations: Dict[str, Any],
    checks: Dict[str, Any],
    kind: str,
) -> Optional[float]:
    candidates = []
    for source in (correlations, checks):
        if not isinstance(source, dict):
            continue
        candidates.extend([
            source.get(f"{kind}_correlation"),
            source.get(f"{kind}Correlation"),
            source.get(kind),
        ])
        nested = source.get("checks") or {}
        if isinstance(nested, dict):
            item = nested.get("production" if kind == "prod" else kind) or nested.get(kind)
            if isinstance(item, dict):
                candidates.append(item.get("max_correlation"))
                candidates.append(item.get("maxCorrelation"))
    for value in candidates:
        number = _to_float(value)
        if number is not None:
            return number
    return None


def _gt(value: Optional[float], threshold: float) -> Optional[bool]:
    return None if value is None else value > threshold


def _lt(value: Optional[float], threshold: float) -> Optional[bool]:
    return None if value is None else value < threshold


def _between(value: Optional[float], low: float, high: float) -> Optional[bool]:
    return None if value is None else low < value < high


def _compact(values: Iterable[Any]) -> List[str]:
    result = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            result.append(text)
    return result


def _camel(name: str) -> str:
    parts = re.split(r"[_\s-]+", name)
    return parts[0] + "".join(part[:1].upper() + part[1:] for part in parts[1:])
