"""Legacy contracts captured before adding optional onboarding-v2 behavior."""
import json
from pathlib import Path

from app.services.tenant_metadata import DEFAULT_CONFIG
from tests.test_company_roleplays import isolate_external_services, world


def test_legacy_openapi_and_session_contract(client, monkeypatch):
    for name in ('FEATURE_COMPANY_CONFIG_MD', 'FEATURE_GOOGLE_LOGIN', 'FEATURE_SHEET_VIEWER', 'FEATURE_OFFER_LETTER', 'FEATURE_UMANG_RND'):
        monkeypatch.delenv(name, raising=False)
    expected = json.loads((Path(__file__).parent / 'golden/v2_openapi.json').read_text())
    assert client.app.openapi() == expected
    assert set(client.get('/api/auth/session').json()['user']) == {'id', 'name', 'email', 'role', 'must_change', 'tenant_id'}
    assert client.get('/api/organizations/current').json() == {'name': 'Default organization', 'version': 1, **DEFAULT_CONFIG}


def test_legacy_invites_remain_temporary_passwords_and_hierarchy(world):
    w = world
    sa, owner, _ = w.company('legacy-v2')
    hr = w.hr(owner, 'legacy-v2')
    w.employee(hr, 'legacy-v2-employee@example.org')
    assert len(w.sent['legacy-v2-employee@example.org']) >= 8
    assert 'http' not in w.sent['legacy-v2-employee@example.org']
    new = w.login('legacy-v2-employee@example.org')
    assert new.get('/api/auth/session').json()['user']['must_change'] == 1
    assert hr.post('/api/onboarding/admins', json={'name': 'No', 'email': 'no@example.org'}).status_code == 403
    assert owner.post('/api/onboarding/employees', json={'name': 'No', 'email': 'no@example.org', 'phone': '9876543210'}).status_code == 403
