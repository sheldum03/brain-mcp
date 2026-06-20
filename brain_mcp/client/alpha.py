"""Alpha management domain — CRUD, PnL, stats, submission, properties, records."""

import time
from typing import Any, Dict, List, Optional


class AlphaMixin:
    def _is_atom(self, detail: Optional[Dict[str, Any]]) -> bool:
        """Detect atom/SINGLE_DATA_SET classification."""
        if not detail or not isinstance(detail, dict):
            return False

        classifications = detail.get('classifications') or []
        for c in classifications:
            cid = (c.get('id') or c.get('name') or '')
            if isinstance(cid, str) and 'SINGLE_DATA_SET' in cid:
                return True

        tags = detail.get('tags') or []
        if isinstance(tags, list):
            for t in tags:
                if isinstance(t, str) and t.strip().lower() == 'atom':
                    return True

        for c in classifications:
            cid = (c.get('id') or c.get('name') or '')
            if isinstance(cid, str) and 'ATOM' in cid.upper():
                return True

        return False

    def get_alpha_details(self, alpha_id: str) -> Dict[str, Any]:
        """Get detailed information about an alpha."""
        self.ensure_authenticated()
        try:
            response = self.session.get(f"{self.base_url}/alphas/{alpha_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get alpha details: {str(e)}", "ERROR")
            raise

    def get_alpha_pnl(self, alpha_id: str) -> Dict[str, Any]:
        """Get PnL data for an alpha with retry logic."""
        self.ensure_authenticated()
        return self._retry_json(f"/alphas/{alpha_id}/recordsets/pnl", alpha_id, "PnL")

    def get_alpha_yearly_stats(self, alpha_id: str) -> Dict[str, Any]:
        """Get yearly statistics for an alpha with retry logic."""
        self.ensure_authenticated()
        return self._retry_json(
            f"/alphas/{alpha_id}/recordsets/yearly-stats", alpha_id, "yearly stats"
        )

    def submit_alpha(self, alpha_id: str) -> bool:
        """Submit an alpha for production."""
        self.ensure_authenticated()
        try:
            self.log(f"📤 Submitting alpha {alpha_id} for production...", "INFO")
            response = self.session.post(f"{self.base_url}/alphas/{alpha_id}/submit")
            response.raise_for_status()
            self.log(f"Alpha {alpha_id} submitted successfully", "SUCCESS")
            return response.__dict__
        except Exception as e:
            self.log(f"❌ Failed to submit alpha: {str(e)}", "ERROR")
            return False

    def set_alpha_properties(
        self,
        alpha_id: str,
        name: Optional[str] = None,
        color: Optional[str] = None,
        tags: Optional[List[str]] = None,
        selection_desc: str = "None",
        combo_desc: str = "None",
    ) -> Dict[str, Any]:
        """Update alpha properties."""
        self.ensure_authenticated()
        try:
            data = {}
            if name:
                data['name'] = name
            if color:
                data['color'] = color
            if tags:
                data['tags'] = tags
            if selection_desc:
                data['selectionDesc'] = selection_desc
            if combo_desc:
                data['comboDesc'] = combo_desc

            response = self.session.patch(f"{self.base_url}/alphas/{alpha_id}", json=data)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to set alpha properties: {str(e)}", "ERROR")
            raise

    def get_record_sets(self, alpha_id: str) -> Dict[str, Any]:
        """List available record sets for an alpha."""
        self.ensure_authenticated()
        try:
            response = self.session.get(f"{self.base_url}/alphas/{alpha_id}/recordsets")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get record sets: {str(e)}", "ERROR")
            raise

    def get_record_set_data(self, alpha_id: str, record_set_name: str) -> Dict[str, Any]:
        """Get data from a specific record set."""
        self.ensure_authenticated()
        try:
            response = self.session.get(
                f"{self.base_url}/alphas/{alpha_id}/recordsets/{record_set_name}"
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get record set data: {str(e)}", "ERROR")
            raise

    # --- shared retry helper for JSON endpoints that may return empty initially ---

    def _retry_json(self, path: str, entity_id: str, label: str) -> Dict[str, Any]:
        max_retries = 5
        retry_delay = 2

        for attempt in range(max_retries):
            try:
                self.log(
                    f"Attempting to get {label} for {entity_id} "
                    f"(attempt {attempt + 1}/{max_retries})", "INFO"
                )

                response = self.session.get(f"{self.base_url}{path}")
                response.raise_for_status()

                text = (response.text or "").strip()
                if not text:
                    if attempt < max_retries - 1:
                        self.log(
                            f"Empty {label} response for {entity_id}, "
                            f"retrying in {retry_delay}s...", "WARNING"
                        )
                        time.sleep(retry_delay)
                        retry_delay *= 1.5
                        continue
                    else:
                        self.log(
                            f"Empty {label} response after {max_retries} attempts "
                            f"for {entity_id}", "WARNING"
                        )
                        return {}

                try:
                    data = response.json()
                    if data:
                        self.log(f"Successfully retrieved {label} for {entity_id}", "SUCCESS")
                        return data
                    else:
                        if attempt < max_retries - 1:
                            self.log(
                                f"Empty {label} JSON for {entity_id}, "
                                f"retrying in {retry_delay}s...", "WARNING"
                            )
                            time.sleep(retry_delay)
                            retry_delay *= 1.5
                            continue
                        else:
                            self.log(
                                f"Empty {label} JSON after {max_retries} attempts "
                                f"for {entity_id}", "WARNING"
                            )
                            return {}
                except Exception as parse_err:
                    if attempt < max_retries - 1:
                        self.log(
                            f"{label} JSON parse failed for {entity_id} "
                            f"(attempt {attempt + 1}), retrying in {retry_delay}s...",
                            "WARNING"
                        )
                        time.sleep(retry_delay)
                        retry_delay *= 1.5
                        continue
                    else:
                        self.log(
                            f"{label} JSON parse failed for {entity_id} after "
                            f"{max_retries} attempts: {parse_err}", "WARNING"
                        )
                        return {}

            except Exception as e:
                if attempt < max_retries - 1:
                    self.log(
                        f"Failed to get {label} for {entity_id} (attempt {attempt + 1}), "
                        f"retrying in {retry_delay}s: {str(e)}", "WARNING"
                    )
                    time.sleep(retry_delay)
                    retry_delay *= 1.5
                    continue
                else:
                    self.log(
                        f"Failed to get {label} for {entity_id} after "
                        f"{max_retries} attempts: {str(e)}", "ERROR"
                    )
                    raise

        return {}
