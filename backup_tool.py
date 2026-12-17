"""Run with the application stopped, particularly when restoring."""
import argparse, os, sqlite3, tempfile
from pathlib import Path
from contextlib import closing
from datetime import datetime
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/'.env')
DEFAULT=Path(os.getenv('DIARY_DB',str(ROOT/'data'/'diary.sqlite3')))
def copy(source,dest,clear_sessions=False):
    source=source.resolve();dest=dest.resolve()
    if source==dest or not source.is_file() or dest.exists():raise ValueError('Нужна существующая исходная база и новый путь назначения')
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd,filename=tempfile.mkstemp(suffix='.sqlite3',dir=dest.parent);os.close(fd);temp=Path(filename)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(temp)) as dst:
            if src.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Ошибка целостности')
            if not {'users','records','pet','pet_inventory','coin_ledger'}<={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}:raise ValueError('Не база Life List')
            if src.execute('PRAGMA user_version').fetchone()[0]>9:raise ValueError('База более новой версии')
            src.backup(dst)
            if clear_sessions:
                if dst.execute("SELECT 1 FROM sqlite_master WHERE name='n81_devices'").fetchone():
                    dst.execute('DELETE FROM n81_outbox');dst.execute('DELETE FROM n81_devices')
                dst.execute('DELETE FROM sessions');dst.commit()
            if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Ошибка проверки копии')
        os.link(temp,dest)
    finally:temp.unlink(missing_ok=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Резервная копия и полное восстановление Life List (оба аккаунта). Остановите сервер перед восстановлением.')
    p.add_argument('action',choices=['backup','restore']);p.add_argument('file',type=Path);p.add_argument('--db',type=Path,default=DEFAULT);a=p.parse_args()
    if a.action=='backup':copy(a.db,a.file);print('Копия:',a.file)
    else:
        if a.db.exists():
            print('Целевая база существует. Не перезаписываю. Остановите сервер, сделайте копию, переместите старую папку data целиком (включая WAL/SHM) и повторите.')
            raise SystemExit(1)
        if any(Path(str(a.db)+x).exists() for x in ('-wal','-shm')):raise SystemExit('Существуют WAL/SHM. Переместите старую папку data целиком.')
        copy(a.file,a.db,True);print('Восстановлено:',a.db)
