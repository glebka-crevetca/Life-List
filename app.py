import calendar, os, sqlite3, secrets, hashlib, hmac, json, time, uuid, re
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
DB=Path(os.getenv('DIARY_DB', str(ROOT/'data'/'diary.sqlite3')))
SECURE=os.getenv('SECURE_COOKIE','false').lower()=='true'
THEMES={'classic','dark','lavender','pink'}
KINDS={'media','recipes','flashcards','notes','shopping','events','tasks','goals','habits','journal','study','blog','finances','wellbeing','books','wishlist','focus','daily'}
SHARED={'media','recipes','tasks','goals','wishlist','notes','shopping','events','habits'}
app=FastAPI(title='Life List',docs_url=None,redoc_url=None,openapi_url=None)
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=15000')
    try:
        yield c; c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()

def init():
    # Back up the original database, including committed WAL pages, before changing schema.
    if DB.exists():
        with sqlite3.connect(DB) as old:
            cols={r[1] for r in old.execute('PRAGMA table_info(records)')}
            if cols and ('priority' not in cols or old.execute('PRAGMA user_version').fetchone()[0]<9):
                folder=DB.parent/'backups'; folder.mkdir(exist_ok=True)
                target=folder/f'pre-v{"02" if "priority" not in cols else ("03" if old.execute('PRAGMA user_version').fetchone()[0]<3 else ("04" if old.execute('PRAGMA user_version').fetchone()[0]<5 else ("06" if old.execute('PRAGMA user_version').fetchone()[0]>=6 else "05")))}-{datetime.now():%Y%m%d-%H%M%S}-{uid()[:8]}.sqlite3'
                if old.execute('PRAGMA user_version').fetchone()[0]==8:
                    target=folder/f'pre-v08-{datetime.now():%Y%m%d-%H%M%S}-{uid()[:8]}.sqlite3'
                with sqlite3.connect(target) as backup: old.backup(backup)
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE, name TEXT, password TEXT, theme TEXT DEFAULT 'classic');
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id) ON DELETE CASCADE, expires REAL);
CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id), scope TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL, day TEXT, status TEXT NOT NULL, value REAL, created TEXT, updated TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS records_scope ON records(owner,scope,kind,day);
CREATE TABLE IF NOT EXISTS pet(id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL DEFAULT 'Моти');
INSERT OR IGNORE INTO pet(id) VALUES(1);
CREATE TABLE IF NOT EXISTS pet_actions(id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id), day TEXT NOT NULL, action TEXT NOT NULL, created TEXT NOT NULL, UNIQUE(owner,day,action));
CREATE TABLE IF NOT EXISTS habit_logs(record_id TEXT REFERENCES records(id) ON DELETE CASCADE, day TEXT, state TEXT, PRIMARY KEY(record_id,day));
CREATE TABLE IF NOT EXISTS awards(record_id TEXT REFERENCES records(id) ON DELETE CASCADE, owner TEXT REFERENCES users(id), PRIMARY KEY(record_id,owner));
CREATE TABLE IF NOT EXISTS login_attempts(key TEXT PRIMARY KEY, count INTEGER, until REAL);
CREATE TABLE IF NOT EXISTS ai_usage(owner TEXT REFERENCES users(id), day TEXT, count INTEGER, PRIMARY KEY(owner,day));''')
        c.execute('BEGIN IMMEDIATE')
        for table, fields in {'records': {'priority':"TEXT NOT NULL DEFAULT 'normal'",'category':"TEXT NOT NULL DEFAULT ''",'color':"TEXT NOT NULL DEFAULT '#659AC6'",'start':"TEXT NOT NULL DEFAULT ''",'duration':'INTEGER','deadline':"TEXT NOT NULL DEFAULT ''",'parent_id':'TEXT REFERENCES records(id)','checklist':'INTEGER NOT NULL DEFAULT 0','position':'INTEGER NOT NULL DEFAULT 0','assignee':'TEXT REFERENCES users(id)','repeat':"TEXT NOT NULL DEFAULT 'none'",'repeat_source':'TEXT','deleted_at':'TEXT','completed_at':'TEXT','stage':"TEXT NOT NULL DEFAULT 'planned'",'project_type':"TEXT NOT NULL DEFAULT 'project'"},'users':{'motion':"TEXT NOT NULL DEFAULT 'full'",'widget_order':"TEXT NOT NULL DEFAULT '[]'",'collapsed':'INTEGER NOT NULL DEFAULT 0'}}.items():
            existing={r[1] for r in c.execute(f'PRAGMA table_info({table})')}
            for col,typ in fields.items():
                if col not in existing: c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {typ}')
        c.execute("UPDATE records SET completed_at=updated WHERE status='done' AND completed_at IS NULL")
        c.execute("UPDATE records SET stage='done' WHERE status='done'")
        c.execute('CREATE UNIQUE INDEX IF NOT EXISTS repeat_once ON records(repeat_source) WHERE repeat_source IS NOT NULL')
        c.execute('CREATE INDEX IF NOT EXISTS record_parent ON records(parent_id)')
        c.execute('CREATE TABLE IF NOT EXISTS shared_activity(id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id), action TEXT, title TEXT, created TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS daily_state(owner TEXT REFERENCES users(id),day TEXT,mood INTEGER,energy INTEGER,main TEXT,evening TEXT,PRIMARY KEY(owner,day))')
        c.execute('CREATE TABLE IF NOT EXISTS purchases(item TEXT PRIMARY KEY,owner TEXT REFERENCES users(id),cost INTEGER,created TEXT)')
        v3.migrate(c)
        v4.migrate(c)
        v5.migrate(c)
        v6.migrate(c)
        v8.migrate(c)
        v81.migrate(c)
    if not os.getenv('DEMO_PASSWORD'):
        try:
            from backup_tool import copy
            target=DB.parent/'backups'/('daily-'+date.today().isoformat()+'.sqlite3')
            if not target.exists():copy(DB,target)
        except (OSError,ValueError,sqlite3.Error) as exc:
            import logging;logging.warning('Automatic backup failed: %s',exc)


def hash_password(p):
    salt=secrets.token_hex(16); result=hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex(); return salt+':'+result

def verify(p,stored):
    try:
        salt,result=stored.split(':'); return hmac.compare_digest(hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex(),result)
    except (ValueError,TypeError): return False

def add_user(username,name,password):
    init(); username=username.strip(); name=name.strip()
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,40}',username) or not 1<=len(name)<=80 or not 12<=len(password)<=128: raise ValueError('Логин: 3–40 латинских символов; имя 1–80; пароль 12–128 символов.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT count(*) FROM users').fetchone()[0]>=2: raise ValueError('Уже созданы два аккаунта.')
        o=uid(); c.execute('INSERT INTO users(id,username,name,password) VALUES(?,?,?,?)',(o,username,name,hash_password(password))); v5.bonus(c,o)

def user(req):
    token=req.cookies.get('diary_session','')
    with db() as c:
        row=c.execute('SELECT u.id,u.name,u.username,u.theme,u.motion,u.widget_order,u.collapsed FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(digest(token),time.time())).fetchone()
    if not row: raise HTTPException(401,'Войдите в аккаунт')
    return dict(row)

def day_ok(day):
    if day:
        try:
            d=date.fromisoformat(day)
            if not 1900<=d.year<=9998 or d.isoformat()!=day: raise ValueError()
        except ValueError: raise HTTPException(422,'Некорректная дата')
    return day

@app.middleware('http')
async def security(req,call_next):
    if req.method not in ('GET','HEAD','OPTIONS') and req.url.path.startswith('/api/'):
        # Нестандартный заголовок блокирует межсайтовую отправку обычных форм; CORS не включён.
        if req.headers.get('x-diary-request')!='1': return JSONResponse({'detail':'Запрос отклонён'},403)
    res=await call_next(req)
    if req.url.path.startswith('/api/'): res.headers['Cache-Control']='no-store'
    res.headers['X-Content-Type-Options']='nosniff'; res.headers['Referrer-Policy']='no-referrer'; res.headers['X-Frame-Options']='DENY'
    res.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    return res

@app.get('/')
def index(): return FileResponse(ROOT/'static'/'index.html',headers={'Cache-Control':'no-cache'})
@app.get('/sw.js')
def sw(): return FileResponse(ROOT/'static'/'sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache'})
class Login(BaseModel):
    username:str=Field(min_length=1,max_length=40); password:str=Field(min_length=1,max_length=128)
@app.post('/api/login')
def login(p:Login,req:Request):
    key=digest((req.client.host if req.client else '')+'|'+p.username.lower())
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); t=time.time(); a=c.execute('SELECT * FROM login_attempts WHERE key=?',(key,)).fetchone()
        if a and a['until']>t and a['count']>=8: return JSONResponse({'detail':'Слишком много попыток. Повторите через 15 минут.'},429)
        u=c.execute('SELECT * FROM users WHERE username=?',(p.username.strip(),)).fetchone()
        if not u or not verify(p.password,u['password']):
            count=a['count']+1 if a and a['until']>t else 1; until=a['until'] if a and a['until']>t else t+900
            c.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',(key,count,until)); return JSONResponse({'detail':'Неверный логин или пароль'},401)
        c.execute('DELETE FROM login_attempts WHERE key=?',(key,)); c.execute('DELETE FROM sessions WHERE expires<?',(t,)); token=secrets.token_urlsafe(32)
        c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),u['id'],t+14*86400))
    r=JSONResponse({'ok':True}); r.set_cookie('diary_session',token,httponly=True,secure=SECURE,samesite='strict',max_age=14*86400); return r
@app.post('/api/logout')
def logout(req:Request):
    with db() as c:
        token=digest(req.cookies.get('diary_session',''))
        c.execute('DELETE FROM n81_devices WHERE session=?',(token,))
        c.execute('DELETE FROM sessions WHERE token=?',(token,))
    r=JSONResponse({'ok':True}); r.delete_cookie('diary_session',secure=SECURE,httponly=True,samesite='strict'); return r
@app.get('/api/me')
def me(req:Request): return user(req)
class Settings(BaseModel):
    theme:str|None=None; motion:str|None=None; widget_order:list[str]|None=None; collapsed:bool|None=None
@app.patch('/api/me')
def settings(p:Settings,req:Request):
    u=user(req)
    if p.theme is not None and p.theme not in THEMES: raise HTTPException(422,'Неизвестная тема')
    if p.motion is not None and p.motion not in {'full','reduced','off'}: raise HTTPException(422,'Неверный режим')
    if p.widget_order is not None and (len(set(p.widget_order))!=len(p.widget_order) or not set(p.widget_order)<=set(WIDGETS)): raise HTTPException(422,'Неверный порядок')
    data=p.model_dump(exclude_none=True)
    if 'widget_order' in data: data['widget_order']=json.dumps(data['widget_order'])
    if data:
        with db() as c: c.execute('UPDATE users SET '+','.join(k+'=?' for k in data)+' WHERE id=?',(*data.values(),u['id']))
    return {'ok':True}
WIDGETS=['start','schedule','pet','focus','deadlines','projects','evening','habits']
class Record(BaseModel):
    kind:str; scope:str='personal'; title:str=Field(min_length=1,max_length=200); note:str=Field(default='',max_length=20000); day:str=Field(default='',max_length=10); status:str='open'; value:float|None=Field(default=None,ge=-1e9,le=1e9); version:int|None=None
    priority:str='normal'; category:str=Field(default='',max_length=80); color:str='#659AC6'; start:str=''; duration:int|None=Field(default=None,ge=1,le=1440); deadline:str=''; parent_id:str|None=None; checklist:bool=False; position:int=Field(default=0,ge=0,le=1000000); assignee:str|None=None; repeat:str='none'; stage:str='planned'; project_type:str='project'

def validate(p):
    if p.kind not in KINDS or p.scope not in {'personal','shared'} or (p.scope=='shared' and p.kind not in SHARED): raise HTTPException(422,'Недопустимый раздел или пространство')
    if not p.title.strip() or p.status not in {'open','done'}: raise HTTPException(422,'Проверьте поля')
    day_ok(p.day); day_ok(p.deadline)
    if p.priority not in {'urgent','high','normal','low'} or p.repeat not in {'none','daily','weekly','monthly'} or p.stage not in {'planned','progress','done','paused'} or p.project_type not in {'goal','project'}: raise HTTPException(422,'Недопустимое значение')
    if p.start and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',p.start): raise HTTPException(422,'Некорректное время')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}',p.color): raise HTTPException(422,'Некорректный цвет')
    if p.repeat!='none' and (p.kind!='tasks' or not p.day or p.checklist): raise HTTPException(422,'Для повторения нужна задача с датой')
    if p.checklist and (p.kind!='tasks' or not p.parent_id): raise HTTPException(422,'Чек-лист должен принадлежать проекту')
    if p.assignee and p.scope!='shared': raise HTTPException(422,'Исполнитель только для совместных записей')

EXTRA=['priority','category','color','start','duration','deadline','parent_id','checklist','position','assignee','repeat','stage','project_type']
def validate_links(c,p,u,id):
    if p.assignee and not c.execute('SELECT 1 FROM users WHERE id=?',(p.assignee,)).fetchone(): raise HTTPException(422,'Исполнитель не найден')
    if p.parent_id:
        parent=access(c,p.parent_id,u)
        if parent['scope']!=p.scope or parent['kind']!='goals' or p.kind not in ('tasks','goals') or (p.kind=='goals' and (p.project_type!='project' or parent['project_type']!='goal')) or (p.kind=='tasks' and parent['project_type']!='project') or parent['id']==id: raise HTTPException(422,'Недопустимая связь с проектом')
    if p.kind=='goals' and p.project_type=='goal' and p.parent_id: raise HTTPException(422,'Цель не может быть дочерней')
    if p.kind=='goals' and c.execute('SELECT 1 FROM records WHERE parent_id=? AND kind!=?',(id,'goals' if p.project_type=='goal' else 'tasks')).fetchone(): raise HTTPException(422,'Сначала перенесите дочерние записи')
def audit(c,u,scope,action,title):
    if scope=='shared': c.execute('INSERT INTO shared_activity VALUES(?,?,?,?,?)',(uid(),u['id'],action,title,now()))
def insert_record(c,p,u,id,source=None):
    t=now(); fields=['id','owner','scope','kind','title','note','day','status','value','created','updated','version','repeat_source','completed_at']+EXTRA
    vals=[id,u['id'],p.scope,p.kind,p.title.strip(),p.note,p.day,p.status,p.value,t,t,1,source,t if p.status=='done' else None]+[('done' if p.status=='done' else ('planned' if p.stage=='done' else p.stage)) if k=='stage' else getattr(p,k) for k in EXTRA]
    c.execute('INSERT INTO records('+','.join(fields)+') VALUES('+','.join('?' for _ in vals)+')',vals)
def next_date(value,repeat):
    d=date.fromisoformat(value)
    if repeat=='monthly':
        y,m=(d.year+1,1) if d.month==12 else (d.year,d.month+1)
        return date(y,m,min(d.day,calendar.monthrange(y,m)[1])).isoformat()
    return (d+timedelta(days=1 if repeat=='daily' else 7)).isoformat()
def recur(c,p,u,id,actor=None):
    if p.repeat=='none' or p.status!='done' or c.execute('SELECT 1 FROM records WHERE repeat_source=?',(id,)).fetchone(): return
    data=p.model_dump(); data.update(day=next_date(p.day,p.repeat),status='open',stage='planned',version=None)
    if p.deadline: data['deadline']=next_date(p.deadline,p.repeat)
    new_id=uid();insert_record(c,Record(**data),u,new_id,id)
    if p.scope=='shared': v81.shared_created(c,actor or u,new_id,p.title)
def award(c,p,u,id):
    v3.reward_record(c,p,u,id)
    if p.kind in ('tasks','goals') and p.status=='done' and not p.checklist and not c.execute('SELECT 1 FROM awards WHERE record_id=?',(id,)).fetchone(): c.execute('INSERT INTO awards VALUES(?,?)',(id,u['id']))

def access(c,id,u):
    r=c.execute('SELECT * FROM records WHERE id=? AND deleted_at IS NULL AND (owner=? OR scope=\'shared\')',(id,u['id'])).fetchone()
    if not r: raise HTTPException(404,'Запись не найдена')
    return r
@app.get('/api/records')
def records(req:Request):
    u=user(req)
    with db() as c:
        rows=c.execute('SELECT r.*,u.name AS author FROM records r JOIN users u ON u.id=r.owner WHERE r.deleted_at IS NULL AND (r.owner=? OR r.scope=\'shared\') ORDER BY r.created DESC',(u['id'],)).fetchall()
        logs=c.execute('SELECT h.* FROM habit_logs h JOIN records r ON r.id=h.record_id WHERE r.owner=? AND r.deleted_at IS NULL',(u['id'],)).fetchall()
    return {'records':[dict(r) for r in rows],'habit_logs':[dict(r) for r in logs]}
@app.post('/api/records')
def create(p:Record,req:Request):
    u=user(req); validate(p); id=uid(); t=now()
    if p.kind=='finances': raise HTTPException(422,'Используйте финансовый менеджер v0.3')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); validate_links(c,p,u,id); insert_record(c,p,u,id); award(c,p,u,id); recur(c,p,u,id); audit(c,u,p.scope,'Создано',p.title); v8.run_rules(c,u,id)
        if p.scope=='shared': v81.shared_created(c,u,id,p.title)
    return {'id':id}
@app.put('/api/records/{id}')
def update(id:str,p:Record,req:Request):
    u=user(req); validate(p)
    if p.kind=='finances': raise HTTPException(422,'Архивная запись: используйте финансовый менеджер v0.3')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=access(c,id,u)
        if p.version!=r['version']: raise HTTPException(409,'Запись изменилась. Обновите страницу и повторите.')
        if p.kind!=r['kind'] or p.scope!=r['scope']: raise HTTPException(422,'Тип и пространство записи менять нельзя')
        # A legacy client may omit new fields; preserve them rather than reset.
        for k in EXTRA:
            if k not in p.model_fields_set: setattr(p,k,r[k])
        validate(p); validate_links(c,p,u,id); v8.check_dependencies(c,id,p)
        fields=['title','note','day','status','value','updated','completed_at']+EXTRA
        completed=(r['completed_at'] or now()) if p.status=='done' else None
        vals=[p.title.strip(),p.note,p.day,p.status,p.value,now(),completed]+[('done' if p.status=='done' else ('planned' if p.stage=='done' else p.stage)) if k=='stage' else getattr(p,k) for k in EXTRA]
        c.execute('UPDATE records SET '+','.join(k+'=?' for k in fields)+',version=version+1 WHERE id=?',(*vals,id))
        award(c,p,u,id); recur(c,p,{'id':r['owner']},id,actor=u); audit(c,u,p.scope,'Завершено' if p.status=='done' and r['status']!='done' else 'Изменено',p.title); v8.run_rules(c,u,id)
    return {'ok':True}
@app.delete('/api/records/{id}')
def delete(id:str,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=access(c,id,u)
        if r['kind']=='finances': raise HTTPException(422,'Архивная запись: используйте финансовый менеджер v0.3')
        if c.execute('SELECT 1 FROM records WHERE parent_id=? AND deleted_at IS NULL',(id,)).fetchone(): raise HTTPException(409,'Сначала перенесите или удалите дочерние записи')
        c.execute('UPDATE records SET deleted_at=?,version=version+1 WHERE id=?',(now(),id)); audit(c,u,r['scope'],'В корзине',r['title'])
    return {'ok':True}
class HabitMark(BaseModel): day:str; state:str
@app.put('/api/habits/{id}/mark')
def habit(id:str,p:HabitMark,req:Request):
    u=user(req); day_ok(p.day)
    if not p.day or p.state not in {'done','minimum','rest','none'}: raise HTTPException(422,'Неверная отметка')
    with db() as c:
        r=access(c,id,u)
        if r['kind']!='habits' or r['owner']!=u['id']: raise HTTPException(404,'Привычка не найдена')
        if p.state=='none': c.execute('DELETE FROM habit_logs WHERE record_id=? AND day=?',(id,p.day))
        else: c.execute('INSERT OR REPLACE INTO habit_logs VALUES(?,?,?)',(id,p.day,p.state))
        if p.state=='none': c.execute('DELETE FROM v4_habit_marks WHERE record_id=? AND owner=? AND day=?',(id,u['id'],p.day))
        else: c.execute('INSERT INTO v4_habit_marks VALUES(?,?,?,?,?) ON CONFLICT(record_id,owner,day) DO UPDATE SET state=excluded.state',(id,u['id'],p.day,p.state,0))
        v3.reward_habit(c,u['id'],id,p.day,p.state)
    return {'ok':True}
@app.get('/api/pet')
def pet(req:Request):
    u=user(req); today=datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        name=c.execute('SELECT name FROM pet').fetchone()[0]; actions=c.execute('SELECT p.action,p.day,u.name FROM pet_actions p JOIN users u ON u.id=p.owner ORDER BY p.created DESC LIMIT 20').fetchall(); count=c.execute('SELECT count(*) FROM pet_actions').fetchone()[0]; mine=c.execute('SELECT action FROM pet_actions WHERE owner=? AND day=?',(u['id'],today)).fetchall(); points=c.execute('SELECT count(*) FROM awards WHERE owner=?',(u['id'],)).fetchone()[0]
    return {'name':name,'xp':count*5,'actions':[dict(a) for a in actions],'today':[a[0] for a in mine],'points':points}
class PetAction(BaseModel): action:str
@app.post('/api/pet/action')
def pet_action(p:PetAction,req:Request):
    u=user(req)
    if p.action not in {'feed','play','care'}: raise HTTPException(422,'Неизвестное действие')
    return v3.interact(v3.Interaction(action=p.action),req)
class PetName(BaseModel): name:str=Field(min_length=1,max_length=40)
@app.patch('/api/pet')
def pet_name(p:PetName,req:Request):
    user(req)
    if not p.name.strip(): raise HTTPException(422,'Введите имя')
    with db() as c: c.execute('UPDATE pet SET name=? WHERE id=1',(p.name.strip(),))
    return {'ok':True}
@app.get('/api/export')
def export(req:Request):
    u=user(req)
    with db() as c:
        result={'schema':2,'daily_state':[dict(r) for r in c.execute('SELECT * FROM daily_state WHERE owner=?',(u['id'],))],'purchases':[dict(r) for r in c.execute('SELECT * FROM purchases WHERE owner=?',(u['id'],))],'awards':[dict(r) for r in c.execute('SELECT * FROM awards WHERE owner=?',(u['id'],))],'exported_at':now(),'profile':{'name':u['name'],'theme':u['theme']},'records':[dict(r) for r in c.execute('SELECT * FROM records WHERE owner=?',(u['id'],))],'habit_logs':[dict(r) for r in c.execute('SELECT h.* FROM habit_logs h JOIN records r ON r.id=h.record_id WHERE r.owner=?',(u['id'],))],'pet_actions':[dict(r) for r in c.execute('SELECT * FROM pet_actions WHERE owner=?',(u['id'],))]}
        result['schema']=8; result['finance']={scope:v3.finance_data(c,scope,u['id']) for scope in ('personal','shared')}; result['coin_ledger']=[dict(r) for r in c.execute('SELECT * FROM coin_ledger WHERE owner=?',(u['id'],))]; result['pet_v3']=v3.pet_data(c,u['id']); result['v4']=v4.export_data(c,u['id']); result['v6']={'meta':{r[0]:json.loads(r[1]) for r in c.execute("SELECT m.record_id,m.payload FROM v6_meta m JOIN records r ON r.id=m.record_id WHERE r.owner=?",(u['id'],))},'reviews':[dict(r) for r in c.execute('SELECT * FROM v6_review WHERE owner=?',(u['id'],))]}
    result['v8']=v8.state(req)
    return JSONResponse(result,headers={'Content-Disposition':'attachment; filename="diary-export.json"'})
class Plan(BaseModel): day:str; minutes:int=Field(ge=15,le=720)
@app.post('/api/plan')
def plan(p:Plan,req:Request):
    u=user(req); day_ok(p.day)
    with db() as c: rows=c.execute("SELECT id,title,day FROM records WHERE owner=? AND scope='personal' AND kind='tasks' AND deleted_at IS NULL AND checklist=0 AND status='open' AND (day=? OR day='') ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, CASE WHEN day=? THEN 0 ELSE 1 END,created",(u['id'],p.day,p.day)).fetchall()
    # Локальный алгоритм, не языковая модель. Не отправляет записи наружу.
    remaining=p.minutes; blocks=[]
    for r in rows:
        if remaining<15: break
        duration=min(25,remaining); blocks.append({'title':r['title'],'minutes':duration}); remaining-=duration
        if remaining>=10: blocks.append({'title':'Перерыв','minutes':5}); remaining-=5
    return {'blocks':blocks,'remaining':remaining,'mode':'local'}

@app.get('/api/v2')
def extras(req:Request):
    u=user(req)
    with db() as c:
        return {'users':[dict(r) for r in c.execute('SELECT id,name FROM users')], 'trash':[dict(r) for r in c.execute("SELECT * FROM records WHERE deleted_at IS NOT NULL AND (owner=? OR scope='shared') ORDER BY deleted_at DESC",(u['id'],))], 'daily':[dict(r) for r in c.execute('SELECT * FROM daily_state WHERE owner=?',(u['id'],))], 'activity':[dict(r) for r in c.execute('SELECT a.*,u.name FROM shared_activity a JOIN users u ON u.id=a.owner ORDER BY a.created DESC LIMIT 100')]}
@app.post('/api/trash/{id}/restore')
def restore(id:str,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); r=c.execute("SELECT * FROM records WHERE id=? AND deleted_at IS NOT NULL AND (owner=? OR scope='shared')",(id,u['id'])).fetchone()
        if not r: raise HTTPException(404,'Запись не найдена')
        if r['kind']=='finances': raise HTTPException(422,'Архивная запись: используйте финансовый менеджер v0.3')
        validate_links(c,Record(**dict(r)),u,id)
        c.execute('UPDATE records SET deleted_at=NULL,version=version+1 WHERE id=?',(id,)); audit(c,u,r['scope'],'Восстановлено',r['title'])
    return {'ok':True}
class Daily(BaseModel):
    mood:int|None=Field(default=None,ge=1,le=5); energy:int|None=Field(default=None,ge=1,le=5); main:str=Field(default='',max_length=1000); evening:str=Field(default='',max_length=20000)
@app.put('/api/daily/{day}')
def daily(day:str,p:Daily,req:Request):
    u=user(req); day_ok(day)
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); c.execute('INSERT OR REPLACE INTO daily_state VALUES(?,?,?,?,?,?)',(u['id'],day,p.mood,p.energy,p.main,p.evening)); v3.reward_daily(c,u['id'],day,p.evening)
    return {'ok':True}
SHOP={'bow':('Бантик',3),'plant':('Растение',5),'bed':('Лежанка',8)}
class Purchase(BaseModel): item:str
@app.post('/api/pet/buy')
def buy(p:Purchase,req:Request):
    return v3.buy_item(v3.Item(item=p.item),req)
@app.get('/api/pet/shop')
def shop(req:Request):
    u=user(req)
    with db() as c:
        owned=[r[0] for r in c.execute('SELECT item FROM pet_inventory WHERE qty>0')]; counts={r[0]:r[1] for r in c.execute('SELECT action,count(*) FROM pet_actions GROUP BY action')}; contributors=c.execute('SELECT count(DISTINCT owner) FROM pet_actions').fetchone()[0]
        spent=c.execute('SELECT coalesce(sum(cost),0) FROM purchases WHERE owner=?',(u['id'],)).fetchone()[0]
    return {'items':[{'id':k,'name':v[0],'cost':v[1],'owned':k in owned} for k,v in SHOP.items()],'spent':spent,'state':{k:min(100,50+counts.get(k,0)*10) for k in ('feed','play','care')},'achievements':[{'name':'Первая забота','done':sum(counts.values())>=1},{'name':'Забота вдвоём','done':contributors>=2},{'name':'Десять действий','done':sum(counts.values())>=10},{'name':'Первый подарок','done':bool(owned)}]}

import v3
import v4
import v5
import v6
import v8
import v81
init()
