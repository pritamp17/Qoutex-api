"""Interactive login: open a real browser, log in by hand, capture the session.

The library's automated login (cloudscraper/playwright form-fill) is blocked by
Quotex's Cloudflare + captcha and yields a null token. This helper instead opens a
visible Chromium, optionally pre-fills your .env credentials, and WAITS for you to
finish logging in (including any captcha / email verification). Once you land on the
authenticated trade page, it reads window.settings.token, builds the SSID frame, and
saves it to sessions/session.json in the format api_quotex expects.

Run this once, interactively, in your own terminal:

    source .venv/bin/activate
    python interactive_login.py

After it succeeds, `python main.py once` / `loop` reuse the session headlessly.
"""
from __future__ import annotations

import asyncio

from playwright.async_api import async_playwright
from api_quotex.login import save_session, validate_ssid

import config

SIGN_IN_URL = "https://qxbroker.com/en/sign-in/"
TARGET_URL = "https://qxbroker.com/en/demo-trade" if config.IS_DEMO else "https://qxbroker.com/en/trade"
TOKEN_WAIT_SECONDS = 300  # how long to wait for you to finish logging in


async def _read_token(page):
    try:
        return await page.evaluate("() => window?.settings?.token ?? null")
    except Exception:
        return None


async def main() -> None:
    email = config.QOUTEX_EMAIL or ""
    password = config.QOUTEX_PASSWORD or ""

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
        )
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        page = await context.new_page()

        print("\nOpening Quotex sign-in. A browser window should appear.")
        await page.goto(SIGN_IN_URL, wait_until="domcontentloaded", timeout=60_000)

        # Best-effort pre-fill so you only have to solve the captcha / click submit.
        for selector, value in (
            ('input[name="email"]', email),
            ('input[name="password"]', password),
        ):
            try:
                box = page.locator(f"{selector}:visible").first
                if value:
                    await box.fill(value, timeout=5_000)
            except Exception:
                pass

        print(
            "\n>>> Finish logging in INSIDE THE BROWSER:\n"
            "    - solve any captcha / complete email verification,\n"
            "    - make sure you reach the trade / demo-trade page.\n"
            f"    Waiting up to {TOKEN_WAIT_SECONDS}s for an authenticated session...\n"
        )

        token = None
        for _ in range(TOKEN_WAIT_SECONDS):
            token = await _read_token(page)
            if token:
                break
            # If the user navigated somewhere else, nudge toward the trade page once authenticated.
            await asyncio.sleep(1)

        if not token:
            # Last attempt: explicitly visit the trade page and re-check.
            try:
                await page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=30_000)
                await page.wait_for_load_state("networkidle", timeout=15_000)
                token = await _read_token(page)
            except Exception:
                pass

        if not token:
            print(
                "\nNo authenticated token found. Login did not complete (captcha/verification "
                "not finished, or credentials wrong). Re-run and complete the login fully."
            )
            await browser.close()
            raise SystemExit(1)

        cookies = await context.cookies()
        cookies_string = "; ".join(
            f"{c.get('name')}={c.get('value')}" for c in cookies if c.get("name") and c.get("value")
        )
        user_agent = await page.evaluate("() => navigator.userAgent")
        ssid = (
            f'42["authorization",{{"session":"{token}",'
            f'"isDemo":{1 if config.IS_DEMO else 0},"tournamentId":0}}]'
        )
        session_data = {
            "token": token,
            "cookies": cookies_string,
            "user_agent": user_agent,
            "is_demo": config.IS_DEMO,
            "ssid": ssid,
        }
        save_session(session_data)
        print("\nToken captured and saved to sessions/session.json.")

        await browser.close()

    print("Validating SSID over WebSocket...")
    ok = await validate_ssid(ssid)
    print("SSID valid ✅" if ok else "SSID saved but validation failed ❌ (try again).")


if __name__ == "__main__":
    asyncio.run(main())
