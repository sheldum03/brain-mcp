"""Unified exception handling for BRAIN MCP tools."""

import json
import requests
from typing import Optional


def _extract_http_error_detail(error: requests.HTTPError) -> str:
    """Extract a human-readable detail from an HTTPError response."""
    try:
        body = error.response.json()
        # Common BRAIN API error shapes
        for key in ("message", "error", "detail", "description"):
            if key in body:
                val = body[key]
                return val if isinstance(val, str) else json.dumps(val)
        return json.dumps(body)
    except Exception:
        text = error.response.text
        return text if text and len(text) < 500 else ""


def _get_retry_after(error: requests.HTTPError) -> Optional[float]:
    """Extract Retry-After header value if present."""
    retry_after = error.response.headers.get("Retry-After")
    if retry_after is not None:
        try:
            return float(retry_after)
        except (ValueError, TypeError):
            return None
    return None


def classify_http_error(error: Exception, context: str = "") -> str:
    """
    Classify an HTTP error and return a user-friendly message.

    Handles requests.HTTPError with status-code-specific messages.
    Falls back to a generic message for other exception types.
    """
    if isinstance(error, requests.HTTPError):
        status = error.response.status_code
        detail = _extract_http_error_detail(error)
        detail_suffix = f": {detail}" if detail else ""

        if status == 400:
            return f"Bad request{detail_suffix}"
        elif status == 401:
            return "Authentication expired. Please re-authenticate."
        elif status == 403:
            return f"Permission denied{detail_suffix}"
        elif status == 404:
            return f"Resource not found{detail_suffix}"
        elif status == 429:
            retry = _get_retry_after(error)
            if retry is not None:
                return f"Rate limit exceeded. Retry after {retry}s."
            return "Rate limit exceeded. Retry after some time."
        elif 500 <= status < 600:
            return f"Server error (HTTP {status}). Please try again later."
        else:
            return f"HTTP error {status}{detail_suffix}"

    elif isinstance(error, requests.ConnectionError):
        return "Connection error. Please check your network connection."

    elif isinstance(error, requests.Timeout):
        return "Request timed out. Please try again."

    elif isinstance(error, json.JSONDecodeError):
        return f"Invalid JSON response: {str(error)}"

    elif isinstance(error, ValueError):
        return f"Invalid value: {str(error)}"

    else:
        return str(error)


def handle_tool_error(error: Exception, context: str = "") -> dict:
    """
    Produce a uniform error-response dict for MCP tools.

    Returns:
        {"error": "<classified message>", "type": "<exception_type_name>", "context": "<context>"}
    """
    exc_type = type(error).__name__
    classified_msg = classify_http_error(error, context)
    return {
        "error": classified_msg,
        "type": exc_type,
        "context": context,
    }
