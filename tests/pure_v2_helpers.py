"""Pure V2 test actors: no legacy chat planner or UI draft setup."""

import asyncio

from fastapi.testclient import TestClient

from app.engine import jobs
from app.repositories.database import connection

PASSWORD = "pure-v2-permanent-password-123"


class PureWorld:
    def __init__(self, app, monkeypatch):
        self.app = app
        self.sent = {}
        self.browsers = []
        self.counter = 0
        from app.engine import delivery

        def gmail(message):
            self.sent[str(message["To"])] = message.get_content()
            return {"status": "gmail_accepted"}

        monkeypatch.setattr(delivery, "gmail", gmail)

    def login(self, email, password=PASSWORD):
        self.counter += 1
        browser = TestClient(self.app, client=(f"203.0.113.{self.counter}", 50000))
        self.browsers.append(browser)
        response = browser.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        browser.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return browser

    def actor(self, browser):
        response = browser.get("/api/auth/session")
        assert response.status_code == 200, response.text
        return response.json()["user"]

    def proposal(self, browser, action, arguments):
        response = browser.post(
            "/api/actions/propose", json={"steps": [{"action": action, "arguments": arguments}]}
        )
        assert response.status_code == 200, response.text
        return response.json()

    def confirm(self, browser, proposal):
        response = browser.post(f"/api/actions/{proposal['token']}/confirm", json={})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed", response.text
        return response.json()

    def apply(self, browser, action, arguments):
        return self.confirm(browser, self.proposal(browser, action, arguments))

    def deliver(self):
        for _ in range(30):
            if jobs.run_one() is None:
                return
        raise AssertionError("Test delivery queue did not drain")

    def activate(self, email):
        self.deliver()
        assert email in self.sent, (email, sorted(self.sent))
        body = self.sent[email]
        password = body.split("Temporary password: ", 1)[1].splitlines()[0]
        browser = self.login(email, password)
        response = browser.post(
            "/api/auth/password", json={"old_password": password, "new_password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        return self.login(email)

    def setup_company(self, administrator, tag="pure"):
        owner_email = f"{tag}-owner@example.org"
        self.apply(
            administrator,
            "company.setup",
            {
                "name": f"{tag.title()} Company",
                "owner_name": f"{tag.title()} Owner",
                "owner_email": owner_email,
            },
        )
        owner = self.activate(owner_email)
        return owner, self.actor(administrator)["tenant_id"]

    def staff_and_employee(self, administrator, tag="pure"):
        owner, tenant = self.setup_company(administrator, tag)
        hr_email = f"{tag}-hr@example.org"
        self.apply(owner, "invite.hr_admin", {"name": f"{tag.title()} HR", "email": hr_email})
        hr = self.activate(hr_email)
        employee_email = f"{tag}-employee@example.org"
        result = self.apply(
            hr,
            "employee.create",
            {"values": {"name": "Rahul Kumar", "email": employee_email, "phone": "9876543210"}},
        )
        employee_id = result["completed"][0]["result"]["id"]
        employee = self.activate(employee_email)
        return owner, hr, employee, tenant, employee_id

    def chat(self, browser, text, thread_id=None, **extra):
        if thread_id is None:
            created = browser.post("/api/conversations")
            assert created.status_code == 201, created.text
            thread_id = created.json()["id"]
        response = browser.post(
            f"/api/conversations/{thread_id}/turn", json={"text": text, **extra}
        )
        return response, thread_id

    def close(self):
        for browser in self.browsers:
            browser.close()


async def paused_worker():
    """Deterministic tests drain the outbox explicitly, never send real mail."""
    await asyncio.Event().wait()


def employee_snapshot():
    with connection() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,tenant_id,name,email,version FROM employees ORDER BY id"
            )
        ]
