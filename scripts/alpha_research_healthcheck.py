#!/usr/bin/env python3
"""Offline healthcheck for alpha research tooling.

This script does not call WorldQuant BRAIN. It checks local imports, CLI wiring,
strategy-template invariants, and core callable availability.
"""

from __future__ import annotations

import argparse
import sys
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
        "run_alpha_research_autopilot",
        "run_alpha_research_campaign",
        "finalize_alpha_research_results",
        "backfill_submission_checks_from_ledger",
    ]
    for name in required_runner:
        if not callable(getattr(research_runner, name, None)):
            failures.append(f"missing callable: research_runner.{name}")
        else:
            checks.append(f"callable research_runner.{name}")

    required_research = [
        "build_alpha_variants",
        "export_alpha_strategy_plan",
        "audit_alpha_research_completion",
        "compact_alpha_research_ledger",
        "export_qualified_alpha_csv",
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

    cli_path = ROOT / "scripts" / "alpha_research_runner.py"
    if not cli_path.exists():
        failures.append("missing CLI script: scripts/alpha_research_runner.py")
    else:
        checks.append("CLI script exists")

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
