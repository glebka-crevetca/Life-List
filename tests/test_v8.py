from test_app import clients,add,records
import app as diary
import base64

def test_dependencies_bulk_and_privacy(clients):
    a,b=clients;x=add(a);y=add(a);s=add(a,'tasks','shared')
    assert a.put('/api/v8/task/'+x,json={'depends':[y],'weight':3}).status_code==200
    assert a.put('/api/v8/task/'+y,json={'depends':[x]}).status_code==422
    assert b.put('/api/v8/task/'+x,json={}).status_code==404
    assert a.put('/api/v8/task/'+s,json={'depends':[y]}).status_code==422
    r=next(r for r in records(a) if r['id']==x)
    assert a.put('/api/records/'+x,json={**r,'status':'done'}).status_code==409
    assert a.post('/api/v8/bulk',json={'rows':[{'id':y,'version':1},{'id':x,'version':1}],'status':'done'}).status_code==200
    assert a.post('/api/v8/bulk',json={'rows':[{'id':x,'version':1}],'day':'2026-12-20'}).status_code==409
    assert x not in b.get('/api/v8/state').json()['tasks']

def test_collections_and_polls(clients):
    a,b=clients
    p=a.post('/api/v8/objects',json={'kind':'collection','title':'Private','data':{'fields':[]}}).json()['id']
    assert b.post('/api/v8/objects',json={'kind':'entry','title':'No','data':{'collection':p}}).status_code==404
    q=a.post('/api/v8/objects',json={'kind':'poll','scope':'shared','title':'Poll','data':{'options':['A','B']}}).json()['id']
    for c in (a,b):assert c.post('/api/v8/vote/'+q,json={'choice':'A'}).status_code==200
    assert len(a.get('/api/v8/state').json()['votes'])==2
    assert b.post('/api/v8/vote/'+q,json={'choice':'B'}).status_code==200
    assert len(a.get('/api/v8/state').json()['votes'])==2
    assert all(o['id']!=p for o in b.get('/api/v8/state').json()['objects'])

def test_files_and_rules(clients):
    a,b=clients;r=add(a,'study');f=a.post('/api/v8/files/'+r,json={'name':'text.txt','data':base64.b64encode(b'hello').decode()});assert f.status_code==200
    path='/api/v8/file/'+f.json()['id'];assert a.get(path).content==b'hello';assert b.get(path).status_code==404
    assert a.post('/api/v8/files/'+r,json={'name':'bad.html','data':'aGVsbG8='}).status_code==422
    assert a.post('/api/v8/objects',json={'kind':'rule','title':'Rule','data':{'source':'study','action':'task','enabled':True}}).status_code==200
    assert a.post('/api/v8/automate').json()['created']==1
    assert a.post('/api/v8/automate').json()['created']==0
    assert not records(b)

def test_prefs_backup_and_pet(clients,tmp_path):
    a,b=clients
    assert a.put('/api/v8/prefs',json={'mobileNav':['home','tasks'],'offline':True}).status_code==200
    assert a.get('/api/v8/state').json()['prefs']['offline']
    assert b.get('/api/v8/state').json()['prefs']=={}
    assert a.patch('/api/v3/pet',json={'room':'garden'}).status_code==200
    from backup_tool import copy
    dest=tmp_path/'backup.sqlite3';copy(diary.DB,dest);copy(dest,tmp_path/'restore.sqlite3',True)
    import sqlite3
    with sqlite3.connect(tmp_path/'restore.sqlite3') as c:
        assert c.execute('SELECT count(*) FROM users').fetchone()[0]==2
        assert c.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
        assert c.execute('PRAGMA user_version').fetchone()[0]==9
