import argparse, getpass, sqlite3
from pathlib import Path
from datetime import datetime
from app import add_user, db, DB, v4, v3
p=argparse.ArgumentParser(); p.add_argument('command',choices=['create-user','backup','grant-developer','revoke-developer','list-users']); p.add_argument('username',nargs='?');p.add_argument('--output');args=p.parse_args()
if args.command=='create-user':
    try:
        login=input('Логин (латиница): ');name=input('Имя: ');password=getpass.getpass('Пароль (от 12 символов): ')
        if password!=getpass.getpass('Повторите пароль: '):raise ValueError('Пароли не совпадают')
        add_user(login,name,password);print('Аккаунт создан.')
    except (ValueError,sqlite3.IntegrityError) as e:raise SystemExit(str(e))
elif args.command=='backup':
    dest=Path(args.output or f'data/backups/diary-{datetime.now():%Y%m%d-%H%M%S}.sqlite3');dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.resolve()==DB.resolve() or dest.exists():raise SystemExit('Укажите новый файл копии.')
    with db() as c,sqlite3.connect(dest) as target:c.backup(target)
    print(f'Копия: {dest}')
else:
    with db() as c:
        if args.command=='list-users':
            for r in c.execute('SELECT id,username,name FROM users'):print(r['username'],r['name'],v3.balance(c,r['id']),'developer' if v4.developer(c,r['id']) else '')
        else:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT id FROM users WHERE username=?',(args.username,)).fetchone()
            if not r:raise SystemExit('Укажите существующий логин (list-users).')
            if args.command=='grant-developer':
                c.execute('DELETE FROM v4_developer');c.execute('INSERT INTO v4_developer VALUES(?)',(r[0],));print('Права выданы только этому аккаунту.')
            else:c.execute('DELETE FROM v4_developer WHERE owner=?',(r[0],));print('Права отозваны.')
