"""Mail transport configuration shared by domain services, independent of routes."""

import logging
import os

import httpx
from fastapi import HTTPException

from app.schemas.employee import EmployeeInput

logger = logging.getLogger(__name__)


def gmail_credentials():
    sender = os.getenv("INVITE_FROM", "").strip()
    credentials = {
        field: os.getenv("GMAIL_" + field.upper(), "").strip()
        for field in ("client_id", "client_secret", "refresh_token")
    }
    if not sender or not all(credentials.values()):
        raise HTTPException(
            503,
            "Configure GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN and INVITE_FROM.",
        )
    try:
        sender = EmployeeInput.email_clean(sender)
    except ValueError:
        raise HTTPException(503, "Set INVITE_FROM to the authorized Gmail address.") from None
    try:
        response = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={**credentials, "grant_type": "refresh_token"},
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
        token = payload.get("access_token") if isinstance(payload, dict) else None
        if isinstance(token, str) and token:
            return token, sender
    except httpx.HTTPStatusError as exc:
        logger.warning("Gmail token endpoint returned HTTP %s", exc.response.status_code)
    except (httpx.RequestError, ValueError):
        logger.warning("Gmail token endpoint unavailable or returned invalid data")
    raise HTTPException(503, "Gmail authorization failed. Check the server's OAuth credentials.")
