"""BrainApiClient package — domain-split modules.

Import the composed client from here:
    from brain_mcp.client import brain_client
    # or
    from brain_mcp.client import BrainApiClient, SimulationData, SimulationSettings
"""

from .core import BrainApiClient, brain_client  # noqa: F401
from .models import SimulationData, SimulationSettings, AuthCredentials  # noqa: F401
