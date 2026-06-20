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
    {
        "id": "field_zscore_reversion",
        "name": "Z-score field reversion",
        "rationale": "Fade statistically stretched field levels after backfill and smoothing.",
        "required_operators": ["rank", "ts_backfill", "ts_zscore", "ts_mean", "ts_rank"],
        "variant_expressions": [
            "-rank(ts_zscore(ts_backfill({field}, 252), 22))",
            "-rank(ts_zscore(ts_backfill({field}, 252), 66))",
            "-rank(ts_zscore(ts_mean(ts_backfill({field}, 252), 5), 22))",
            "-rank(ts_zscore(ts_mean(ts_backfill({field}, 252), 22), 66))",
            "-rank(ts_rank(ts_zscore(ts_backfill({field}, 252), 22), 66))",
            "-rank(ts_rank(ts_zscore(ts_mean(ts_backfill({field}, 252), 5), 66), 120))",
            "rank(ts_zscore(ts_backfill({field}, 252), 22))",
            "rank(ts_zscore(ts_mean(ts_backfill({field}, 252), 22), 120))",
        ],
    },
    {
        "id": "field_decay_trend",
        "name": "Decay-smoothed field trend",
        "rationale": "Use decay-smoothed field changes to keep trend signals while reducing turnover.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_decay_linear", "ts_rank"],
        "variant_expressions": [
            "rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 5), 22))",
            "rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 22), 66))",
            "rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 66), 120))",
            "rank(ts_rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 5), 22), 66))",
            "rank(ts_rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 22), 66), 120))",
            "-rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 5), 22))",
            "-rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 22), 66))",
            "-rank(ts_rank(ts_decay_linear(ts_delta(ts_backfill({field}, 252), 22), 66), 120))",
        ],
    },
    {
        "id": "field_volatility_scaled",
        "name": "Volatility-scaled field signal",
        "rationale": "Scale field changes by their own recent volatility to reduce noisy tails.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_std_dev", "ts_mean"],
        "variant_expressions": [
            "rank(ts_delta(ts_backfill({field}, 252), 5) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 5), 66)))",
            "rank(ts_delta(ts_backfill({field}, 252), 22) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 5), 66)))",
            "rank(ts_delta(ts_backfill({field}, 252), 66) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 22), 120)))",
            "-rank(ts_delta(ts_backfill({field}, 252), 5) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 5), 66)))",
            "-rank(ts_delta(ts_backfill({field}, 252), 22) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 22), 120)))",
            "rank(ts_mean(ts_delta(ts_backfill({field}, 252), 5), 22) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 5), 66)))",
            "rank(ts_mean(ts_delta(ts_backfill({field}, 252), 22), 66) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 22), 120)))",
            "-rank(ts_mean(ts_delta(ts_backfill({field}, 252), 22), 66) / (1 + ts_std_dev(ts_delta(ts_backfill({field}, 252), 22), 120)))",
        ],
    },
    {
        "id": "field_group_neutralized",
        "name": "Group-neutralized field signal",
        "rationale": "Neutralize field signals by sector, industry, or subindustry to lower crowding and correlation risk.",
        "required_operators": ["rank", "ts_backfill", "ts_delta", "ts_mean", "ts_rank", "group_neutralize"],
        "variant_expressions": [
            "group_neutralize(rank(ts_delta(ts_backfill({field}, 252), 5)), sector)",
            "group_neutralize(rank(ts_delta(ts_backfill({field}, 252), 22)), industry)",
            "group_neutralize(rank(ts_delta(ts_backfill({field}, 252), 66)), subindustry)",
            "group_neutralize(-rank(ts_delta(ts_backfill({field}, 252), 5)), sector)",
            "group_neutralize(-rank(ts_delta(ts_backfill({field}, 252), 22)), industry)",
            "group_neutralize(rank(ts_mean(ts_backfill({field}, 252), 22)), industry)",
            "group_neutralize(rank(ts_rank(ts_backfill({field}, 252), 120)), subindustry)",
            "group_neutralize(-rank(ts_rank(ts_backfill({field}, 252), 120)), subindustry)",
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
        "source",
        "seed_batch_id",
        "batch_id",
        "batch_key",
        "field_id",
        "field_name",
        "field_type",
        "multisimulation_id",
        "multisimulation_location",
        "seed_audit_passed",
        "expression",
        "expression_hash",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            metrics = record.get("metrics") or {}
            provenance = _record_provenance(record)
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
                "source": provenance.get("source"),
                "seed_batch_id": provenance.get("seed_batch_id"),
                "batch_id": provenance.get("batch_id"),
                "batch_key": provenance.get("batch_key"),
                "field_id": provenance.get("field_id"),
                "field_name": provenance.get("field_name"),
                "field_type": provenance.get("field_type"),
                "multisimulation_id": provenance.get("multisimulation_id"),
                "multisimulation_location": provenance.get("multisimulation_location"),
                "seed_audit_passed": provenance.get("seed_audit_passed"),
                "expression": record.get("expression"),
                "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
            })
    return {"success": True, "csv_path": str(path), "qualified_count": len(records)}


def _record_provenance(record: Dict[str, Any]) -> Dict[str, Any]:
    settings = record.get("settings") or {}
    return {
        "source": _first_provenance_value(settings, record, "source", "batch_source"),
        "seed_batch_id": _first_provenance_value(settings, record, "seed_batch_id"),
        "batch_id": _first_provenance_value(settings, record, "batch_id"),
        "batch_key": _first_provenance_value(settings, record, "batch_key", "key"),
        "dataset_id": _first_provenance_value(settings, record, "dataset_id"),
        "field_id": _first_provenance_value(settings, record, "field_id", "fieldId"),
        "field_name": _first_provenance_value(settings, record, "field_name", "fieldName"),
        "field_type": _first_provenance_value(settings, record, "field_type", "fieldType"),
        "strategy_id": _first_provenance_value(settings, record, "strategy_id", "source_template"),
        "multisimulation_id": _first_provenance_value(settings, record, "multisimulation_id", "simulation_id"),
        "multisimulation_location": _first_provenance_value(settings, record, "multisimulation_location", "simulation_location"),
        "seed_audit_passed": _first_provenance_value(settings, record, "seed_audit_passed"),
    }


def _first_provenance_value(settings: Dict[str, Any], record: Dict[str, Any], *names: str) -> Any:
    for container in (settings, record):
        if not isinstance(container, dict):
            continue
        for name in names:
            value = container.get(name)
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return ""


def export_alpha_completion_manifest(
    output_path: str = "alpha_research/completion_manifest.json",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    max_blocker_examples: int = 50,
) -> Dict[str, Any]:
    """Export a machine-readable manifest of completion evidence and blockers."""
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
        max_examples=max_blocker_examples,
    )
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    qualified_alphas = []
    for record in records[:target_count]:
        metrics = record.get("metrics") or {}
        qualified_alphas.append({
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": record.get("datasets") or [],
            "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
            "source_template": record.get("source_template"),
            "provenance": _record_provenance(record),
            "settings": record.get("settings") or {},
            "metrics": {
                "sharpe": metrics.get("sharpe"),
                "fitness": metrics.get("fitness"),
                "turnover": metrics.get("turnover"),
                "margin": metrics.get("margin"),
            },
            "submission_passed": _record_submission_passed(record),
        })

    achieved = bool(audit.get("achieved"))
    blockers = []
    non_counted_rejections = []
    remaining = int(audit.get("remaining_to_target") or 0)
    if remaining:
        blockers.append({
            "reason": "insufficient_qualified_alpha_count",
            "count": remaining,
            "message": f"{remaining} more qualified alpha records are required.",
        })
    for reason, count in (audit.get("rejected_counts") or {}).items():
        if count:
            item = {
                "reason": reason,
                "count": count,
                "examples": (audit.get("rejected_examples") or {}).get(reason, []),
            }
            if achieved:
                non_counted_rejections.append(item)
            else:
                blockers.append(item)

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "achieved": achieved,
        "requirements": {
            "target_count": target_count,
            "min_sharpe": min_sharpe,
            "require_submission_pass": require_submission_pass,
            "require_unique_expression": require_unique_expression,
            "require_alpha_id": True,
            "require_expression": True,
            "require_dataset_evidence": True,
        },
        "ledger_path": audit.get("ledger_path"),
        "qualified_count": audit.get("qualified_count"),
        "remaining_to_target": audit.get("remaining_to_target"),
        "dataset_count": audit.get("dataset_count"),
        "datasets": audit.get("datasets") or {},
        "qualified_alphas": qualified_alphas,
        "blockers": blockers,
        "non_counted_rejections": non_counted_rejections,
        "next_commands": [
            "python scripts/alpha_research_runner.py backfill-checks",
            "python scripts/alpha_research_runner.py gate-diagnose",
            "python scripts/alpha_research_runner.py adapt",
            "python scripts/alpha_research_runner.py finalize",
        ],
    }

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "success": True,
        "manifest_path": str(path),
        "achieved": manifest["achieved"],
        "qualified_count": manifest["qualified_count"],
        "remaining_to_target": manifest["remaining_to_target"],
        "blocker_count": len(blockers),
        "manifest": manifest,
    }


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
    """Export the fixed, auditable queue of qualified alphas intended for submission."""
    audit = audit_alpha_research_completion(
        min_sharpe=min_sharpe,
        target_count=target_count,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
        max_examples=50,
    )
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )
    records = sorted(
        records,
        key=lambda record: (
            -float((record.get("metrics") or {}).get("sharpe") or 0.0),
            str(record.get("alpha_id") or ""),
        ),
    )
    queue = []
    selected_hashes = set()
    dataset_counts: Dict[str, int] = {}
    template_counts: Dict[str, int] = {}

    def can_select(record: Dict[str, Any], enforce_limits: bool) -> bool:
        if len(queue) >= target_count:
            return False
        expr_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
        if expr_hash in selected_hashes:
            return False
        if not enforce_limits:
            return True
        datasets = _compact(record.get("datasets") or [record.get("dataset_id")])
        template = str(record.get("source_template") or "unknown")
        if max_per_template > 0 and template_counts.get(template, 0) >= max_per_template:
            return False
        if max_per_dataset > 0:
            for dataset in datasets:
                if dataset_counts.get(dataset, 0) >= max_per_dataset:
                    return False
        return True

    def append_record(record: Dict[str, Any], limit_relaxed: bool) -> None:
        metrics = record.get("metrics") or {}
        datasets = _compact(record.get("datasets") or [record.get("dataset_id")])
        for dataset in datasets:
            dataset_counts[dataset] = dataset_counts.get(dataset, 0) + 1
        template = str(record.get("source_template") or "unknown")
        template_counts[template] = template_counts.get(template, 0) + 1
        expr_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
        selected_hashes.add(expr_hash)
        queue.append({
            "rank": len(queue) + 1,
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": datasets,
            "expression_hash": expr_hash,
            "source_template": template,
            "provenance": _record_provenance(record),
            "settings_profile": (record.get("settings") or {}).get("settingsProfile")
                or (record.get("settings") or {}).get("settings_profile"),
            "metrics": {
                "sharpe": metrics.get("sharpe"),
                "fitness": metrics.get("fitness"),
                "turnover": metrics.get("turnover"),
                "margin": metrics.get("margin"),
            },
            "submission_passed": _record_submission_passed(record),
            "limit_relaxed": limit_relaxed,
        })

    for record in records:
        if can_select(record, enforce_limits=True):
            append_record(record, limit_relaxed=False)
        if len(queue) >= target_count:
            break

    restricted_queue_count = len(queue)
    if len(queue) < target_count:
        for record in records:
            if can_select(record, enforce_limits=False):
                append_record(record, limit_relaxed=True)
            if len(queue) >= target_count:
                break

    package = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_path": str(_resolve_ledger_path(ledger_path)),
        "achieved": bool(audit.get("achieved")),
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "require_unique_expression": require_unique_expression,
        "max_per_dataset": max_per_dataset,
        "max_per_template": max_per_template,
        "queue_count": len(queue),
        "restricted_queue_count": restricted_queue_count,
        "limit_relaxed_count": len([item for item in queue if item.get("limit_relaxed")]),
        "remaining_to_target": max(target_count - len(queue), 0),
        "dataset_counts": dataset_counts,
        "template_counts": template_counts,
        "queue": queue,
        "excluded_summary": audit.get("rejected_counts") or {},
        "excluded_examples": audit.get("rejected_examples") or {},
    }
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(package, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return {
        "success": True,
        "queue_path": str(path),
        "achieved": package["achieved"],
        "queue_count": len(queue),
        "remaining_to_target": package["remaining_to_target"],
        "dataset_count": len(dataset_counts),
        "queue": package,
    }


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
            "provenance": _record_provenance(record),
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


def export_alpha_provenance_report(
    output_path: str = "alpha_research/alpha_provenance.json",
    markdown_path: str = "alpha_research/alpha_provenance.md",
    min_sharpe: float = 1.0,
    target_count: int = 100,
    require_submission_pass: bool = True,
    require_unique_expression: bool = True,
    ledger_path: Optional[str] = None,
    require_field_id: bool = False,
    require_batch_id: bool = False,
    require_multisimulation_id: bool = False,
) -> Dict[str, Any]:
    """Export provenance coverage for counted qualified alpha records."""
    records = _qualified_records(
        min_sharpe=min_sharpe,
        require_submission_pass=require_submission_pass,
        require_unique_expression=require_unique_expression,
        ledger_path=ledger_path,
    )[:target_count]
    coverage = {
        "alpha_id": 0,
        "dataset": 0,
        "field_id": 0,
        "source": 0,
        "seed_batch_id": 0,
        "batch_id": 0,
        "batch_key": 0,
        "multisimulation_id": 0,
        "multisimulation_location": 0,
    }
    missing_examples: Dict[str, List[Dict[str, Any]]] = {
        "dataset": [],
        "field_id": [],
        "batch_id": [],
        "multisimulation_id": [],
        "seed_batch_id": [],
    }
    items = []
    for record in records:
        metrics = record.get("metrics") or {}
        provenance = _record_provenance(record)
        datasets = _compact(record.get("datasets") or [record.get("dataset_id"), provenance.get("dataset_id")])
        source = str(provenance.get("source") or "")
        checks = {
            "alpha_id": bool(str(record.get("alpha_id") or "").strip()),
            "dataset": bool(datasets),
            "field_id": bool(str(provenance.get("field_id") or "").strip()),
            "source": bool(source),
            "seed_batch_id": bool(str(provenance.get("seed_batch_id") or "").strip()),
            "batch_id": bool(str(provenance.get("batch_id") or "").strip()),
            "batch_key": bool(str(provenance.get("batch_key") or "").strip()),
            "multisimulation_id": bool(str(provenance.get("multisimulation_id") or "").strip()),
            "multisimulation_location": bool(str(provenance.get("multisimulation_location") or "").strip()),
        }
        for key, passed in checks.items():
            if passed:
                coverage[key] += 1
        item = {
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": datasets,
            "source_template": record.get("source_template"),
            "expression_hash": record.get("expression_hash") or expression_fingerprint(record.get("expression") or ""),
            "provenance": provenance,
            "sharpe": metrics.get("sharpe"),
            "checks": checks,
        }
        if not checks["dataset"] and len(missing_examples["dataset"]) < 25:
            missing_examples["dataset"].append(item)
        if require_field_id and not checks["field_id"] and len(missing_examples["field_id"]) < 25:
            missing_examples["field_id"].append(item)
        if require_batch_id and not checks["batch_id"] and len(missing_examples["batch_id"]) < 25:
            missing_examples["batch_id"].append(item)
        if require_multisimulation_id and not checks["multisimulation_id"] and len(missing_examples["multisimulation_id"]) < 25:
            missing_examples["multisimulation_id"].append(item)
        if source == "seed_batch" and not checks["seed_batch_id"] and len(missing_examples["seed_batch_id"]) < 25:
            missing_examples["seed_batch_id"].append(item)
        items.append(item)

    required_missing = {
        "dataset": len(missing_examples["dataset"]),
        "field_id": len(missing_examples["field_id"]) if require_field_id else 0,
        "batch_id": len(missing_examples["batch_id"]) if require_batch_id else 0,
        "multisimulation_id": len(missing_examples["multisimulation_id"]) if require_multisimulation_id else 0,
        "seed_batch_id": len(missing_examples["seed_batch_id"]),
    }
    report = {
        "success": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_path": str(_resolve_ledger_path(ledger_path)),
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "require_unique_expression": require_unique_expression,
        "require_field_id": require_field_id,
        "require_batch_id": require_batch_id,
        "require_multisimulation_id": require_multisimulation_id,
        "qualified_count": len(records),
        "provenance_complete": len(records) >= target_count and all(count == 0 for count in required_missing.values()),
        "coverage": coverage,
        "required_missing": required_missing,
        "missing_examples": missing_examples,
        "records": items,
    }
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    if markdown_path:
        markdown = Path(markdown_path)
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(_render_alpha_provenance_markdown(report), encoding="utf-8")
        report["markdown_path"] = str(markdown)
    report["output_path"] = str(path)
    return report


def _render_alpha_provenance_markdown(report: Dict[str, Any]) -> str:
    lines = [
        "# Alpha Provenance Report",
        "",
        f"- Generated at: {report.get('generated_at')}",
        f"- Qualified count: {report.get('qualified_count')}",
        f"- Target count: {report.get('target_count')}",
        f"- Provenance complete: {report.get('provenance_complete')}",
        "",
        "## Coverage",
        "",
        "| Field | Count |",
        "|---|---:|",
    ]
    for key, count in (report.get("coverage") or {}).items():
        lines.append(f"| `{key}` | {count} |")
    lines.extend([
        "",
        "## Required missing",
        "",
        "| Field | Missing examples |",
        "|---|---:|",
    ])
    for key, count in (report.get("required_missing") or {}).items():
        lines.append(f"| `{key}` | {count} |")
    lines.extend([
        "",
        "## Alpha provenance",
        "",
        "| Rank | Alpha | Dataset | Template | Source | Seed batch | Field | Multisim | Sharpe |",
        "|---:|---|---|---|---|---|---|---|---:|",
    ])
    for index, item in enumerate(report.get("records") or [], start=1):
        provenance = item.get("provenance") or {}
        lines.append(
            f"| {index} | {_md_cell(item.get('alpha_id'))} | {_md_cell(', '.join(item.get('datasets') or []))} | "
            f"{_md_cell(item.get('source_template'))} | {_md_cell(provenance.get('source'))} | "
            f"{_md_cell(provenance.get('seed_batch_id'))} | {_md_cell(provenance.get('field_id'))} | "
            f"{_md_cell(provenance.get('multisimulation_id'))} | {item.get('sharpe')} |"
        )
    lines.append("")
    return "\n".join(lines)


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


def export_alpha_dataset_lineage_report(
    output_path: str = "alpha_research/dataset_lineage.json",
    markdown_path: Optional[str] = "alpha_research/dataset_lineage.md",
    ledger_path: Optional[str] = None,
    catalog_path: str = "alpha_research/field_catalog.jsonl",
    min_sharpe: float = 1.0,
    require_submission_pass: bool = True,
    target_count: int = 100,
) -> Dict[str, Any]:
    """Export dataset evidence and inference status for Sharpe-qualified alpha records."""
    ledger = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(ledger)
    catalog = _read_lineage_field_catalog(catalog_path)
    lineages = []
    missing_dataset = []
    inferred_dataset = []
    explicit_dataset = []

    for record in records:
        metrics = record.get("metrics") or {}
        sharpe = _to_float(metrics.get("sharpe"))
        if sharpe is None or sharpe <= min_sharpe:
            continue
        if require_submission_pass and not _record_submission_passed(record):
            continue

        expression = record.get("expression") or ""
        explicit = _compact(record.get("datasets") or [record.get("dataset_id")])
        inferred = _infer_lineage_datasets(expression, catalog)
        datasets = sorted(set(explicit + inferred))
        source = "explicit" if explicit else "missing"
        if explicit and inferred:
            source = "explicit_and_inferred"
        elif inferred:
            source = "inferred_from_field_catalog"

        item = {
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": datasets,
            "explicit_datasets": explicit,
            "inferred_datasets": inferred,
            "dataset_source": source,
            "expression_hash": record.get("expression_hash") or expression_fingerprint(expression),
            "source_template": record.get("source_template"),
            "provenance": _record_provenance(record),
            "sharpe": sharpe,
            "submission_passed": _record_submission_passed(record),
        }
        lineages.append(item)
        if explicit:
            explicit_dataset.append(item)
        elif inferred:
            inferred_dataset.append(item)
        else:
            missing_dataset.append(item)

    lineages = sorted(lineages, key=lambda item: (-float(item.get("sharpe") or 0.0), str(item.get("alpha_id") or "")))
    counted = lineages[:target_count]
    dataset_counts: Dict[str, int] = {}
    for item in counted:
        for dataset in item.get("datasets") or []:
            dataset_counts[dataset] = dataset_counts.get(dataset, 0) + 1

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_path": str(ledger),
        "catalog_path": catalog_path,
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "require_submission_pass": require_submission_pass,
        "catalog_field_count": len(catalog),
        "eligible_count": len(lineages),
        "counted_count": len(counted),
        "missing_dataset_count": len([item for item in counted if not item.get("datasets")]),
        "inferred_dataset_count": len([item for item in counted if item.get("dataset_source") == "inferred_from_field_catalog"]),
        "explicit_dataset_count": len([item for item in counted if item.get("explicit_datasets")]),
        "dataset_counts": dict(sorted(dataset_counts.items(), key=lambda item: (-item[1], item[0]))),
        "counted_lineages": counted,
        "missing_dataset_examples": missing_dataset[:50],
        "inferred_dataset_examples": inferred_dataset[:50],
        "all_lineages": lineages,
        "recommendations": _dataset_lineage_recommendations(counted, catalog_path),
    }

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    written_markdown_path = ""
    if markdown_path:
        md = Path(markdown_path)
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(_dataset_lineage_markdown(report), encoding="utf-8")
        written_markdown_path = str(md)

    return {
        "success": True,
        "report_path": str(path),
        "markdown_path": written_markdown_path,
        "eligible_count": len(lineages),
        "counted_count": len(counted),
        "missing_dataset_count": report["missing_dataset_count"],
        "dataset_count": len(dataset_counts),
        "report": report,
    }


def _read_lineage_field_catalog(catalog_path: str) -> Dict[str, str]:
    records = _read_jsonl(Path(catalog_path))
    catalog: Dict[str, str] = {}
    for record in records:
        field_id = str(record.get("field_id") or "").strip()
        dataset_id = str(record.get("dataset_id") or "").strip()
        if field_id and dataset_id:
            catalog[field_id] = dataset_id
    return catalog


def _infer_lineage_datasets(expression: str, catalog: Dict[str, str]) -> List[str]:
    if not expression or not catalog:
        return []
    found = []
    for field_id, dataset_id in catalog.items():
        if field_id and field_id in expression:
            found.append(dataset_id)
    return sorted(set(found))


def _dataset_lineage_recommendations(counted: List[Dict[str, Any]], catalog_path: str) -> List[Dict[str, Any]]:
    missing = [item for item in counted if not item.get("datasets")]
    inferred = [item for item in counted if item.get("dataset_source") == "inferred_from_field_catalog"]
    recommendations = []
    if missing:
        recommendations.append({
            "action": "backfill_datasets",
            "reason": "Some counted alphas still lack dataset evidence.",
            "command": (
                "python scripts/alpha_research_runner.py backfill-datasets "
                f"--catalog-path {catalog_path}"
            ),
        })
    if inferred:
        recommendations.append({
            "action": "review_inferred_datasets",
            "reason": "Some dataset evidence is inferred from field catalog and should be reviewed before final submission.",
        })
    return recommendations


def _dataset_lineage_markdown(report: Dict[str, Any]) -> str:
    lines = [
        "# Alpha Dataset Lineage Report",
        "",
        f"- Generated at: {report.get('generated_at')}",
        f"- Ledger: {report.get('ledger_path')}",
        f"- Field catalog: {report.get('catalog_path')}",
        f"- Counted records: {report.get('counted_count')} / {report.get('target_count')}",
        f"- Missing dataset count: {report.get('missing_dataset_count')}",
        f"- Inferred dataset count: {report.get('inferred_dataset_count')}",
        "",
        "## Dataset counts",
        "",
        "| Dataset | Count |",
        "|---|---:|",
    ]
    for dataset, count in (report.get("dataset_counts") or {}).items():
        lines.append(f"| {dataset} | {count} |")

    lines.extend([
        "",
        "## Counted alpha lineage",
        "",
        "| Alpha ID | Dataset source | Datasets | Sharpe | Template |",
        "|---|---|---|---:|---|",
    ])
    for item in report.get("counted_lineages") or []:
        lines.append(
            "| {alpha_id} | {source} | {datasets} | {sharpe} | {template} |".format(
                alpha_id=item.get("alpha_id") or "",
                source=item.get("dataset_source") or "",
                datasets=", ".join(item.get("datasets") or []),
                sharpe=item.get("sharpe") or "",
                template=item.get("source_template") or "",
            )
        )
    return "\n".join(lines)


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


def analyze_submission_gate_failures(
    min_sharpe: float = 1.0,
    ledger_path: Optional[str] = None,
    min_records: int = 3,
    max_examples: int = 20,
) -> Dict[str, Any]:
    """Analyze submission-gate failures by dataset, template, profile, and field type."""
    path = _resolve_ledger_path(ledger_path)
    records = _read_jsonl(path)
    categories = {
        "total_records": len(records),
        "sharpe_qualified_records": 0,
        "submission_passed": 0,
        "submission_failed": 0,
        "missing_submission_gate": 0,
        "high_turnover": 0,
        "low_turnover": 0,
    }
    reason_counts: Dict[str, int] = {}
    dataset_stats: Dict[str, Dict[str, Any]] = {}
    template_stats: Dict[str, Dict[str, Any]] = {}
    profile_stats: Dict[str, Dict[str, Any]] = {}
    field_type_stats: Dict[str, Dict[str, Any]] = {}
    failed_examples: List[Dict[str, Any]] = []

    def update_bucket(
        buckets: Dict[str, Dict[str, Any]],
        key: str,
        passed: bool,
        failures: List[str],
        example: Dict[str, Any],
    ) -> None:
        key = str(key or "unknown")
        item = buckets.setdefault(key, {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "failure_reasons": {},
            "examples": [],
        })
        item["total"] += 1
        if passed:
            item["passed"] += 1
        else:
            item["failed"] += 1
            for failure in failures:
                item["failure_reasons"][failure] = item["failure_reasons"].get(failure, 0) + 1
            if len(item["examples"]) < 5:
                item["examples"].append(example)

    def finalize_buckets(buckets: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        finalized: Dict[str, Dict[str, Any]] = {}
        for key, value in buckets.items():
            total = int(value.get("total") or 0)
            passed = int(value.get("passed") or 0)
            failed = int(value.get("failed") or 0)
            finalized[key] = {
                "total": total,
                "passed": passed,
                "failed": failed,
                "pass_rate": round(passed / total, 4) if total else 0.0,
                "fail_rate": round(failed / total, 4) if total else 0.0,
                "failure_reasons": dict(sorted(
                    (value.get("failure_reasons") or {}).items(),
                    key=lambda item: (-item[1], item[0]),
                )),
                "examples": value.get("examples") or [],
            }
        return dict(sorted(
            finalized.items(),
            key=lambda item: (-item[1]["failed"], -item[1]["fail_rate"], item[0]),
        ))

    for record in records:
        metrics = record.get("metrics") or {}
        sharpe = _to_float(metrics.get("sharpe"))
        if sharpe is None or sharpe <= min_sharpe:
            continue

        categories["sharpe_qualified_records"] += 1
        passed = _record_submission_passed(record)
        gate = record.get("submission_gate") or {}
        failures = _submission_failure_reasons(record)
        if not failures and not passed:
            failures = ["missing_submission_gate"] if not gate else ["submission_not_passed"]

        turnover = _normalize_turnover(_to_float(metrics.get("turnover")))
        if turnover is not None and turnover > 0.70:
            categories["high_turnover"] += 1
            if "high_turnover" not in failures and not passed:
                failures.append("high_turnover")
        if turnover is not None and turnover < 0.01:
            categories["low_turnover"] += 1
            if "low_turnover" not in failures and not passed:
                failures.append("low_turnover")

        if passed:
            categories["submission_passed"] += 1
        else:
            categories["submission_failed"] += 1
            if not gate:
                categories["missing_submission_gate"] += 1
            for failure in failures:
                reason_counts[failure] = reason_counts.get(failure, 0) + 1

        settings = record.get("settings") or {}
        example = {
            "alpha_id": record.get("alpha_id"),
            "dataset_id": record.get("dataset_id"),
            "datasets": record.get("datasets") or [],
            "source_template": record.get("source_template"),
            "settings_profile": settings.get("settingsProfile") or settings.get("settings_profile"),
            "field_type": settings.get("field_type"),
            "sharpe": sharpe,
            "fitness": metrics.get("fitness"),
            "turnover": turnover,
            "failures": failures,
        }
        if not passed and len(failed_examples) < max_examples:
            failed_examples.append(example)

        for dataset in _compact(record.get("datasets") or [record.get("dataset_id")]):
            update_bucket(dataset_stats, dataset, passed, failures, example)
        update_bucket(template_stats, record.get("source_template") or "unknown", passed, failures, example)
        update_bucket(
            profile_stats,
            settings.get("settingsProfile") or settings.get("settings_profile") or "unknown",
            passed,
            failures,
            example,
        )
        update_bucket(field_type_stats, settings.get("field_type") or "unknown", passed, failures, example)

    finalized_datasets = finalize_buckets(dataset_stats)
    finalized_templates = finalize_buckets(template_stats)
    finalized_profiles = finalize_buckets(profile_stats)
    finalized_field_types = finalize_buckets(field_type_stats)

    avoid_datasets = [
        {"dataset_id": key, **value}
        for key, value in finalized_datasets.items()
        if value["total"] >= min_records and value["failed"] > value["passed"]
    ][:20]
    prefer_datasets = [
        {"dataset_id": key, **value}
        for key, value in sorted(
            finalized_datasets.items(),
            key=lambda item: (-item[1]["pass_rate"], -item[1]["passed"], item[0]),
        )
        if value["total"] >= min_records and value["passed"] > 0
    ][:20]
    avoid_templates = [
        {"strategy_id": key, **value}
        for key, value in finalized_templates.items()
        if value["total"] >= min_records and value["failed"] > value["passed"]
    ][:20]
    prefer_templates = [
        {"strategy_id": key, **value}
        for key, value in sorted(
            finalized_templates.items(),
            key=lambda item: (-item[1]["pass_rate"], -item[1]["passed"], item[0]),
        )
        if value["total"] >= min_records and value["passed"] > 0
    ][:20]

    recommendations: List[Dict[str, Any]] = []
    if categories["sharpe_qualified_records"] == 0:
        recommendations.append({
            "action": "continue_search",
            "reason": "No Sharpe-qualified ledger records exist yet.",
        })
    if categories["missing_submission_gate"] > 0:
        recommendations.append({
            "action": "backfill_submission_checks",
            "reason": "Some Sharpe-qualified records are missing submission-gate evidence.",
            "command": "python scripts/alpha_research_runner.py backfill-checks",
        })
    if reason_counts.get("prod_correlation") or reason_counts.get("self_correlation"):
        recommendations.append({
            "action": "increase_diversity",
            "reason": "Correlation failures are blocking otherwise Sharpe-qualified alphas.",
            "suggested_profile": "diversified",
            "avoid_datasets": [item["dataset_id"] for item in avoid_datasets[:10]],
            "avoid_templates": [item["strategy_id"] for item in avoid_templates[:10]],
        })
    if categories["high_turnover"] > categories["low_turnover"] and categories["high_turnover"] > 0:
        recommendations.append({
            "action": "reduce_turnover",
            "reason": "High turnover appears in Sharpe-qualified submission failures.",
            "suggested_profile": "low_turnover",
        })
    if categories["low_turnover"] > categories["high_turnover"] and categories["low_turnover"] > 0:
        recommendations.append({
            "action": "increase_activity",
            "reason": "Low turnover appears in Sharpe-qualified submission failures.",
            "suggested_profile": "balanced",
        })
    if prefer_datasets or prefer_templates:
        recommendations.append({
            "action": "exploit_submission_pass_rates",
            "reason": "Prioritize search dimensions with observed submission passes.",
            "prefer_datasets": [item["dataset_id"] for item in prefer_datasets[:10]],
            "prefer_templates": [item["strategy_id"] for item in prefer_templates[:10]],
        })

    return {
        "ledger_path": str(path),
        "min_sharpe": min_sharpe,
        "min_records": min_records,
        "categories": categories,
        "submission_failure_reasons": dict(sorted(reason_counts.items(), key=lambda item: (-item[1], item[0]))),
        "dataset_submission_stats": finalized_datasets,
        "template_submission_stats": finalized_templates,
        "profile_submission_stats": finalized_profiles,
        "field_type_submission_stats": finalized_field_types,
        "prefer_datasets": prefer_datasets,
        "avoid_datasets": avoid_datasets,
        "prefer_templates": prefer_templates,
        "avoid_templates": avoid_templates,
        "failed_examples": failed_examples,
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


def export_alpha_next_batch_plan(
    output_path: str = "alpha_research/next_batch_plan.json",
    markdown_path: str = "alpha_research/next_batch_plan.md",
    ledger_path: Optional[str] = None,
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
    resolved_ledger_path = _resolve_ledger_path(ledger_path)
    ledger_records = _read_jsonl(resolved_ledger_path)
    catalog_file = Path(field_catalog_path)
    field_records = _read_jsonl(catalog_file) if catalog_file.exists() else []
    operator_load = _load_operator_names(operators_path)
    operator_names = set(operator_load.get("operator_names") or [])
    operator_catalog_exists = bool(operator_load.get("exists"))

    dataset_stats: Dict[str, Dict[str, Any]] = {}
    template_stats: Dict[str, Dict[str, Any]] = {}
    field_stats: Dict[str, Dict[str, Any]] = {}
    qualified_hashes = set()
    attempted_fields = set()

    for record in ledger_records:
        metrics = record.get("metrics") or {}
        sharpe = _to_float(metrics.get("sharpe"))
        fitness = _to_float(metrics.get("fitness"))
        turnover = _to_float(metrics.get("turnover"))
        submission_passed = _record_submission_passed(record)
        sharpe_qualified = sharpe is not None and sharpe > min_sharpe
        counted = sharpe_qualified and submission_passed
        if counted:
            expression_hash = record.get("expression_hash") or expression_fingerprint(record.get("expression") or "")
            if expression_hash:
                qualified_hashes.add(expression_hash)

        dataset_ids = _compact(record.get("datasets") or [record.get("dataset_id")])
        if not dataset_ids:
            dataset_ids = ["unknown"]
        for dataset_id in dataset_ids:
            _update_next_plan_stats(
                dataset_stats,
                dataset_id,
                sharpe=sharpe,
                fitness=fitness,
                turnover=turnover,
                submission_passed=submission_passed,
                counted=counted,
                failure_reasons=_submission_failure_reasons(record),
            )

        template_id = str(record.get("source_template") or "unknown")
        _update_next_plan_stats(
            template_stats,
            template_id,
            sharpe=sharpe,
            fitness=fitness,
            turnover=turnover,
            submission_passed=submission_passed,
            counted=counted,
            failure_reasons=_submission_failure_reasons(record),
        )

        field_id = _record_field_id(record)
        if field_id:
            attempted_fields.add(field_id)
            _update_next_plan_stats(
                field_stats,
                field_id,
                sharpe=sharpe,
                fitness=fitness,
                turnover=turnover,
                submission_passed=submission_passed,
                counted=counted,
                failure_reasons=_submission_failure_reasons(record),
            )

    dataset_rank = _rank_next_plan_stats(dataset_stats, max_datasets)
    template_rank = _rank_next_plan_stats(template_stats, max_templates)
    template_rank, filtered_templates = _filter_template_rank_by_operator_support(
        template_rank,
        operator_names=operator_names,
        operator_catalog_exists=operator_catalog_exists,
        exclude_unsupported_operators=exclude_unsupported_operators,
    )
    known_template_ids = {item.get("key") for item in template_rank}
    for template in STRATEGY_TEMPLATES:
        template_id = template.get("id")
        if not template_id or template_id in known_template_ids:
            continue
        operator_support = _template_operator_support(template_id, operator_names, operator_catalog_exists)
        if exclude_unsupported_operators and operator_support.get("known_unsupported"):
            filtered_templates.append({
                "key": template_id,
                "reason": "operator_not_in_catalog",
                "operator_support": operator_support,
            })
            continue
        template_rank.append({
            "key": template_id,
            "priority_score": 10.0,
            "attempts": 0,
            "qualified_count": 0,
            "submission_passed": 0,
            "best_sharpe": None,
            "avg_sharpe": None,
            "avg_fitness": None,
            "avg_turnover": None,
            "top_failure_reasons": [],
            "reason": "untried_strategy_family",
            "operator_support": operator_support,
        })
        if len(template_rank) >= max_templates:
            break
    template_rank = template_rank[:max_templates]

    field_rank = _rank_catalog_fields(
        field_records=field_records,
        dataset_rank=dataset_rank,
        field_stats=field_stats,
        attempted_fields=attempted_fields,
        limit=max_fields,
    )
    next_batches = _build_next_batch_recommendations(field_rank, template_rank, max_fields)

    qualified_count = len(qualified_hashes)
    remaining = max(target_count - qualified_count, 0)
    result = {
        "success": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_path": str(resolved_ledger_path),
        "field_catalog_path": field_catalog_path,
        "field_catalog_exists": catalog_file.exists(),
        "operators_path": operators_path,
        "operator_catalog_exists": operator_catalog_exists,
        "operator_count": len(operator_names),
        "exclude_unsupported_operators": exclude_unsupported_operators,
        "ledger_record_count": len(ledger_records),
        "field_catalog_record_count": len(field_records),
        "target_count": target_count,
        "min_sharpe": min_sharpe,
        "qualified_submission_passed_count": qualified_count,
        "remaining_count": remaining,
        "recommended_datasets": dataset_rank,
        "recommended_templates": template_rank[:max_templates],
        "filtered_templates": filtered_templates,
        "recommended_fields": field_rank,
        "next_batches": next_batches,
        "next_actions": _next_plan_actions(ledger_records, field_records, remaining),
    }

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")

    if markdown_path:
        markdown = Path(markdown_path)
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(_render_next_batch_plan_markdown(result), encoding="utf-8")
        result["markdown_path"] = str(markdown)
    result["output_path"] = str(output)
    return result


def export_alpha_next_batches(
    plan_path: str = "alpha_research/next_batch_plan.json",
    output_path: str = "alpha_research/next_batches.json",
    markdown_path: str = "alpha_research/next_batches.md",
    max_batches: int = 20,
    max_variants: int = 8,
) -> Dict[str, Any]:
    """Build concrete alpha-expression batches from a next-batch priority plan."""
    plan_file = Path(plan_path)
    if not plan_file.exists():
        return {
            "success": False,
            "error": f"Plan file does not exist: {plan_path}",
            "suggested_command": "python scripts/alpha_research_runner.py next-plan",
        }
    try:
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"success": False, "error": f"Invalid plan JSON: {exc}", "plan_path": plan_path}

    generated = []
    skipped = []
    seen_expressions = set()
    for item in (plan.get("next_batches") or [])[:max_batches]:
        field_id = str(item.get("field_id") or "").strip()
        strategy_id = str(item.get("strategy_id") or "").strip()
        dataset_id = str(item.get("dataset_id") or "").strip()
        field_type = str(item.get("field_type") or "MATRIX").strip() or "MATRIX"
        if not field_id or not strategy_id:
            skipped.append({"item": item, "reason": "missing_field_or_strategy"})
            continue
        variants = build_alpha_variants(
            field_id=field_id,
            strategy_id=strategy_id,
            dataset_id=dataset_id,
            field_type=field_type,
            max_variants=max_variants,
        )
        if variants.get("error"):
            skipped.append({"item": item, "reason": variants.get("error"), "valid_strategy_ids": variants.get("valid_strategy_ids")})
            continue
        expressions = []
        for expression in variants.get("alpha_expressions") or []:
            fingerprint = expression_fingerprint(expression)
            if fingerprint in seen_expressions:
                continue
            seen_expressions.add(fingerprint)
            expressions.append(expression)
        if not expressions:
            skipped.append({"item": item, "reason": "all_expressions_duplicate"})
            continue
        generated.append({
            "batch_id": f"next_batch_{len(generated) + 1:03d}",
            "source_plan_rank": item.get("rank"),
            "priority_score": item.get("priority_score"),
            "dataset_id": dataset_id,
            "field_id": field_id,
            "field_type": field_type,
            "strategy_id": strategy_id,
            "strategy_name": variants.get("strategy_name"),
            "variant_count": len(expressions),
            "required_operators": variants.get("required_operators") or [],
            "alpha_expressions": expressions,
            "source_reasons": item.get("reasons") or [],
        })

    result = {
        "success": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "plan_path": plan_path,
        "output_path": output_path,
        "markdown_path": markdown_path,
        "requested_max_batches": max_batches,
        "requested_max_variants": max_variants,
        "batch_count": len(generated),
        "expression_count": sum(len(item.get("alpha_expressions") or []) for item in generated),
        "batches": generated,
        "skipped": skipped,
        "suggested_next_command": "python scripts/alpha_research_runner.py campaign --target-count 100 --min-sharpe 1.0 --max-new-batches 1",
    }
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    if markdown_path:
        markdown = Path(markdown_path)
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(_render_next_batches_markdown(result), encoding="utf-8")
    return result


def audit_alpha_next_batches(
    batch_path: str = "alpha_research/next_batches.json",
    output_path: str = "alpha_research/next_batches_audit.json",
    markdown_path: str = "alpha_research/next_batches_audit.md",
    operators_path: str = "alpha_research/operators.json",
    expected_variants: int = 8,
    require_operator_catalog: bool = False,
) -> Dict[str, Any]:
    """Audit generated next-batch expressions before live simulation."""
    batch_file = Path(batch_path)
    if not batch_file.exists():
        return {
            "success": False,
            "passed": False,
            "error": f"Batch file does not exist: {batch_path}",
            "suggested_command": "python scripts/alpha_research_runner.py next-batches",
        }
    try:
        payload = json.loads(batch_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"success": False, "passed": False, "error": f"Invalid batch JSON: {exc}", "batch_path": batch_path}

    operator_load = _load_operator_names(operators_path)
    operator_names = set(operator_load.get("operator_names") or [])
    operator_catalog_exists = bool(operator_load.get("exists"))
    global_expression_owner: Dict[str, str] = {}
    audits = []
    issue_counts: Dict[str, int] = {}
    total_expressions = 0

    for batch in payload.get("batches") or []:
        batch_id = str(batch.get("batch_id") or "").strip()
        expressions = [str(item).strip() for item in (batch.get("alpha_expressions") or []) if str(item).strip()]
        required_operators = [str(item).strip() for item in (batch.get("required_operators") or []) if str(item).strip()]
        total_expressions += len(expressions)
        issues = []
        if not batch_id:
            issues.append({"code": "missing_batch_id", "severity": "error"})
        if not str(batch.get("dataset_id") or "").strip():
            issues.append({"code": "missing_dataset_id", "severity": "error"})
        if not str(batch.get("field_id") or "").strip():
            issues.append({"code": "missing_field_id", "severity": "error"})
        if not str(batch.get("strategy_id") or "").strip():
            issues.append({"code": "missing_strategy_id", "severity": "error"})
        if len(expressions) != expected_variants:
            issues.append({
                "code": "unexpected_variant_count",
                "severity": "warning",
                "expected": expected_variants,
                "actual": len(expressions),
            })
        if not required_operators:
            issues.append({"code": "missing_required_operators", "severity": "warning"})
        if require_operator_catalog and not operator_catalog_exists:
            issues.append({"code": "missing_operator_catalog", "severity": "error", "operators_path": operators_path})
        if operator_names:
            missing_operators = sorted([operator for operator in required_operators if operator not in operator_names])
            if missing_operators:
                issues.append({
                    "code": "operator_not_in_catalog",
                    "severity": "error",
                    "operators": missing_operators,
                })

        local_hashes = set()
        duplicate_indexes = []
        global_duplicates = []
        for index, expression in enumerate(expressions, start=1):
            fingerprint = expression_fingerprint(expression)
            if fingerprint in local_hashes:
                duplicate_indexes.append(index)
            local_hashes.add(fingerprint)
            previous_owner = global_expression_owner.get(fingerprint)
            if previous_owner:
                global_duplicates.append({"expression_index": index, "previous_batch_id": previous_owner})
            else:
                global_expression_owner[fingerprint] = batch_id or f"batch_{len(audits) + 1}"
        if duplicate_indexes:
            issues.append({"code": "duplicate_expression_in_batch", "severity": "error", "expression_indexes": duplicate_indexes})
        if global_duplicates:
            issues.append({"code": "duplicate_expression_across_batches", "severity": "error", "duplicates": global_duplicates})

        for issue in issues:
            code = str(issue.get("code") or "unknown")
            issue_counts[code] = issue_counts.get(code, 0) + 1
        audits.append({
            "batch_id": batch_id,
            "dataset_id": batch.get("dataset_id"),
            "field_id": batch.get("field_id"),
            "strategy_id": batch.get("strategy_id"),
            "variant_count": len(expressions),
            "required_operators": required_operators,
            "passed": not any(issue.get("severity") == "error" for issue in issues),
            "issues": issues,
        })

    passed = bool(audits) and not any(not item.get("passed") for item in audits)
    result = {
        "success": True,
        "passed": passed,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "batch_path": batch_path,
        "output_path": output_path,
        "markdown_path": markdown_path,
        "operators_path": operators_path,
        "operator_catalog_exists": operator_catalog_exists,
        "operator_count": len(operator_names),
        "expected_variants": expected_variants,
        "batch_count": len(audits),
        "passed_batch_count": sum(1 for item in audits if item.get("passed")),
        "expression_count": total_expressions,
        "issue_counts": dict(sorted(issue_counts.items())),
        "batches": audits,
        "next_actions": _next_batch_audit_actions(passed, operator_catalog_exists, require_operator_catalog, issue_counts),
    }
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    if markdown_path:
        markdown = Path(markdown_path)
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(_render_next_batches_audit_markdown(result), encoding="utf-8")
    return result


def _update_next_plan_stats(
    stats: Dict[str, Dict[str, Any]],
    key: str,
    sharpe: Optional[float],
    fitness: Optional[float],
    turnover: Optional[float],
    submission_passed: bool,
    counted: bool,
    failure_reasons: List[str],
) -> None:
    entry = stats.setdefault(key or "unknown", {
        "attempts": 0,
        "qualified_count": 0,
        "submission_passed": 0,
        "sum_sharpe": 0.0,
        "count_sharpe": 0,
        "sum_fitness": 0.0,
        "count_fitness": 0,
        "sum_turnover": 0.0,
        "count_turnover": 0,
        "best_sharpe": None,
        "failure_reasons": {},
    })
    entry["attempts"] += 1
    if counted:
        entry["qualified_count"] += 1
    if submission_passed:
        entry["submission_passed"] += 1
    if sharpe is not None:
        entry["sum_sharpe"] += sharpe
        entry["count_sharpe"] += 1
        entry["best_sharpe"] = sharpe if entry["best_sharpe"] is None else max(entry["best_sharpe"], sharpe)
    if fitness is not None:
        entry["sum_fitness"] += fitness
        entry["count_fitness"] += 1
    if turnover is not None:
        entry["sum_turnover"] += turnover
        entry["count_turnover"] += 1
    reason_counts = entry["failure_reasons"]
    for reason in failure_reasons:
        reason_counts[reason] = reason_counts.get(reason, 0) + 1


def _rank_next_plan_stats(stats: Dict[str, Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    ranked = []
    for key, entry in stats.items():
        attempts = max(int(entry.get("attempts") or 0), 1)
        avg_sharpe = _safe_average(entry, "sum_sharpe", "count_sharpe")
        avg_fitness = _safe_average(entry, "sum_fitness", "count_fitness")
        avg_turnover = _safe_average(entry, "sum_turnover", "count_turnover")
        best_sharpe = entry.get("best_sharpe")
        qualified_count = int(entry.get("qualified_count") or 0)
        submission_passed = int(entry.get("submission_passed") or 0)
        score = qualified_count * 1000.0
        score += submission_passed * 250.0
        score += max(float(best_sharpe or 0.0), 0.0) * 100.0
        score += max(float(avg_sharpe or 0.0), 0.0) * 50.0
        score += max(float(avg_fitness or 0.0), 0.0) * 25.0
        score += min(attempts, 20) * 2.0
        if avg_turnover is not None and 0.01 < avg_turnover < 0.70:
            score += 25.0
        if avg_turnover is not None and avg_turnover >= 0.70:
            score -= 100.0
        failure_reasons = entry.get("failure_reasons") or {}
        top_failures = [
            {"reason": reason, "count": count}
            for reason, count in sorted(failure_reasons.items(), key=lambda item: item[1], reverse=True)[:5]
        ]
        ranked.append({
            "key": key,
            "priority_score": round(score, 4),
            "attempts": entry.get("attempts", 0),
            "qualified_count": qualified_count,
            "submission_passed": submission_passed,
            "qualified_rate": qualified_count / attempts,
            "submission_pass_rate": submission_passed / attempts,
            "best_sharpe": best_sharpe,
            "avg_sharpe": avg_sharpe,
            "avg_fitness": avg_fitness,
            "avg_turnover": avg_turnover,
            "top_failure_reasons": top_failures,
            "reason": _next_plan_reason(qualified_count, best_sharpe, avg_sharpe, avg_turnover),
        })
    return sorted(ranked, key=lambda item: item["priority_score"], reverse=True)[:limit]


def _filter_template_rank_by_operator_support(
    template_rank: List[Dict[str, Any]],
    operator_names: set,
    operator_catalog_exists: bool,
    exclude_unsupported_operators: bool,
) -> tuple:
    filtered = []
    kept = []
    for item in template_rank:
        template_id = str(item.get("key") or "")
        support = _template_operator_support(template_id, operator_names, operator_catalog_exists)
        item["operator_support"] = support
        if exclude_unsupported_operators and support.get("known_unsupported"):
            filtered.append({
                "key": template_id,
                "reason": "operator_not_in_catalog",
                "operator_support": support,
            })
            continue
        kept.append(item)
    return kept, filtered


def _template_operator_support(
    template_id: str,
    operator_names: set,
    operator_catalog_exists: bool,
) -> Dict[str, Any]:
    template = next((item for item in STRATEGY_TEMPLATES if item.get("id") == template_id), None)
    required = list(template.get("required_operators") or []) if template else []
    if not operator_catalog_exists:
        return {
            "status": "unchecked",
            "required_operators": required,
            "missing_operators": [],
            "known_unsupported": False,
        }
    if not required:
        return {
            "status": "unknown_template",
            "required_operators": [],
            "missing_operators": [],
            "known_unsupported": False,
        }
    missing = sorted([operator for operator in required if operator not in operator_names])
    return {
        "status": "supported" if not missing else "unsupported",
        "required_operators": required,
        "missing_operators": missing,
        "known_unsupported": bool(missing),
    }


def _next_plan_reason(
    qualified_count: int,
    best_sharpe: Optional[float],
    avg_sharpe: Optional[float],
    avg_turnover: Optional[float],
) -> str:
    if qualified_count > 0:
        return "already_has_submission_passed_sharpe_hits"
    if best_sharpe is not None and best_sharpe > 0.75:
        return "near_target_best_sharpe"
    if avg_sharpe is not None and avg_sharpe > 0.25:
        return "positive_average_sharpe"
    if avg_turnover is not None and avg_turnover >= 0.70:
        return "high_turnover_penalty"
    return "limited_or_mixed_history"


def _record_field_id(record: Dict[str, Any]) -> str:
    settings = record.get("settings") or {}
    return _first_text(
        record,
        "field_id",
        "fieldId",
        "datafield_id",
        "datafieldId",
        "data_field_id",
    ) or _first_text(
        settings,
        "field_id",
        "fieldId",
        "datafield_id",
        "datafieldId",
        "data_field_id",
    )


def _rank_catalog_fields(
    field_records: List[Dict[str, Any]],
    dataset_rank: List[Dict[str, Any]],
    field_stats: Dict[str, Dict[str, Any]],
    attempted_fields: set,
    limit: int,
) -> List[Dict[str, Any]]:
    dataset_scores = {item.get("key"): float(item.get("priority_score") or 0.0) for item in dataset_rank}
    ranked_by_field: Dict[str, Dict[str, Any]] = {}
    for record in field_records:
        field_id = _catalog_text(record, "field_id", "fieldId", "datafield_id", "datafieldId", "id")
        if not field_id:
            continue
        dataset_id = _catalog_text(record, "dataset_id", "datasetId", "dataSetId", "dataset")
        field_type = _catalog_text(record, "field_type", "fieldType", "data_type", "dataType", "type")
        score = dataset_scores.get(dataset_id, 0.0)
        reasons = []
        if dataset_id in dataset_scores:
            reasons.append("high_priority_dataset")
        if field_id not in attempted_fields:
            score += 25.0
            reasons.append("untried_field")
        if str(field_type).upper() in {"MATRIX", "VECTOR"}:
            score += 5.0
            reasons.append("supported_data_type")
        if field_id in field_stats:
            field_rank = _rank_next_plan_stats({field_id: field_stats[field_id]}, 1)
            if field_rank:
                score += float(field_rank[0].get("priority_score") or 0.0)
                reasons.append("field_has_history")
        current = ranked_by_field.get(field_id)
        item = {
            "field_id": field_id,
            "dataset_id": dataset_id,
            "field_type": field_type or "MATRIX",
            "priority_score": round(score, 4),
            "reasons": reasons or ["catalog_fallback"],
        }
        if current is None or item["priority_score"] > current["priority_score"]:
            ranked_by_field[field_id] = item

    for field_id, entry in field_stats.items():
        if field_id in ranked_by_field:
            continue
        field_rank = _rank_next_plan_stats({field_id: entry}, 1)
        score = float(field_rank[0].get("priority_score") or 0.0) if field_rank else 0.0
        ranked_by_field[field_id] = {
            "field_id": field_id,
            "dataset_id": "",
            "field_type": "MATRIX",
            "priority_score": round(score, 4),
            "reasons": ["ledger_field_history"],
        }

    return sorted(ranked_by_field.values(), key=lambda item: item["priority_score"], reverse=True)[:limit]


def _catalog_text(record: Dict[str, Any], *names: str) -> str:
    containers = [record]
    for nested_name in ("field", "datafield", "dataField", "dataset", "dataSet"):
        nested = record.get(nested_name)
        if isinstance(nested, dict):
            containers.append(nested)
    for container in containers:
        value = _first_text(container, *names)
        if value:
            return value
    return ""


def _first_text(data: Dict[str, Any], *names: str) -> str:
    if not isinstance(data, dict):
        return ""
    for name in names:
        value = data.get(name)
        if isinstance(value, dict):
            value = value.get("id") or value.get("name")
        if isinstance(value, list):
            value = value[0] if value else ""
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _build_next_batch_recommendations(
    field_rank: List[Dict[str, Any]],
    template_rank: List[Dict[str, Any]],
    limit: int,
) -> List[Dict[str, Any]]:
    template_ids = [item.get("key") for item in template_rank if item.get("key") and item.get("key") != "unknown"]
    if not template_ids:
        template_ids = [item["id"] for item in STRATEGY_TEMPLATES[:4]]
    batches = []
    for index, field in enumerate(field_rank[:limit]):
        template_id = template_ids[index % len(template_ids)]
        template_score = 0.0
        for template in template_rank:
            if template.get("key") == template_id:
                template_score = float(template.get("priority_score") or 0.0)
                break
        batches.append({
            "rank": index + 1,
            "dataset_id": field.get("dataset_id") or "",
            "field_id": field.get("field_id") or "",
            "field_type": field.get("field_type") or "MATRIX",
            "strategy_id": template_id,
            "estimated_variants": 8,
            "priority_score": round(float(field.get("priority_score") or 0.0) + template_score, 4),
            "reasons": field.get("reasons") or [],
        })
    return sorted(batches, key=lambda item: item["priority_score"], reverse=True)


def _next_plan_actions(
    ledger_records: List[Dict[str, Any]],
    field_records: List[Dict[str, Any]],
    remaining: int,
) -> List[Dict[str, str]]:
    actions = []
    if not field_records:
        actions.append({
            "action": "prime_field_catalog",
            "command": "python scripts/alpha_research_runner.py prime",
            "reason": "No local field catalog exists for dataset/field-aware prioritization.",
        })
    if not ledger_records:
        actions.append({
            "action": "start_campaign",
            "command": "python scripts/alpha_research_runner.py campaign --target-count 100 --min-sharpe 1.0",
            "reason": "No local alpha results exist yet.",
        })
    elif remaining > 0:
        actions.append({
            "action": "continue_campaign",
            "command": "python scripts/alpha_research_runner.py campaign --target-count 100 --min-sharpe 1.0 --max-new-batches 1",
            "reason": f"{remaining} more submission-passed Sharpe-qualified alphas are still needed.",
        })
    else:
        actions.append({
            "action": "finalize_evidence",
            "command": "python scripts/alpha_research_runner.py finalize",
            "reason": "Local ledger appears to have enough qualified records; produce the auditable package.",
        })
    return actions


def _render_next_batch_plan_markdown(result: Dict[str, Any]) -> str:
    lines = [
        "# Alpha Next Batch Plan",
        "",
        f"- Generated at: {result.get('generated_at')}",
        f"- Ledger records: {result.get('ledger_record_count')}",
        f"- Field catalog records: {result.get('field_catalog_record_count')}",
        f"- Operator catalog exists: {result.get('operator_catalog_exists')}",
        f"- Operator-aware filtering: {result.get('exclude_unsupported_operators')}",
        f"- Qualified submission-passed count: {result.get('qualified_submission_passed_count')}",
        f"- Remaining count: {result.get('remaining_count')}",
        "",
        "## Recommended datasets",
        "",
        "| Rank | Dataset | Score | Attempts | Qualified | Best Sharpe | Reason |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]
    for index, item in enumerate(result.get("recommended_datasets") or [], start=1):
        lines.append(
            f"| {index} | {_md_cell(item.get('key'))} | {item.get('priority_score')} | "
            f"{item.get('attempts')} | {item.get('qualified_count')} | {item.get('best_sharpe')} | "
            f"{_md_cell(item.get('reason'))} |"
        )

    lines.extend([
        "",
        "## Recommended templates",
        "",
        "| Rank | Template | Score | Attempts | Qualified | Best Sharpe | Reason |",
        "|---:|---|---:|---:|---:|---:|---|",
    ])
    for index, item in enumerate(result.get("recommended_templates") or [], start=1):
        lines.append(
            f"| {index} | {_md_cell(item.get('key'))} | {item.get('priority_score')} | "
            f"{item.get('attempts')} | {item.get('qualified_count')} | {item.get('best_sharpe')} | "
            f"{_md_cell(item.get('reason'))} |"
        )

    filtered_templates = result.get("filtered_templates") or []
    if filtered_templates:
        lines.extend([
            "",
            "## Filtered templates",
            "",
            "| Template | Reason | Missing operators |",
            "|---|---|---|",
        ])
        for item in filtered_templates:
            support = item.get("operator_support") or {}
            lines.append(
                f"| {_md_cell(item.get('key'))} | {_md_cell(item.get('reason'))} | "
                f"{_md_cell(', '.join(support.get('missing_operators') or []))} |"
            )

    lines.extend([
        "",
        "## Next batches",
        "",
        "| Rank | Dataset | Field | Type | Strategy | Score |",
        "|---:|---|---|---|---|---:|",
    ])
    for item in result.get("next_batches") or []:
        lines.append(
            f"| {item.get('rank')} | {_md_cell(item.get('dataset_id'))} | {_md_cell(item.get('field_id'))} | "
            f"{_md_cell(item.get('field_type'))} | {_md_cell(item.get('strategy_id'))} | {item.get('priority_score')} |"
        )

    lines.extend(["", "## Next actions", ""])
    for action in result.get("next_actions") or []:
        lines.append(f"- `{action.get('action')}`: {action.get('reason')} Command: `{action.get('command')}`")
    lines.append("")
    return "\n".join(lines)


def _render_next_batches_markdown(result: Dict[str, Any]) -> str:
    lines = [
        "# Alpha Next Batches",
        "",
        f"- Generated at: {result.get('generated_at')}",
        f"- Source plan: `{result.get('plan_path')}`",
        f"- Batch count: {result.get('batch_count')}",
        f"- Expression count: {result.get('expression_count')}",
        "",
        "## Batch summary",
        "",
        "| Batch | Dataset | Field | Type | Strategy | Variants | Score |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for batch in result.get("batches") or []:
        lines.append(
            f"| {_md_cell(batch.get('batch_id'))} | {_md_cell(batch.get('dataset_id'))} | "
            f"{_md_cell(batch.get('field_id'))} | {_md_cell(batch.get('field_type'))} | "
            f"{_md_cell(batch.get('strategy_id'))} | {batch.get('variant_count')} | "
            f"{batch.get('priority_score')} |"
        )

    lines.extend(["", "## Expressions", ""])
    for batch in result.get("batches") or []:
        lines.append(f"### {batch.get('batch_id')} - {batch.get('strategy_id')}")
        lines.append("")
        lines.append(f"- Dataset: `{batch.get('dataset_id')}`")
        lines.append(f"- Field: `{batch.get('field_id')}`")
        lines.append(f"- Required operators: `{', '.join(batch.get('required_operators') or [])}`")
        lines.append("")
        lines.append("```text")
        for expression in batch.get("alpha_expressions") or []:
            lines.append(expression)
        lines.append("```")
        lines.append("")

    skipped = result.get("skipped") or []
    if skipped:
        lines.extend(["## Skipped plan items", ""])
        for item in skipped:
            lines.append(f"- `{item.get('reason')}`")
        lines.append("")
    return "\n".join(lines)


def _load_operator_names(operators_path: str) -> Dict[str, Any]:
    path = Path(operators_path)
    if not path.exists():
        return {"exists": False, "operator_names": [], "error": ""}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"exists": True, "operator_names": [], "error": f"Invalid operator catalog JSON: {exc}"}
    return {
        "exists": True,
        "operator_names": sorted(_extract_operator_names(payload)),
        "error": "",
    }


def _extract_operator_names(value: Any) -> set:
    names = set()
    if isinstance(value, dict):
        for key in ("name", "operator", "operatorName", "id"):
            item = value.get(key)
            if isinstance(item, str) and item.strip():
                names.add(item.strip())
        for key in ("operators", "results", "data", "items", "operator_names", "operatorNames"):
            names.update(_extract_operator_names(value.get(key)))
    elif isinstance(value, list):
        for item in value:
            names.update(_extract_operator_names(item))
    elif isinstance(value, str) and value.strip():
        names.add(value.strip())
    return names


def _next_batch_audit_actions(
    passed: bool,
    operator_catalog_exists: bool,
    require_operator_catalog: bool,
    issue_counts: Dict[str, int],
) -> List[Dict[str, str]]:
    actions = []
    if not operator_catalog_exists:
        actions.append({
            "action": "refresh_operator_catalog",
            "command": "python scripts/alpha_research_runner.py prime",
            "reason": "No local operator catalog was found; operator support could not be fully checked.",
        })
    if issue_counts.get("operator_not_in_catalog"):
        actions.append({
            "action": "filter_unsupported_templates",
            "command": "python scripts/alpha_research_runner.py next-plan && python scripts/alpha_research_runner.py next-batches",
            "reason": "Some batches require operators missing from the local catalog.",
        })
    if issue_counts.get("duplicate_expression_in_batch") or issue_counts.get("duplicate_expression_across_batches"):
        actions.append({
            "action": "regenerate_batches",
            "command": "python scripts/alpha_research_runner.py next-batches --max-batches 20",
            "reason": "Duplicate expressions reduce simulation coverage.",
        })
    if require_operator_catalog and not operator_catalog_exists:
        actions.append({
            "action": "rerun_audit_after_prime",
            "command": "python scripts/alpha_research_runner.py next-batches-audit --require-operator-catalog",
            "reason": "The audit was configured to fail without an operator catalog.",
        })
    if passed:
        actions.append({
            "action": "run_live_campaign",
            "command": "python scripts/alpha_research_runner.py campaign --target-count 100 --min-sharpe 1.0 --max-new-batches 1",
            "reason": "Generated batches passed local structural checks.",
        })
    return actions


def _render_next_batches_audit_markdown(result: Dict[str, Any]) -> str:
    lines = [
        "# Alpha Next Batches Audit",
        "",
        f"- Generated at: {result.get('generated_at')}",
        f"- Passed: {result.get('passed')}",
        f"- Batch count: {result.get('batch_count')}",
        f"- Passed batch count: {result.get('passed_batch_count')}",
        f"- Expression count: {result.get('expression_count')}",
        f"- Operator catalog exists: {result.get('operator_catalog_exists')}",
        f"- Operator count: {result.get('operator_count')}",
        "",
        "## Issue counts",
        "",
    ]
    issue_counts = result.get("issue_counts") or {}
    if issue_counts:
        for code, count in issue_counts.items():
            lines.append(f"- `{code}`: {count}")
    else:
        lines.append("- No issues found.")

    lines.extend([
        "",
        "## Batch audit",
        "",
        "| Batch | Dataset | Field | Strategy | Variants | Passed | Issues |",
        "|---|---|---|---|---:|---|---|",
    ])
    for batch in result.get("batches") or []:
        issues = ", ".join(str(issue.get("code")) for issue in (batch.get("issues") or [])) or ""
        lines.append(
            f"| {_md_cell(batch.get('batch_id'))} | {_md_cell(batch.get('dataset_id'))} | "
            f"{_md_cell(batch.get('field_id'))} | {_md_cell(batch.get('strategy_id'))} | "
            f"{batch.get('variant_count')} | {batch.get('passed')} | {_md_cell(issues)} |"
        )

    lines.extend(["", "## Next actions", ""])
    for action in result.get("next_actions") or []:
        lines.append(f"- `{action.get('action')}`: {action.get('reason')} Command: `{action.get('command')}`")
    lines.append("")
    return "\n".join(lines)


def _md_cell(value: Any) -> str:
    return str(value if value is not None else "").replace("|", "\\|")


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
