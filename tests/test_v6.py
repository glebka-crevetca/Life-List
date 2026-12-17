from test_app import clients, add
import app as diary

def test_metadata_privacy_and_links(clients):
    a,b=clients
    n=add(a,'notes'); s=add(a,'recipes','shared'); t=add(a,'tasks')
    assert a.put('/api/v6/meta/'+n,json={'group':'Учёба'}).status_code==200
    assert b.put('/api/v6/meta/'+n,json={'group':'no'}).status_code==404
    assert a.put('/api/v6/meta/'+s,json={'related':n}).status_code==422
    assert a.put('/api/v6/meta/'+t,json={'related':n}).status_code==200
    assert b.put('/api/v6/meta/'+s,json={'ingredients':'Рис'}).status_code==200
    assert n not in b.get('/api/v6/state').json()['meta']
    assert a.get('/api/v6/state').json()['meta'][s]['ingredients']=='Рис'

def test_review_and_widgets(clients):
    a,b=clients; i=add(a,'flashcards')
    assert a.put('/api/v6/meta/'+i,json={'answer':'Ответ'}).status_code==200
    assert b.post('/api/v6/review/'+i,json={'grade':3,'day':'2026-12-16'}).status_code==404
    assert a.post('/api/v6/review/'+i,json={'grade':3,'day':'2026-12-16'}).json()['due']=='2026-12-20'
    assert a.post('/api/v6/review/'+i,json={'grade':2,'day':'2026-12-20'}).json()['interval']==8
    assert a.put('/api/v6/preferences',json={'hidden':['pet']}).status_code==200
    diary.init()
    assert a.get('/api/v6/state').json()['hidden']==['pet']
    assert b.get('/api/v6/state').json()['hidden']==[]
    with diary.db() as c:assert c.execute('PRAGMA user_version').fetchone()[0]==9
