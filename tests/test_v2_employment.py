import pytest
from fastapi import HTTPException
from app.core.features import NAMES, enabled
from app.repositories import feature_schema
from app.repositories.database import connection
from app.security.policy import FEATURE_ACTIONS, authorize_feature
from app.services import employment
from tests.test_company_roleplays import isolate_external_services, world

@pytest.mark.parametrize('role',['super_admin','owner','hr_admin','employee'])
@pytest.mark.parametrize('action',list(FEATURE_ACTIONS))
def test_feature_role_matrix_every_cell(role,action):
    actor={'id':'u','role':role,'tenant_id':'t','must_change':False}
    if role in FEATURE_ACTIONS[action]:
        authorize_feature(actor,action,{'tenant_id':'t','user_id':'u'})
        with pytest.raises(HTTPException) as exc:
            authorize_feature(actor,action,{'tenant_id':'foreign','user_id':'u'})
        assert exc.value.status_code==404
    else:
        with pytest.raises(HTTPException) as exc:
            authorize_feature(actor,action)
        assert exc.value.status_code==403


def test_flags_default_off(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name,raising=False)
        assert not enabled(name)


def test_active_backfill_pending_access_and_deactivation(world,monkeypatch):
    w=world;sa,owner,tid=w.company('status');hr=w.hr(owner,'status')
    eid=w.employee(hr,'old-status@example.org');existing=w.login('old-status@example.org',activate=True)
    monkeypatch.setenv('FEATURE_OFFER_LETTER','true')
    feature_schema.initialize();feature_schema.initialize()
    with connection() as db:
        assert db.execute('SELECT employment_status FROM users WHERE email=?',('old-status@example.org',)).fetchone()['employment_status']=='active'
    assert existing.get('/api/conversations').status_code==200
    created=hr.post('/api/onboarding/employees',json={'name':'Pending Person','email':'pending-status@example.org','phone':'9876543210'})
    assert created.status_code==200,created.text
    pending=w.login('pending-status@example.org',activate=True)
    session=pending.get('/api/auth/session').json()['user']
    assert session['restricted'] is True
    assert pending.get('/api/onboarding/me').status_code==200
    assert pending.get('/api/conversations').status_code==403
    assert pending.get('/api/organizations/current').status_code==403
    actor=hr.get('/api/auth/session').json()['user']
    with connection() as db:
        result=employment.transition(db,actor,eid,'inactive','hr_deactivated')
        assert result['status_reason']=='hr_deactivated'
    assert existing.get('/api/auth/session').status_code==401
    with connection() as db:
        for state,reason in [('active','offboarded'),('inactive',None),('inactive','pending_verification')]:
            with pytest.raises(HTTPException):employment.transition(db,actor,eid,state,reason)
        assert employment.transition(db,actor,eid,'active')['employment_status']=='active'


def test_employee_cannot_manage_status_and_cross_tenant_denied(world,monkeypatch):
    w=world;sa,owner,tid=w.company('statusacl');hr=w.hr(owner,'statusacl');eid=w.employee(hr,'status-acl@example.org');employee=w.login('status-acl@example.org',activate=True)
    monkeypatch.setenv('FEATURE_OFFER_LETTER','true');feature_schema.initialize()
    user=employee.get('/api/auth/session').json()['user']
    with connection() as db:
        with pytest.raises(HTTPException) as e:employment.transition(db,user,eid,'inactive','hr_deactivated')
        assert e.value.status_code==403
        with pytest.raises(HTTPException) as e:employment.transition(db,{**user,'role':'hr_admin','tenant_id':'foreign'},eid,'inactive','hr_deactivated')
        assert e.value.status_code==404


def test_status_confirmation_is_server_owned_and_flags_off_hide_new_fields(world,monkeypatch):
    from app.api.employment import router
    from app.services import employees
    w=world;_,owner,_=w.company('statusconfirm');hr=w.hr(owner,'statusconfirm');eid=w.employee(hr,'status-confirm@example.org')
    monkeypatch.setenv('FEATURE_OFFER_LETTER','true');feature_schema.initialize();w.client.app.include_router(router)
    person=hr.get('/api/onboarding/employees/'+eid).json()
    proposal=hr.post('/api/employment/'+eid+'/preview',json={'state':'inactive','reason':'hr_deactivated','version':person['version']})
    assert proposal.status_code==200,proposal.text
    with connection() as db:assert db.execute('SELECT employment_status FROM employees WHERE id=?',(eid,)).fetchone()['employment_status']=='active'
    token=proposal.json()['confirmation_id']
    assert owner.post('/api/employment/confirm',json={'confirmation_id':token}).status_code==404
    assert hr.post('/api/employment/confirm',json={'confirmation_id':token}).status_code==200
    assert hr.post('/api/employment/confirm',json={'confirmation_id':token}).status_code==409
    monkeypatch.delenv('FEATURE_OFFER_LETTER')
    response=hr.get('/api/onboarding/employees/'+eid)
    assert response.status_code==200
    assert 'employment_status' not in response.json()
