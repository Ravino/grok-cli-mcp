[English](README.md) | **Русский**

# grok-cli-mcp

**MCP-сервер для официального Grok CLI** — работает через OAuth, **без API-ключа**.

Даёт инструменты `grok_query`, `grok_continue`, `grok_models` и `grok_sessions`
любому MCP-клиенту (Claude Code, Cline, Cursor и т.д.), используя твой уже
залогиненный аккаунт Grok.

---

## Требования

- Python ≥ 3.8
- Установленный и залогиненный `grok` CLI (`grok login`, проверить — `grok models`)

---

## Установка

```bash
pipx install grok-cli-mcp-server
```

Или из исходников:

```bash
cd ~/grok-cli-mcp
pipx install -e . --force
```

После установки в `PATH` появится бинарь `grok-cli-mcp`. (Пакет на PyPI
называется `grok-cli-mcp-server`, а команда остаётся `grok-cli-mcp`.)

---

## Подключение к Claude Code

`~/.claude/mcp.json` **не читается** Claude Code. Регистрируй сервер через CLI:

```bash
claude mcp add grok --scope user -- grok-cli-mcp
```

С логом в файл:

```bash
claude mcp add grok --scope user -- grok-cli-mcp --log-file ~/grok-mcp.log
```

Проверка:

```bash
claude mcp list        # grok: grok-cli-mcp - ✔ Connected
```

После этого перезапусти Claude Code, чтобы подхватились инструменты.

---

## Инструменты

### `grok_query`

| Параметр             | Тип     | Описание                                            |
|----------------------|---------|-----------------------------------------------------|
| `prompt` (required)  | string  | Текст запроса                                        |
| `model`              | string  | Модель, напр. `grok-composer-2.5-fast`              |
| `effort`             | string  | `low` \| `medium` \| `high` \| `xhigh` \| `max`     |
| `reasoning_effort`   | string  | Уровень reasoning effort                            |
| `agent`              | string  | Имя агента или путь к файлу определения             |
| `permission_mode`    | string  | Режим разрешений                                    |
| `resume`             | string  | Возобновить конкретную сессию по ID (см. `grok_sessions`) |
| `max_turns`          | integer | Максимум ходов агента                               |
| `output_format`      | string  | `plain` \| `json` \| `streaming-json` (по умолчанию `plain`) |
| `best_of_n`          | integer | Прогнать задачу N раз параллельно и выбрать лучшее (headless) |
| `check`              | boolean | Дописать self-verification цикл к промпту (headless)         |
| `sandbox`            | string  | Профиль песочницы ФС/сети (из `~/.grok/sandbox.toml`)        |
| `rules`              | string  | Доп. правила к системному промпту                            |
| `allow`              | string/array | Правило(а) разрешения, напр. `Bash(git:*)`; строка или список |
| `deny`               | string/array | Правило(а) запрета; строка или список                  |
| `tools`              | string  | Встроенные инструменты разрешить (через запятую)            |
| `disallowed_tools`   | string  | Встроенные инструменты убрать (через запятую)               |
| `system_prompt_override` | string | Переопределить системный промпт агента                  |
| `no_plan`            | boolean | Отключить шаг планирования                          |
| `no_subagents`       | boolean | Отключить субагентов                                |
| `always_approve`     | boolean | Авто-подтверждение всех вызовов инструментов        |
| `disable_web_search` | boolean | Отключить web search / web fetch                    |
| `cwd`                | string  | Рабочий каталог сессии                              |
| `worktree`           | string/boolean | Новый git worktree: имя (string) или `true` (без имени) |
| `timeout`            | number  | Макс. ожидание ответа в секундах (по умолчанию 600) |

### `grok_continue`

Продолжает последнюю сессию Grok для текущего рабочего каталога новым промптом
(флаг `--continue`). Параметры те же, что у `grok_query`, кроме `agent`, `worktree`
и `resume`.

### `grok_models`

Без параметров. Возвращает список доступных моделей (`grok models`).

### `grok_sessions`

Список или поиск прошлых сессий Grok. Возвращает ID сессий (для параметра `resume`
у `grok_query`) и краткие описания.

| Параметр  | Тип     | Описание                                                     |
|-----------|---------|--------------------------------------------------------------|
| `query`   | string  | Ключевое слово для поиска; без него — список последних сессий |
| `limit`   | integer | Максимум сессий в выводе (по умолчанию 20)                   |

---

## Использование (из Claude Code)

```
@grok Напиши функцию суммирования списка с типизацией
```

С параметрами инструмент вызывается так:

```json
{
  "prompt": "Напиши hello world на Python с комментариями",
  "no_plan": true,
  "output_format": "json"
}
```

> ⚠️ **Совместимость моделей.** Дефолтная модель `grok-composer-2.5-fast` **не
> поддерживает** `effort` / `reasoning_effort` — запрос с ними вернёт ошибку
> API 400. Используй их только с reasoning-моделями (`grok-build` и т.п.).

---

## Отладка и тесты

```bash
# Офлайн-тесты (юнит + протокол, без сети и без логина в grok)
python3 -m unittest test_mcp

# + живой smoke (реально дёргает grok CLI, нужен grok login)
GROK_LIVE=1 python3 -m unittest test_mcp

# Ручной запуск сервера (общается по stdio, JSON-RPC)
grok-cli-mcp

# С логом
grok-cli-mcp --log-file ~/grok-mcp.log
```

---

## Лицензия

[MIT](LICENSE) © Evgenii Nekrasov
