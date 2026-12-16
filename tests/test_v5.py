from test_app import clients
import app as diary
import v5, json, time
from concurrent.futures import ThreadPoolExecutor

def set_time(hours):
    with diary.db() as c:
        c.execute('UPDATE pet_v5 SET last=last-?,busy_until=CASE WHEN busy_until>0 THEN busy_until-? ELSE 0 END',(hours*3600,hours*3600))

def finish():
    with diary.db() as c:
        c.execute('UPDATE pet_v5 SET busy_until=last WHERE busy_until>0')
        v5.advance(c)

def get(c):return c.get('/api/v3/pet').json()
def act(c,a,item=None):return c.post('/api/v3/pet/action',json={'action':a,'item':item})
def buy(c,i):return c.post('/api/v3/pet/buy',json={'item':i})
def config(c,**k):return c.patch('/api/v3/pet',json=k)
def rich():
    with diary.db() as c:
        for r in c.execute('SELECT id FROM users').fetchall():diary.v3.credit(c,r[0],'test:'+r[0],1000,'Test')

def test_welcome_and_time(clients):
    a,b=clients;assert get(a)['coins']==get(b)['coins']==50
    diary.init();diary.init();assert get(a)['coins']==50
    with diary.db() as c:c.execute('UPDATE pet_v5 SET stats=?,last=?',(json.dumps(dict(satiety=100,mood=100,clean=100,energy=100)),time.time()))
    set_time(24);p=get(a);assert abs(p['satiety']-34)<.2 and abs(p['mood']-40)<.2 and abs(p['clean']-40)<.2 and abs(p['energy']-30.4)<.2
    assert get(b)['energy']==p['energy'];assert config(a,rest=True).status_code==200;set_time(24);assert get(b)['energy']==p['energy']

def test_requirements_and_concurrent_food(clients):
    a,b=clients
    for k in ('feed','play','brush','care'):assert act(a,k).status_code==409
    assert buy(a,'dry').status_code==200
    before=get(a)['satiety']
    with ThreadPoolExecutor(2) as ex:results=list(ex.map(lambda c:act(c,'feed','dry').status_code,(a,b)))
    assert sorted(results)==[200,409];assert get(a)['inventory']['dry']==0;assert abs(get(a)['satiety']-before)<.1
    finish();assert abs(get(b)['satiety']-before-12)<.2
    assert buy(a,'ball').status_code==200;assert act(a,'play','ball').status_code==409
    assert config(a,slot='toy1',item='ball').status_code==200;assert act(b,'play','ball').status_code==200;finish()
    assert buy(a,'comb').status_code==200;assert act(b,'brush','comb').status_code==200;finish();assert get(a)['inventory']['comb']==1

def test_sleep_and_placement(clients):
    a,b=clients;rich();assert buy(a,'scratch').status_code==200
    assert config(a,slot='left',item='scratch').status_code==200
    assert config(b,slot='right',item='scratch').status_code==409
    assert buy(a,'scratch').status_code==200;assert config(b,slot='right',item='scratch').status_code==200
    assert buy(a,'rug').status_code==200;assert config(a,slot='picture1',item='rug').status_code==422;assert config(a,slot='rug',item='rug').status_code==200
    assert buy(a,'bed').status_code==200;assert config(a,slot='left',item='bed').status_code==200
    before=get(a)['energy'];assert act(a,'sleep','bed').status_code==200;assert abs(get(b)['energy']-before)<.1
    assert config(b,slot='left',item='').status_code==409
    set_time(1);assert abs(get(b)['energy']-min(100,before+13))<.2
    assert act(b,'wake').status_code==200;finish();assert not get(a)['sleeping']

def test_wardrobe_and_presets(clients):
    a,b=clients;rich();eq={'head':'hat','face':'glasses','neck':'collar','body':'cape'}
    for z,k in eq.items():assert buy(a,k).status_code==200;assert config(a,wear_slot=z,wear=k).status_code==200
    assert get(b)['equipment']==eq
    assert config(a,wear_slot='head',wear='glasses').status_code==422
    assert a.post('/api/v5/pet/preset',json={'kind':'wear','name':'Look'}).status_code==200
    id=get(b)['presets'][0]['id'];assert config(a,wear_slot='head',wear='').status_code==200
    assert b.post('/api/v5/pet/preset',json={'kind':'wear','id':id}).status_code==200;assert get(a)['equipment']==eq
    assert buy(a,'shampoo').status_code==200;assert act(a,'care','shampoo').status_code==200;assert get(b)['pending']['action']=='care';assert get(b)['equipment']==eq;finish();assert get(b)['equipment']==eq

def test_catalog_and_reserve(clients):
    a,b=clients;assert a.post('/api/v5/pet/reserve').status_code==409
    with diary.db() as c:
        for r in c.execute('SELECT id FROM users').fetchall():diary.v3.credit(c,r[0],'spend:'+r[0],-50,'Test')
    assert a.post('/api/v5/pet/reserve').status_code==200;assert b.post('/api/v5/pet/reserve').status_code==409
    assert get(a)['inventory']['dry']==1
    catalog=get(a)['catalog'];assert len(catalog)==91
    assert all((diary.ROOT/'static'/'items'/(x['id']+'.svg')).is_file() for x in catalog)
