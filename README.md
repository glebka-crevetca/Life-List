# Life List v0.8.1

Личный и совместный планировщик для двух аккаунтов. Исправления интерфейса, автоматизаций, привычек и системные Web Push-уведомления. Python, FastAPI, SQLite, HTML, CSS и JavaScript. Четыре темы; виртуальный питомец, дневник, задачи, календарь, привычки, учёба, финансы, заметки, библиотека, творчество, рецепты, медиаколлекции и новые универсальные коллекции.

**Пользователям v0.8:** обязательно прочитайте [UPDATE.md](UPDATE.md) перед запуском. Не перезаписывайте старую папку и базу. Список изменений — [CHANGELOG.md](CHANGELOG.md). Механика питомца — [GAMEPLAY.md](GAMEPLAY.md). Историческая документация — [docs/README_v06.md](docs/README_v06.md).

## Новая установка (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py create-user
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Откройте http://127.0.0.1:8000. До двух аккаунтов. Создайте второй через `manage.py create-user` по желанию. Для панели разработчика: `manage.py grant-developer LOGIN`. Выдавайте права только доверенному владельцу. На бесплатном Render используйте `render_demo.py` и отдельную тестовую базу (см. UPDATE.md).

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Реальный хостинг, полный PWA offline-first и полноценный импорт сторонних календарей требуют дополнительной проверки. Не используйте демоверсию как постоянное хранилище. Полный бэкап содержит приватные данные обоих аккаунтов; не публикуйте его.
