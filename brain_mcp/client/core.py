"""Core BrainApiClient — session management, logging, and composed class."""

import base64
import sys
from typing import Any, Dict

import requests

from .auth import AuthMixin
from .simulation import SimulationMixin
from .data import DataMixin
from .alpha import AlphaMixin
from .correlation import CorrelationMixin
from .user import UserMixin
from .platform import PlatformMixin
from .analytics import AnalyticsMixin
from .content import ContentMixin
from .messages import MessagesMixin
from .forum import ForumMixin


class BrainApiClient(
    AuthMixin,
    SimulationMixin,
    DataMixin,
    AlphaMixin,
    CorrelationMixin,
    UserMixin,
    PlatformMixin,
    AnalyticsMixin,
    ContentMixin,
    MessagesMixin,
    ForumMixin,
):
    """WorldQuant BRAIN API client — composed from domain mixins."""

    def __init__(self):
        self.base_url = "https://api.worldquantbrain.com"
        self.session = requests.Session()
        self.auth_credentials = None
        self.is_authenticating = False

        self.session.timeout = 30
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })

    def log(self, message: str, level: str = "INFO"):
        """Log to stderr to avoid MCP protocol interference."""
        try:
            print(f"[{level}] {message}", file=sys.stderr)
        except UnicodeEncodeError:
            try:
                safe = message.encode('ascii', 'ignore').decode('ascii')
                print(f"[{level}] {safe}", file=sys.stderr)
            except Exception:
                print(f"[{level}] Log message", file=sys.stderr)


# Singleton used across tool modules
brain_client = BrainApiClient()
