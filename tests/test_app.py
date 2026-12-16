import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as diary
from fastapi.testclient import TestClient
import pytest

H={'X-Diary-Request':'1'}
@pytest.fixture
def clients(tmp_path,monkeypatch):
    monkeypatch.setattr(diary,'DB',tmp_path/'test.sqlite3')
    diary.init()
    diary.add_user('alice','Alice','password-one-123')
    diary.add_user('bob','Bob','password-two-123')
    a=TestClient(diary.app,headers=H); b=TestClient(diary.app,headers=H)
    for c,username,p in ((a,'alice','password-one-123'),(b,'bob','password-two-123')):
        assert c.post('/api/login',json={'username':username,'password':p}).status_code==200
    yield a,b
    a.close();b.close()

def add(c,kind='tasks',scope='personal',**kw):
    data=dict(kind=kind,scope=scope,title='Test',day='2026-12-09');data.update(kw)
    r=c.post('/api/records',json=data); assert r.status_code==200,r.text
    return r.json()['id']

def records(c): return c.get('/api/records').json()['records']

def test_login_and_limit(clients):
    a,b=clients
    with pytest.raises(ValueError): diary.add_user('third','Third','password-three-123')
    assert TestClient(diary.app).get('/api/records').status_code==401
    assert TestClient(diary.app).post('/api/logout').status_code==403
    assert a.get('/api/me').json()['name']=='Alice'
    assert b.get('/api/me').json()['name']=='Bob'
    assert a.post('/api/logout').status_code==200
    assert a.get('/api/me').status_code==401

def test_privacy_and_shared(clients):
    a,b=clients
    private=add(a,'journal',note='private'); shared=add(a,'tasks','shared'); goal=add(b,'goals','shared')
    assert {r['id'] for r in records(b)}=={shared,goal}
    assert b.delete('/api/records/'+private).status_code==404
    assert b.put('/api/records/'+private,json={'kind':'journal','title':'steal','version':1}).status_code==404
    assert a.post('/api/records',json={'kind':'journal','scope':'shared','title':'no'}).status_code==422
    row=next(r for r in records(b) if r['id']==shared)
    assert b.put('/api/records/'+shared,json={**row,'title':'changed'}).status_code==200
    assert a.put('/api/records/'+shared,json=row).status_code==409
    assert next(r for r in records(a) if r['id']==shared)['title']=='changed'

def test_theme(clients):
    a,b=clients
    for theme in ('dark','lavender','pink','classic'):
        assert a.patch('/api/me',json={'theme':theme}).status_code==200
        assert a.get('/api/me').json()['theme']==theme
        assert b.get('/api/me').json()['theme']=='classic'
    assert a.patch('/api/me',json={'theme':'bad'}).status_code==422

def test_pet_and_rewards(clients):
    a,b=clients
    assert a.patch('/api/pet',json={'name':'Mochi'}).status_code==200
    assert b.get('/api/pet').json()['name']=='Mochi'
    for c in (a,b): assert c.post('/api/pet/action',json={'action':'feed'}).status_code==409
    assert a.get('/api/pet').json()['xp']==0
    id=add(a)
    for status in ('done','open','done'):
        r=next(r for r in records(a) if r['id']==id)
        assert a.put('/api/records/'+id,json={**r,'status':status}).status_code==200
    assert a.get('/api/pet').json()['points']==1
    assert b.get('/api/pet').json()['points']==0

def test_habit_export_plan(clients):
    a,b=clients
    h=add(a,'habits'); add(a,title='Read');add(b,title='Private B'); add(b,'tasks','shared',title='Shared')
    assert a.put(f'/api/habits/{h}/mark',json={'day':'2026-12-09','state':'rest'}).status_code==200
    assert b.put(f'/api/habits/{h}/mark',json={'day':'2026-12-09','state':'done'}).status_code==404
    assert a.get('/api/export').json()['habit_logs'][0]['state']=='rest'
    plan=a.post('/api/plan',json={'day':'2026-12-09','minutes':60}).json()
    assert plan['blocks'][0]['title']=='Read' and len(plan['blocks'])==2
    assert all(r['owner']==a.get('/api/me').json()['id'] for r in a.get('/api/export').json()['records'])

def test_pwa(clients):
    a,_=clients
    for p in ['/','/sw.js','/static/app.js','/static/style.css','/static/manifest.webmanifest','/static/icon-192.png','/static/icon-512.png']:
        assert a.get(p).status_code==200
    assert a.get('/api/records').headers['cache-control']=='no-store'

def test_project_checklist_and_access(clients):
    a,b=clients
    goal=add(a,'goals',project_type='goal'); project=add(a,'goals',parent_id=goal,project_type='project',priority='high',deadline='2026-12-25')
    child=add(a,parent_id=project,checklist=True,day='')
    assert b.post('/api/records',json={'kind':'tasks','title':'No','parent_id':project,'checklist':True}).status_code==404
    assert a.delete('/api/records/'+project).status_code==409
    row=next(r for r in records(a) if r['id']==child)
    assert a.put('/api/records/'+child,json={**row,'status':'done'}).status_code==200
    assert next(r for r in records(a) if r['id']==child)['completed_at']
    assert a.delete('/api/records/'+child).status_code==200
    assert child not in {r['id'] for r in records(a)}
    assert b.post('/api/trash/'+child+'/restore').status_code==404
    assert a.post('/api/trash/'+child+'/restore').status_code==200
    assert next(r for r in records(a) if r['id']==child)['status']=='done'
    assert a.post('/api/records',json={'kind':'goals','title':'Cycle','project_type':'goal','parent_id':project}).status_code==422

def test_recurrence_and_priority(clients):
    a,b=clients
    id=add(a,priority='urgent',category='Учёба',color='#abcdef',start='09:30',duration=60,deadline='2026-12-10',repeat='weekly')
    for status in ('done','open','done'):
        row=next(r for r in records(a) if r['id']==id)
        assert a.put('/api/records/'+id,json={**row,'status':status}).status_code==200
    children=[r for r in records(a) if r['repeat_source']==id]
    assert len(children)==1 and children[0]['day']=='2026-12-16' and children[0]['deadline']=='2026-12-17'
    assert children[0]['duration']==60 and children[0]['priority']=='urgent'
    assert a.get('/api/pet').json()['points']==1
    assert a.post('/api/records',json={'kind':'tasks','title':'bad','priority':'bad'}).status_code==422

def test_shared_assignment_and_activity(clients):
    a,b=clients
    id=add(a,'tasks','shared',assignee=b.get('/api/me').json()['id'],repeat='daily')
    row=next(r for r in records(b) if r['id']==id)
    assert b.put('/api/records/'+id,json={**row,'status':'done'}).status_code==200
    next_row=next(r for r in records(a) if r['repeat_source']==id)
    assert next_row['owner']==a.get('/api/me').json()['id']
    assert next_row['assignee']==b.get('/api/me').json()['id']
    assert len(a.get('/api/v2').json()['activity'])==2
    add(a,'journal',title='SECRET')
    assert 'SECRET' not in b.get('/api/v2').text

def test_daily_and_prefs(clients):
    a,b=clients
    assert a.put('/api/daily/2026-12-09',json={'mood':4,'energy':2,'main':'private','evening':'notes'}).status_code==200
    assert a.get('/api/v2').json()['daily'][0]['main']=='private'
    assert b.get('/api/v2').json()['daily']==[]
    assert a.patch('/api/me',json={'motion':'off','collapsed':True,'widget_order':['pet','start']}).status_code==200
    assert a.get('/api/me').json()['motion']=='off'
    assert b.get('/api/me').json()['motion']=='full'
    assert a.patch('/api/me',json={'widget_order':['pet','pet']}).status_code==422

def test_shop_balance_and_trash(clients):
    a,b=clients
    assert a.post('/api/v3/pet/buy',json={'item':'house'}).status_code==409
    ids=[add(a,status='done') for _ in range(8)]
    assert a.get('/api/v3/pet').json()['coins']==66
    assert a.post('/api/v3/pet/buy',json={'item':'bow'}).status_code==200
    assert b.post('/api/v3/pet/buy',json={'item':'bow'}).status_code==409
    assert b.get('/api/v3/pet').json()['inventory']['bow']==1
    assert a.delete('/api/records/'+ids[0]).status_code==200
    assert a.get('/api/v3/pet').json()['coins']==56
    assert a.post('/api/trash/'+ids[0]+'/restore').status_code==200
    assert a.get('/api/v3/pet').json()['coins']==56

def test_migrate_legacy_database(tmp_path,monkeypatch):
    import sqlite3
    path=tmp_path/'legacy.sqlite3'
    # Original v0.1 record and user schemas; other original tables created by init.
    with sqlite3.connect(path) as c:
        c.executescript("""CREATE TABLE users(id TEXT PRIMARY KEY,username TEXT UNIQUE COLLATE NOCASE,name TEXT,password TEXT,theme TEXT DEFAULT 'classic');
        CREATE TABLE records(id TEXT PRIMARY KEY,owner TEXT REFERENCES users(id),scope TEXT NOT NULL,kind TEXT NOT NULL,title TEXT NOT NULL,note TEXT NOT NULL,day TEXT,status TEXT NOT NULL,value REAL,created TEXT,updated TEXT,version INTEGER NOT NULL DEFAULT 1);
        INSERT INTO users VALUES('u1','alice','Alice','old-hash','pink');
        INSERT INTO records VALUES('r1','u1','personal','tasks','Legacy','Note','2026-12-09','done',NULL,'2026-12-09T12:00:00+00:00','2026-12-09T12:00:00+00:00',7);
        CREATE TABLE awards(record_id TEXT REFERENCES records(id) ON DELETE CASCADE,owner TEXT REFERENCES users(id),PRIMARY KEY(record_id,owner)); INSERT INTO awards VALUES('r1','u1');""")
    monkeypatch.setattr(diary,'DB',path); diary.init(); diary.init()
    backups=list((tmp_path/'backups').glob('pre-v02-*.sqlite3')); assert len(backups)==1
    with sqlite3.connect(backups[0]) as c:
        assert 'priority' not in {r[1] for r in c.execute('PRAGMA table_info(records)')}
        assert c.execute('SELECT title FROM records').fetchone()[0]=='Legacy'
    with diary.db() as c:
        row=dict(c.execute('SELECT * FROM records').fetchone())
        assert row['id']=='r1' and row['version']==7 and row['priority']=='normal' and row['stage']=='done'
        assert row['note']=='Note' and c.execute('SELECT count(*) FROM awards').fetchone()[0]==1
        assert c.execute('SELECT password,theme FROM users').fetchone()[0]=='old-hash'
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
