"""Server-authoritative pet simulation. All writes occur under BEGIN IMMEDIATE."""
import json,time,math
from collections import Counter
from datetime import date
from fastapi import HTTPException,Request
from pydantic import BaseModel
import v3
from app import app,db,user,uid,now
C=v3.CATALOG

def add(group, entries):
    for k,n,p in entries:C[k]=dict(id=k,name=n,cost=p,icon=k,group=group)
add('food',[('dry','Сухой корм',2)])
add('toy',[('butterfly','Интерактивная бабочка',45),('track','Трек с шариком',55)])
add('care',[('comb','Базовая расчёска',10),('soft_brush','Мягкая щётка',25),('massage_brush','Массажная щётка',40),('premium_brush','Премиальная щётка',60),('wipes','Влажные салфетки',2),('shampoo','Обычный шампунь',4),('soft_shampoo','Мягкий шампунь',6),('fur_shampoo','Шампунь для шёрстки',8),('premium_shampoo','Премиальный шампунь',12),('spray','Спрей для шёрстки',3),('towel','Полотенце',12)])
add('wear',[(k,n,p) for k,n,p in [('hat_pink','Розовая шапочка',40),('hat_olive','Оливковая шапочка',40),('pom_hat','Шапка с помпоном',45),('beret','Берет',30),('panama','Панама',30),('wizard_hat','Шляпа волшебника',55),('round_glasses','Круглые очки',35),('heart_glasses','Очки-сердечки',40),('sun_glasses','Солнечные очки',40),('striped_scarf','Шарфик в полоску',35),('wizard_cape','Плащ волшебника',55),('raincoat','Дождевик',45),('vest','Жилетка',40),('bowtie','Бабочка',25),('dot_bandana','Бандана в горошек',25)]])
add('decor',[(k,n,25) for k,n in [('rug_pink','Пудровый коврик'),('rug_lavender','Лавандовый коврик'),('rug_flower','Коврик-цветок'),('rug_woven','Плетёный коврик'),('rug_paws','Коврик с лапками'),('rug_heart','Коврик-сердце'),('rug_stars','Звёздный коврик'),('rug_check','Шахматный коврик')]]+ [('curtain_pink','Розовые шторы',30),('painting_moon','Картина с луной',30),('plant_cactus','Кактус',15),('lamp_pink','Розовая лампа',35)])
FOOD=dict(dry=(12,0),cookie=(5,5),crunch=(10,4),snack=(18,2),fish=(22,3),chicken=(24,2),pate=(28,4),cream_treat=(12,8),tuna=(32,5),salmon=(40,7),premium=(45,5))
TOYS=dict(ball=(10,2),feather=(12,3),yarn=(15,3),mouse=(20,4),bear=(24,2),wand=(28,5),puzzle=(32,3),tunnel=(36,6),butterfly=(40,5),track=(45,4))
BRUSH=dict(comb=(8,2),soft_brush=(14,4),massage_brush=(20,6),premium_brush=(28,8))
CARE=dict(wipes=10,shampoo=22,soft_shampoo=32,fur_shampoo=40,premium_shampoo=55,spray=12)
BEDS=dict(cushion=10,bed=13,basket=14,hammock=16,sofa=17,house=20,pillow=10)
FURN=dict(scratch=18,tower=30,shelf=12,stool=8)
WEAR={k:'head' for k in ('hat','bandana','crown','flower','ribbon','star','hat_pink','hat_olive','pom_hat','beret','panama','wizard_hat','dot_bandana')}
WEAR.update({k:'face' for k in ('glasses','round_glasses','heart_glasses','sun_glasses')});WEAR.update({k:'neck' for k in ('bow','collar','scarf','tie','striped_scarf','bowtie')});WEAR.update({k:'body' for k in ('cape','wizard_cape','raincoat','vest')})
ZONES={'left':'furniture','right':'furniture','toy1':'toy','toy2':'toy','toy3':'toy','rug':'rug','curtain':'curtain','picture1':'painting','picture2':'painting','clock':'clock','lamp1':'lamp','lamp2':'lamp','plant1':'plant','plant2':'plant','shelf1':'small','shelf2':'small','shelf3':'small'}
def decor_type(k):
    for prefix in ('rug','curtain','painting','clock','lamp','plant'):
        if k.startswith(prefix):return prefix
    return {'star_lamp':'lamp','flowers':'plant'}.get(k,'small')
for k,x in C.items():
    g=x['group'];x['consumable']=k in FOOD or k in CARE
    x['zone_type']=decor_type(k) if g=='decor' else g
    x['wear_slot']=WEAR.get(k,'')
    x['effect']= ('+'+str(FOOD[k][0])+' сытость · +'+str(FOOD[k][1])+' настроение') if k in FOOD else ('+'+str(TOYS[k][0])+' настроение · −'+str(TOYS[k][1])+' энергия') if k in TOYS else ('+'+str(BRUSH[k][0])+' чистота · +'+str(BRUSH[k][1])+' настроение') if k in BRUSH else ('+'+str(CARE[k])+' чистота') if k in CARE else ('+'+str(BEDS[k])+' энергии/ч') if k in BEDS else ('+'+str(FURN[k])+' настроение') if k in FURN else 'Аксессуар / оформление'

def bonus(c,o):v3.credit(c,o,'v05-welcome:'+o,50,'Стартовый бонус v0.5')
def inventory(c):return dict(c.execute('SELECT item,qty FROM pet_inventory').fetchall())
def clean_slots(sl,inv):
    out={};used=Counter()
    for z,k in sl.items():
        if k not in C:continue
        if z=='toy':z='toy1'
        if z=='decor':z=next((a for a,b in ZONES.items() if b==C[k]['zone_type'] and a not in out),'')
        if z in ZONES and ZONES[z]==C[k]['zone_type'] and z not in out and used[k]<inv.get(k,0):out[z]=k;used[k]+=1
    return out

def migrate(c):
    c.execute("CREATE TABLE IF NOT EXISTS pet_v5(id INTEGER PRIMARY KEY CHECK(id=1),last REAL NOT NULL,stats TEXT NOT NULL,equipment TEXT NOT NULL,rest INTEGER DEFAULT 0,sleep_item TEXT DEFAULT '',favorites TEXT DEFAULT '{}',busy_until REAL DEFAULT 0,pending TEXT DEFAULT '{}',lights INTEGER DEFAULT 1,curtains INTEGER DEFAULT 1)")
    c.execute('CREATE TABLE IF NOT EXISTS pet_v5_presets(id TEXT PRIMARY KEY,kind TEXT,name TEXT,payload TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS pet_v5_reserve(day TEXT PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS pet_v5_used(action TEXT,item TEXT,PRIMARY KEY(action,item))')
    if not c.execute('SELECT 1 FROM pet_v5').fetchone():
        p=dict(c.execute('SELECT * FROM pet_v3').fetchone());eq={WEAR[p['wear']]:p['wear']} if p['wear'] in WEAR else {}
        c.execute('INSERT INTO pet_v5(id,last,stats,equipment) VALUES(1,?,?,?)',(time.time(),json.dumps({k:float(p[k]) for k in ('satiety','mood','clean','energy')}),json.dumps(eq)))
        inv=inventory(c);sl=clean_slots(json.loads(p['slots']),inv)
        c.execute('UPDATE pet_v3 SET slots=? WHERE id=1',(json.dumps(sl),))
        for key,done in [('new_home',bool(sl)),('playroom',sum(z.startswith('toy') for z in sl)>=3),('collector',sum(q>0 for q in inv.values())>=10),('family_album',c.execute('SELECT count(*) FROM pet_album').fetchone()[0]>=3)]:
            if done:c.execute('INSERT OR IGNORE INTO pet_achievement_claims VALUES(?)',('v05:'+key,))
    for r in c.execute('SELECT id FROM users'):bonus(c,r[0])
    if c.execute('PRAGMA user_version').fetchone()[0]<5:c.execute('PRAGMA user_version=5')

def advance(c,t=None):
    t=time.time() if t is None else t
    s=dict(c.execute('SELECT * FROM pet_v5').fetchone());p=dict(c.execute('SELECT * FROM pet_v3').fetchone());stats=json.loads(s['stats']);pending=json.loads(s['pending']);t=max(t,s['last'])
    def elapsed(end):
        h=max(0,end-s['last'])/3600
        if not s['rest']:
            rates={'satiety':-1.375 if p['sleeping'] else -2.75,'mood':0 if p['sleeping'] else -2.5,'clean':-1.25 if p['sleeping'] else -2.5,'energy':BEDS.get(s['sleep_item'],8) if p['sleeping'] else -2.9}
            for k,r in rates.items():stats[k]=max(0,min(100,stats[k]+h*r))
        s['last']=end
    if pending and t>=s['busy_until']:
        elapsed(max(s['last'],s['busy_until']))
        for k,v in pending.get('delta',{}).items():stats[k]=max(0,min(100,stats[k]+v))
        c.execute('INSERT OR IGNORE INTO pet_v5_used VALUES(?,?)',(pending.get('action',''),pending.get('item','')))
        pending={};s['busy_until']=0
    elapsed(t)
    c.execute('UPDATE pet_v5 SET last=?,stats=?,pending=?,busy_until=? WHERE id=1',(t,json.dumps(stats),json.dumps(pending),s['busy_until']))
    c.execute('UPDATE pet_v3 SET satiety=?,mood=?,clean=?,energy=? WHERE id=1',tuple(round(stats[k],2) for k in ('satiety','mood','clean','energy')))
    s.update(stats=stats,pending=pending,equipment=json.loads(s['equipment']),favorites=json.loads(s['favorites']));return s,p

def achievements5(c,s,p):
    sl=p['slots'];inv=p['inventory'];used=dict(c.execute("SELECT action,count(*) FROM pet_v5_used GROUP BY action").fetchall())
    presets=dict(c.execute('SELECT kind,count(*) FROM pet_v5_presets GROUP BY kind').fetchall())
    conditions=[('new_home','Новый дом',bool(sl)),('fashion','Модник',bool(presets.get('wear'))),('playroom','Игровая комната',sum(z.startswith('toy') for z in sl)>=3),('gourmet','Маленький гурман',used.get('feed',0)>=5),('sweet_sleep','Сладкий сон',bool(c.execute("SELECT 1 FROM pet_v5_used WHERE action='sleep' AND item!=''").fetchone())),('clean_paws','Чистые лапки',used.get('care',0)>=2),('designer','Дизайнер',bool(presets.get('room'))),('collector','Коллекционер',sum(q>0 for q in inv.values())>=10),('family_album','Семейный альбом',len(p['album'])>=3)]
    result=[]
    for key,label,done in conditions:
        key='v05:'+key
        if done and c.execute('INSERT OR IGNORE INTO pet_achievement_claims VALUES(?)',(key,)).rowcount:
            for r in c.execute('SELECT id FROM users').fetchall():v3.credit(c,r[0],'achievement:'+key+':'+r[0],5,'Достижение: '+label)
        result.append({'name':label,'done':bool(c.execute('SELECT 1 FROM pet_achievement_claims WHERE key=?',(key,)).fetchone())})
    return result

def augment(c,p,o):
    s,_=advance(c);p.update({k:round(v,1) for k,v in s['stats'].items()});p.update({k:s[k] for k in ('equipment','rest','sleep_item','favorites','busy_until','pending','lights','curtains')});p['achievements']+=achievements5(c,s,p);p['coins']=v3.balance(c,o);p['history']=[dict(r) for r in c.execute('SELECT amount,label,created FROM coin_ledger WHERE owner=? AND amount!=0 ORDER BY created DESC LIMIT 100',(o,))];p['zones']=ZONES;p['presets']=[dict(r) for r in c.execute('SELECT * FROM pet_v5_presets')];p['reserve_available']=not c.execute('SELECT 1 FROM pet_v5_reserve WHERE day=?',(date.today().isoformat(),)).fetchone() and not any(p['inventory'].get(k,0) for k in FOOD) and p['shared_coins']<2 and all(v3.balance(c,r[0])<2 for r in c.execute('SELECT id FROM users'));return p

def config(p,req):
    user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');s,old=advance(c);inv=inventory(c);sl=json.loads(old['slots']);eq=s['equipment']
        if p.skin is not None:
            if p.skin not in v3.SKINS:raise HTTPException(422,'Неверная расцветка')
            c.execute('UPDATE pet_v3 SET skin=?',(p.skin,))
        if p.room is not None:
            if p.room not in ('olive','pink','lavender','garden'):raise HTTPException(422,'Неверная комната')
            c.execute('UPDATE pet_v3 SET room=?',(p.room,))
        if p.wear is not None or p.wear_slot is not None:
            k=p.wear or '';z=p.wear_slot or WEAR.get(k)
            if not z and not k:eq={}
            elif z not in ('head','face','neck','body') or (k and (WEAR.get(k)!=z or not inv.get(k))):raise HTTPException(422,'Аксессуар не подходит или не куплен')
            elif k:eq[z]=k
            else:eq.pop(z,None)
            c.execute('UPDATE pet_v5 SET equipment=?',(json.dumps(eq),));c.execute('UPDATE pet_v3 SET wear=?',(next(iter(eq.values()),''),))
        if p.slot is not None:
            z='toy1' if p.slot=='toy' else p.slot;k=p.item or ''
            if z not in ZONES or (k and (k not in C or C[k]['zone_type']!=ZONES[z] or not inv.get(k))):raise HTTPException(422,'Предмет не подходит зоне')
            if k:sl[z]=k
            else:sl.pop(z,None)
            if any(n>inv.get(i,0) for i,n in Counter(sl.values()).items()):raise HTTPException(409,'Нет свободного экземпляра')
            if old['sleeping'] and s['sleep_item'] and s['sleep_item'] not in sl.values():raise HTTPException(409,'Сначала разбудите питомца')
            c.execute('UPDATE pet_v3 SET slots=?',(json.dumps(sl),))
        for k in ('rest','lights','curtains'):
            if getattr(p,k) is not None:c.execute('UPDATE pet_v5 SET '+k+'=?',(int(getattr(p,k)),))
        if p.favorite is not None:
            k=p.item or '';f=s['favorites'];allowed={'food':FOOD,'toy':TOYS,'bed':BEDS}
            if p.favorite not in allowed or (k and (k not in allowed[p.favorite] or not inv.get(k))):raise HTTPException(422,'Неверный предмет')
            if k:f[p.favorite]=k
            else:f.pop(p.favorite,None)
            c.execute('UPDATE pet_v5 SET favorites=?',(json.dumps(f),))
    return {'ok':True}

def action(p,req):
    u=user(req);k=p.item or '';a={'treat':'feed','toy':'play','wash':'care'}.get(p.action,p.action)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');s,old=advance(c);inv=inventory(c);sl=json.loads(old['slots']);placed=set(sl.values());delta={};duration=0
        if s['pending']:raise HTTPException(409,'Действие уже выполняется')
        if old['sleeping'] and a not in ('wake','sleep'):raise HTTPException(409,'Сначала разбудите котика')
        if a=='sleep':
            if k and (k not in BEDS or k not in placed):raise HTTPException(409,'Спальное место не размещено')
            c.execute('UPDATE pet_v3 SET sleeping=1');c.execute('UPDATE pet_v5 SET sleep_item=?',(k,));c.execute('INSERT OR IGNORE INTO pet_v5_used VALUES(?,?)',('sleep',k))
        elif a=='wake':c.execute('UPDATE pet_v3 SET sleeping=0');c.execute("UPDATE pet_v5 SET sleep_item=''");duration=3
        elif a in ('feed','play','brush','care','furniture','dryoff'):
            allowed={'feed':FOOD,'play':TOYS,'brush':BRUSH,'care':CARE,'furniture':FURN,'dryoff':{'towel':1}}[a]
            if k not in allowed or not inv.get(k):raise HTTPException(409,'Необходим предмет из инвентаря')
            if a in ('play','furniture') and k not in placed:raise HTTPException(409,'Сначала разместите предмет')
            if a=='feed':delta=dict(zip(('satiety','mood'),FOOD[k]));duration=4
            if a=='play':delta={'mood':TOYS[k][0],'energy':-TOYS[k][1]};duration=5
            if a=='brush':delta=dict(zip(('clean','mood'),BRUSH[k]));duration=5
            if a=='care':delta={'clean':CARE[k]};duration=7 if 'shampoo' in k else 4
            if a=='furniture':delta={'mood':FURN[k],'energy':-2};duration=5
            if a=='dryoff':duration=3;delta={'clean':2}
            if s['stats']['energy']+delta.get('energy',0)<0:raise HTTPException(409,'Питомцу нужен отдых')
            if k in FOOD or k in CARE:c.execute('UPDATE pet_inventory SET qty=qty-1 WHERE item=? AND qty>0',(k,))
        elif a in ('pet','hold','call'):delta={'mood':{'pet':2,'hold':2,'call':1}[a]};duration=3
        else:raise HTTPException(422,'Неизвестное действие')
        label=v3.ACTIONS.get(a,(a,))[0]+(': '+C[k]['name'] if k in C else '')
        if duration:c.execute('UPDATE pet_v5 SET busy_until=?,pending=?',(s['last']+duration,json.dumps({'action':a,'item':k,'delta':delta,'start':s['last'],'duration':duration})))
        c.execute('INSERT INTO pet_events VALUES(?,?,?,?)',(uid(),u['id'],label,now()))
        if a not in ('wake','call'):c.execute('INSERT OR IGNORE INTO pet_actions VALUES(?,?,?,?,?)',(uid(),u['id'],date.today().isoformat(),a,now()))
        v3.achievement_rewards(c)
    return {'ok':True,'duration':duration}

@app.post('/api/v5/pet/reserve')
def reserve(req:Request):
    user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');inv=inventory(c)
        if any(inv.get(k,0) for k in FOOD) or c.execute('SELECT shared_coins FROM pet_v3').fetchone()[0]>=2 or any(v3.balance(c,r[0])>=2 for r in c.execute('SELECT id FROM users')):raise HTTPException(409,'Есть корм или средства для покупки')
        if not c.execute('INSERT OR IGNORE INTO pet_v5_reserve VALUES(?)',(date.today().isoformat(),)).rowcount:raise HTTPException(409,'Резерв сегодня уже получен')
        c.execute("INSERT INTO pet_inventory VALUES('dry',1) ON CONFLICT(item) DO UPDATE SET qty=qty+1")
    return {'ok':True}
class Preset(BaseModel):kind:str;name:str='';id:str=''
@app.post('/api/v5/pet/preset')
def preset(p:Preset,req:Request):
    user(req)
    with db() as c:
        c.execute('BEGIN IMMEDIATE');s,old=advance(c)
        if p.kind not in ('wear','room'):raise HTTPException(422,'Неверный тип')
        if p.id:
            r=c.execute('SELECT payload FROM pet_v5_presets WHERE id=? AND kind=?',(p.id,p.kind)).fetchone()
            if not r:raise HTTPException(404,'Нет комплекта')
            data=json.loads(r[0]);inv=inventory(c)
            if p.kind=='wear':
                if any(not inv.get(k) for k in data.values()):raise HTTPException(409,'Нет предметов')
                c.execute('UPDATE pet_v5 SET equipment=?',(r[0],))
            else:
                if old['sleeping']:raise HTTPException(409,'Сначала разбудите питомца')
                if clean_slots(data['slots'],inv)!=data['slots']:raise HTTPException(409,'Не хватает предметов')
                c.execute('UPDATE pet_v3 SET room=?,slots=?',(data['room'],json.dumps(data['slots'])))
        else:
            if not p.name.strip() or len(p.name)>80:raise HTTPException(422,'Название 1–80 символов')
            data=s['equipment'] if p.kind=='wear' else {'room':old['room'],'slots':json.loads(old['slots'])}
            c.execute('INSERT INTO pet_v5_presets VALUES(?,?,?,?)',(uid(),p.kind,p.name,json.dumps(data)))
    return {'ok':True}
