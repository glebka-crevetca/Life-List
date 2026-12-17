"""Additive v0.8 features. Existing record versions remain authoritative."""
import base64, json, re, sqlite3, hashlib
from datetime import date, timedelta, datetime
from pathlib import Path
from fastapi import Request, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
import app as core
from app import app, db, user, access, uid, now, day_ok, audit, Record, validate, validate_links, insert_record

def migrate(c):
    for sql in (
        'CREATE TABLE IF NOT EXISTS v8_task(id TEXT PRIMARY KEY REFERENCES records(id), data TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS v8_prefs(owner TEXT PRIMARY KEY REFERENCES users(id), data TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS v8_objects(id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),scope TEXT NOT NULL,kind TEXT NOT NULL,title TEXT NOT NULL,data TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS v8_votes(object_id TEXT REFERENCES v8_objects(id) ON DELETE CASCADE,owner TEXT REFERENCES users(id),choice TEXT NOT NULL,PRIMARY KEY(object_id,owner))',
        'CREATE TABLE IF NOT EXISTS v8_files(id TEXT PRIMARY KEY,record_id TEXT REFERENCES records(id),owner TEXT REFERENCES users(id),name TEXT NOT NULL,mime TEXT NOT NULL,data BLOB NOT NULL,created TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS v8_events(owner TEXT REFERENCES users(id),event TEXT NOT NULL,PRIMARY KEY(owner,event))',
        'CREATE INDEX IF NOT EXISTS v8_objects_scope ON v8_objects(scope,owner,kind)',
        'CREATE INDEX IF NOT EXISTS v8_files_record ON v8_files(record_id)',
    ): c.execute(sql)
    if c.execute('PRAGMA user_version').fetchone()[0]<8:c.execute('PRAGMA user_version=8')

def visible(c,id,u):
    r=c.execute("SELECT * FROM v8_objects WHERE id=? AND (owner=? OR scope='shared')",(id,u['id'])).fetchone()
    if not r:raise HTTPException(404,'Запись не найдена')
    return r

def decoded(r):return {**dict(r),'data':json.loads(r['data'])}
class TaskMeta(BaseModel):
    calendar:str=Field(default='',max_length=80)
    tags:str=Field(default='',max_length=300)
    custom_status:str=Field(default='',max_length=80)
    important:bool=False
    urgent:bool=False
    weight:float=Field(default=1,gt=0,le=1000)
    depends:list[str]=Field(default_factory=list,max_length=30)
class ObjectData(BaseModel):
    kind:str
    scope:str='personal'
    title:str=Field(min_length=1,max_length=200)
    data:dict=Field(default_factory=dict)
    version:int|None=None
class Vote(BaseModel):choice:str=Field(max_length=200)
class FileData(BaseModel):
    name:str=Field(min_length=1,max_length=180)
    data:str=Field(max_length=7000000)
class Bulk(BaseModel):
    rows:list[dict]=Field(min_length=1,max_length=100)
    day:str|None=None
    priority:str|None=None
    status:str|None=None

@app.get('/api/v8/state')
def state(req:Request):
    u=user(req);o=u['id']
    with db() as c:
        p=c.execute('SELECT data FROM v8_prefs WHERE owner=?',(o,)).fetchone()
        tasks={r[0]:json.loads(r[1]) for r in c.execute("SELECT m.id,m.data FROM v8_task m JOIN records r ON r.id=m.id WHERE r.deleted_at IS NULL AND (r.owner=? OR r.scope='shared')",(o,))}
        objects=[decoded(r) for r in c.execute("SELECT * FROM v8_objects WHERE owner=? OR scope='shared' ORDER BY created DESC",(o,))]
        votes=[dict(r) for r in c.execute("SELECT v.object_id,v.owner,v.choice FROM v8_votes v JOIN v8_objects x ON x.id=v.object_id WHERE x.owner=? OR x.scope='shared'",(o,))]
        files=[dict(r) for r in c.execute("SELECT f.id,f.record_id,f.name,f.mime,length(f.data) AS size FROM v8_files f JOIN records r ON r.id=f.record_id WHERE r.deleted_at IS NULL AND (r.owner=? OR r.scope='shared')",(o,))]
    return dict(prefs=json.loads(p[0]) if p else {},tasks=tasks,objects=objects,votes=votes,files=files)

@app.put('/api/v8/prefs')
def prefs(p:dict,req:Request):
    u=user(req)
    if len(json.dumps(p))>25000:raise HTTPException(422,'Слишком много настроек')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');old=c.execute('SELECT data FROM v8_prefs WHERE owner=?',(u['id'],)).fetchone();data=json.loads(old[0]) if old else {};data.update(p)
        c.execute('INSERT OR REPLACE INTO v8_prefs VALUES(?,?)',(u['id'],json.dumps(data)))
    return {'ok':True}

@app.put('/api/v8/task/{id}')
def task_meta(id:str,p:TaskMeta,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=access(c,id,u)
        if r['kind'] not in ('tasks','goals'):raise HTTPException(422,'Не задача или проект')
        seen=set()
        def walk(k):
            if k==id:raise HTTPException(422,'Циклическая зависимость')
            if k in seen:return
            seen.add(k);q=access(c,k,u)
            if q['kind']!='tasks' or q['scope']!=r['scope']:raise HTTPException(422,'Недопустимая зависимость')
            row=c.execute('SELECT data FROM v8_task WHERE id=?',(k,)).fetchone()
            if row:
                for child in json.loads(row[0]).get('depends',[]):walk(child)
        for k in p.depends:walk(k)
        c.execute('INSERT OR REPLACE INTO v8_task VALUES(?,?)',(id,p.model_dump_json()))
    return {'ok':True}

def check_dependencies(c,id,p):
    if p.status!='done':return
    row=c.execute('SELECT data FROM v8_task WHERE id=?',(id,)).fetchone()
    if row:
        for k in json.loads(row[0]).get('depends',[]):
            r=c.execute('SELECT status,deleted_at FROM records WHERE id=?',(k,)).fetchone()
            if not r or r['deleted_at'] or r['status']!='done':raise HTTPException(409,'Сначала завершите зависимые задачи')

@app.post('/api/v8/bulk')
def bulk(p:Bulk,req:Request):
    u=user(req)
    if p.status not in (None,'open','done') or p.priority not in (None,'urgent','high','normal','low'):raise HTTPException(422,'Некорректное изменение')
    if p.day is not None:day_ok(p.day)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for item in p.rows:
            r=access(c,str(item.get('id','')),u)
            if r['kind']!='tasks' or item.get('version')!=r['version']:raise HTTPException(409,'Обновите список задач')
            changes={k:v for k,v in [('day',p.day),('priority',p.priority),('status',p.status)] if v is not None};data=Record(**{**dict(r),**changes});validate(data);check_dependencies(c,r['id'],data)
            completed=(r['completed_at'] or now()) if data.status=='done' else None
            c.execute('UPDATE records SET day=?,priority=?,status=?,stage=?,completed_at=?,updated=?,version=version+1 WHERE id=?',(data.day,data.priority,data.status,'done' if data.status=='done' else ('planned' if r['stage']=='done' else r['stage']),completed,now(),r['id']))
            core.award(c,data,u,r['id']);core.recur(c,data,{'id':r['owner']},r['id']);audit(c,u,r['scope'],'Изменено',r['title'])
    return {'ok':True}

KINDS={'collection','entry','memory','date','poll','idea','template','rule','focus_shared'}
@app.post('/api/v8/objects')
@app.put('/api/v8/objects/{id}')
def object_save(p:ObjectData,req:Request,id:str=''):
    u=user(req)
    if p.kind not in KINDS or p.scope not in ('personal','shared') or (p.kind in ('rule','template') and p.scope!='personal') or not p.title.strip() or len(json.dumps(p.data))>60000:raise HTTPException(422,'Некорректная запись')
    if p.kind=='rule':
        d=p.data
        if d.get('source') not in ('books','blog','study','recipes','tasks','wishlist') or d.get('trigger','create') not in ('create','done') or d.get('action') not in ('task','shopping') or (d.get('action')=='shopping' and d.get('source')!='recipes') or not isinstance(d.get('enabled',True),bool) or not isinstance(d.get('category',''),str) or len(d.get('category',''))>80:
            raise HTTPException(422,'Проверьте источник, событие и действие правила')
        p.data.setdefault('trigger','create')
        p.data.setdefault('enabled',True)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if p.kind=='entry':
            parent=visible(c,str(p.data.get('collection','')),u)
            if parent['kind']!='collection' or parent['scope']!=p.scope:raise HTTPException(422,'Коллекция недоступна')
        if p.kind=='poll':
            opts=p.data.get('options',[])
            if not isinstance(opts,list) or not 2<=len(opts)<=20 or any(not isinstance(x,str) or not x.strip() or len(x)>200 for x in opts) or len(set(opts))!=len(opts):raise HTTPException(422,'Нужно 2–20 различных вариантов')
        if id:
            old=visible(c,id,u)
            if old['version']!=p.version or old['scope']!=p.scope or old['kind']!=p.kind:raise HTTPException(409,'Запись изменилась')
            if p.kind=='poll' and json.loads(old['data']).get('options')!=p.data.get('options'):c.execute('DELETE FROM v8_votes WHERE object_id=?',(id,))
            c.execute('UPDATE v8_objects SET title=?,data=?,version=version+1 WHERE id=?',(p.title.strip(),json.dumps(p.data),id))
        else:
            id=uid();c.execute('INSERT INTO v8_objects VALUES(?,?,?,?,?,?,1,?)',(id,u['id'],p.scope,p.kind,p.title.strip(),json.dumps(p.data),now()))
            if p.scope=='shared':core.v81.shared_created(c,u,id,p.title)
        audit(c,u,p.scope,'Сохранено',p.title)
    return {'id':id}
@app.delete('/api/v8/objects/{id}')
def object_delete(id:str,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=visible(c,id,u)
        if r['kind']=='collection' and any(json.loads(x[0]).get('collection')==id for x in c.execute("SELECT data FROM v8_objects WHERE kind='entry'")):raise HTTPException(409,'Сначала удалите элементы коллекции')
        c.execute('DELETE FROM v8_objects WHERE id=?',(id,));audit(c,u,r['scope'],'Удалено',r['title'])
    return {'ok':True}
@app.post('/api/v8/vote/{id}')
def vote(id:str,p:Vote,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=visible(c,id,u)
        opts=json.loads(r['data']).get('options',[]) if r['kind']=='poll' else ['♥','👍','✨']
        if p.choice not in opts:raise HTTPException(422,'Нет варианта')
        c.execute('INSERT OR REPLACE INTO v8_votes VALUES(?,?,?)',(id,u['id'],p.choice))
    return {'ok':True}

@app.post('/api/v8/files/{id}')
def upload(id:str,p:FileData,req:Request):
    u=user(req);name=Path(p.name.replace('\\','/')).name
    try:b=base64.b64decode(p.data,validate=True)
    except Exception:raise HTTPException(422,'Некорректный файл')
    ext=Path(name).suffix.lower();types={'.pdf':'application/pdf','.txt':'text/plain','.md':'text/plain','.csv':'text/csv','.docx':'application/octet-stream','.xlsx':'application/octet-stream','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}
    if ext not in types or not 0<len(b)<=5*1024*1024:raise HTTPException(422,'Формат не поддерживается или файл больше 5 МБ')
    if ext=='.pdf' and not b.startswith(b'%PDF-'):raise HTTPException(422,'Некорректный PDF')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');access(c,id,u)
        if c.execute('SELECT count(*) FROM v8_files WHERE record_id=?',(id,)).fetchone()[0]>=10 or c.execute('SELECT coalesce(sum(length(data)),0) FROM v8_files WHERE owner=?',(u['id'],)).fetchone()[0]+len(b)>100*1024*1024:raise HTTPException(422,'Лимит вложений')
        fid=uid();c.execute('INSERT INTO v8_files VALUES(?,?,?,?,?,?,?)',(fid,id,u['id'],name,types[ext],b,now()))
    return {'id':fid}
@app.get('/api/v8/file/{id}')
def file(id:str,req:Request):
    from urllib.parse import quote
    u=user(req)
    with db() as c:
        r=c.execute('SELECT * FROM v8_files WHERE id=?',(id,)).fetchone()
        if not r:raise HTTPException(404,'Файл не найден')
        access(c,r['record_id'],u)
        return Response(r['data'],media_type=r['mime'],headers={'Content-Disposition':('inline' if r['mime']=='application/pdf' else 'attachment')+"; filename*=UTF-8''"+quote(r['name'])})
@app.delete('/api/v8/file/{id}')
def file_delete(id:str,req:Request):
    u=user(req)
    with db() as c:
        r=c.execute('SELECT record_id FROM v8_files WHERE id=?',(id,)).fetchone()
        if not r:raise HTTPException(404,'Файл не найден')
        access(c,r[0],u);c.execute('DELETE FROM v8_files WHERE id=?',(id,))
    return {'ok':True}

def run_rules(c,u,only_id=None,rule_id=None):
    """Event-driven rules for new changes, or explicit historical run. Idempotent."""
    created=0
    rules=[decoded(r) for r in c.execute("SELECT * FROM v8_objects WHERE kind='rule' AND owner=? AND scope='personal'",(u['id'],))]
    for rule in rules:
        if rule_id and rule['id']!=rule_id:continue
        d=rule['data'];kind=d.get('source');action=d.get('action')
        if not d.get('enabled') or kind not in ('books','blog','study','recipes','tasks','wishlist') or action not in ('task','shopping'):continue
        sql="SELECT * FROM records WHERE owner=? AND kind=? AND scope='personal' AND deleted_at IS NULL"
        args=[u['id'],kind]
        if only_id:sql+=' AND id=?';args.append(only_id)
        for r in c.execute(sql,args).fetchall():
            if r['note'].startswith('Автоматизация: '):continue
            if d.get('category') and r['category']!=d['category']:continue
            if d.get('trigger')=='done' and r['status']!='done':continue
            key=rule['id']+':'+r['id'];titles=[r['title']]
            if action=='shopping':
                if kind!='recipes':continue
                m=c.execute('SELECT payload FROM v6_meta WHERE record_id=?',(r['id'],)).fetchone();titles=[x.strip()[:200] for x in json.loads(m[0]).get('ingredients','').splitlines() if x.strip()] if m else []
            if not titles:continue
            if not c.execute('INSERT OR IGNORE INTO v8_events VALUES(?,?)',(u['id'],key)).rowcount:continue
            for title in titles[:100]:
                if action=='shopping' and c.execute("SELECT 1 FROM records WHERE scope='shared' AND kind='shopping' AND title=? AND deleted_at IS NULL AND status='open'",(title,)).fetchone():continue
                p=Record(kind='shopping' if action=='shopping' else 'tasks',scope='shared' if action=='shopping' else 'personal',title=title,day=r['day'] or '',note='Автоматизация: '+rule['title']);id=uid();insert_record(c,p,u,id);audit(c,u,p.scope,'Автоматизация',title);created+=1
                if p.scope=='shared':core.v81.shared_created(c,u,id,title)
                if p.kind=='tasks':c.execute('INSERT OR REPLACE INTO v6_meta VALUES(?,?)',(id,json.dumps({'related':r['id']})))
    return created

@app.post('/api/v8/automate')
def automate(req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');return {'created':run_rules(c,u)}

@app.get('/api/v8/reminders')
def reminders(req:Request):
    u=user(req);end=(date.today()+timedelta(days=7)).isoformat()
    with db() as c:
        return {'tasks':[dict(r) for r in c.execute("SELECT id,title,deadline FROM records WHERE deleted_at IS NULL AND status='open' AND deadline!='' AND deadline<=? AND (owner=? OR scope='shared') ORDER BY deadline LIMIT 100",(end,u['id']))], 'payments':[dict(r) for r in c.execute("SELECT name,day,amount FROM finance_recurring WHERE day<=? AND (owner=? OR scope='shared') ORDER BY day LIMIT 100",(end,u['id']))]}

# Seasonal content is additive; existing IDs, effects and purchases are unchanged.
import v5
SEASONAL=[('winter_rug','Зимний коврик',30,'decor','rug'),('winter_lamp','Зимний фонарь',35,'decor','lamp'),('winter_plant','Ёлочка',30,'decor','plant'),('winter_picture','Зимний пейзаж',25,'decor','painting'),('spring_rug','Весенний коврик',30,'decor','rug'),('spring_plant','Горшок с тюльпанами',25,'decor','plant'),('spring_curtain','Весенние шторы',30,'decor','curtain'),('spring_picture','Весенний пейзаж',25,'decor','painting')]
for k,n,p,g,z in SEASONAL:
    v5.C[k]={'id':k,'name':n,'cost':p,'icon':k,'group':g,'consumable':False,'zone_type':z,'wear_slot':'','effect':'Сезонное оформление'}

@app.get('/api/v8/summary')
def summary(req:Request,period:str):
    u=user(req);o=u['id']
    if not re.fullmatch(r'\d{4}(?:-\d{2})?',period):raise HTTPException(422,'Выберите месяц или год')
    if len(period)==7:day_ok(period+'-01')
    if len(period)==4:day_ok(period+'-01-01')
    pattern=period+'%'
    with db() as c:
        records={r[0]:r[1] for r in c.execute("SELECT kind,count(*) FROM records WHERE scope='personal' AND owner=? AND deleted_at IS NULL AND (day LIKE ? OR (coalesce(day,'')='' AND created LIKE ?)) GROUP BY kind",(o,pattern,pattern))}
        finance={r[0]:r[1] for r in c.execute("SELECT type,coalesce(sum(amount),0) FROM finance_transactions WHERE owner=? AND scope='personal' AND deleted=0 AND day LIKE ? GROUP BY type",(o,pattern))}
        sleep=c.execute('SELECT count(*) FROM v4_wellbeing WHERE owner=? AND day LIKE ?',(o,pattern)).fetchone()[0]
        pet=c.execute('SELECT count(*) FROM pet_events WHERE owner=? AND created LIKE ?',(o,pattern)).fetchone()[0]
        objects={r[0]:r[1] for r in c.execute("SELECT kind,count(*) FROM v8_objects WHERE owner=? AND scope='personal' AND created LIKE ? GROUP BY kind",(o,pattern))}
        marks=c.execute("SELECT count(*) FROM v4_habit_marks WHERE owner=? AND day LIKE ? AND state IN ('done','minimum')",(o,pattern)).fetchone()[0]
    return {'records':records,'finance':finance,'sleep':sleep,'pet':pet,'objects':objects,'habit_marks':marks}

@app.get('/api/v8/backup/{name}')
def download_backup(name:str,req:Request):
    from fastapi.responses import FileResponse
    from v4 import require_dev
    u=user(req)
    with db() as c:require_dev(c,u)
    if not re.fullmatch(r'(?:daily-\d{4}-\d{2}-\d{2}|manual-[0-9a-f-]+|pre-v\d+-[0-9a-f-]+)\.sqlite3',name):raise HTTPException(404,'Копия не найдена')
    p=core.DB.parent/'backups'/name
    if not p.is_file():raise HTTPException(404,'Копия не найдена')
    return FileResponse(p,media_type='application/octet-stream',filename=name)

@app.post('/api/v81/rules/{id}/run')
def rule_run(id:str,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r=visible(c,id,u)
        if r['kind']!='rule' or r['owner']!=u['id']:raise HTTPException(404,'Правило не найдено')
        return {'created':run_rules(c,u,rule_id=id)}
