# Alpha research ledger workflow

This directory stores local research progress toward 100 Sharpe-qualified alphas.

Default ledger:

```text
alpha_research/ledger.jsonl
```

Default event log:

```text
alpha_research/events.jsonl
```

Recommended loop:

1. Authenticate with `authenticate`.
2. Confirm settings with `get_platform_setting_options`.
3. Discover datasets and fields with `get_datasets` and `get_datafields`.
4. Generate strategy ideas with `propose_alpha_research_strategies`.
5. Generate exactly 8 expressions with `build_alpha_variants`.
6. Submit with `create_multiSim(..., visualization=false, wait_for_completion=false)`.
7. Poll with `check_multisimulation_status`, then collect with `get_multisimulation_result`.
8. Persist results with `record_multisimulation_results`.
9. Track progress with `summarize_alpha_research_ledger(min_sharpe=1.0, target_count=100)`.

Do not count an alpha toward the final 100 unless its ledger record includes an alpha id, dataset id, expression, and Sharpe greater than 1.0.

## Resumable runner

For a long campaign, use the runner tools instead of manually managing every batch:

```text
start_alpha_research_run(...)
step_alpha_research_run(max_new_batches=1, poll_existing=true)
get_alpha_research_run_status()
```

`step_alpha_research_run` is intentionally bounded. Repeated calls advance the campaign by polling outstanding multisimulations, recording completed alphas, and submitting a small number of new 8-expression batches.

Use `prime` after `start` and before `preview` when you want to populate `run_state.json` with operator cache, datasets, and field candidates without submitting simulations. It calls BRAIN discovery endpoints but never creates simulations.

Use `preview` before new submissions to export the next planned dataset/field/template combinations from local `run_state.json`. It does not call BRAIN, does not mutate cursors, and does not submit simulations.

Previewed batches include `priority_score`, `priority_reasons`, and `risk_flags`. The score is based only on local ledger history, submission-gate passes, dataset/template hit rates, duplicate-expression checks, and local operator cache availability. Use it to review high-risk batches before submitting more simulations.

Use `candidate-report` after `prime` to summarize candidate field coverage, preview score buckets, dataset/template concentration, and risk flags before spending simulation quota.

For bounded automatic runs, pass `--min-priority-score` to `step`, `autopilot`, or `campaign` to skip locally low-scored candidates before submitting simulations. Skipped candidates are recorded in `run_state.json` with a low-priority reason; `--max-low-priority-skips` caps how many can be skipped in one step.

Use `progress` after each run cycle to write a single local report with status, audit gaps, submission-gate diagnostics, preview batches, and recommended next commands. It is offline and does not mutate `run_state.json`.

By default, the runner calls `get_submission_check` for completed alphas whose Sharpe exceeds `submission_check_min_sharpe`, then stores that result beside the alpha id, expression, and dataset id in the ledger.

The runner marks `target_reached` only when `audit_alpha_research_completion` reports enough records with alpha id, expression, dataset evidence, Sharpe greater than `min_sharpe`, and submission-gate pass status when required.

Completion evidence:

```text
audit_alpha_research_completion(min_sharpe=1.0, target_count=100, require_submission_pass=true)
export_alpha_research_report()
export_alpha_completion_manifest()
export_alpha_submission_queue()
```

The objective is not complete until the audit returns `achieved=true`. The audit requires each counted alpha to have an alpha id, expression, dataset id or dataset list, Sharpe greater than the threshold, and a passing submission gate when `require_submission_pass=true`.

CLI equivalent:

```text
python scripts/alpha_research_runner.py start --target-count 100 --min-sharpe 1.0
python scripts/alpha_research_runner.py start --data-type MATRIX --data-type VECTOR --max-datafield-pages-per-dataset 3
python scripts/alpha_research_runner.py plan --target-count 100 --min-sharpe 1.0 --data-type MATRIX --data-type VECTOR
python scripts/alpha_research_runner.py preflight --data-type MATRIX --data-type VECTOR
python scripts/alpha_research_healthcheck.py
python scripts/alpha_research_runner.py prime --max-field-candidate-count 200
python scripts/alpha_research_runner.py candidate-report --output-path alpha_research/candidate_report.json
python scripts/alpha_research_runner.py step --max-new-batches 1 --max-pending-batches 5
python scripts/alpha_research_runner.py status
python scripts/alpha_research_runner.py preview --max-batches 10 --output-path alpha_research/next_batches.json
python scripts/alpha_research_runner.py progress --output-path alpha_research/progress_report.json
python scripts/alpha_research_runner.py control pause --reason "manual review"
python scripts/alpha_research_runner.py control resume
python scripts/alpha_research_runner.py audit
python scripts/alpha_research_runner.py report
python scripts/alpha_research_runner.py evidence
python scripts/alpha_research_runner.py manifest
python scripts/alpha_research_runner.py queue
python scripts/alpha_research_runner.py csv
python scripts/alpha_research_runner.py coverage
python scripts/alpha_research_runner.py dataset-lineage
python scripts/alpha_research_runner.py provenance-report
python scripts/alpha_research_runner.py diagnose
python scripts/alpha_research_runner.py gate-diagnose
python scripts/alpha_research_runner.py adapt
python scripts/alpha_research_runner.py compact
python scripts/alpha_research_runner.py backfill-checks
python scripts/alpha_research_runner.py backfill-datasets
python scripts/alpha_research_runner.py finalize
python scripts/alpha_research_runner.py completion-status
python scripts/alpha_research_runner.py next-plan
python scripts/alpha_research_runner.py next-batches
python scripts/alpha_research_runner.py next-batches-audit
python scripts/alpha_research_runner.py import-next-batches
python scripts/alpha_research_runner.py prepare-seed-batches
python scripts/alpha_research_runner.py evidence-audit
python scripts/alpha_research_runner.py prepare-qualified
python scripts/alpha_research_runner.py submit-qualified
python scripts/alpha_research_runner.py submission-status
python scripts/alpha_research_runner.py submission-report
python scripts/alpha_research_runner.py campaign
python scripts/alpha_research_runner.py import-existing --stage IS
python scripts/alpha_research_runner.py import-existing --stage OS
python scripts/alpha_research_runner.py import-multisim --simulation-id <MULTISIM_ID>
python scripts/alpha_research_runner.py autopilot --max-iterations 20 --max-new-batches 1 --max-pending-batches 5
```

Useful start profiles:

```text
--settings-profile balanced
--settings-profile conservative
--settings-profile low_turnover
--settings-profile diversified
```

Default strategy coverage includes momentum, mean reversion, acceleration, persistence, volatility-adjusted change, short-long spreads, rank-horizon spreads, signal-to-noise levels, volatility-regime signals, and smoothed reversal. Every strategy still generates exactly 8 expressions per batch and uses one dataset field at a time.

Use `diagnose` after every several batches. It summarizes low Sharpe, low fitness, turnover, correlation, dataset hit rates, and template hit rates, then returns the next profile or template direction to try.

Use `gate-diagnose` after submission checks have been recorded. It analyzes Sharpe-qualified records by dataset, strategy template, settings profile, and field type, then reports which dimensions are more likely to fail submission gates and which should be prioritized.

Use `adapt` after `diagnose` or `gate-diagnose` to write the recommended dataset/template/profile ordering into `run_state.json`. It does not delete ledger records or pending batches, and it can prioritize dimensions with observed submission passes while switching profiles for correlation or turnover failures.

Simulation failures are tracked in `run_state.json` by dataset, field, field type, strategy, and error category. If the same exact combination fails repeatedly, the runner blacklists it and skips it in later steps. `status` exposes `top_failure_patterns`, `failure_pattern_count`, and `blacklisted_pattern_count`.

Long-running commands append progress events to `alpha_research/events.jsonl`, including start, poll, submit, adapt, target reached, and campaign finalize events. Use it as an operational audit trail if a run is interrupted.

Use `control pause` before manual review or account-limit cooldowns. While a run is `paused` or `stopped`, `step` will not submit new simulations and `autopilot` exits before the next iteration. Use `control resume` for paused runs and `control reactivate` for stopped runs.

Before starting a from-scratch search, import existing account alphas. This can immediately seed the ledger with already simulated IS/OS candidates and their datasets:

```text
python scripts/alpha_research_runner.py import-existing --stage IS --max-pages 5
python scripts/alpha_research_runner.py import-existing --stage OS --max-pages 5
python scripts/alpha_research_runner.py audit
```

If you already have multisimulation IDs from manual runs or an interrupted process, import completed child results into the ledger:

```text
python scripts/alpha_research_runner.py import-multisim --simulation-id <MULTISIM_ID> --dataset-id <DATASET_ID>
```

If dataset id is unknown, import first, then run `backfill-datasets` after the field catalog has been populated.

For long campaigns, the runner records an expression hash for each alpha expression and skips duplicate expressions before submitting a new batch. `step` and `autopilot` also mark stale pending batches as failed after `--pending-timeout-minutes`, freeing capacity for new batches.

When `--data-type VECTOR` is used, generated variants wrap the field as `vec_avg(field)` before applying time-series and rank operators. The runner still checks operator availability; if `vec_avg` is not enabled for the account, those VECTOR batches are skipped.

If the ledger accumulates duplicate alpha records, write a compacted copy:

```text
python scripts/alpha_research_runner.py compact --output-path alpha_research/ledger.compacted.jsonl
```

Before final audit, backfill missing submission-check evidence for Sharpe-qualified records:

```text
python scripts/alpha_research_runner.py backfill-checks --ledger-path alpha_research/ledger.jsonl --output-path alpha_research/ledger.checked.jsonl --min-sharpe 1.0
python scripts/alpha_research_runner.py audit --ledger-path alpha_research/ledger.checked.jsonl
python scripts/alpha_research_runner.py report --ledger-path alpha_research/ledger.checked.jsonl
```

The runner also writes discovered fields to:

```text
alpha_research/field_catalog.jsonl
```

If imported historical alphas are missing dataset evidence, infer datasets from expressions and the local field catalog:

```text
python scripts/alpha_research_runner.py backfill-datasets --ledger-path alpha_research/ledger.jsonl --catalog-path alpha_research/field_catalog.jsonl --output-path alpha_research/ledger.datasets.jsonl
```

To produce the final evidence package in one command:

```text
python scripts/alpha_research_runner.py finalize --ledger-path alpha_research/ledger.jsonl --target-count 100 --min-sharpe 1.0
```

Before claiming completion, export a blocker manifest:

```text
python scripts/alpha_research_runner.py manifest --ledger-path alpha_research/ledger.final.jsonl --target-count 100 --min-sharpe 1.0
python scripts/alpha_research_runner.py queue --ledger-path alpha_research/ledger.final.jsonl --target-count 100 --min-sharpe 1.0
python scripts/alpha_research_runner.py dataset-lineage --ledger-path alpha_research/ledger.final.jsonl --target-count 100 --min-sharpe 1.0
```

The manifest writes `alpha_research/completion_manifest.json` with the exact requirements, counted alpha ids, dataset evidence, and remaining blockers such as missing alpha ids, missing datasets, duplicate expressions, low Sharpe, or failed submission gates. The queue writes `alpha_research/submission_queue.json`, a fixed ranked list of the alpha ids intended for final submission.

`dataset-lineage` writes `alpha_research/dataset_lineage.json` and `alpha_research/dataset_lineage.md`, showing whether each counted alpha's dataset evidence is explicit in the ledger or inferred from `field_catalog.jsonl`.

Strategy generation covers momentum, reversion, persistence, acceleration, volatility-adjusted, z-score, decay-smoothed, volatility-scaled, and group-neutralized field families. Run preflight/operator filtering before live simulations because available BRAIN operators can differ by account.

`next-plan` writes `alpha_research/next_batch_plan.json` and `alpha_research/next_batch_plan.md`. It uses local ledger performance and `field_catalog.jsonl` to rank the datasets, templates, fields, and next field/template batches most likely to move the search toward 100 submission-passed Sharpe-qualified alphas.

Use `next-plan --exclude-unsupported-operators` after `prime` if you want the plan to skip strategy templates whose required operators are missing from `alpha_research/operators.json`.

`next-batches` reads `alpha_research/next_batch_plan.json` and writes concrete 8-expression alpha batches to `alpha_research/next_batches.json` and `alpha_research/next_batches.md`. Use it after `next-plan` when you want an auditable handoff from ranked fields/templates to actual expressions before running live simulations.

`next-batches-audit` reads `alpha_research/next_batches.json` and writes `alpha_research/next_batches_audit.json` plus `alpha_research/next_batches_audit.md`. It checks missing dataset/field/template metadata, duplicate expressions, variant counts, and required operators against a local operator catalog when available. Use `--require-operator-catalog` if live simulation should be blocked until `prime` has refreshed operator evidence.

`import-next-batches` imports audited `alpha_research/next_batches.json` into the active runner state as `seed_batches`. Subsequent `step` or `campaign` runs consume these seed batches first, then fall back to the normal field/template cursor. Use `--replace` to replace an older seed queue. Use `--require-audit-pass` before live submissions so import fails unless `alpha_research/next_batches_audit.json` exists and reports `passed=true`.

`prepare-seed-batches` is the one-command local handoff: it runs `next-plan`, `next-batches`, `next-batches-audit`, and a gated `import-next-batches`. By default it excludes templates with unsupported operators, requires `alpha_research/operators.json`, requires audit pass, replaces the old seed queue, and resets `seed_cursor`.

```text
python scripts/alpha_research_runner.py prepare-seed-batches
python scripts/alpha_research_runner.py next-batches-audit --require-operator-catalog
python scripts/alpha_research_runner.py import-next-batches --replace --require-audit-pass
python scripts/alpha_research_runner.py step --max-new-batches 1 --require-seed-audit-pass
```

After importing seed batches, `preview` also shows those seeded candidates first without advancing `seed_cursor`, so you can inspect the exact expressions that `step` would submit next.

Use `--require-seed-audit-pass` on `step`, `autopilot`, or `campaign` when seeded batches are present. This blocks live submissions from remaining `seed_batches` unless the active run state records a passed `next-batches-audit`.

When seeded batches complete, ledger records keep the original `source`, `seed_batch_id`, `batch_id`, `field_id`, `dataset_id`, and multisimulation identifiers under `settings`, so final reports can trace qualified alphas back to the exact prepared seed batch. Final CSV, completion manifest, submission queue, evidence bundle, and dataset lineage exports also surface this as explicit provenance fields.

`provenance-report` writes `alpha_research/alpha_provenance.json` and `alpha_research/alpha_provenance.md`, summarizing dataset, field, seed batch, batch, and multisimulation coverage for counted qualified alphas. Add `--require-field-id`, `--require-batch-id`, or `--require-multisimulation-id` when those provenance fields should affect the report's `provenance_complete` flag.

By default, `queue` first limits concentration to at most 25 alphas per dataset and 40 per template, then relaxes those limits only if needed to fill `target_count`. Override this with `--max-per-dataset` and `--max-per-template`.

`prepare-qualified` and `submit-qualified` read `alpha_research/submission_queue.json` by default when it exists. If the queue file is absent, they fall back to selecting qualified records from `ledger.final.jsonl`.

`submit-qualified --apply` writes every real submission attempt to `alpha_research/submission_log.jsonl`. Re-running the command skips alpha ids already logged with `status=submitted`; use `--force-resubmit` only when you intentionally want to retry already submitted alpha ids.

Use `submission-status` after or during final submission to compare `alpha_research/submission_queue.json` with `alpha_research/submission_log.jsonl`. It reports submitted, failed, and pending alpha ids and prints the resume command when work remains.

`finalize` writes an initial submission report, usually with queued alphas pending if no real submission log exists yet. Use `submission-report` after `submit-qualified --apply` to refresh `alpha_research/submission_report.json` and `alpha_research/submission_report.md` for audit or handoff.

To run the bounded end-to-end campaign in one command:

```text
python scripts/alpha_research_runner.py campaign --target-count 100 --min-sharpe 1.0 --data-type MATRIX --data-type VECTOR --settings-profile conservative --max-iterations 50 --max-new-batches 1 --max-pending-batches 5 --sleep-seconds 30
```

`campaign` runs preflight first. If preflight is not ready, it stops before submitting simulations unless `--continue-on-preflight-failure` is provided.

For unattended runs, cap new multisimulation submissions with `--max-new-batches-per-run`. Poll/import/finalize can continue after the budget is reached, but no new batches are submitted:

```text
python scripts/alpha_research_runner.py campaign --max-new-batches-per-run 25
```

This writes:

```text
alpha_research/ledger.checked.jsonl
alpha_research/ledger.final.jsonl
alpha_research/qualified_alpha_report.md
alpha_research/qualified_alphas.csv
alpha_research/qualified_alpha_evidence.json
alpha_research/completion_manifest.json
alpha_research/submission_queue.json
alpha_research/dataset_lineage.json
alpha_research/dataset_lineage.md
alpha_research/alpha_provenance.json
alpha_research/alpha_provenance.md
alpha_research/submission_report.json
alpha_research/submission_report.md
```

If and only if final audit passes, `finalize` also writes:

```text
alpha_research/COMPLETED.json
```

This marker is the machine-readable completion flag for the objective. If it does not exist, the project has not proven completion.

Use `completion-status` as the final local proof check. It verifies the completion marker, final ledger audit, completion manifest, submission queue, dataset lineage report, and provenance report:

```text
python scripts/alpha_research_runner.py completion-status --completion-marker-path alpha_research/COMPLETED.json --final-ledger-path alpha_research/ledger.final.jsonl --manifest-path alpha_research/completion_manifest.json --queue-path alpha_research/submission_queue.json --dataset-lineage-path alpha_research/dataset_lineage.json --provenance-path alpha_research/alpha_provenance.json
```

It returns `complete=true` only when the completion marker exists, the final ledger audit still passes, the completion manifest independently reports enough qualified alphas, the submission queue contains enough qualified alpha ids, dataset lineage proves the counted alpha records have dataset evidence, and provenance coverage reports `provenance_complete=true`.

Use `evidence-audit` after `finalize` to check that all final evidence package files exist and have consistent counts:

```text
python scripts/alpha_research_runner.py evidence-audit
```

If you also need proof that the queued alphas were actually submitted, require the submission log:

```text
python scripts/alpha_research_runner.py completion-status --require-submitted --submission-log-path alpha_research/submission_log.jsonl
```

With `--require-submitted`, `complete=true` also requires `submission-status` to show enough queued alpha ids logged with `status=submitted`.

After `finalize`, optionally prepare qualified alphas for review by generating names and tags. This is a dry run by default:

```text
python scripts/alpha_research_runner.py prepare-qualified --ledger-path alpha_research/ledger.final.jsonl
```

To actually update alpha properties on BRAIN, pass `--apply`.

After review, you can dry-run the submission list:

```text
python scripts/alpha_research_runner.py submit-qualified --ledger-path alpha_research/ledger.final.jsonl
```

Only submit to BRAIN after manual review:

```text
python scripts/alpha_research_runner.py submit-qualified --ledger-path alpha_research/ledger.final.jsonl --apply
```

For unattended bounded progress:

```text
python scripts/alpha_research_runner.py autopilot --max-iterations 50 --max-new-batches 1 --max-pending-batches 5 --pending-timeout-minutes 45 --adapt-every 5 --sleep-seconds 30
```

This command imports existing alphas, advances pending simulations, submits bounded new batches, applies diagnostic adaptation every few iterations, and stops when audit passes or the iteration limit is reached.

When audit passes, autopilot exports:

```text
alpha_research/qualified_alpha_report.md
alpha_research/qualified_alphas.csv
```

If you run from the shell, set `BRAIN_EMAIL` and `BRAIN_PASSWORD` for commands that need platform access. Passwords are not written to the project config.

Run `preflight` before unattended searches. It checks whether platform settings are supported, required operators are enabled, datasets are discoverable, and sampled datasets return usable fields.

Run `plan` before the campaign if you need a human-readable research strategy document. It writes:

```text
alpha_research/alpha_strategy_plan.md
```

Run `scripts/alpha_research_healthcheck.py` after code edits. It is offline and checks imports, CLI presence, strategy-template invariants, and MATRIX/VECTOR variant generation.
