"""Authentication: obtain a Quotex SSID and return a connected AsyncQuotexClient.

Uses the api_quotex library's get_ssid(), passing credentials explicitly from .env
(so we don't depend on the library's own sessions/config.json). The session is cached
by the library to sessions/session.json and reused on subsequent runs, so the login
browser only opens on the first run or when the session expires.
"""
from __future__ import annotations

import logging

from api_quotex import AsyncQuotexClient, get_ssid

import config

logger = logging.getLogger(__name__)


async def get_session() -> dict:
    """Log in (or reuse a cached session) and return the session_data dict.

    Raises RuntimeError if no valid SSID could be obtained.
    """
    email, password = config.require_credentials()
    success, session_data = await get_ssid(
        email=email,
        password=password,
        is_demo=config.IS_DEMO,
    )
    if not success or not session_data:
        raise RuntimeError(
            "Failed to obtain a Quotex SSID. Check credentials in .env, and if a "
            "browser opened for login, complete it (captcha/2FA) and retry."
        )
    if not (session_data.get("ssid") or session_data.get("token")):
        raise RuntimeError("get_ssid succeeded but returned no ssid/token.")
    return session_data


async def connect() -> AsyncQuotexClient:
    """Return a connected AsyncQuotexClient. Caller is responsible for disconnect()."""
    session_data = await get_session()
    ssid_or_token = session_data.get("ssid") or session_data.get("token")
    client = AsyncQuotexClient(
        ssid=ssid_or_token,
        is_demo=session_data.get("is_demo", config.IS_DEMO),
        persistent_connection=False,
    )
    if not await client.connect():
        raise RuntimeError("Connected to get_ssid but WebSocket connect() failed.")
    logger.info("Connected to Quotex (is_demo=%s).", session_data.get("is_demo", config.IS_DEMO))
    return client
