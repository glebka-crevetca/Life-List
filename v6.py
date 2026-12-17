"""Additive education and collections extension."""
import json
from datetime import date,timedelta
from fastapi import Request,HTTPException
from pydantic import BaseModel,Field
from app import app,db,user,access,now,day_ok

def migrate(c):
    c.execute('CREATE TABLE IF NOT EXISTS v6_meta(record_id TEXT PRIMARY KEY REFERENCES records(id), payload TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS v6_review(record_id TEXT REFERENCES records(id),owner TEXT REFERENCES users(id),due TEXT NOT NULL,interval INTEGER NOT NULL,reviews INTEGER NOT NULL,PRIMARY KEY(record_id,owner))')
    c.execute('CREATE TABLE IF NOT EXISTS v6_preferences(owner TEXT PRIMARY KEY REFERENCES users(id),hidden TEXT NOT NULL)')
    if c.execute('PRAGMA user_version').fetchone()[0]<6:c.execute('PRAGMA user_version=6')
class Details(BaseModel):
    subtype:str=Field(default='',max_length=40)
    group:str=Field(default='',max_length=200)
    creator:str=Field(default='',max_length=200)
    progress:int=Field(default=0,ge=0,le=1000000)
    total:int=Field(default=0,ge=0,le=1000000)
    rating:int=Field(default=0,ge=0,le=5)
    phase:str=Field(default='',max_length=40)
    link:str=Field(default='',max_length=2000)
    related:str=Field(default='',max_length=64)
    ingredients:str=Field(default='',max_length=10000)
    answer:str=Field(default='',max_length=10000)
class Review(BaseModel):
    grade:int=Field(ge=0,le=3)
    day:str
class Pref(BaseModel):
    hidden:list[str]=Field(max_length=8)
@app.get('/api/v6/state')
def state(req:Request):
    u=user(req);o=u['id']
    with db() as c:
        meta={r[0]:json.loads(r[1]) for r in c.execute("SELECT m.record_id,m.payload FROM v6_meta m JOIN records r ON r.id=m.record_id WHERE r.deleted_at IS NULL AND (r.owner=? OR r.scope='shared')",(o,))}
        reviews=[dict(r) for r in c.execute('SELECT * FROM v6_review WHERE owner=?',(o,))]
        p=c.execute('SELECT hidden FROM v6_preferences WHERE owner=?',(o,)).fetchone()
    return dict(meta=meta,reviews=reviews,hidden=json.loads(p[0]) if p else [])
@app.put('/api/v6/meta/{id}')
def save(id:str,p:Details,req:Request):
    u=user(req)
    if p.total and p.progress>p.total:raise HTTPException(422,'Прогресс превышает общее количество')
    with db() as c:
        r=access(c,id,u)
        if p.related:
            target=access(c,p.related,u)
            if (target['scope']!=r['scope'] and not (r['kind']=='focus' and r['scope']=='personal' and target['kind'] in ('tasks','goals'))) or target['id']==id:raise HTTPException(422,'Недопустимая связь')
        c.execute('INSERT OR REPLACE INTO v6_meta VALUES(?,?)',(id,p.model_dump_json()))
        import v8
        v8.run_rules(c,u,id)
    return {'ok':True}
@app.post('/api/v6/review/{id}')
def review(id:str,p:Review,req:Request):
    u=user(req);day_ok(p.day)
    if not p.day:raise HTTPException(422,'Нужна дата')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=access(c,id,u)
        if r['kind']!='flashcards':raise HTTPException(422,'Не карточка')
        old=c.execute('SELECT * FROM v6_review WHERE record_id=? AND owner=?',(id,u['id'])).fetchone()
        interval=old['interval'] if old else 0
        n=[1,max(1,round(interval*1.2)),max(2,interval*2),max(4,interval*3)][p.grade];n=min(365,n)
        due=(date.fromisoformat(p.day)+timedelta(days=n)).isoformat()
        c.execute('INSERT OR REPLACE INTO v6_review VALUES(?,?,?,?,?)',(id,u['id'],due,n,(old['reviews'] if old else 0)+1))
    return {'due':due,'interval':n}
@app.put('/api/v6/preferences')
def prefs(p:Pref,req:Request):
    u=user(req)
    if not set(p.hidden)<={'start','schedule','pet','focus','deadlines','projects','evening','habits'}:raise HTTPException(422,'Неизвестный виджет')
    with db() as c:c.execute('INSERT OR REPLACE INTO v6_preferences VALUES(?,?)',(u['id'],json.dumps(p.hidden)))
    return {'ok':True}
