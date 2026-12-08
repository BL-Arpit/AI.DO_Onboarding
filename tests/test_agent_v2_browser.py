"""Opt-in real Chromium smoke test against the built frontend and actual SQL/API."""

# ruff: noqa: F811
import os
import socket
import threading
import time

import pytest

from app.engine import catalog
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


@pytest.mark.skipif(
    os.getenv("RUN_AGENT_V2_BROWSER") != "1", reason="Explicit local Chromium smoke test"
)
def test_studio_publish_propagates_to_actual_catalog_and_form(engine, monkeypatch, tmp_path):
    import uvicorn
    from playwright.sync_api import expect, sync_playwright

    from app.main import create_app

    w, (sa, _, hr, _), eid, config = engine
    authenticated = w.login("engine-engineer@example.org", "engineer-password-123")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    monkeypatch.setenv("FEATURE_AGENT_V2", "true")
    monkeypatch.setenv("APP_URL", f"http://testserver:{port}")
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, lifespan="off", log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None,
                headless=True,
                args=[
                    "--no-sandbox",
                    "--no-proxy-server",
                    "--host-resolver-rules=MAP testserver 127.0.0.1",
                ],
            )
            context = browser.new_context()
            context.add_cookies(
                [
                    {"name": c.name, "value": c.value, "domain": "testserver", "path": "/"}
                    for c in authenticated.cookies.jar
                ]
            )
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://testserver:{port}/")
            page.get_by_role("button", name="Actions and attachments").click()
            page.get_by_role("button", name="Config Studio", exact=True).click()
            page.get_by_role("button", name="Employee details", exact=True).click()
            page.get_by_role("button", name="+ Emergency contact", exact=True).click()
            expect(page.get_by_label("Detail name 4")).to_have_value("Emergency contact")
            page.get_by_role("button", name="Review and publish").click()
            page.get_by_role("button", name="Confirm", exact=True).click()
            expect(page.get_by_text("Changes saved", exact=True)).to_be_visible()
            page.screenshot(path=str(tmp_path / "studio-published.png"), full_page=True)
            with connection() as db:
                assert "emergency_contact" in {f["key"] for f in catalog.describe(db, hr)["fields"]}
                assert "emergency_contact" in catalog.describe(db, hr)["views"][0]["columns"]
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
