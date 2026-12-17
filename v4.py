"""Life List extensions. Existing record and inventory IDs are retained."""
import json, base64, binascii, sqlite3, re
from datetime import date, datetime, timedelta
from fastapi import Request, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from app import app, db, user, uid, now, access, audit, day_ok
import app as core
import v3

DEFAULTS={'expense':[('Продукты','🛒'),('Кафе','🍽️'),('Транспорт','🚌'),('Жильё','🏠'),('Одежда','👕'),('Уход','🧴'),('Здоровье','💊'),('Образование','📚'),('Развлечения','🎮'),('Хобби','🎨'),('Подарки','🎁'),('Путешествия','✈️'),('Связь','📱'),('Техника','💻'),('Питомцы','🐾'),('Подписки','🧾'),('Дом и быт','🛋️'),('Покупки','🛍️'),('Услуги','🔧'),('Прочее','📦')], 'income':[('Зарплата','💼'),('Фриланс','💻'),('Премия','🏆'),('Подарки','🎁'),('Стипендия','🎓'),('Возвраты','↩️'),('Продажи','📦'),('Прочее','💰')]}

def migrate(c):
    for s in [
        'CREATE TABLE IF NOT EXISTS v4_developer(owner TEXT PRIMARY KEY REFERENCES users(id))',
        'CREATE TABLE IF NOT EXISTS v4_admin_log(id TEXT PRIMARY KEY,actor TEXT,target TEXT,delta INTEGER,after INTEGER,created TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_seed(scope TEXT,owner TEXT,PRIMARY KEY(scope,owner))',
        'CREATE TABLE IF NOT EXISTS v4_favorites(owner TEXT,category TEXT,PRIMARY KEY(owner,category))',
        'CREATE TABLE IF NOT EXISTS v4_templates(id TEXT PRIMARY KEY,owner TEXT,scope TEXT,name TEXT,payload TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_record_meta(record_id TEXT PRIMARY KEY REFERENCES records(id),payload TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_habit_marks(record_id TEXT REFERENCES records(id),owner TEXT,day TEXT,state TEXT,amount REAL,PRIMARY KEY(record_id,owner,day))',
        'CREATE TABLE IF NOT EXISTS v4_comments(id TEXT PRIMARY KEY,record_id TEXT REFERENCES records(id),owner TEXT,body TEXT,created TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_images(id TEXT PRIMARY KEY,owner TEXT,record_id TEXT, mime TEXT,data BLOB,created TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_profile(owner TEXT PRIMARY KEY,avatar TEXT,read_at TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_drafts(owner TEXT,key TEXT,payload TEXT,PRIMARY KEY(owner,key))',
        'CREATE TABLE IF NOT EXISTS v4_journal_templates(id TEXT PRIMARY KEY,owner TEXT,name TEXT,body TEXT)',
        'CREATE TABLE IF NOT EXISTS v4_wellbeing(owner TEXT,day TEXT,bed TEXT,wake TEXT,quality INTEGER,note TEXT,PRIMARY KEY(owner,day))',
    ]: c.execute(s)
    if c.execute('PRAGMA user_version').fetchone()[0]<4:c.execute('PRAGMA user_version=4')

def seed(c,scope,o):
    key=o if scope=='personal' else '*'
    if not c.execute('INSERT OR IGNORE INTO v4_seed VALUES(?,?)',(scope,key)).rowcount:return
    w,args=v3.where(scope,o)
    for typ,entries in DEFAULTS.items():
        for i,(name,icon) in enumerate(entries):
            if not c.execute(f'SELECT 1 FROM finance_categories WHERE {w} AND type=? AND lower(name)=lower(?)',(*args,typ,name)).fetchone():
                # SQLite lower() is ASCII-only; also compare Unicode in Python.
                if any(r[0].casefold()==name.casefold() for r in c.execute(f'SELECT name FROM finance_categories WHERE {w} AND type=?',(*args,typ))):continue
                c.execute('INSERT INTO finance_categories(id,owner,scope,name,type,color,icon) VALUES(?,?,?,?,?,?,?)',(uid(),o,scope,name,typ,['#828d59','#a97986','#7896a8','#a68b60','#957bb4'][i%5],icon))

def developer(c,o):return bool(c.execute('SELECT 1 FROM v4_developer WHERE owner=?',(o,)).fetchone())
def require_dev(c,u):
    if not developer(c,u['id']):raise HTTPException(403,'Требуются права разработчика')
def admin_adjust(c,actor,target,mode,amount):
    if not c.execute('SELECT 1 FROM users WHERE id=?',(target,)).fetchone():raise HTTPException(404,'Аккаунт не найден')
    if mode not in ('add','remove','set') or not 0<=amount<=1000000:raise HTTPException(422,'Некорректная операция')
    before=v3.balance(c,target);delta=amount if mode=='add' else -amount if mode=='remove' else amount-before
    if before+delta<0:raise HTTPException(422,'Недостаточно монет')
    key=uid();v3.credit(c,target,'admin:'+key,delta,'Корректировка разработчика');c.execute('INSERT INTO v4_admin_log VALUES(?,?,?,?,?,?)',(key,actor,target,delta,before+delta,now()));return before+delta
class Adjust(BaseModel): target:str;mode:str;amount:int=Field(ge=0,le=1000000,strict=True)
@app.get('/api/v4/admin')
def admin_get(req:Request):
    u=user(req)
    with db() as c:
        require_dev(c,u);return {'users':[dict(r)|{'coins':v3.balance(c,r['id'])} for r in c.execute('SELECT id,username,name FROM users')],'history':[dict(r) for r in c.execute('SELECT l.*,u.username FROM v4_admin_log l JOIN users u ON u.id=l.target ORDER BY created DESC LIMIT 100')]}
@app.post('/api/v4/admin')
def admin_post(p:Adjust,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');require_dev(c,u);return {'coins':admin_adjust(c,u['id'],p.target,p.mode,p.amount)}
@app.get('/api/v4/state')
def state(req:Request):
    u=user(req);o=u['id']
    with db() as c:
        visible="(r.owner=? OR r.scope='shared') AND r.deleted_at IS NULL"
        meta={r['record_id']:json.loads(r['payload']) for r in c.execute('SELECT m.* FROM v4_record_meta m JOIN records r ON r.id=m.record_id WHERE '+visible,(o,))}
        comments=[dict(r) for r in c.execute('SELECT m.*,u.name FROM v4_comments m JOIN records r ON r.id=m.record_id JOIN users u ON u.id=m.owner WHERE '+visible+' AND r.scope=\'shared\' ORDER BY m.created',(o,))]
        marks=[dict(r) for r in c.execute('SELECT m.* FROM v4_habit_marks m JOIN records r ON r.id=m.record_id WHERE '+visible,(o,))]
        images=[dict(r) for r in c.execute('SELECT i.id,i.record_id FROM v4_images i JOIN records r ON r.id=i.record_id WHERE '+visible,(o,))]
        profile=c.execute('SELECT * FROM v4_profile WHERE owner=?',(o,)).fetchone()
        return {'developer':developer(c,o),'meta':meta,'comments':comments,'marks':marks,'images':images,'profile':dict(profile) if profile else {},'avatars':{r[0]:r[1] for r in c.execute('SELECT owner,avatar FROM v4_profile')},'templates':[dict(r) for r in c.execute('SELECT * FROM v4_journal_templates WHERE owner=?',(o,))],'wellbeing':[dict(r) for r in c.execute('SELECT * FROM v4_wellbeing WHERE owner=?',(o,))]}
class Meta(BaseModel):
    emoji:str=Field(default='',max_length=16); tags:str=Field(default='',max_length=500); favorite:bool=False; archived:bool=False; habit_type:str='boolean'; target:float=Field(default=1,gt=0,le=1000000); minimum:float=Field(default=0,ge=0,le=1000000); unit:str=Field(default='',max_length=40); weekdays:list[int]=Field(default_factory=lambda:list(range(7))); weekly:int=Field(default=0,ge=0,le=7); period:str=''; link:str=Field(default='',max_length=2000)
@app.put('/api/v4/meta/{id}')
def meta_set(id:str,p:Meta,req:Request):
    u=user(req)
    if p.habit_type not in ('boolean','quantity','time') or any(n not in range(7) for n in p.weekdays) or p.minimum>p.target:raise HTTPException(422,'Проверьте настройки привычки')
    with db() as c:access(c,id,u);c.execute('INSERT OR REPLACE INTO v4_record_meta VALUES(?,?)',(id,p.model_dump_json()))
    return {'ok':True}
class Mark(BaseModel): day:str;state:str;amount:float=Field(default=0,ge=0,le=1000000)
@app.put('/api/v4/habit/{id}')
def mark(id:str,p:Mark,req:Request):
    u=user(req);o=u['id'];day_ok(p.day)
    if not p.day or p.state not in ('none','done','minimum','rest'):raise HTTPException(422,'Неверная отметка')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=access(c,id,u)
        if r['kind']!='habits':raise HTTPException(422,'Не привычка')
        if p.state=='none':c.execute('DELETE FROM v4_habit_marks WHERE record_id=? AND owner=? AND day=?',(id,o,p.day))
        else:c.execute('INSERT OR REPLACE INTO v4_habit_marks VALUES(?,?,?,?,?)',(id,o,p.day,p.state,p.amount))
        if r['scope']=='personal':
            if p.state=='none':c.execute('DELETE FROM habit_logs WHERE record_id=? AND day=?',(id,p.day))
            else:c.execute('INSERT OR REPLACE INTO habit_logs VALUES(?,?,?)',(id,p.day,p.state))
        v3.reward_habit(c,o,id+(':'+o if r['scope']=='shared' else ''),p.day,p.state)
        audit(c,u,r['scope'],'Отметка привычки',r['title'])
    return {'ok':True}
class Text(BaseModel): body:str=Field(min_length=1,max_length=5000)
@app.post('/api/v4/comment/{id}')
def comment(id:str,p:Text,req:Request):
    u=user(req)
    with db() as c:
        r=access(c,id,u)
        if r['scope']!='shared' or r['kind'] not in ('tasks','goals','wishlist'):raise HTTPException(422,'Комментарии только к общим задачам, проектам и желаниям')
        c.execute('INSERT INTO v4_comments VALUES(?,?,?,?,?)',(uid(),id,u['id'],p.body,now()));audit(c,u,'shared','Комментарий',r['title'])
    return {'ok':True}
class Image(BaseModel): data:str=Field(max_length=2800000); mime:str
@app.post('/api/v4/image/{id}')
def image_add(id:str,p:Image,req:Request):
    u=user(req)
    try:data=base64.b64decode(p.data,validate=True)
    except (ValueError,binascii.Error):raise HTTPException(422,'Неверное изображение')
    valid=(p.mime=='image/png' and data.startswith(b'\x89PNG\r\n\x1a\n')) or (p.mime=='image/jpeg' and data.startswith(b'\xff\xd8\xff')) or (p.mime=='image/webp' and data[:4]==b'RIFF' and data[8:12]==b'WEBP')
    if not valid or len(data)>2*1024*1024:raise HTTPException(422,'PNG, JPEG или WebP до 2 МБ')
    with db() as c:
        r=access(c,id,u)
        if r['kind'] not in ('journal','wishlist','goals','study','books','blog','notes','recipes','media'):raise HTTPException(422,'Вложения недоступны')
        if c.execute('SELECT count(*) FROM v4_images WHERE record_id=?',(id,)).fetchone()[0]>=10:raise HTTPException(422,'Не более 10 изображений на запись')
        c.execute('INSERT INTO v4_images VALUES(?,?,?,?,?,?)',(uid(),u['id'],id,p.mime,data,now()))
    return {'ok':True}
@app.get('/api/v4/image/{id}')
def image_get(id:str,req:Request):
    u=user(req)
    with db() as c:
        r=c.execute('SELECT * FROM v4_images WHERE id=?',(id,)).fetchone()
        if not r:raise HTTPException(404,'Нет изображения')
        access(c,r['record_id'],u);return Response(r['data'],media_type=r['mime'],headers={'Cache-Control':'no-store'})
@app.delete('/api/v4/image/{id}')
def image_delete(id:str,req:Request):
    u=user(req)
    with db() as c:
        r=c.execute('SELECT * FROM v4_images WHERE id=?',(id,)).fetchone()
        if not r:raise HTTPException(404,'Нет изображения')
        access(c,r['record_id'],u);c.execute('DELETE FROM v4_images WHERE id=?',(id,))
    return {'ok':True}
class Profile(BaseModel): avatar:str=Field(default='🌿',max_length=16)
@app.put('/api/v4/profile')
def profile(p:Profile,req:Request):
    u=user(req)
    with db() as c:c.execute('INSERT INTO v4_profile VALUES(?,?,?) ON CONFLICT(owner) DO UPDATE SET avatar=excluded.avatar',(u['id'],p.avatar,''))
    return {'ok':True}
@app.post('/api/v4/read')
def read(req:Request):
    u=user(req)
    with db() as c:c.execute('INSERT INTO v4_profile VALUES(?,?,?) ON CONFLICT(owner) DO UPDATE SET read_at=excluded.read_at',(u['id'],'🌿',now()))
    return {'ok':True}
class Draft(BaseModel): title:str=Field(default='',max_length=200);note:str=Field(default='',max_length=20000)
@app.get('/api/v4/draft/{key}')
def draft_get(key:str,req:Request):
    u=user(req)
    with db() as c:r=c.execute('SELECT payload FROM v4_drafts WHERE owner=? AND key=?',(u['id'],key)).fetchone();return json.loads(r[0]) if r else {}
@app.put('/api/v4/draft/{key}')
def draft_put(key:str,p:Draft,req:Request):
    u=user(req)
    if len(key)>100:raise HTTPException(422,'Неверный ключ')
    with db() as c:c.execute('INSERT OR REPLACE INTO v4_drafts VALUES(?,?,?)',(u['id'],key,p.model_dump_json()))
    return {'ok':True}
@app.delete('/api/v4/draft/{key}')
def draft_delete(key:str,req:Request):
    u=user(req)
    with db() as c:c.execute('DELETE FROM v4_drafts WHERE owner=? AND key=?',(u['id'],key))
    return {'ok':True}
class JT(BaseModel): name:str=Field(min_length=1,max_length=100);body:str=Field(max_length=20000)
@app.post('/api/v4/journal-template')
def jt(p:JT,req:Request):
    u=user(req)
    with db() as c:c.execute('INSERT INTO v4_journal_templates VALUES(?,?,?,?)',(uid(),u['id'],p.name,p.body))
    return {'ok':True}
@app.delete('/api/v4/journal-template/{id}')
def jt_delete(id:str,req:Request):
    u=user(req)
    with db() as c:c.execute('DELETE FROM v4_journal_templates WHERE owner=? AND id=?',(u['id'],id))
    return {'ok':True}
class Well(BaseModel): bed:str='';wake:str='';quality:int=Field(default=3,ge=1,le=5);note:str=Field(default='',max_length=5000)
@app.put('/api/v4/wellbeing/{day}')
def wellbeing(day:str,p:Well,req:Request):
    u=user(req);day_ok(day)
    if not day:raise HTTPException(422,'Укажите дату')
    for t in (p.bed,p.wake):
        if t and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',t):raise HTTPException(422,'Неверное время')
    with db() as c:c.execute('INSERT OR REPLACE INTO v4_wellbeing VALUES(?,?,?,?,?,?)',(u['id'],day,p.bed,p.wake,p.quality,p.note))
    return {'ok':True}
@app.get('/api/v4/finance/{scope}')
def finance_extra(scope:str,req:Request):
    u=user(req);o=u['id'];v3.scope_ok(scope)
    with db() as c:
        seed(c,scope,o);w,args=v3.where(scope,o)
        return {'favorites':[r[0] for r in c.execute('SELECT category FROM v4_favorites WHERE owner=?',(o,))], 'templates':[dict(r)|{'payload':json.loads(r['payload'])} for r in c.execute('SELECT * FROM v4_templates WHERE scope=? AND owner=?',(scope,o))]}
@app.post('/api/v4/finance/{scope}/favorite/{id}')
def favorite(scope:str,id:str,req:Request):
    u=user(req);o=u['id'];v3.scope_ok(scope)
    with db() as c:
        v3.get_row(c,'categories',id,scope,o)
        if not c.execute('DELETE FROM v4_favorites WHERE owner=? AND category=?',(o,id)).rowcount:c.execute('INSERT INTO v4_favorites VALUES(?,?)',(o,id))
    return {'ok':True}
class FT(BaseModel): name:str=Field(min_length=1,max_length=100); transaction:str
@app.post('/api/v4/finance/{scope}/template')
def template(scope:str,p:FT,req:Request):
    u=user(req);o=u['id'];v3.scope_ok(scope)
    with db() as c:
        t=v3.get_row(c,'transactions',p.transaction,scope,o)
        if t['deleted']:raise HTTPException(422,'Операция в корзине')
        payload={k:t[k] for k in ('type','amount','account','dest','category','note')};c.execute('INSERT INTO v4_templates VALUES(?,?,?,?,?)',(uid(),o,scope,p.name,json.dumps(payload)))
    return {'ok':True}
@app.delete('/api/v4/finance/{scope}/template/{id}')
def template_del(scope:str,id:str,req:Request):
    u=user(req);v3.scope_ok(scope)
    with db() as c:c.execute('DELETE FROM v4_templates WHERE owner=? AND scope=? AND id=?',(u['id'],scope,id))
    return {'ok':True}
@app.get('/api/v4/backups')
def backups(req:Request):
    u=user(req)
    with db() as c:require_dev(c,u)
    folder=core.DB.parent/'backups';return {'files':[{'name':p.name,'size':p.stat().st_size} for p in sorted(folder.glob('*.sqlite3'),reverse=True)][:100]}
@app.post('/api/v4/backups')
def backup(req:Request):
    u=user(req)
    with db() as c:
        require_dev(c,u);folder=core.DB.parent/'backups';folder.mkdir(exist_ok=True);path=folder/('manual-'+uid()+'.sqlite3')
        with sqlite3.connect(path) as target:c.backup(target)
    return {'name':path.name}


def export_data(c,o):
    # Personal export does not expose another user's personal rows or admin data.
    result={k:[dict(r) for r in c.execute('SELECT * FROM '+table+' WHERE owner=?',(o,))] for k,table in [('profile','v4_profile'),('drafts','v4_drafts'),('wellbeing','v4_wellbeing'),('habit_marks','v4_habit_marks'),('journal_templates','v4_journal_templates'),('finance_templates','v4_templates'),('favorites','v4_favorites')]}
    result['record_meta']=[dict(r) for r in c.execute('SELECT m.* FROM v4_record_meta m JOIN records r ON r.id=m.record_id WHERE r.owner=?',(o,))]
    result['comments']=[dict(r) for r in c.execute('SELECT * FROM v4_comments WHERE owner=?',(o,))]
    result['images']=[dict(r) for r in c.execute('SELECT i.id,i.record_id,i.mime,i.created FROM v4_images i JOIN records r ON r.id=i.record_id WHERE r.owner=?',(o,))]
    return result
