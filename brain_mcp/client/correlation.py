"""Correlation domain — production, self, check, submission check."""

import time
from typing import Any, Dict


class CorrelationMixin:
    def get_production_correlation(self, alpha_id: str) -> Dict[str, Any]:
        """Get production correlation data with retry logic."""
        self.ensure_authenticated()
        return self._retry_correlation(
            f"/alphas/{alpha_id}/correlations/prod", alpha_id, "production correlation"
        )

    def get_self_correlation(self, alpha_id: str) -> Dict[str, Any]:
        """Get self-correlation data with retry logic."""
        self.ensure_authenticated()
        return self._retry_correlation(
            f"/alphas/{alpha_id}/correlations/self", alpha_id, "self correlation"
        )

    def check_correlation(
        self, alpha_id: str, correlation_type: str = "both", threshold: float = 0.7
    ) -> Dict[str, Any]:
        """Check alpha correlation against production/self alphas."""
        self.ensure_authenticated()

        try:
            results = {
                'alpha_id': alpha_id,
                'threshold': threshold,
                'correlation_type': correlation_type,
                'checks': {}
            }

            check_types = []
            if correlation_type == "both":
                check_types = ["production", "self"]
            else:
                check_types = [correlation_type]

            all_passed = True

            for check_type in check_types:
                if check_type == "production":
                    correlation_data = self.get_production_correlation(alpha_id)
                elif check_type == "self":
                    correlation_data = self.get_self_correlation(alpha_id)
                else:
                    continue

                max_correlation = self._derive_max_correlation(correlation_data)
                passes = max_correlation < threshold

                results['checks'][check_type] = {
                    'max_correlation': max_correlation,
                    'passes_check': passes,
                    'correlation_data': correlation_data
                }

                if not passes:
                    all_passed = False

            results['all_passed'] = all_passed
            return results

        except Exception as e:
            self.log(f"Failed to check correlation: {str(e)}", "ERROR")
            raise

    def get_submission_check(self, alpha_id: str) -> Dict[str, Any]:
        """Comprehensive pre-submission check."""
        self.ensure_authenticated()

        try:
            from brain_mcp.research import evaluate_submission_gate

            correlation_checks = self.check_correlation(alpha_id, correlation_type="both")
            alpha_details = self.get_alpha_details(alpha_id)
            gate_checks = evaluate_submission_gate({
                **alpha_details,
                "correlation_checks": correlation_checks,
            })

            return {
                'correlation_checks': correlation_checks,
                'alpha_details': alpha_details,
                'gate_checks': gate_checks,
                'all_passed': bool(correlation_checks['all_passed'] and gate_checks['all_passed'])
            }
        except Exception as e:
            self.log(f"Failed to get submission check: {str(e)}", "ERROR")
            raise

    # --- helpers ---

    def _retry_correlation(
        self, path: str, alpha_id: str, label: str
    ) -> Dict[str, Any]:
        max_retries = 5
        retry_delay = 20

        for attempt in range(max_retries):
            try:
                self.log(
                    f"Attempting to get {label} for {alpha_id} "
                    f"(attempt {attempt + 1}/{max_retries})", "INFO"
                )

                response = self.session.get(f"{self.base_url}{path}")
                response.raise_for_status()

                text = (response.text or "").strip()
                if not text:
                    if attempt < max_retries - 1:
                        self.log(
                            f"Empty {label} response for {alpha_id}, "
                            f"retrying in {retry_delay}s...", "WARNING"
                        )
                        time.sleep(retry_delay)
                        continue
                    else:
                        self.log(
                            f"Empty {label} response after {max_retries} attempts "
                            f"for {alpha_id}", "WARNING"
                        )
                        return {}

                try:
                    data = response.json()
                    if data:
                        self.log(f"Successfully retrieved {label} for {alpha_id}", "SUCCESS")
                        return data
                    else:
                        if attempt < max_retries - 1:
                            self.log(
                                f"Empty {label} JSON for {alpha_id}, "
                                f"retrying in {retry_delay}s...", "WARNING"
                            )
                            time.sleep(retry_delay)
                            continue
                        else:
                            self.log(
                                f"Empty {label} JSON after {max_retries} attempts "
                                f"for {alpha_id}", "WARNING"
                            )
                            return {}
                except Exception as parse_err:
                    if attempt < max_retries - 1:
                        self.log(
                            f"{label} JSON parse failed for {alpha_id} "
                            f"(attempt {attempt + 1}), retrying in {retry_delay}s...",
                            "WARNING"
                        )
                        time.sleep(retry_delay)
                        continue
                    else:
                        self.log(
                            f"{label} JSON parse failed for {alpha_id} after "
                            f"{max_retries} attempts: {parse_err}", "WARNING"
                        )
                        return {}

            except Exception as e:
                if attempt < max_retries - 1:
                    self.log(
                        f"Failed to get {label} for {alpha_id} (attempt {attempt + 1}), "
                        f"retrying in {retry_delay}s: {str(e)}", "WARNING"
                    )
                    time.sleep(retry_delay)
                    continue
                else:
                    self.log(
                        f"Failed to get {label} for {alpha_id} after "
                        f"{max_retries} attempts: {str(e)}", "ERROR"
                    )
                    raise

        return {}

    @staticmethod
    def _derive_max_correlation(correlation_data: Any) -> float:
        """Extract max correlation value from various response shapes."""
        if isinstance(correlation_data, dict):
            schema = correlation_data.get('schema') or {}
            if isinstance(schema, dict) and 'max' in schema:
                return float(schema['max'])
            elif 'max' in correlation_data:
                return float(correlation_data['max'])
            else:
                records = correlation_data.get('records') or []
                if isinstance(records, list) and records:
                    candidate_max = None
                    for row in records:
                        if isinstance(row, (list, tuple)):
                            for v in row:
                                try:
                                    vf = float(v)
                                    if -1.0 <= vf <= 1.0:
                                        candidate_max = (
                                            vf if candidate_max is None
                                            else max(candidate_max, vf)
                                        )
                                except Exception:
                                    continue
                        elif isinstance(row, dict):
                            for key in ('correlation', 'prodCorrelation',
                                        'selfCorrelation', 'max'):
                                try:
                                    vf = float(row.get(key))
                                    if -1.0 <= vf <= 1.0:
                                        candidate_max = (
                                            vf if candidate_max is None
                                            else max(candidate_max, vf)
                                        )
                                except Exception:
                                    continue
                    if candidate_max is None:
                        raise ValueError("Unable to derive max correlation from records")
                    return float(candidate_max)
                else:
                    raise KeyError(
                        "Correlation response missing 'schema.max' or top-level 'max' "
                        "and no 'records' to derive from"
                    )
        else:
            raise TypeError("Correlation data is not a dictionary")
