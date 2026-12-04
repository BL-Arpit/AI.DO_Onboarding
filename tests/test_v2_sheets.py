import csv
import io
import json
import pytest
from openpyxl import load_workbook
from app.repositories import feature_schema
from app.repositories.database import connection
from app.services.excel import export_grid
from tests.test_company_roleplays import isolate_external_services,world

@pytest.fixture
def sheet_world(world,monkeypatch):
    w=world;sa,owner,tid=w.company('sheet');hr=w.hr(owner,'sheet');eid=w.employee(hr,'sheet-person@example.org');employee=w.login('sheet-person@example.org',activate=True)
    monkeypatch.setenv('FEATURE_SHEET_VIEWER','true');feature_schema.initialize()
    from app.api.sheets import router
    w.client.app.include_router(router)
    return w,sa,owner,hr,employee,eid


def test_sheet_read_download_paging_and_access(sheet_world):
    w,sa,owner,hr,employee,eid=sheet_world
    created=hr.post('/api/sheets',json={'title':'Employees\r\nUnsafe','source':'employees'})
    assert created.status_code==200,created.text
    sid=created.json()['id'];path='/api/sheets/'+sid
    grid=owner.get(path).json();assert grid['total']==1 and len(grid['rows'])==1
    assert set(grid['rows'][0])=={c['key'] for c in grid['columns']}
    assert 'target_id' not in json.dumps(grid)
    assert owner.get(path,params={'offset':1,'limit':1}).json()['rows']==[]
    assert owner.get(path,params={'search':'not-present'}).json()['total']==0
    assert owner.get(path,params={'sort':'not-a-column'}).status_code==422
    assert employee.get(path).status_code==403
    assert sa.get(path).status_code==404
    raw=owner.get(path+'/download?format=xlsx');assert raw.status_code==200,raw.text
    workbook=load_workbook(io.BytesIO(raw.content));values=list(workbook.active.values);workbook.close()
    assert list(values[0])==[c['label'] for c in grid['columns']]
    assert list(values[1])==[grid['rows'][0][c['key']] or None for c in grid['columns']]
    assert '\r' not in raw.headers['content-disposition'] and '\n' not in raw.headers['content-disposition']
    with connection() as db:db.execute('UPDATE sheet_artifacts SET expires_at=0 WHERE id=?',(sid,))
    assert owner.get(path).status_code==404
    assert owner.get(path+'/download').status_code==404


def test_cross_tenant_and_deleted_record_recheck(sheet_world):
    w,sa,owner,hr,employee,eid=sheet_world
    sid=hr.post('/api/sheets',json={'source':'employees'}).json()['id']
    _,foreign,_=w.company('sheet-foreign')
    assert foreign.get('/api/sheets/'+sid).status_code==404
    assert foreign.get('/api/sheets/'+sid+'/download').status_code==404
    with connection() as db:db.execute('UPDATE employees SET deleted_at=1 WHERE id=?',(eid,))
    assert owner.get('/api/sheets/'+sid).json()['total']==0


def test_chat_list_emits_authenticated_sheet_artifact(sheet_world):
    w,sa,owner,hr,employee,eid=sheet_world
    result=w.chat(hr,'Show employees',action='submissions')
    data=result['messages'][-1]['data'];assert data['sheet']['url'].startswith('/sheets/')
    assert hr.get('/api/sheets/'+data['sheet']['id']).status_code==200
    from fastapi.testclient import TestClient
    from app.main import create_app
    browser=TestClient(create_app());browser.cookies.update(hr.cookies)
    assert browser.get(data['sheet']['url']).status_code==200
    assert TestClient(create_app()).get(data['sheet']['url']).status_code==401


def test_csv_and_excel_formula_cells_are_literals():
    columns=[{'key':'v','label':'=header'}]
    values=['=1+1','+cmd','-cmd','@sum','\t=cmd','\r=cmd','  =cmd','normal']
    rows=[{'v':v} for v in values]
    data=export_grid(columns,rows,'csv').decode('utf-8-sig')
    exported=list(csv.reader(io.StringIO(data)))
    assert all(row[0].startswith("'") for row in exported[:-1])
    assert exported[-1]==['normal']
    workbook=load_workbook(io.BytesIO(export_grid(columns,rows,'xlsx')),data_only=False)
    assert all(c[0].data_type=='s' for c in workbook.active)
    assert [r[0].value for r in list(workbook.active)[1:]]==values
    workbook.close()


def test_account_sheet_rechecks_role_mask_and_size_cap(sheet_world,monkeypatch):
    from app.services import sheets
    w,sa,owner,hr,employee,eid=sheet_world
    sid=sa.post('/api/sheets',json={'source':'accounts','title':'Accounts'}).json()['id']
    source=sa.get('/api/sheets/'+sid).json()
    masked=hr.get('/api/sheets/'+sid).json()
    assert source['total']>masked['total']
    assert all(row['role']=='employee' for row in masked['rows'])
    monkeypatch.setattr(sheets,'MAX_BYTES',10)
    assert hr.post('/api/sheets',json={'source':'employees'}).status_code==413
