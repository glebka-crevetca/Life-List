from test_app import clients,add,records
from datetime import date
import app as diary

def test_coins_and_shared_pet(clients):
    a,b=clients
    id=add(a,status='done');r=next(r for r in records(a) if r['id']==id)
    for s in ('open','done'):
        r=next(r for r in records(a) if r['id']==id);assert a.put('/api/records/'+id,json={**r,'status':s}).status_code==200
    assert a.get('/api/v3/pet').json()['coins']==52
    assert a.post('/api/v3/pet/deposit',json={'amount':2}).status_code==200
    assert b.get('/api/v3/pet').json()['shared_coins']==2
    assert b.post('/api/v3/pet/buy',json={'item':'cookie','shared':True}).status_code==200
    assert a.get('/api/v3/pet').json()['inventory']['cookie']==1
    assert a.post('/api/v3/pet/action',json={'action':'treat','item':'cookie'}).status_code==200
    assert b.post('/api/v3/pet/action',json={'action':'treat','item':'cookie'}).status_code==409
    assert a.patch('/api/v3/pet',json={'skin':'calico','room':'pink'}).status_code==200
    assert b.get('/api/v3/pet').json()['skin']=='calico'
    assert a.patch('/api/v3/pet',json={'wear':'crown'}).status_code==422
    assert len(a.get('/api/v3/pet').json()['catalog'])==91
    assert a.post('/api/v3/pet/album').status_code==200
    assert len(b.get('/api/v3/pet').json()['album'])==1

def test_habit_and_daily_rewards(clients):
    a,b=clients;d=date.today().isoformat();h=add(a,'habits')
    for s in ('done','none','minimum'):
        assert a.put('/api/habits/'+h+'/mark',json={'day':d,'state':s}).status_code==200
    for _ in range(2):assert a.put('/api/daily/'+d,json={'evening':'done'}).status_code==200
    assert a.get('/api/v3/pet').json()['coins']==54
    for _ in range(5):add(a,'focus',status='done',value=25)
    assert a.get('/api/v3/pet').json()['coins']==60

def fin(c,kind,scope='personal',**kw):
    r=c.post('/api/v3/finance/'+scope+'/'+kind,json=kw);assert r.status_code==200,r.text;return r.json()['id']
def test_finance_math_privacy_and_trash(clients):
    a,b=clients;d=date.today().isoformat();x=fin(a,'accounts',name='Card',opening=100000);y=fin(a,'accounts',name='Cash');cat=fin(a,'categories',name='Food',type='expense')
    income=fin(a,'transactions',type='income',amount=50000,account=x,day=d)
    expense=fin(a,'transactions',type='expense',amount=12501,account=x,category=cat,day=d)
    transfer=fin(a,'transactions',type='transfer',amount=20000,account=x,dest=y,day=d)
    dat=a.get('/api/v3/finance/personal').json();assert sum(t['balance'] for t in dat['accounts'])==137499
    assert {t['id']:t['balance'] for t in dat['accounts']}=={x:117499,y:20000}
    assert b.get('/api/v3/finance/personal').json()['accounts']==[]
    assert b.post('/api/v3/finance/personal/transactions',json=dict(type='income',amount=10,account=x,day=d)).status_code==404
    assert b.delete('/api/v3/finance/personal/transactions/'+expense).status_code==404
    assert a.delete('/api/v3/finance/personal/transactions/'+expense).status_code==200
    assert sum(t['balance'] for t in a.get('/api/v3/finance/personal').json()['accounts'])==150000
    assert a.post('/api/v3/finance/personal/transactions/'+expense+'/restore').status_code==200
    goal=fin(a,'goals',name='Trip',target=200000)
    assert a.post('/api/v3/finance/personal/goals/'+goal+'/log',json={'amount':10000,'day':d}).status_code==200
    assert sum(t['balance'] for t in a.get('/api/v3/finance/personal').json()['accounts'])==137499
    assert a.get('/api/v3/finance/personal/csv').status_code==200
    assert a.get('/api/export').json()['finance']['personal']['accounts']

def test_shared_finance_and_recurring(clients):
    a,b=clients;d=date.today().isoformat();x=fin(a,'accounts','shared',name='Common');cat=fin(b,'categories','shared',name='Home',type='expense');z=fin(b,'recurring','shared',name='Sub',amount=1234,day=d,account=x,category=cat,subscription=True)
    assert a.post('/api/v3/finance/shared/recurring/'+z+'/confirm').status_code==200
    assert b.post('/api/v3/finance/shared/recurring/'+z+'/confirm').status_code==422
    assert b.get('/api/v3/finance/shared').json()['accounts'][0]['balance']==-1234
    assert b.get('/api/v3/finance/personal').json()['transactions']==[]
    assert a.post('/api/v3/finance/personal/transactions',json=dict(type='expense',amount=10,account=x,day=d)).status_code==404

def test_migrate_v02_balances_and_finance(tmp_path,monkeypatch):
    import sqlite3, subprocess, os
    from pathlib import Path
    old=Path(__file__).resolve().parents[2]/'MyLifeDiary_v0.2'
    if not (old/'app.py').exists():
        import pytest;pytest.skip('Для проверки оригинальной версии положите папку v0.2 рядом')
    path=tmp_path/'old.sqlite3'
    code="""import app
app.add_user('alice','Alice','password-one-123')
with app.db() as c:
 u=c.execute('SELECT id FROM users').fetchone()[0]
 for i in range(4):
  p=app.Record(kind='tasks',title='Task',status='done'); id=app.uid(); app.insert_record(c,p,{'id':u},id); app.award(c,p,{'id':u},id)
 c.execute('INSERT INTO purchases VALUES(?,?,?,?)',('bow',u,3,app.now()))
 c.execute('INSERT INTO pet_actions VALUES(?,?,?,?,?)',(app.uid(),u,'2026-12-09','feed',app.now()))
 for value in [12.34,-2.50]: app.insert_record(c,app.Record(kind='finances',title='Legacy money',value=value,day='2026-12-09'),{'id':u},app.uid())
"""
    subprocess.run([__import__('sys').executable,'-c',code],cwd=old,env={**os.environ,'DIARY_DB':str(path)},check=True)
    monkeypatch.setattr(diary,'DB',path);diary.init();diary.init()
    with diary.db() as c:
        o=c.execute('SELECT id FROM users').fetchone()[0];assert diary.v3.balance(c,o)==51
        assert c.execute('SELECT qty FROM pet_inventory WHERE item=\'bow\'').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM pet_actions').fetchone()[0]==1
        data=diary.v3.finance_data(c,'personal',o);assert data['accounts'][0]['balance']==984
        assert len(data['transactions'])==2 and c.execute('PRAGMA user_version').fetchone()[0]==5
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert len(list((tmp_path/'backups').glob('pre-v03-*.sqlite3')))==1
