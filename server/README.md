# BrowserAIAgent

Локальный мост между браузерным расширением (Manifest V3) и FastAPI-сервером для выполнения действий AI-агента (`read_file`, `write_file`, `run_command`) в рамках рабочей директории проекта.

## Структура проекта

- `server/app/main.py` — FastAPI-сервер, маршруты `/health` и `/execute`, проверка токена, песочница путей и валидация команд.
- `server/app/models.py` — Pydantic-модели запросов и ответов (`AgentAction`, `ExecuteRequest`, `ActionResult`, `ExecuteResponse`).
- `extention/manifest.json` — конфигурация расширения Chrome (Manifest V3).
- `extention/background.js` — service worker, проксирует запросы к `http://127.0.0.1:8765`.
- `extention/content.js` — парсит блоки `agent_actions` на странице, отображает панель управления и отправляет отчёт обратно в интерфейс.
- `extention/popup.html`, `extention/popup.js` — настройка токена и проверка соединения (`/health`).
- `prompt.txt` — системный шаблон инструкций для модели.

## Требования

- Python 3.11+
- FastAPI, Uvicorn, Pydantic
- Браузер на базе Chromium (Chrome, Edge, Brave)

## Запуск сервера

Из каталога `server/`:

```bash
pip install fastapi uvicorn pydantic
uvicorn app.main:app --host 127.0.0.1 --port 8765 --reload
```

Переменные окружения (опционально):

- `AGENT_ROOT` — корневая директория, внутри которой разрешены операции с файлами (по умолчанию: родительский каталог `app/`, т. е. `server/`).
- `AGENT_TOKEN` — токен авторизации для заголовка `X-Agent-Token` (по умолчанию: `my-local-token`).

Проверка доступности:

```bash
curl -H "X-Agent-Token: my-local-token" [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health)
```

## Установка расширения

1. Откройте `chrome://extensions`.
2. Включите режим разработчика (Developer mode).
3. Нажмите **Загрузить распакованное расширение** и выберите папку `extention/`.
4. В popup-окне расширения укажите тот же `AGENT_TOKEN`, что и на сервере, и выполните проверку соединения.

## Использование

Модель возвращает действия в JSON-формате внутри блока `agent_actions`:

```json
{
  "actions": [
    {
      "type": "run_command",
      "command": "git status --short",
      "timeout_sec": 15
    }
  ]
}
```

Поддерживаемые типы действий:

- `read_file` — чтение файла относительно `AGENT_ROOT` (ответ обрезается до 12 000 символов).
- `write_file` — запись файла относительно `AGENT_ROOT` (до 65 536 символов).
- `run_command` — выполнение команды в `AGENT_ROOT` (до 300 символов, таймаут 1–120 секунд).

За один запрос `/execute` принимается от 1 до 5 действий. Флаг `dry_run: true` позволяет проверить действия без записи файлов и запуска команд.

## Ограничения безопасности

Защита реализована на стороне сервера (`server/app/main.py`):

- **Авторизация:** все запросы требуют совпадения заголовка `X-Agent-Token`.
- **Песочница путей:** операции `read_file` и `write_file` ограничены директорией `AGENT_ROOT`; выход за её пределы (например, через `../`) отклоняется.
- **Чувствительные пути:** доступ к `.git`, `.env`, `id_rsa`, `id_ed25519` заблокирован. Запись файлов с расширениями `.pem`, `.key`, `.pfx`, `.p12` запрещена.
- **Валидация команд:**
  - Запрещены метасимволы оболочки и цепочки (`;`, `&`, `|`, `` ` ``, `<(`, `$(`).
  - Заблокированы разрушительные команды и модифицирующие операции Git (`rm -rf`, `rmdir /s`, `del /f`, `format`, `shutdown`, `reboot`, `mkfs`, `dd`, `sudo`, `git push`, `git reset --hard`, `git clean -fd`).
  - В режиме `auto_mode: true` разрешены только команды из белого списка: `git status`, `git diff`, `git log`, `pytest`, `python -m pytest`, `ruff check`, `mypy`.

## Ограничения текущей версии

- Автозапуск команд (`Auto-run`) может не срабатывать без ручного нажатия `Run` в зависимости от состояния DOM и версии расширения.
- Из-за песочницы `AGENT_ROOT` (если сервер запущен с корнем в `server/`) агент не может напрямую изменять файлы в `extention/` через `write_file` — правки расширения выполняются вручную с последующей перезагрузкой в `chrome://extensions`.
