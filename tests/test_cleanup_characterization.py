"""Characterization of commit 3431b9c; transport is synthetic, handlers are real."""
import json
from pathlib import Path

import httpx
import pytest

from app.chat import groq_provider
from app.extraction.documents.extractors import aadhaar, cheque, pan, passbook
from tests.test_company_roleplays import isolate_external_services, world
from tests.test_groq_provider import native, transport

CASES = json.loads((Path(__file__).parent / 'golden/ocr.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=lambda c: c['extractor'] + ':' + c['source'])
def test_ocr_output_snapshot(case):
    module = {'aadhaar': aadhaar, 'pan': pan, 'cheque': cheque, 'passbook': passbook}[case['extractor']]
    result = getattr(module, 'extract_' + case['extractor'])(case['text'])
    if hasattr(result, 'model_dump'):
        result = result.model_dump(mode='json')
    assert result == case['expected']


def test_all_roles_identity_policy_and_denied_native_tools(world, monkeypatch):
    w = world
    sa, owner, _ = w.company('golden')
    hr = w.hr(owner, 'golden')
    w.employee(hr, 'golden-employee@example.org')
    employee = w.login('golden-employee@example.org', activate=True)
    responses = []
    def handler(request):
        body = json.loads(request.content)
        if body.get('tools'):
            responses.append(body)
            return httpx.Response(200, json=native('execute_sql', {'sql': 'DELETE FROM users'}))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'Synthetic result.'}}]})
    transport(monkeypatch, handler)
    for role, browser in [('super_admin', sa), ('owner', owner), ('hr_admin', hr), ('employee', employee)]:
        identity = browser.get('/api/auth/session').json()['user']
        assert identity['role'] == role
        answer = w.chat(browser, 'who am i?')
        assert identity['name'] in answer['messages'][-1]['text']
        assert not answer['active_confirmation']
        permission = w.chat(browser, 'can i change my company name?')
        assert 'super admin' in permission['messages'][-1]['text'].lower()
        assert not permission['active_confirmation']
        thread = browser.post('/api/conversations').json()['id']
        bad = browser.post(f'/api/conversations/{thread}/turn', json={'text': 'perform an arbitrary operation'})
        assert bad.status_code == 503
        assert bad.json()['detail'] == 'Groq returned an invalid tool request. No action was executed; please clarify the request.'
    assert len(responses) == 4
    assert owner.post('/api/onboarding/employees', json={'name': 'Forbidden', 'email': 'forbidden@example.org', 'phone': '9876543210'}).status_code == 403
    assert employee.get('/api/onboarding/employees').status_code == 403
    assert hr.post('/api/onboarding/admins', json={'name': 'Forbidden', 'email': 'forbidden@example.org'}).status_code == 403


def test_native_draft_confirm_cancel_and_rename(world, monkeypatch):
    w = world
    sa, owner, _ = w.company('controls')
    hr = w.hr(owner, 'controls')
    queue = []
    def handler(request):
        body = json.loads(request.content)
        if body.get('tools'):
            tool, args = queue.pop(0)
            return httpx.Response(200, json=native(tool, args))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'Synthetic result.'}}]})
    transport(monkeypatch, handler)
    queue.append(('invite_hr', {'name': 'Second HR', 'email': 'second-hr@example.org'}))
    proposal = w.chat(owner, 'Invite Second HR, second-hr@example.org')
    assert proposal['active_confirmation']
    assert 'second-hr@example.org' not in w.sent
    cancelled = w.chat(owner, 'never mind')
    assert not cancelled['active_confirmation']
    assert 'second-hr@example.org' not in w.sent
    queue.append(('invite_hr', {'name': 'Second HR', 'email': 'second-hr@example.org'}))
    proposal = w.chat(owner, 'Invite Second HR, second-hr@example.org')
    result = w.chat(owner, 'yes invite')
    assert not result['active_confirmation']
    assert 'second-hr@example.org' in w.sent
    queue.append(('employee_draft', {'name': 'New Person', 'email': 'new-person@example.org', 'phone': '9876543210'}))
    draft = w.chat(hr, 'Add New Person, new-person@example.org, 9876543210')
    card = draft['messages'][-1]['data']
    assert card['type'] == 'employee_draft'
    assert card['fields']['name'] == 'New Person'
    assert hr.get('/api/onboarding/employees').json() == []
    proposal = w.chat(hr, 'Review', action='add', draft_id=card['id'], fields=card['fields'])
    assert proposal['active_confirmation']
    w.confirm(hr, proposal)
    assert hr.get('/api/onboarding/employees').json()[0]['name'] == 'New Person'
    queue.append(('rename_company', {'organization_name': 'Renamed Controls'}))
    proposal = w.chat(sa, 'Rename company to Renamed Controls')
    assert owner.get('/api/organizations/current').json()['name'] == 'controls'
    w.chat(sa, 'cancel')
    assert owner.get('/api/organizations/current').json()['name'] == 'controls'
    queue.append(('rename_company', {'organization_name': 'Renamed Controls'}))
    proposal = w.chat(sa, 'Rename company to Renamed Controls')
    w.confirm(sa, proposal)
    assert owner.get('/api/organizations/current').json()['name'] == 'Renamed Controls'
    assert not queue


@pytest.mark.parametrize('role,planned', [('owner', True), ('hr_admin', True), ('employee', True), ('super_admin', False)])
def test_yes_invite_without_pending_preserves_dual_gates(monkeypatch, role, planned):
    from app.chat import onboarding_agent, smollm_agent, workflow_guide, hr_conversation, administration_agent, customer_setup
    monkeypatch.setenv('CHAT_PROVIDER', 'groq')
    monkeypatch.setattr(workflow_guide, 'respond', lambda *a: None)
    monkeypatch.setattr(hr_conversation, 'respond', lambda *a: None)
    monkeypatch.setattr(administration_agent, 'respond', lambda *a: None)
    monkeypatch.setattr(customer_setup, 'respond', lambda *a: ('setup path', None))
    monkeypatch.setattr(smollm_agent, 'run', lambda *a: ('planner path', None))
    result = onboarding_agent.reply_to({}, {}, onboarding_agent.Turn(text='yes invite'), {'role': role})
    assert result == ('planner path' if planned else 'setup path', None)


def test_document_upload_review_and_beginner_checklist(world, monkeypatch):
    import io
    from dataclasses import replace
    from PIL import Image
    w = world
    sa, owner, _ = w.company('documents')
    hr = w.hr(owner, 'documents')
    eid = w.employee(hr, 'documents-employee@example.org')
    employee = w.login('documents-employee@example.org', activate=True)
    w.client.app.state.settings = replace(w.client.app.state.settings, document_mode='google_vision')
    monkeypatch.setattr(w.client.app.state.pipeline, 'process', lambda content, filename, kind: {
        'classification': {'document_type': kind},
        'extraction': {'document_type': kind, 'status': 'partial', 'extracted_data': {'name': 'Karthik Reddy'}},
    })
    raw = io.BytesIO()
    Image.new('RGB', (64, 40), 'white').save(raw, format='PNG')
    person = employee.get('/api/onboarding/me').json()
    assert employee.post('/api/onboarding/me/submit', json={'version': person['version']}).status_code == 422
    for kind in ['PAN_CARD', 'AADHAAR_CARD', 'CHEQUE']:
        response = employee.post('/api/onboarding/me/documents', data={'document_type': kind}, files={'file': ('test.png', raw.getvalue())})
        assert response.status_code == 200, response.text
    person = response.json()
    assert len(person['workflow']['government_types']) == 2
    assert len(person['workflow']['bank_types']) == 1
    document_id = person['documents'][0]['id']
    assert hr.get(f'/api/onboarding/documents/{document_id}/preview').status_code == 200
    assert owner.post(f'/api/onboarding/employees/{eid}/onboard', json={'version': person['version']}).status_code == 403
    submit = employee.post('/api/onboarding/me/submit', json={'version': person['version']})
    assert submit.status_code == 200, submit.text
    approval = hr.post(f'/api/onboarding/employees/{eid}/onboard', json={'version': submit.json()['version']})
    assert approval.status_code == 200, approval.text
    assert approval.json()['status'] == 'onboarded'


def test_live_auth_asset_and_openapi_contract(client):
    import re
    root = client.get('/')
    assert root.status_code == 200
    assert '<div id="root"></div>' in root.text
    for url in re.findall(r'(?:src|href)="(/assets/[^\"]+)"', root.text):
        assert client.get(url).status_code == 200, url
    docs = client.get('/docs')
    assert docs.status_code == 200
    for url in re.findall(r'(?:src|href)="(/assets/[^\"]+)"', docs.text):
        assert client.get(url).status_code == 200, url
    assert client.get('/openapi.json').status_code == 200
    client.headers.pop('X-CSRF-Token')
    assert client.post('/api/conversations').status_code == 403
    session = client.get('/api/auth/session')
    client.headers['X-CSRF-Token'] = session.json()['csrf_token']
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/auth/session').status_code == 401
    assert client.get('/api/onboarding/employees').status_code == 401


def test_missing_react_build_returns_explicit_503(client, monkeypatch):
    original = Path.is_file
    def missing(path):
        if path == Path(__file__).resolve().parents[1] / "app/static/react/index.html":
            return False
        return original(path)
    monkeypatch.setattr(Path, "is_file", missing)
    response = client.get("/")
    assert response.status_code == 503
    assert response.text == "frontend not built"


@pytest.mark.parametrize('case', json.loads((Path(__file__).parent / 'golden/integers.json').read_text()))
def test_integer_error_contracts(case, monkeypatch):
    from app.chat.groq_provider import _integer
    from app.chat.conversational_model import _integer_setting
    from app.chat.local_models import _bounded_env
    if case['input'] is None:
        monkeypatch.delenv('AIDO_TEST_INTEGER', raising=False)
    else:
        monkeypatch.setenv('AIDO_TEST_INTEGER', case['input'])
    functions = {'groq': lambda: _integer('AIDO_TEST_INTEGER', 80, 100), 'gguf': lambda: _integer_setting('AIDO_TEST_INTEGER', 80, 1, 100), 'local': lambda: _bounded_env('AIDO_TEST_INTEGER', 80, 1, 100)}
    try:
        actual = {'value': functions[case['provider']]()}
    except Exception as exc:
        actual = {'exception': type(exc).__name__, 'message': getattr(exc, 'detail', str(exc)), 'status': getattr(exc, 'status_code', None)}
    assert actual == case['expected']
