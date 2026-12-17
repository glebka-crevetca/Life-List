"""Pet economy and manual finance ledger. All mutations run inside SQLite transactions."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json, re
from fastapi import HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from app import app, db, user, uid, now, day_ok, audit

SKINS=['ginger','gray','black','white','cream','chocolate','siam','tuxedo','calico','tortie']
CATALOG={}
def group(cat,items):
    for key,name,cost,icon in items: CATALOG[key]={'id':key,'name':name,'cost':cost,'icon':key,'group':cat}
group('food', [('fish','Рыбка',4,'🐟'),('pate','Паштет',5,'🥫'),('chicken','Курочка',4,'🍗'),('cookie','Печенье',2,'🍪'),('tuna','Тунец',6,'🐟'),('salmon','Лосось',8,'🍣'),('cream_treat','Молоко',5,'🥛'),('crunch','Хрустящие кусочки',3,'🍘'),('premium','Особый корм',8,'🍲'),('snack','Влажный корм',3,'🍬')])
group('wear',[('bow','Бантик',15,'🎀'),('collar','Ошейник',25,'🔔'),('scarf','Шарфик',30,'🧣'),('hat','Шапочка',40,'🧢'),('bandana','Бандана',20,'🧣'),('tie','Галстук',25,'👔'),('crown','Корона',60,'👑'),('flower','Цветок',18,'🌸'),('glasses','Очки',35,'👓'),('cape','Накидка',45,'🦸'),('ribbon','Лента',22,'🎗️'),('star','Звёздочка',30,'⭐')])
group('toy',[('yarn','Клубок',15,'🧶'),('mouse','Мышка',20,'🐭'),('wand','Удочка',30,'🎣'),('ball','Мячик',10,'⚽'),('tunnel','Тоннель',40,'🌀'),('bear','Мишка',25,'🧸'),('feather','Пёрышко',12,'🪶'),('puzzle','Головоломка',35,'🧩')])
group('furniture',[('bed','Лежанка',30,'🛏️'),('scratch','Когтеточка',60,'🪵'),('house','Домик',120,'🏠'),('tower','Комплекс',100,'🗼'),('sofa','Диванчик',80,'🛋️'),('shelf','Полочка',45,'🪜'),('basket','Корзинка',35,'🧺'),('cushion','Подушка',30,'🛏️'),('hammock','Гамак',70,'🌙'),('stool','Ступенька',30,'🪑')])
group('decor',[('plant','Растение',10,'🪴'),('rug','Коврик',25,'🟫'),('lamp','Лампа',35,'💡'),('painting','Картина',30,'🖼️'),('clock','Часы',20,'🕰️'),('flowers','Цветы',18,'💐'),('books','Книги',15,'📚'),('star_lamp','Ночник',45,'🌟'),('curtain','Шторы',30,'🪟'),('pillow','Декор-подушка',20,'💝')])
ACTIONS={'feed':('Кормление','satiety',15),'play':('Игра','mood',12),'care':('Уход','clean',15),'pet':('Погладить','mood',8),'brush':('Расчесать','clean',12),'sleep':('Отдых','energy',25),'wake':('Разбудить','energy',0),'hold':('На руки','mood',8),'call':('Позвать','mood',4)}
def credit(c,owner,key,amount,label,day=None,limit=None):
    if limit and c.execute('SELECT count(*) FROM coin_ledger WHERE owner=? AND day=? AND label=? AND amount>0',(owner,day,label)).fetchone()[0]>=limit: amount=0
    c.execute('INSERT OR IGNORE INTO coin_ledger(owner,event,amount,label,day,created) VALUES(?,?,?,?,?,?)',(owner,key,amount,label,day or date.today().isoformat(),now()))
def balance(c,owner): return c.execute('SELECT coalesce(sum(amount),0) FROM coin_ledger WHERE owner=?',(owner,)).fetchone()[0]
def reward_record(c,p,u,id):
    if p.status!='done': return
    k=p.kind; owner=(p.assignee or u['id']) if p.scope=='shared' and k=='tasks' else u['id']
    if k=='tasks': amt,label=(1,'Подзадача') if p.checklist else (2,'Задача')
    elif k=='goals': amt,label=(20,'Цель') if p.project_type=='goal' else (10,'Проект')
    elif k=='focus' and p.value and p.value>=1: amt,label=2,'Фокус'
    else: return
    # event globally unique for each record, including shared ones.
    if c.execute('SELECT 1 FROM coin_ledger WHERE event=?',('record:'+id,)).fetchone(): return
    credit(c,owner,'record:'+id,amt,label,date.today().isoformat(),3 if k=='focus' else None)
def reward_habit(c,owner,id,day,state):
    if state in ('done','minimum'): credit(c,owner,'habit:'+id+':'+day,1,'Привычка',date.today().isoformat(),5)
def reward_daily(c,owner,day,evening):
    if evening.strip(): credit(c,owner,'daily:'+owner+':'+day,3,'Итоги дня')

def achievement_rewards(c, historical=False):
    counts=c.execute('SELECT count(*),count(DISTINCT owner) FROM pet_actions').fetchone()
    owned=c.execute('SELECT 1 FROM pet_inventory WHERE qty>0').fetchone()
    for key,label,amount,done in [('first','Первая забота',5,counts[0]>=1),('together','Забота вдвоём',10,counts[1]>=2),('ten','Десять действий',10,counts[0]>=10),('gift','Первый подарок',5,bool(owned))]:
        if not done:continue
        # Mark global achievement once; only existing users receive a bonus.
        if not c.execute('INSERT OR IGNORE INTO pet_achievement_claims VALUES(?)',(key,)).rowcount:continue
        if not historical:
            for r in c.execute('SELECT id FROM users').fetchall():credit(c,r[0],'achievement:'+key+':'+r[0],amount,'Достижение: '+label)

def migrate(c):
    # Caller owns transaction; no executescript (implicit commit).
    statements=[
    'CREATE TABLE IF NOT EXISTS coin_ledger(owner TEXT NOT NULL REFERENCES users(id), event TEXT PRIMARY KEY, amount INTEGER NOT NULL, label TEXT NOT NULL, day TEXT NOT NULL, created TEXT NOT NULL)',
    "CREATE TABLE IF NOT EXISTS pet_v3(id INTEGER PRIMARY KEY CHECK(id=1),skin TEXT DEFAULT 'chocolate',room TEXT DEFAULT 'olive',wear TEXT DEFAULT '',sleeping INTEGER DEFAULT 0,satiety INTEGER DEFAULT 50,mood INTEGER DEFAULT 50,clean INTEGER DEFAULT 50,energy INTEGER DEFAULT 70,shared_coins INTEGER DEFAULT 0,slots TEXT DEFAULT '{}')",
    'CREATE TABLE IF NOT EXISTS pet_inventory(item TEXT PRIMARY KEY,qty INTEGER NOT NULL CHECK(qty>=0))',
    'CREATE TABLE IF NOT EXISTS pet_achievement_claims(key TEXT PRIMARY KEY)',
    'CREATE TABLE IF NOT EXISTS pet_album(id TEXT PRIMARY KEY,owner TEXT,name TEXT,snapshot TEXT,created TEXT)',
    'CREATE TABLE IF NOT EXISTS pet_events(id TEXT PRIMARY KEY,owner TEXT,action TEXT,created TEXT)',
    'CREATE TABLE IF NOT EXISTS finance_accounts(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,color TEXT NOT NULL,icon TEXT NOT NULL,opening INTEGER NOT NULL,archived INTEGER DEFAULT 0)',
    'CREATE TABLE IF NOT EXISTS finance_categories(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,type TEXT NOT NULL,color TEXT NOT NULL,icon TEXT NOT NULL,parent TEXT,archived INTEGER DEFAULT 0)',
    'CREATE TABLE IF NOT EXISTS finance_transactions(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,type TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),account TEXT NOT NULL REFERENCES finance_accounts(id),dest TEXT REFERENCES finance_accounts(id),category TEXT REFERENCES finance_categories(id),day TEXT NOT NULL,note TEXT NOT NULL,deleted INTEGER DEFAULT 0,legacy TEXT UNIQUE,version INTEGER DEFAULT 1)',
    'CREATE TABLE IF NOT EXISTS finance_budgets(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,category TEXT NOT NULL REFERENCES finance_categories(id),month TEXT NOT NULL,amount INTEGER NOT NULL)',
    'CREATE TABLE IF NOT EXISTS finance_goals(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,target INTEGER NOT NULL,deadline TEXT NOT NULL,wishlist TEXT)',
    'CREATE TABLE IF NOT EXISTS finance_goal_logs(id TEXT PRIMARY KEY,goal TEXT NOT NULL REFERENCES finance_goals(id) ON DELETE CASCADE,owner TEXT NOT NULL,amount INTEGER NOT NULL,day TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS finance_recurring(id TEXT PRIMARY KEY,owner TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,amount INTEGER NOT NULL,day TEXT NOT NULL,account TEXT NOT NULL REFERENCES finance_accounts(id),category TEXT REFERENCES finance_categories(id),period TEXT NOT NULL,subscription INTEGER NOT NULL)',
    'CREATE TABLE IF NOT EXISTS prefs_v3(owner TEXT PRIMARY KEY,density TEXT DEFAULT \'normal\',shadows INTEGER DEFAULT 1,decor INTEGER DEFAULT 1,sound INTEGER DEFAULT 0)',
    ]
    for s in statements:c.execute(s)
    if c.execute('PRAGMA user_version').fetchone()[0]>=3: return
    c.execute('INSERT OR IGNORE INTO pet_v3(id) VALUES(1)')
    for k,col in [('feed','satiety'),('play','mood'),('care','clean')]:
        count=c.execute('SELECT count(*) FROM pet_actions WHERE action=?',(k,)).fetchone()[0];c.execute(f'UPDATE pet_v3 SET {col}=?',(min(100,50+count*10),))
    c.execute('INSERT OR IGNORE INTO pet_inventory SELECT item,1 FROM purchases')
    for r in c.execute('SELECT * FROM pet_actions').fetchall():
        c.execute('INSERT OR IGNORE INTO pet_events VALUES(?,?,?,?)',(r['id'],r['owner'],ACTIONS.get(r['action'],(r['action'],))[0],r['created']))
    for u in c.execute('SELECT id FROM users').fetchall():
        o=u[0]; n=c.execute('SELECT count(*) FROM awards WHERE owner=?',(o,)).fetchone()[0]; spent=c.execute('SELECT coalesce(sum(cost),0) FROM purchases WHERE owner=?',(o,)).fetchone()[0]
        credit(c,o,'legacy:'+o,n-spent,'Баланс v0.2')
    # Mark historical rewards without changing balance. Existing unfinished records earn normally.
    for r in c.execute("SELECT id,owner FROM records WHERE status='done' AND kind IN ('tasks','goals','focus') UNION SELECT record_id,owner FROM awards").fetchall():credit(c,r[1],'record:'+r[0],0,'История v0.2')
    for r in c.execute("SELECT h.record_id,h.day,r.owner FROM habit_logs h JOIN records r ON r.id=h.record_id WHERE h.state IN ('done','minimum')").fetchall():credit(c,r[2],'habit:'+r[0]+':'+r[1],0,'История v0.2')
    for r in c.execute("SELECT owner,day FROM daily_state WHERE trim(evening)!=''").fetchall():credit(c,r[0],'daily:'+r[0]+':'+r[1],0,'История v0.2')
    for r in c.execute("SELECT * FROM records WHERE kind='finances' AND value IS NOT NULL AND value!=0").fetchall():
        o=r['owner']; a='legacy-account:'+o; typ='income' if r['value']>0 else 'expense'; cat='legacy-'+typ+':'+o
        amount=int((Decimal(str(abs(r['value'])))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        if not amount: continue
        c.execute('INSERT OR IGNORE INTO finance_accounts(id,owner,scope,name,color,icon,opening) VALUES(?,?,?,?,?,?,0)',(a,o,'personal','Импортировано из v0.2','#828d59','📥'))
        c.execute('INSERT OR IGNORE INTO finance_categories(id,owner,scope,name,type,color,icon) VALUES(?,?,?,?,?,?,?)',(cat,o,'personal','Импортировано из v0.2',typ,'#a5a5a5','📥'))
        c.execute('INSERT OR IGNORE INTO finance_transactions(id,owner,scope,type,amount,account,category,day,note,deleted,legacy) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(uid(),o,'personal',typ,amount,a,cat,r['day'] or (r['created'] or now())[:10],r['title']+'\n'+r['note'],int(bool(r['deleted_at'])),r['id']))
    achievement_rewards(c,True)
    c.execute('PRAGMA user_version=3')

class PetPrefs(BaseModel): skin:str|None=None; room:str|None=None; wear:str|None=None; slot:str|None=None; item:str|None=None; wear_slot:str|None=None; rest:bool|None=None; lights:bool|None=None; curtains:bool|None=None; favorite:str|None=None
class Item(BaseModel): item:str; shared:bool=False
class MoveCoins(BaseModel): amount:int=Field(ge=1,le=100000)
class Interaction(BaseModel): action:str; item:str|None=None

def pet_data(c,o):
    p=dict(c.execute('SELECT * FROM pet_v3 WHERE id=1').fetchone());p['slots']=json.loads(p['slots']);inv={r[0]:r[1] for r in c.execute('SELECT item,qty FROM pet_inventory')};p['inventory']=inv
    p['achievements']=[{'name':label,'done':bool(c.execute('SELECT 1 FROM pet_achievement_claims WHERE key=?',(key,)).fetchone())} for key,label in [('first','Первая забота'),('together','Забота вдвоём'),('ten','Десять действий'),('gift','Первый подарок')]];p['catalog']=list(CATALOG.values());p['coins']=balance(c,o);p['history']=[dict(r) for r in c.execute('SELECT amount,label,created FROM coin_ledger WHERE owner=? AND amount!=0 ORDER BY created DESC LIMIT 100',(o,))];p['album']=[dict(r) for r in c.execute('SELECT id,name,snapshot,created FROM pet_album ORDER BY created DESC LIMIT 40')];p['events']=[dict(r) for r in c.execute('SELECT e.action,e.created,u.name FROM pet_events e JOIN users u ON u.id=e.owner ORDER BY e.created DESC LIMIT 30')];import v5;return v5.augment(c,p,o)
@app.get('/api/v3/pet')
def pet_get(req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');return pet_data(c,u['id'])
@app.patch('/api/v3/pet')
def pet_config(p:PetPrefs,req:Request):
    import v5
    return v5.config(p,req)
@app.post('/api/v3/pet/buy')
def buy_item(p:Item,req:Request):
    u=user(req);o=u['id'];item=CATALOG.get(p.item)
    if not item:raise HTTPException(422,'Нет такого предмета')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');qty=c.execute('SELECT qty FROM pet_inventory WHERE item=?',(p.item,)).fetchone()
        if (item['group']=='wear' or p.item in ('comb','soft_brush','massage_brush','premium_brush','towel')) and qty and qty[0]:raise HTTPException(409,'Уже приобретено')
        if p.shared:
            if c.execute('SELECT shared_coins FROM pet_v3').fetchone()[0]<item['cost']:raise HTTPException(409,'Недостаточно монет в копилке')
            c.execute('UPDATE pet_v3 SET shared_coins=shared_coins-?',(item['cost'],))
        else:
            if balance(c,o)<item['cost']:raise HTTPException(409,'Недостаточно монет')
            credit(c,o,'buy:'+uid(),-item['cost'],'Покупка: '+item['name'])
        c.execute('INSERT INTO pet_inventory VALUES(?,1) ON CONFLICT(item) DO UPDATE SET qty=qty+1',(p.item,));audit(c,u,'shared','Куплено для питомца',item['name']);achievement_rewards(c)
    return {'ok':True}
@app.post('/api/v3/pet/deposit')
def deposit(p:MoveCoins,req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if balance(c,u['id'])<p.amount:raise HTTPException(409,'Недостаточно монет')
        credit(c,u['id'],'deposit:'+uid(),-p.amount,'В общую копилку');c.execute('UPDATE pet_v3 SET shared_coins=shared_coins+?',(p.amount,));audit(c,u,'shared','Взнос в копилку',str(p.amount)+' монет')
    return {'ok':True}
@app.post('/api/v3/pet/action')
def interact(p:Interaction,req:Request):
    import v5
    return v5.action(p,req)
@app.post('/api/v3/pet/album')
def album(req:Request):
    u=user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');p=pet_data(c,u['id']);snap={k:p[k] for k in ('skin','room','wear','slots','sleeping','equipment','sleep_item','lights','curtains')};name=c.execute('SELECT name FROM pet').fetchone()[0]
        c.execute('INSERT INTO pet_album VALUES(?,?,?,?,?)',(uid(),u['id'],name,json.dumps(snap),now()))
    return {'ok':True}
@app.delete('/api/v3/pet/album/{id}')
def album_delete(id:str,req:Request):
    user(req)
    with db() as c:c.execute('DELETE FROM pet_album WHERE id=?',(id,))
    return {'ok':True}
class Pref(BaseModel): density:str='normal';shadows:bool=True;decor:bool=True;sound:bool=False
@app.get('/api/v3/prefs')
def prefs_get(req:Request):
    u=user(req)
    with db() as c:r=c.execute('SELECT * FROM prefs_v3 WHERE owner=?',(u['id'],)).fetchone();return dict(r) if r else Pref().model_dump()
@app.put('/api/v3/prefs')
def prefs_set(p:Pref,req:Request):
    u=user(req)
    if p.density not in ('normal','compact'):raise HTTPException(422,'Неверная плотность')
    with db() as c:c.execute('INSERT OR REPLACE INTO prefs_v3 VALUES(?,?,?,?,?)',(u['id'],p.density,p.shadows,p.decor,p.sound))
    return {'ok':True}

# Finance API: scope is enforced for every foreign key, not merely the selected view.
class Account(BaseModel):
    name:str=Field(min_length=1,max_length=80); color:str='#828d59'; icon:str='💳'; opening:int=Field(default=0,ge=-10**12,le=10**12); archived:bool=False
class Category(BaseModel):
    name:str=Field(min_length=1,max_length=80); type:str; color:str='#828d59'; icon:str='📁'; parent:str|None=None; archived:bool=False
class Tx(BaseModel):
    type:str; amount:int=Field(gt=0,le=10**12); account:str; dest:str|None=None; category:str|None=None; day:str; note:str=Field(default='',max_length=3000); version:int|None=None
class Budget(BaseModel): category:str; month:str; amount:int=Field(gt=0,le=10**12)
class Goal(BaseModel): name:str=Field(min_length=1,max_length=100); target:int=Field(gt=0,le=10**12); deadline:str=''; wishlist:str|None=None
class GoalLog(BaseModel): amount:int=Field(ge=-10**12,le=10**12); day:str
class Recurring(BaseModel): name:str=Field(min_length=1,max_length=100); amount:int=Field(gt=0,le=10**12); day:str; account:str; category:str|None=None; period:str='monthly'; subscription:bool=False
TABLES={'accounts':'finance_accounts','categories':'finance_categories','transactions':'finance_transactions','budgets':'finance_budgets','goals':'finance_goals','recurring':'finance_recurring'}
MODELS={'accounts':Account,'categories':Category,'transactions':Tx,'budgets':Budget,'goals':Goal,'recurring':Recurring}
def scope_ok(scope):
    if scope not in ('personal','shared'):raise HTTPException(422,'Неверное пространство')
def where(scope,o):return ('scope=?'+(' AND owner=?' if scope=='personal' else ''),(scope,o) if scope=='personal' else (scope,))
def get_row(c,k,id,scope,o):
    w,args=where(scope,o);r=c.execute(f'SELECT * FROM {TABLES[k]} WHERE id=? AND {w}',(id,*args)).fetchone()
    if not r:raise HTTPException(404,'Запись не найдена')
    return r
def finance_data(c,scope,o):
    w,args=where(scope,o);result={k:[dict(r) for r in c.execute(f'SELECT * FROM {table} WHERE {w}',args)] for k,table in TABLES.items()}
    ids=[r['id'] for r in result['goals']]; result['goal_logs']=[dict(r) for r in c.execute('SELECT * FROM finance_goal_logs WHERE goal IN ('+','.join('?' for _ in ids)+')',ids)] if ids else []
    for a in result['accounts']:
        v=a['opening']
        for t in result['transactions']:
            if t['deleted']:continue
            if t['account']==a['id']:v+=t['amount'] if t['type']=='income' else -t['amount']
            if t['type']=='transfer' and t['dest']==a['id']:v+=t['amount']
        a['balance']=v
    return result
@app.get('/api/v3/finance/{scope}')
def finance_get(scope:str,req:Request):
    u=user(req);scope_ok(scope)
    with db() as c:
        from v4 import seed
        seed(c,scope,u['id']);return finance_data(c,scope,u['id'])
def validate_fin(c,k,p,scope,o,id):
    if hasattr(p,'name') and not p.name.strip():raise HTTPException(422,'Введите название')
    if hasattr(p,'color') and (not re.fullmatch(r'#[0-9a-fA-F]{6}',p.color) or len(p.icon)>16):raise HTTPException(422,'Неверный цвет или иконка')
    if k=='categories':
        if p.type not in ('income','expense'):raise HTTPException(422,'Тип категории')
        if id:
            old=get_row(c,k,id,scope,o)
            if old['type']!=p.type:raise HTTPException(422,'Тип существующей категории нельзя менять')
        if p.parent:
            parent=get_row(c,k,p.parent,scope,o)
            if parent['parent'] or parent['type']!=p.type or p.parent==id or (id and c.execute('SELECT 1 FROM finance_categories WHERE parent=?',(id,)).fetchone()):raise HTTPException(422,'Допустим один уровень подкатегорий')
    if k in ('transactions','recurring'):
        if not day_ok(p.day):raise HTTPException(422,'Укажите дату')
        get_row(c,'accounts',p.account,scope,o)
        if k=='transactions':
            if p.type not in ('income','expense','transfer'):raise HTTPException(422,'Тип операции')
            if p.type=='transfer':
                if not p.dest or p.dest==p.account or p.category:raise HTTPException(422,'Выберите два разных счёта без категории')
                get_row(c,'accounts',p.dest,scope,o)
            elif p.dest:raise HTTPException(422,'Получатель только для перевода')
        elif p.period not in ('weekly','monthly','yearly'):raise HTTPException(422,'Период')
        if p.category:
            cat=get_row(c,'categories',p.category,scope,o)
            if cat['type']!=(p.type if k=='transactions' else 'expense'):raise HTTPException(422,'Категория другого типа')
    if k=='budgets':
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',p.month) or not day_ok(p.month+'-01'):raise HTTPException(422,'Неверный месяц')
        if get_row(c,'categories',p.category,scope,o)['type']!='expense':raise HTTPException(422,'Бюджет только для расходов')
        w,args=where(scope,o)
        if c.execute(f'SELECT 1 FROM finance_budgets WHERE {w} AND category=? AND month=? AND id!=?',(*args,p.category,p.month,id or '')).fetchone():raise HTTPException(409,'Бюджет категории уже существует')
    if k=='goals':
        day_ok(p.deadline)
        if p.wishlist and not c.execute("SELECT 1 FROM records WHERE id=? AND scope=? AND (owner=? OR scope='shared') AND kind='wishlist' AND deleted_at IS NULL",(p.wishlist,scope,o)).fetchone():raise HTTPException(422,'Желание не найдено')

def parse_fin(kind,data):
    if kind not in MODELS:raise HTTPException(404,'Неизвестный раздел')
    try:return MODELS[kind](**data)
    except (ValueError,TypeError):raise HTTPException(422,'Проверьте заполненные поля')
@app.post('/api/v3/finance/{scope}/{kind}')
def finance_create(scope:str,kind:str,data:dict,req:Request):
    u=user(req);o=u['id'];scope_ok(scope);p=parse_fin(kind,data);id=uid()
    with db() as c:
        c.execute('BEGIN IMMEDIATE');validate_fin(c,kind,p,scope,o,None);v=p.model_dump(exclude={'version'});keys=['id','owner','scope',*v];vals=[id,o,scope,*v.values()];c.execute(f'INSERT INTO {TABLES[kind]} ('+','.join(keys)+') VALUES('+','.join('?' for _ in keys)+')',vals)
        if scope=='shared':
            import app as core
            core.v81.shared_created(c,u,id,'Добавлена запись в общих финансах','finances')
    return {'id':id}
@app.put('/api/v3/finance/{scope}/{kind}/{id}')
def finance_update(scope:str,kind:str,id:str,data:dict,req:Request):
    u=user(req);o=u['id'];scope_ok(scope);p=parse_fin(kind,data)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=get_row(c,kind,id,scope,o);validate_fin(c,kind,p,scope,o,id);v=p.model_dump(exclude={'version'})
        if kind=='transactions' and (r['deleted'] or r['version']!=p.version):raise HTTPException(409,'Операция изменилась или находится в корзине')
        c.execute(f'UPDATE {TABLES[kind]} SET '+','.join(k+'=?' for k in v)+(',version=version+1' if kind=='transactions' else '')+' WHERE id=?',(*v.values(),id))
    return {'ok':True}
@app.delete('/api/v3/finance/{scope}/{kind}/{id}')
def finance_delete(scope:str,kind:str,id:str,req:Request):
    u=user(req);scope_ok(scope)
    if kind not in TABLES:raise HTTPException(404,'Неизвестный раздел')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');get_row(c,kind,id,scope,u['id'])
        if kind=='transactions':c.execute('UPDATE finance_transactions SET deleted=1,version=version+1 WHERE id=?',(id,))
        elif kind in ('accounts','categories'):c.execute(f'UPDATE {TABLES[kind]} SET archived=1 WHERE id=?',(id,))
        else:c.execute(f'DELETE FROM {TABLES[kind]} WHERE id=?',(id,))
    return {'ok':True}
@app.post('/api/v3/finance/{scope}/transactions/{id}/restore')
def finance_restore(scope:str,id:str,req:Request):
    u=user(req);scope_ok(scope)
    with db() as c:
        get_row(c,'transactions',id,scope,u['id']);c.execute('UPDATE finance_transactions SET deleted=0,version=version+1 WHERE id=?',(id,))
    return {'ok':True}
@app.post('/api/v3/finance/{scope}/goals/{id}/log')
def finance_log(scope:str,id:str,p:GoalLog,req:Request):
    u=user(req);scope_ok(scope);day_ok(p.day)
    if not p.day or not p.amount:raise HTTPException(422,'Введите сумму и дату')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');get_row(c,'goals',id,scope,u['id']);total=c.execute('SELECT coalesce(sum(amount),0) FROM finance_goal_logs WHERE goal=?',(id,)).fetchone()[0]
        if total+p.amount<0:raise HTTPException(422,'Накопления не могут быть отрицательными')
        c.execute('INSERT INTO finance_goal_logs VALUES(?,?,?,?,?)',(uid(),id,u['id'],p.amount,p.day))
    return {'ok':True}
@app.post('/api/v3/finance/{scope}/recurring/{id}/confirm')
def recurring_confirm(scope:str,id:str,req:Request):
    from app import next_date
    u=user(req);scope_ok(scope)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=get_row(c,'recurring',id,scope,u['id']);key='recurring:'+id+':'+r['day'];d=date.fromisoformat(r['day'])
        if d>date.today():raise HTTPException(422,'Дата платежа ещё не наступила')
        if r['period']=='yearly':
            import calendar
            nxt=date(d.year+1,d.month,min(d.day,calendar.monthrange(d.year+1,d.month)[1])).isoformat()
        else:nxt=next_date(r['day'],r['period'])
        tid=uid();added=c.execute('INSERT OR IGNORE INTO finance_transactions(id,owner,scope,type,amount,account,category,day,note,legacy) VALUES(?,?,?,?,?,?,?,?,?,?)',(tid,u['id'],scope,'expense',r['amount'],r['account'],r['category'],r['day'],r['name'],key)).rowcount
        c.execute('UPDATE finance_recurring SET day=? WHERE id=?',(nxt,id))
        if added and scope=='shared':
            import app as core
            core.v81.shared_created(c,u,tid,'Добавлена запись в общих финансах','finances')
    return {'ok':True}
@app.get('/api/v3/finance/{scope}/csv')
def finance_csv(scope:str,req:Request):
    import csv,io
    u=user(req);scope_ok(scope)
    with db() as c:d=finance_data(c,scope,u['id'])
    names={r['id']:r['name'] for r in d['accounts']+d['categories']};out=io.StringIO();w=csv.writer(out,delimiter=';');w.writerow(['Дата','Тип','Сумма, RUB','Счёт','Получатель','Категория','Комментарий'])
    def clean(s):return "'"+s if s and s.lstrip().startswith(('=','+','-','@')) else s
    for t in sorted(d['transactions'],key=lambda x:x['day'],reverse=True):
        if not t['deleted']:w.writerow([t['day'],t['type'],f"{Decimal(t['amount'])/100:.2f}",*[clean(names.get(t[k],'')) for k in ('account','dest','category')],clean(t['note'])])
    return Response('\ufeff'+out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="finance.csv"'})
