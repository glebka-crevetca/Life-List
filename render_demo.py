"""Life List v0.8: initialize a disposable Render demonstration database."""
import os

password = os.environ.get('DEMO_PASSWORD', '')
if not 12 <= len(password) <= 128:
    raise SystemExit('Set DEMO_PASSWORD to a unique password of 12–128 characters.')
expected_db = '/tmp/lifelist-demo/diary.sqlite3'
if os.environ.get('DIARY_DB') != expected_db:
    raise SystemExit(f'Set DIARY_DB={expected_db}; never use a personal database.')
if os.environ.get('SECURE_COOKIE', '').lower() != 'true':
    raise SystemExit('Set SECURE_COOKIE=true for the HTTPS demo.')

from app import add_user, db, verify, hash_password, v3

with db() as c:
    users = c.execute('SELECT id, username, password FROM users').fetchall()
    if any(r['username'] != 'demo' for r in users):
        raise SystemExit('Unexpected account in the demo database; refusing to modify it.')
if not users:
    add_user('demo', 'Демонстрационный аккаунт', password)
with db() as c:
    c.execute('BEGIN IMMEDIATE')
    account = c.execute("SELECT id,password FROM users WHERE username='demo'").fetchone()
    owner = account['id']
    if not verify(password, account['password']):
        c.execute('UPDATE users SET password=? WHERE id=?', (hash_password(password), owner))
        c.execute('DELETE FROM sessions WHERE user_id=?', (owner,))
    # 50 welcome coins are already granted by v0.5. Give 9950 extra once.
    v3.credit(c, owner, 'render-demo-start:' + owner, 9950, 'Демонстрационные монеты')
print('Life List demo initialized; log in as demo.')
