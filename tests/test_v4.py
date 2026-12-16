from test_app import clients,add,records
from datetime import date
import app as diary
import base64

def test_dev_grant_and_ledger(clients):
    a,b=clients;u=a.get('/api/me').json()['id'];v=b.get('/api/me').json()['id']
    assert a.get('/api/v4/admin').status_code==403
    with diary.db() as c:c.execute('INSERT INTO v4_developer VALUES(?)',(u,))
    assert b.post('/api/v4/admin',json={'target':v,'mode':'add','amount':100}).status_code==403
    assert a.post('/api/v4/admin',json={'target':v,'mode':'add','amount':100}).json()['coins']==150
    assert a.post('/api/v4/admin',json={'target':v,'mode':'remove','amount':151}).status_code==422
    assert a.post('/api/v4/admin',json={'target':v,'mode':'set','amount':20}).json()['coins']==20
    assert b.get('/api/v3/pet').json()['coins']==20
    assert len(a.get('/api/v4/admin').json()['history'])==2
    assert a.post('/api/v4/backups').status_code==200
    assert b.get('/api/v4/backups').status_code==403

def test_default_finance_and_favorites(clients):
    a,b=clients
    for scope in ('personal','shared'):
        data=a.get('/api/v3/finance/'+scope).json();assert len(data['categories'])==28
        assert len(a.get('/api/v3/finance/'+scope).json()['categories'])==28
    x=a.get('/api/v3/finance/personal').json()['categories'][0]['id']
    assert b.post('/api/v4/finance/personal/favorite/'+x).status_code==404
    assert a.post('/api/v4/finance/personal/favorite/'+x).status_code==200
    assert x in a.get('/api/v4/finance/personal').json()['favorites']
    assert x not in b.get('/api/v4/finance/personal').json()['favorites']
    assert len(b.get('/api/v3/finance/shared').json()['categories'])==28

def test_shared_wish_comments_and_habit(clients):
    a,b=clients;d=date.today().isoformat();h=add(a,'habits','shared');w=add(a,'wishlist','shared');p=add(a,'journal');t=add(a,'tasks','shared')
    assert b.put('/api/v4/meta/'+p,json={'tags':'secret'}).status_code==404
    assert b.put('/api/v4/meta/'+w,json={'emoji':'🎁'}).status_code==200
    assert b.post('/api/v4/comment/'+t,json={'body':'hello'}).status_code==200
    assert a.post('/api/v4/comment/'+p,json={'body':'no'}).status_code==422
    for c in (a,b):assert c.put('/api/v4/habit/'+h,json={'day':d,'state':'done','amount':2}).status_code==200
    assert len(a.get('/api/v4/state').json()['marks'])==2
    assert len(a.get('/api/v4/state').json()['comments'])==1
    assert a.post('/api/v3/finance/shared/goals',json={'name':'Wish','target':10000,'wishlist':w}).status_code==200
    assert b.post('/api/v3/finance/personal/goals',json={'name':'Wish','target':10000,'wishlist':w}).status_code==422

def test_journal_drafts_and_private_images(clients):
    a,b=clients;j=add(a,'journal');p={'title':'draft','note':'secret'}
    assert a.put('/api/v4/draft/journal-new',json=p).status_code==200
    assert a.get('/api/v4/draft/journal-new').json()==p
    assert b.get('/api/v4/draft/journal-new').json()=={}
    png=base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'test').decode()
    assert a.post('/api/v4/image/'+j,json={'data':png,'mime':'image/png'}).status_code==200
    i=a.get('/api/v4/state').json()['images'][0]['id'];assert a.get('/api/v4/image/'+i).status_code==200
    assert b.get('/api/v4/image/'+i).status_code==404
    assert b.get('/api/v4/state').json()['images']==[]
    assert a.post('/api/v4/image/'+j,json={'data':png,'mime':'image/svg+xml'}).status_code==422

def test_wellbeing_and_catalog(clients):
    a,b=clients;d=date.today().isoformat();assert a.put('/api/v4/wellbeing/'+d,json={'bed':'23:00','wake':'07:00','quality':4}).status_code==200
    assert b.get('/api/v4/state').json()['wellbeing']==[]
    assert a.get('/api/v4/state').json()['wellbeing'][0]['bed']=='23:00'
    catalog=a.get('/api/v3/pet').json()['catalog'];assert len({x['icon'] for x in catalog})==91
    assert all((diary.ROOT/'static'/'items'/(x['id']+'.svg')).is_file() for x in catalog)
    assert {x['id']:x['name'] for x in catalog}['snack']=='Влажный корм'
    assert a.post('/api/v3/pet/action',json={'action':'sleep'}).status_code==200
    assert b.get('/api/v3/pet').json()['sleeping']==1
