"""Copy a v0.8 SQLite database safely into this separate v0.8.1 folder."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
import os

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description='Безопасное копирование базы v0.8 в новую версию v0.8.1')
parser.add_argument('old', type=Path, help='Папка v0.8 или путь к файлу SQLite')
args = parser.parse_args()
source = args.old.expanduser().resolve()
if source.is_dir():
    source = source / 'data' / 'diary.sqlite3'
dest = root / 'data' / 'diary.sqlite3'
if not source.is_file():
    raise SystemExit(f'База не найдена: {source}. Если задан DIARY_DB, укажите фактический путь к файлу.')
if source == dest.resolve() or dest.exists():
    raise SystemExit(f'Целевая база уже существует: {dest}. Не перезаписываю данные. Используйте чистую папку v0.8.1.')
dest.parent.mkdir(exist_ok=True)
temp = dest.with_name('diary-copy-in-progress.sqlite3')
if temp.exists():
    raise SystemExit(f'Найдена незавершённая копия {temp}. Проверьте её вручную.')
try:
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as old, closing(sqlite3.connect(temp)) as new:
        if old.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('Исходная база не прошла проверку целостности')
        tables={r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'users','records','pet','awards','habit_logs'} <= tables:
            raise RuntimeError('Файл не похож на базу Life List v0.8')
        old.backup(new)
        if new.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('Копия не прошла проверку целостности')
    # No overwrite, even if the destination appeared while copying.
    os.link(temp,dest)
except Exception as e:
    raise SystemExit(f'Копирование не завершено: {e}. Исходная база не изменена.')
finally:
    if temp.exists(): temp.unlink()
print(f'База скопирована: {dest}\nИсходная версия не изменена. При первом запуске v0.8.1 будет создана дополнительная резервная копия и выполнена миграция.')
