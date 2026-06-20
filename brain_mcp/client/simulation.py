"""Simulation domain for BrainApiClient."""

from time import sleep
from typing import Any, Dict

from .models import SimulationData


class SimulationMixin:
    def create_simulation(self, simulation_data: SimulationData) -> Dict[str, str]:
        """Create a new simulation on BRAIN platform."""
        self.ensure_authenticated()

        try:
            self.log("🚀 Creating simulation...", "INFO")

            settings_dict = simulation_data.settings.model_dump()

            if simulation_data.type == "REGULAR":
                settings_dict.pop('selectionHandling', None)
                settings_dict.pop('selectionLimit', None)
                settings_dict.pop('componentActivation', None)

            settings_dict = {k: v for k, v in settings_dict.items() if v is not None}

            payload = {
                'type': simulation_data.type,
                'settings': settings_dict
            }

            if simulation_data.type == "REGULAR":
                if simulation_data.regular:
                    payload['regular'] = simulation_data.regular
            elif simulation_data.type == "SUPER":
                if simulation_data.combo:
                    payload['combo'] = simulation_data.combo
                if simulation_data.selection:
                    payload['selection'] = simulation_data.selection

            payload = {k: v for k, v in payload.items() if v is not None}

            response = self.session.post(f"{self.base_url}/simulations", json=payload)
            response.raise_for_status()

            location = response.headers.get('Location', '')
            simulation_id = location.split('/')[-1] if location else None

            self.log(f"Simulation created with ID: {simulation_id}", "SUCCESS")

            while True:
                simulation_progress = self.session.get(location)
                retry_after = simulation_progress.headers.get("Retry-After", 0)
                if retry_after == 0 or retry_after == "0":
                    break
                print("Sleeping for " + str(retry_after) + " seconds")
                sleep(float(retry_after))
            print("Alpha done simulating, getting alpha details")
            alpha_id = simulation_progress.json()["alpha"]
            alpha = self.session.get("https://api.worldquantbrain.com/alphas/" + alpha_id)
            result = alpha.json()
            result['note'] = "if you got a negative alpha sharpe, you can just add a minus sign in front of the last line of the Alpha to flip then think the next step."
            return result

        except Exception as e:
            self.log(f"❌ Failed to create simulation: {str(e)}", "ERROR")
            raise
