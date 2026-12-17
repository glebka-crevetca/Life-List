"""Life List v0.8.1: account-scoped inbox and opt-in Web Push."""
import base64, json, logging, os, re, threading, time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import Request, HTTPException
from pydantic import BaseModel, Field
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import app as core
from app import app, db, user, uid, now, digest

CATEGORIES = ('shared','events','deadlines','payments','pet')
ROUTES = {'home','tasks','habits','journal','goals','focus','study','blog','finances','wellbeing','books','wishlist','pet','shared','notes','recipes','media','collections','memories','dates','settings'}
DEFAULTS = dict(shared=True,events=True,deadlines=True,payments=True,pet=False,timezone='Europe/Moscow',reminder_time='09:00',quiet_start='22:00',quiet_end='08:00',private=True)
DEMO = bool(os.getenv('DEMO_PASSWORD'))
PUSH_ENABLED = not DEMO or os.getenv('ENABLE_DEMO_PUSH','false').lower()=='true'

def migrate(c):
    for sql in (
        'CREATE TABLE IF NOT EXISTS n81_prefs(owner TEXT PRIMARY KEY REFERENCES users(id), data TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS n81_inbox(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), event TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, route TEXT NOT NULL, created REAL NOT NULL, read INTEGER NOT NULL DEFAULT 0, UNIQUE(owner,event))',
        'CREATE INDEX IF NOT EXISTS n81_inbox_owner ON n81_inbox(owner,created DESC)',
        'CREATE TABLE IF NOT EXISTS n81_devices(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), session TEXT NOT NULL, endpoint TEXT NOT NULL UNIQUE, keys TEXT NOT NULL, label TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL DEFAULT \'Готово\')',
        'CREATE TABLE IF NOT EXISTS n81_outbox(notice TEXT NOT NULL REFERENCES n81_inbox(id) ON DELETE CASCADE, device TEXT NOT NULL REFERENCES n81_devices(id) ON DELETE CASCADE, next REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(notice,device))',
        'CREATE TABLE IF NOT EXISTS n81_key(id INTEGER PRIMARY KEY CHECK(id=1), private TEXT NOT NULL, public TEXT NOT NULL, contact TEXT)',
    ): c.execute(sql)
    if 'contact' not in {r[1] for r in c.execute('PRAGMA table_info(n81_key)')}:c.execute('ALTER TABLE n81_key ADD COLUMN contact TEXT')
    c.execute('PRAGMA user_version=9')

class Prefs(BaseModel):
    shared:bool=True; events:bool=True; deadlines:bool=True; payments:bool=True; pet:bool=False
    timezone:str=Field(default='Europe/Moscow',max_length=100)
    reminder_time:str='09:00'; quiet_start:str='22:00'; quiet_end:str='08:00'; private:bool=True

def prefs(c,owner):
    r=c.execute('SELECT data FROM n81_prefs WHERE owner=?',(owner,)).fetchone()
    return {**DEFAULTS,**(json.loads(r[0]) if r else {})}

def b64(b):return base64.urlsafe_b64encode(b).rstrip(b'=').decode()
def unb64(s):return base64.b64decode(s+'='*(-len(s)%4),altchars=b'-_',validate=True)

def keys(c):
    r=c.execute('SELECT * FROM n81_key WHERE id=1').fetchone()
    if not r:
        k=ec.generate_private_key(ec.SECP256R1())
        priv=b64(k.private_numbers().private_value.to_bytes(32,'big'))
        pub=b64(k.public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint))
        c.execute('INSERT OR IGNORE INTO n81_key(id,private,public) VALUES(1,?,?)',(priv,pub))
        r=c.execute('SELECT * FROM n81_key WHERE id=1').fetchone()
    return dict(r)

def session(req):return digest(req.cookies.get('diary_session',''))

def queue_notice(c,owner,event,category,title,body,route,when=None,target=None):
    p=prefs(c,owner)
    if category in CATEGORIES and not p[category]:return False
    t=time.time() if when is None else when
    id=uid()
    if not c.execute('INSERT OR IGNORE INTO n81_inbox(id,owner,event,category,title,body,route,created) VALUES(?,?,?,?,?,?,?,?)',(id,owner,event,category,title[:200],body[:400],route if route in ROUTES else 'home',t)).rowcount:return False
    if PUSH_ENABLED:
        c.execute('''INSERT INTO n81_outbox(notice,device,next) SELECT ?,d.id,? FROM n81_devices d JOIN sessions s ON d.session=s.token AND s.user_id=d.owner WHERE d.owner=? AND s.expires>? AND (? IS NULL OR d.id=?)''',(id,t,owner,t,target,target))
    return True

def shared_created(c,u,event,title,route='shared'):
    actor=c.execute('SELECT name FROM users WHERE id=?',(u['id'],)).fetchone()
    if not actor:return
    for r in c.execute('SELECT id FROM users WHERE id!=?',(u['id'],)).fetchall():
        queue_notice(c,r[0],'shared:'+event,'shared','Новая совместная запись',actor[0]+': '+title,route)

def scan(c,ts=None):
    """Build due notices once per occurrence, respecting each user's local clock."""
    ts=time.time() if ts is None else ts
    owners=c.execute('SELECT id FROM users').fetchall()
    # Only advance the existing model when a pet reminder is enabled. No new game mechanics.
    ps=None
    if any(prefs(c,o[0])['pet'] for o in owners):
        ps=core.v5.advance(c,ts)
    for r in owners:
        o=r[0];p=prefs(c,o)
        local=datetime.fromtimestamp(ts,ZoneInfo(p['timezone']))
        day=local.date().isoformat();clock=local.strftime('%H:%M')
        params=(o,day)
        if p['events']:
            for x in c.execute("SELECT id,title,start,day FROM records WHERE deleted_at IS NULL AND status='open' AND kind IN ('events','tasks') AND (owner=? OR scope='shared') AND day IN (?,?) AND (kind='events' OR start!='')",(o,day,(local.date()+timedelta(days=1)).isoformat())):
                if x['start']:
                    start=datetime.fromisoformat(x['day']+'T'+x['start']).replace(tzinfo=local.tzinfo)
                    if not start-timedelta(minutes=30)<=local<=start+timedelta(minutes=15):continue
                elif x['day']!=day or clock<p['reminder_time']:continue
                queue_notice(c,o,'event:'+x['id']+':'+x['day']+':'+x['start'],'events','Событие / расписание',x['title']+(' · '+x['start'] if x['start'] else ''),'tasks',ts)
            if clock>=p['reminder_time']:
                for x in c.execute("SELECT id,title,data FROM v8_objects WHERE kind='date' AND (owner=? OR scope='shared')",(o,)):
                    if json.loads(x['data']).get('day')==day:queue_notice(c,o,'date:'+x['id']+':'+day,'events','Важная дата',x['title'],'dates',ts)
        if clock>=p['reminder_time']:
            if p['deadlines']:
                for x in c.execute("SELECT id,kind,title FROM records WHERE deleted_at IS NULL AND status='open' AND kind IN ('tasks','goals') AND (owner=? OR scope='shared') AND deadline=?",params):
                    queue_notice(c,o,'deadline:'+x['id']+':'+day,'deadlines','Сегодня дедлайн',x['title'],'goals' if x['kind']=='goals' else 'tasks',ts)
            if p['payments']:
                for x in c.execute("SELECT id,name FROM finance_recurring WHERE (owner=? OR scope='shared') AND day=?",params):
                    queue_notice(c,o,'payment:'+x['id']+':'+day,'payments','Напоминание о платеже',x['name'],'finances',ts)
            if p['pet'] and ps:
                s,pet=ps
                if not s['rest'] and not pet['sleeping']:
                    labels={'satiety':'сытость','mood':'настроение','clean':'чистота','energy':'энергия'}
                    low=[labels[k] for k,v in s['stats'].items() if k in labels and v<=35]
                    if low:queue_notice(c,o,'pet:'+day,'pet','Время для питомца','Можно заглянуть в комнату котика. Требуют внимания: '+', '.join(low)+'.','pet',ts)
    c.execute('DELETE FROM n81_outbox WHERE notice IN (SELECT id FROM n81_inbox WHERE created<?)',(ts-86400,))
    c.execute('DELETE FROM n81_devices WHERE NOT EXISTS (SELECT 1 FROM sessions s WHERE s.token=n81_devices.session AND s.user_id=n81_devices.owner AND s.expires>?)',(ts,))

def permitted_endpoint(s):
    try:
        p=urlsplit(s);host=p.hostname or ''
        allowed=host in {'fcm.googleapis.com','android.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com'} or any(host.endswith(x) for x in ('.push.services.mozilla.com','.push.apple.com','.notify.windows.com','.wns.windows.com'))
        return p.scheme=='https' and allowed and p.port in (None,443) and not p.username and not p.password and not p.fragment and bool(p.path) and not any(ord(ch)<33 for ch in s)
    except ValueError:return False

class Subscription(BaseModel):
    endpoint:str=Field(max_length=2048); keys:dict[str,str]; label:str=Field(default='Устройство',max_length=80)
class DeviceRef(BaseModel):
    endpoint:str=Field(max_length=2048)

@app.get('/api/v81/notifications')
def state(req:Request):
    u=user(req);o=u['id']
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        return {'prefs':prefs(c,o),'notices':[dict(r) for r in c.execute('SELECT id,category,title,body,route,created,read FROM n81_inbox WHERE owner=? ORDER BY created DESC LIMIT 100',(o,))],
                'unread':c.execute('SELECT count(*) FROM n81_inbox WHERE owner=? AND read=0',(o,)).fetchone()[0],
                'devices':[dict(r) for r in c.execute('SELECT id,label,status,created,session=? AS current FROM n81_devices WHERE owner=?',(session(req),o))],
                'publicKey':keys(c)['public'] if PUSH_ENABLED else None,'pushAvailable':PUSH_ENABLED}

@app.put('/api/v81/notifications/prefs')
def save_prefs(p:Prefs,req:Request):
    u=user(req)
    try:ZoneInfo(p.timezone)
    except (ValueError,ZoneInfoNotFoundError):raise HTTPException(422,'Неизвестный часовой пояс')
    for t in (p.reminder_time,p.quiet_start,p.quiet_end):
        if not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',t):raise HTTPException(422,'Проверьте время')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO n81_prefs VALUES(?,?)',(u['id'],p.model_dump_json()))
    return {'ok':True}

@app.post('/api/v81/notifications/read')
def read(req:Request):
    u=user(req)
    with db() as c:c.execute('UPDATE n81_inbox SET read=1 WHERE owner=?',(u['id'],))
    return {'ok':True}

@app.post('/api/v81/notifications/device')
def subscribe(p:Subscription,req:Request):
    u=user(req)
    if not PUSH_ENABLED:raise HTTPException(403,'Web Push отключён в публичной демонстрации')
    if not permitted_endpoint(p.endpoint):raise HTTPException(422,'Служба уведомлений браузера не поддерживается')
    try:
        if len(p.keys['p256dh'])>100 or len(p.keys['auth'])>32:raise ValueError()
        public=unb64(p.keys['p256dh']);auth=unb64(p.keys['auth'])
        if len(public)!=65 or len(auth)!=16:raise ValueError()
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),public)
    except (KeyError,ValueError,TypeError):raise HTTPException(422,'Некорректная подписка браузера')
    contact=os.getenv('VAPID_SUBJECT','').strip()
    if not contact and req.url.scheme=='https':contact='https://'+req.url.netloc
    if not (re.fullmatch(r'mailto:[^@\s]+@[^@\s]+\.[^@\s]+',contact) or re.fullmatch(r'https://[^/\s]+(?:/[^\s]*)?',contact)):
        raise HTTPException(422,'В локальной установке задайте действительный VAPID_SUBJECT (mailto:ваш email или HTTPS-адрес) в .env и перезапустите сервер.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        keys(c);c.execute('UPDATE n81_key SET contact=? WHERE id=1',(contact,))
        old=c.execute('SELECT * FROM n81_devices WHERE endpoint=?',(p.endpoint,)).fetchone()
        if old and old['owner']!=u['id']:
            # Never silently give an endpoint of another account a different owner.
            raise HTTPException(409,'Это устройство уже подключено к другому аккаунту. Отключите подписку браузера и подключите заново.')
        if old:
            c.execute('UPDATE n81_devices SET session=?,keys=?,label=?,status=? WHERE id=?',(session(req),json.dumps({'p256dh':p.keys['p256dh'],'auth':p.keys['auth']}),p.label,'Готово',old['id']))
        else:
            if c.execute('SELECT count(*) FROM n81_devices WHERE owner=?',(u['id'],)).fetchone()[0]>=12:raise HTTPException(422,'Достигнут лимит 12 устройств')
            c.execute('INSERT INTO n81_devices(id,owner,session,endpoint,keys,label,created) VALUES(?,?,?,?,?,?,?)',(uid(),u['id'],session(req),p.endpoint,json.dumps({'p256dh':p.keys['p256dh'],'auth':p.keys['auth']}),p.label,time.time()))
    return {'ok':True}

@app.delete('/api/v81/notifications/device/{id}')
def unsubscribe(id:str,req:Request):
    u=user(req)
    with db() as c:
        c.execute('DELETE FROM n81_devices WHERE id=? AND owner=?',(id,u['id']))
    return {'ok':True}

@app.post('/api/v81/notifications/test')
def test_device(p:DeviceRef,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        d=c.execute('SELECT id FROM n81_devices WHERE owner=? AND endpoint=? AND session=?',(u['id'],p.endpoint,session(req))).fetchone()
        if not d:raise HTTPException(404,'Сначала подключите это устройство')
        if c.execute("SELECT 1 FROM n81_inbox WHERE owner=? AND category='test' AND created>?",(u['id'],time.time()-20)).fetchone():raise HTTPException(429,'Тест можно отправлять раз в 20 секунд')
        queue_notice(c,u['id'],'test:'+uid(),'test','Life List','Тестовое уведомление. Подключение работает.','settings',target=d[0])
    return {'ok':True}

def quiet(p,ts):
    clock=datetime.fromtimestamp(ts,ZoneInfo(p['timezone'])).strftime('%H:%M')
    a,b=p['quiet_start'],p['quiet_end']
    return a!=b and (a<=clock<b if a<b else clock>=a or clock<b)

def deliver_once(ts=None,sender=None):
    """Claim one queued delivery, then send outside the SQLite transaction."""
    ts=time.time() if ts is None else ts
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        rows=c.execute('''SELECT q.notice,q.device,q.attempts,n.owner,n.category,n.title,n.body,n.route,n.created,d.endpoint,d.keys
            FROM n81_outbox q JOIN n81_inbox n ON n.id=q.notice JOIN n81_devices d ON d.id=q.device
            JOIN sessions s ON s.token=d.session AND s.user_id=d.owner WHERE q.next<=? AND s.expires>? ORDER BY q.next LIMIT 50''',(ts,ts)).fetchall()
        row=None
        for r in rows:
            p=prefs(c,r['owner'])
            if r['created']<ts-86400 or (r['category'] in CATEGORIES and not p[r['category']]):
                c.execute('DELETE FROM n81_outbox WHERE notice=? AND device=?',(r['notice'],r['device']));continue
            if r['category']!='test' and quiet(p,ts):
                c.execute('UPDATE n81_outbox SET next=? WHERE notice=? AND device=?',(ts+60,r['notice'],r['device']));continue
            row=dict(r);break
        if not row:return False
        c.execute('UPDATE n81_outbox SET next=?,attempts=attempts+1 WHERE notice=? AND device=?',(ts+90,row['notice'],row['device']))
        keyrow=keys(c);key=keyrow['private'];row['contact']=os.getenv('VAPID_SUBJECT','').strip() or keyrow['contact']
    p= prefs_snapshot(row['owner'])
    payload={'title':'Life List' if p['private'] and row['category']!='test' else row['title'],
             'body':'Новое уведомление. Откройте Life List.' if p['private'] and row['category']!='test' else row['body'],
             'route':row['route'],'tag':row['notice']}
    status='Отправлено в службу браузера';code=201
    try:
        if not permitted_endpoint(row['endpoint']):code=410
        else:code=(sender or send_push)(row,key,payload)
    except Exception:
        code=0
    with db() as c:
        ident=(row['notice'],row['device'])
        if code in (404,410):
            c.execute('DELETE FROM n81_devices WHERE id=?',(row['device'],))
        elif 200<=code<300:
            c.execute('DELETE FROM n81_outbox WHERE notice=? AND device=?',ident)
            c.execute('UPDATE n81_devices SET status=? WHERE id=?',(status,row['device']))
        elif code in (400,401,403) or row['attempts']>=4:
            c.execute('DELETE FROM n81_outbox WHERE notice=? AND device=?',ident)
            c.execute('UPDATE n81_devices SET status=? WHERE id=?',('Не удалось отправить ('+str(code or 'сеть')+'). Переподключите устройство.',row['device']))
        else:
            c.execute('UPDATE n81_outbox SET next=? WHERE notice=? AND device=?',(ts+min(3600,60*2**row['attempts']),*ident))
            c.execute('UPDATE n81_devices SET status=? WHERE id=?',('Ожидает повтора',row['device']))
    return True

def prefs_snapshot(owner):
    with db() as c:return prefs(c,owner)

def send_push(row,key,payload):
    import requests
    from pywebpush import webpush,WebPushException
    class NoRedirect(requests.Session):
        def post(self,url,**kw):
            return super().post(url,allow_redirects=False,**kw)
    with NoRedirect() as s:
        try:
            response=webpush(subscription_info={'endpoint':row['endpoint'],'keys':json.loads(row['keys'])},data=json.dumps(payload,ensure_ascii=False),vapid_private_key=key,vapid_claims={'sub':row['contact']},ttl=3600,timeout=10,requests_session=s)
            return response.status_code
        except WebPushException as exc:return exc.response.status_code if exc.response is not None else 0

_stop=threading.Event()
_thread=None
def loop():
    next_scan=0
    while not _stop.is_set():
        try:
            t=time.time()
            if t>=next_scan:
                with db() as c:
                    c.execute('BEGIN IMMEDIATE');scan(c,t)
                next_scan=t+30
            if PUSH_ENABLED:
                for _ in range(12):
                    if _stop.is_set() or not deliver_once():break
        except Exception:
            logging.warning('Life List notification worker error; retrying')
        _stop.wait(5)

@app.on_event('startup')
def start():
    global _thread
    if _thread and _thread.is_alive():return
    _stop.clear();_thread=threading.Thread(target=loop,name='lifelist-notifications',daemon=True);_thread.start()

@app.on_event('shutdown')
def stop():
    _stop.set()
    if _thread:_thread.join(timeout=12)
