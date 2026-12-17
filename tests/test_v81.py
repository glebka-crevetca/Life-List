from test_app import clients,add,records
import app as diary
import v81
import json,time,sqlite3
from datetime import datetime,timezone
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat

def state(c):return c.get('/api/v81/notifications').json()
def sub(c,suffix='test'):
    k=ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
    p={'endpoint':'https://fcm.googleapis.com/fcm/send/'+suffix,'keys':{'p256dh':v81.b64(k),'auth':v81.b64(b'a'*16)},'label':suffix}
    assert c.post('/api/v81/notifications/device',json=p).status_code==200
    return p

def test_recipient_only_and_no_private_data(clients):
    a,b=clients
    add(a,'notes',title='SECRET')
    add(a,'tasks','shared',title='Common task')
    assert not state(a)['notices']
    assert len(state(b)['notices'])==1 and 'Common task' in state(b)['notices'][0]['body']
    r=a.post('/api/v8/objects',json={'kind':'memory','scope':'shared','title':'Memory','data':{}})
    assert r.status_code==200
    assert len(state(b)['notices'])==2
    assert 'SECRET' not in str(state(b))
    assert b.post('/api/v81/notifications/read').status_code==200
    assert state(b)['unread']==0
    pref=state(b)['prefs'];pref['shared']=False
    assert b.put('/api/v81/notifications/prefs',json=pref).status_code==200
    add(a,'habits','shared',title='New')
    assert len(state(b)['notices'])==2

def test_device_queue_privacy_logout_and_retry(clients,monkeypatch):
    monkeypatch.setenv('VAPID_SUBJECT','mailto:admin@example.com')
    a,b=clients
    x=sub(a,'alice1');y=sub(b,'bob1');z=sub(b,'bob2')
    b.put('/api/v81/notifications/prefs',json={**state(b)['prefs'],'quiet_start':'00:00','quiet_end':'00:00'})
    assert a.post('/api/v81/notifications/device',json=y).status_code==409
    assert a.post('/api/v81/notifications/device',json={**x,'endpoint':'https://127.0.0.1/private'}).status_code==422
    add(a,'tasks','shared',title='Sensitive title')
    calls=[]
    def sender(row,key,payload):
        calls.append((row['endpoint'],payload));return 201
    while v81.deliver_once(sender=sender):pass
    assert {x[0] for x in calls}=={y['endpoint'],z['endpoint']}
    assert all('Sensitive title' not in str(p) and p['title']=='Life List' for _,p in calls)
    assert b.post('/api/v81/notifications/test',json={'endpoint':y['endpoint']}).status_code==200
    assert v81.deliver_once(sender=lambda *args:410)
    assert len(state(b)['devices'])==1
    assert b.post('/api/logout').status_code==200
    with diary.db() as c:assert c.execute("SELECT count(*) FROM n81_devices").fetchone()[0]==1

def test_reminders_dedup_and_pet_rest(clients):
    a,b=clients
    dt=datetime(2026,12,17,7,0,tzinfo=timezone.utc)
    for c in (a,b):
        p=state(c)['prefs'];p.update(timezone='Europe/Moscow',reminder_time='09:00',pet=True)
        assert c.put('/api/v81/notifications/prefs',json=p).status_code==200
    add(a,'tasks',day='2026-12-17',deadline='2026-12-17',start='10:15',title='Today')
    a.post('/api/v8/objects',json={'kind':'date','title':'Birthday','data':{'day':'2026-12-17'}})
    with diary.db() as c:
        c.execute("UPDATE pet_v5 SET rest=1")
        v81.scan(c,dt.timestamp());v81.scan(c,dt.timestamp())
    assert {x['category'] for x in state(a)['notices']}=={'deadlines','events'}
    assert len(state(a)['notices'])==3
    assert not state(b)['notices']

def test_habit_delete_restore_and_rule_individual(clients):
    a,b=clients;h=add(a,'habits')
    assert a.put('/api/v4/habit/'+h,json={'day':'2026-12-17','state':'done','amount':1}).status_code==200
    assert a.delete('/api/records/'+h).status_code==200
    assert h not in [x['id'] for x in records(a)]
    assert a.post('/api/trash/'+h+'/restore').status_code==200
    assert any(x['record_id']==h for x in a.get('/api/v4/state').json()['marks'])
    add(a,'study');r=a.post('/api/v8/objects',json={'kind':'rule','title':'Test','data':{'source':'study','action':'task','enabled':True}}).json()['id']
    assert b.post('/api/v81/rules/'+r+'/run').status_code==404
    assert a.post('/api/v81/rules/'+r+'/run').json()['created']==1
    assert a.post('/api/v81/rules/'+r+'/run').json()['created']==0

def test_migration_keeps_rows(clients):
    a,b=clients;add(a,'habits');add(a,'tasks',status='done')
    assert a.post('/api/v3/pet/buy',json={'item':'dry'}).status_code==200
    before={}
    with diary.db() as c:
        for tbl in ['users','records','pet','coin_ledger','pet_inventory','pet_v5','v8_objects']:
            before[tbl]=[tuple(r) for r in c.execute('SELECT * FROM '+tbl)]
        c.execute('PRAGMA user_version=8')
    diary.init();diary.init()
    with diary.db() as c:
        for tbl,rows in before.items():assert [tuple(r) for r in c.execute('SELECT * FROM '+tbl)]==rows
        assert c.execute('PRAGMA user_version').fetchone()[0]==9
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert len(list((diary.DB.parent/'backups').glob('pre-v08-*.sqlite3')))==1

def test_real_webpush_encryption_with_mock_network(clients,monkeypatch):
    import requests
    a,b=clients
    monkeypatch.setenv('VAPID_SUBJECT','mailto:admin@example.com')
    sub(b,'transport')
    b.put('/api/v81/notifications/prefs',json={**state(b)['prefs'],'quiet_start':'00:00','quiet_end':'00:00'})
    add(a,'tasks','shared',title='Test encrypted')
    sent=[]
    def post(self,url,**kw):
        sent.append(kw)
        resp=requests.Response();resp.status_code=201;resp._content=b'';return resp
    monkeypatch.setattr(requests.Session,'post',post)
    assert v81.deliver_once()
    assert len(sent)==1
    headers={k.lower():v for k,v in sent[0]['headers'].items()}
    assert headers['content-encoding']=='aes128gcm'
    assert headers['authorization'].lower().startswith('vapid ')
    assert b'Test encrypted' not in sent[0]['data']
    assert sent[0]['allow_redirects'] is False
    assert state(b)['devices'][0]['status']=='Отправлено в службу браузера'
