# Развёртывание MytraTS в локальной сети (Apache2 + GitHub)

## Итоговая схема
```
Браузер ──:80──▶ Apache2
                   ├── /        → статика SvelteKit (Apache раздаёт frontend-svelte/build)
                   └── /api/*   → uvicorn 127.0.0.1:8000 (бэкенд Litestar)
```
- Бэкенд слушает только `127.0.0.1:8000`; наружу смотрит только Apache на порту **80**.
- Фронтенд ходит в API по относительному пути `/api` → один origin, без CORS/cookie-проблем.
- **Снаружи (из среды DSH/ассистента) сервер `10.10.102.214` недоступен.** Диагностику портов, `systemctl`, `curl` и деплой нужно выполнять на самом рабочем сервере или из машины, подключённой к рабочей сети/VPN. В APK/QR указывается `http://10.10.102.214` без порта — это порт 80; `8000` наружу не опубликован.

## Требования
- Debian/Ubuntu + Apache2, доступ в интернет.
- **Системный Python 3.11** — обязателен (проект закреплён на `>=3.11`).
  В Ubuntu 24.04 «из коробки» только 3.12, поэтому 3.11 ставится из PPA deadsnakes (см. §1).
  Нельзя позволять `uv` скачивать собственный Python в `/home/<юзер>`: сервис `mytra`
  туда доступа не имеет и падает с `status=203/EXEC`.
- `bun` — сборка фронтенда.
- СУБД не нужна: SQLite-файл `mytra.db` (передаётся отдельно, в git его нет).
- pandas/numpy удалены — привязки к CPU x86-64-v2 больше нет.

## 1. Подготовка сервера
```bash
sudo apt update && sudo apt install -y git apache2 sqlite3
# Системный Python 3.11 (в Ubuntu 24.04 по умолчанию только 3.12)
sudo add-apt-repository -y ppa:deadsnakes/ppa && sudo apt update
sudo apt install -y python3.11 python3.11-venv
curl -LsSf https://astral.sh/uv/install.sh | sh      # uv
curl -fsSL https://bun.sh/install | bash             # bun
# после установки перезайти в сессию (или source ~/.local/bin/env / ~/.bashrc)
```

## 2. Клонирование из GitHub
```bash
sudo mkdir -p /opt/mytra && sudo chown "$USER:" /opt/mytra
git clone https://github.com/Rozenwaard/MytraTS.git /opt/mytra
```

## 3. Бэкенд
```bash
cd /opt/mytra
# only-system — использовать системный Python 3.11, а не скачивать свой в /home/<юзер>
uv sync --python-preference only-system            # создаст .venv (в т.ч. uvicorn)
cp .env.example .env
echo "SECRET_KEY=$(openssl rand -base64 24)" > .env
```
База: положите полученный от разработчика файл `mytra.db` в `/opt/mytra/mytra.db`.
Миграции схемы запускаются вручную (автозапуска при старте нет). Если база старой версии:
- без колонки `errors` — `uv run python _scratch/_migrate_errors.py`;
- без таблицы `app_settings` (виджет «Приоритеты») — `uv run python _scratch/_migrate_app_settings.py`.
- без таблицы `help_files` (исходник .docx для «Скачать .docx») — `uv run python migrate_help_files.py`.
- без таблицы `tickets` (mytra.db) и `ticket_attachments` (tickets.db, вложения тикетов) — `uv run python _scratch/_migrate_tickets.py`.
- без колонки `session_version` в `users` (отзыв сессий при сбросе пароля) — `uv run python _scratch/_migrate_session_version.py`.
- без колонки `temp_password_hash` в `users` (одноразовые пароли) — `uv run python _scratch/_migrate_temp_password.py`.

Первый вход: логин = табельный номер, пароль = табельный номер (система попросит сменить).

## 4. Фронтенд (Svelte, `frontend-svelte/`)

Фронтенд на SvelteKit 2 + Svelte 5 (Runes), менеджер `bun`, порт **5174** (dev),
прокси `/api` → `:8000`.

### Ключевые решения (зафиксированы, не менять без причины)

- **Tailwind CSS v4 — только v4, НЕ v3.** Стили подключаются плагином `@tailwindcss/vite`
  (`vite.config.ts` → `tailwindcss()`), тема описана в `src/routes/layout.css` через
  `@import 'tailwindcss'` + `@theme inline` + `@custom-variant dark`. Отдельных
  `tailwind.config.js` / `postcss.config.js` **нет и не должно быть**. Даунгрейд до v3 (или
  классические `@tailwind base/components/utilities`) ломает генерацию стилей — страница
  рендерится «голой», без CSS.
- **Node `^20.19.0 || >=22.12.0`** — требование Vite 8. Node 18 не подходит.
- **Сборка — только свежим `bun`** (не yarn/npm). Свежий bun несёт собственный lightningcss,
  который понимает синтаксис Tailwind v4 (`--spacing()` и т.д.). На старом bun/Node сборка
  падает с `lightningcss … --spacing()` / «unsupported syntax».
- **Прод-режим — статика (SPA), не Node-сервер.** Приложение и так SPA (`ssr = false`
  в корневом `+layout.ts`), поэтому подключён `@sveltejs/adapter-static` с
  `fallback: 'index.html'`: `bun run build` даёт статический `build/index.html` + ассеты.
  Apache раздаёт их напрямую (DocumentRoot + SPA-fallback через `RewriteRule`), отдельный
  Node-сервер не нужен. Это же нужно для Capacitor (нативный shell грузит статику).

### Требования

- Node ≥ 20.19 (проверка `node -v`).
- Свежий `bun` (проверка `bun -v`), ставится как в §1.
- В `package.json` прописан `engines: { "node": ">=20.19.0" }`, а в `.npmrc` —
  `engine-strict=true`: на старом Node установка/сборка упадёт сразу с понятной ошибкой,
  а не с загадочным `--spacing()`.

### Запуск (dev)

```bash
# 1. бэкенд (порт 8000) — отдельный терминал
cd /opt/mytra && uv run uvicorn app:app --reload --port 8000

# 2. фронт Svelte (порт 5174) — другой терминал
cd /opt/mytra/frontend-svelte && bun install && bun run dev
```
Открыть `http://localhost:5174`. Логин — табельный номер + пароль (первый вход — сменить пароль).

### Сборка (prod)

```bash
cd /opt/mytra/frontend-svelte && bun install && bun run build
# → build/ со статическим index.html + ассетами (SPA)
```

Node-сервер не нужен: Apache раздаёт `build/` как статику (§6), `/api` проксирует на `127.0.0.1:8000`.


## 5. systemd-сервис бэкенда
Файл `/etc/systemd/system/mytra.service`:
```ini
[Unit]
Description=Mytra backend (uvicorn)
After=network.target

[Service]
Type=simple
User=mytra
Group=mytra
WorkingDirectory=/opt/mytra
ExecStart=/opt/mytra/.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```
```bash
sudo useradd --system --home /opt/mytra --shell /usr/sbin/nologin mytra
sudo chown -R mytra:mytra /opt/mytra
sudo chmod -R o+rX /opt/mytra      # чтобы Apache мог читать файлы
sudo systemctl daemon-reload
sudo systemctl enable --now mytra
sudo systemctl status mytra        # active (running)
```

## 6. Apache2
```bash
sudo a2enmod proxy proxy_http rewrite
```
Файл `/etc/apache2/sites-available/mytra.conf` (боевой конфиг, работает в локалке):
```apache
<VirtualHost *:80>
    # Раскомментировать, если доступ по DNS-имени; для доступа по IP — оставить закрытым
    # ServerName mytra.company.ru

    ProxyPreserveHost On
    ProxyRequests Off

    # API — на бэкенд. Обязано стоять ВЫШЕ "/": ProxyPass матчит по порядку объявления,
    # первый совпавший выигрывает, поэтому catch-all "/" перехватил бы "/api/*" раньше бэкенда.
    ProxyPass /api http://127.0.0.1:8000/api
    ProxyPassReverse /api http://127.0.0.1:8000/api

    # Svelte-приложение — статика (SPA). DocumentRoot на build/.
    DocumentRoot /opt/mytra/frontend-svelte/build
    <Directory /opt/mytra/frontend-svelte/build>
        Options -Indexes
    </Directory>

    # SPA-fallback: не-файловые пути → index.html, но НЕ /api и НЕ существующие файлы (_app/*).
    RewriteEngine On
    RewriteCond %{REQUEST_URI} !^/api
    RewriteCond %{REQUEST_FILENAME} !-f
    RewriteCond %{REQUEST_FILENAME} !-d
    RewriteRule ^ /index.html [L]
</VirtualHost>
```
```bash
sudo a2dissite 000-default
sudo a2ensite mytra
sudo apache2ctl configtest
sudo systemctl reload apache2
```

### Почему `/api` обязателен в целевом URL
`ProxyPass` не «добавляет» префикс, а **заменяет** его: совпавшая часть пути отбрасывается
и подставляется путь из второго аргумента.
- ❌ `ProxyPass /api http://127.0.0.1:8000` — путь у цели пустой, поэтому `/api/login`
  уедет на бэкенд как `/login`. **Все 9 роутеров приложения зарегистрированы как
  `Router("/api", ...)`**, то есть каждый эндпоинт живёт под `/api/...` → получите 404 на всё API.
- ✅ `ProxyPass /api http://127.0.0.1:8000/api` — `/api/login` → `/api/login`. Верно.

Не путать с dev-режимом: Vite (`frontend-svelte/vite.config.ts`, `proxy: { "/api": "http://localhost:8000" }`)
префикс **сохраняет**, поэтому там короткая запись работает. У Apache семантика другая.

### Остальные директивы
- `ProxyPreserveHost On` — передаёт бэкенду исходный `Host` вместо `127.0.0.1:8000`.
- `ProxyRequests Off` — это и так дефолт, но пишем явно: страхует от превращения сервера
  в открытый forward-прокси.
- `LimitRequestBody` не задаём: дефолт Apache — `0` (без лимита), а реальный потолок задаёт
  само приложение — `request_max_body_size=65 МБ` в `app.py`. Если понадобятся xlsx крупнее,
  поднимать нужно **и** там, и (при необходимости) в Apache.
- `ProxyTimeout` тоже не задаём. Он наследует `Timeout` (в Debian/Ubuntu `apache2.conf` — 300 с),
  и этого хватает: `POST /api/upload` только принимает файл и сразу отдаёт `upload_id`, а разбор
  и слияние идут фоновой задачей (`asyncio.create_task`), прогресс фронт опрашивает через
  `GET /api/upload/progress/{id}`. То есть долгая обработка через прокси не висит.
- CORS в прод-режиме не участвует: фронт и API на одном origin. `CORSConfig` в `app.py`
  прописан только под dev-origin `http://localhost:5174`.

### Svelte-фронт: статика (SPA)

Отдельного сервиса для фронта нет: Apache раздаёт `frontend-svelte/build/` как статику
(dev — `bun run dev`). SPA-fallback через `RewriteRule` → `index.html` (см. §6), поэтому
клиентский роутинг (`/dashboard`, `/main-afl`, …) работает без Node.

## 7. Файрвол и проверка
```bash
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw enable
curl http://127.0.0.1:8000/api/login   # JSON (бэкенд жив)
curl http://localhost/api/login        # JSON (прокси работает)
```
Открыть в браузере `http://<ip-сервера>/`.

### Внешний доступ РКС через VPN (для сетевых/системных админов)

Сетевой доступ и роль в приложении — разные уровни:

- VPN/файрвол должен открывать РКС только веб-приложение (80/443). Не открывайте наружу `8000`, SSH и файлы БД; администрирование остаётся внутренним.
- После входа под ролью `заказчик` серверный `middleware.py` пропускает только вход/смену пароля, `/api/me`, поиск пользователей для входа, регистрацию `/api/rks/uploads`, экспорт выполненных и чтение `/api/rks/execution`, отчёта/фото заданий заказчика РКС. Остальные API, включая дашборд, `main-afl`, help, админку и данные не-РКС, возвращают 403 — это не зависит от того, что скрыто в меню.
- Не выдавайте этой учётке роль администратора/оператора/менеджера. Для РКС должна быть только роль `заказчик`.
- Учётка пока общая на организацию; пароль должен быть сменён при первом входе и не должен переиспользоваться. При появлении нескольких сотрудников лучше разнести на персональные учётки (модель это уже поддерживает).
- Скрытие верхнего пункта «РКС» и редирект по фронтенду — только UX; граница безопасности — серверный whitelist и проверки владельца загрузки.
- Подробности по РКС: `docs/РКС-РЕГИСТРАЦИЯ.md`.

## Особенности окружения (прод-сервер)

### pandas / numpy удалены
Раньше из-за pandas/numpy держали пин `numpy<2` и потолок `requires-python <3.13`
(краш на импорте `RuntimeError: NumPy was built with baseline optimizations: (X86_V2)`
на старом гипервизоре). Сейчас pandas/numpy в зависимостях нет — см. `STATE.md`.

### Чего НЕ делать
- **Не «лечить» зависимости руками на сервере.** `uv sync` приводит `.venv` в точное
  соответствие с `uv.lock`, поэтому любой ручной `uv pip install ...` будет снесён
  при первом же обновлении.
- **Не использовать `uv add --frozen`** для обхода ошибки резолвинга: `--frozen` пропускает
  пересчёт lock-файла, и `pyproject.toml` с `uv.lock` расходятся.
- В venv, созданном `uv`, **нет `pip`** (`.venv/bin/pip: command not found` — это норма).
  Если всё же нужна разовая установка: `uv pip install <pkg> --python /opt/mytra/.venv/bin/python`.

### Если добавляете новые бинарные зависимости
`pydantic-core`, `cryptography`, `python-calamine`, `uvloop`, `httptools` собраны под базовый
x86-64 и работают. Научные пакеты (`pyarrow`, `scipy`, `numpy`) собираются под x86-64-v2
и могут упасть на старом гипервизоре — проверяйте перед добавлением.

### CPU (прод-сервер): Xeon E5-2603 v3 = Haswell-EP
Набор инструкций `SSE4.2 + AVX + AVX2 + FMA + BMI1/2 + F16C + AES`, **без AVX-512**.
- `bun` таргетирует Nehalem (SSE4.2) + AVX2/AVX-512-пути на лету → работает.
- Бинарники под AVX-512/x86-64-v4 не запустятся — не подключать без проверки.
- Крах `CPU lacks AVX support`/`Illegal instruction` был из-за эмуляции «Common KVM processor»
  (маскирует SSE4.2/AVX), а не железа. **ВМ обязана работать на host-CPU** (или `host-passthrough`/`Haswell`).
- Прод-фронт — статика (Apache), Node-рантайм для него не нужен.

## Обновление
Рекомендуемая команда обновления с GitHub (бэкенд + Svelte-фронт, оба сервиса):
```bash
sudo systemctl stop mytra && \
sudo chown -R "$USER:" /opt/mytra && \
cd /opt/mytra && git reset --hard origin/master && git pull && \
uv sync --python-preference only-system && \
cd frontend-svelte && bun install && bun run build && cd .. && \
sudo -u mytra python3 /opt/mytra/scripts/migrate_mobile_for_prod.py /opt/mytra/sand.db && \
sudo chown -R mytra:mytra /opt/mytra && \
sudo chmod 755 /opt/mytra && \
sudo chmod 600 /opt/mytra/.env && \
sudo chmod 640 /opt/mytra/mytra.db /opt/mytra/story.db /opt/mytra/tickets.db /opt/mytra/sand.db && \
sudo chmod -R o+rX /opt/mytra/frontend-svelte/build && \
sudo systemctl start mytra
```
- `git reset --hard origin/master` — сброс локальных правок на сервере (adapter-static уже в репо — `bun add`/`sed` больше не нужны).
- `uv sync --python-preference only-system` — бэкенд на системном Python 3.11.
- `bun install && bun run build` — собирает `frontend-svelte/build` (статический SPA).
- `/opt/mytra` должен быть **755**, не 750: Apache (`www-data`) должен проходить через каталог и читать `frontend-svelte/build`. Если поставить 750 — статика отдаёт **403 Permission denied**, хотя API работает.

### Inbound, карты и APK

Отдельно от git-обновления, потому что это данные/бинарники:

```bash
# 1. Остановить сервис
sudo systemctl stop mytra

# 2. Inbound (файл кладётся в /home/ral или /home/ral/migration)
sudo cp /home/ral/inbound.db /opt/mytra/inbound.db
sudo rm -f /opt/mytra/inbound.db-wal /opt/mytra/inbound.db-shm
sudo chown mytra:mytra /opt/mytra/inbound.db
sudo chmod 640 /opt/mytra/inbound.db

# 3. Карты z15 (файлы, не через админку Mytra)
sudo mkdir -p /opt/mytra/apk_data/maps
sudo cp /home/ral/*.pmtiles /opt/mytra/apk_data/maps/
sudo chown -R mytra:mytra /opt/mytra/apk_data/maps
sudo chmod 755 /opt/mytra/apk_data/maps
sudo chmod 644 /opt/mytra/apk_data/maps/*.pmtiles

# 4. APK 52 (если обновляем вручную, иначе — через админку MytraGo)
sudo cp /home/ral/52-MytraGo-prod.apk /opt/mytra/apk_data/mytrago.apk
sudo chown mytra:mytra /opt/mytra/apk_data/mytrago.apk
sudo chmod 644 /opt/mytra/apk_data/mytrago.apk
```

`version.json` должен содержать `versionCode: 52`, `versionName: "52"`, актуальные `sha256` и `size`.

Мобильная миграция (`sand.db`) теперь входит в штатное обновление:

```bash
sudo -u mytra python3 /opt/mytra/scripts/migrate_mobile_for_prod.py /opt/mytra/sand.db
```

Для сезонного замещающего тарифа в операционной БД (идемпотентно):

```bash
sudo -u mytra python3 /opt/mytra/scripts/migrate_seasonal_tariff.py /opt/mytra/mytra.db
```

Она идемпотентно добавляет `owntask.meter_high`, `rks_mobile_reports.meter_high`
и `rks_mobile_reports.instrumental_conclusion`; без неё запись отчёта по ИП упадёт.

Порядок: бэкап БД → `systemctl stop mytra` → git reset/`uv sync`/`bun build` → копирование `inbound.db`, карт, APK → миграция → `systemctl start mytra`.
Импорт inbound в `sand.db` запускается **вручную** в MytraGo → «Загрузка» → «Импорт новых заданий»; повторный запуск идемпотентен по `task_uid`.

## Бэкап БД (все 4 базы)
```bash
sudo systemctl stop mytra
D=$(date +%F)
# mytra.db   — операционная (задания);
# story.db   — архив story_afl + справочник потребителей;
# tickets.db — вложения тикетов;
# sand.db    — песочница УЛР (libra + копия main_afl + work_catalog).
for db in mytra.db story.db tickets.db sand.db; do
  [ -f "/opt/mytra/$db" ] && sudo -u mytra cp "/opt/mytra/$db" "/backup/${db%.db}-$D.db"
done
sudo systemctl start mytra
```

> Включён WAL (`journal_mode=wal`): рядом с базами появляются файлы `-wal`/`-shm`. При штатной остановке сервиса (как выше) SQLite переносит их в основной файл, и `cp` корректен. При аварийном падении процесса в `-wal` могут остаться зафиксированные транзакции — тогда снимайте снимок на живой базе: `sqlite3 /opt/mytra/$db ".backup '/backup/${db%.db}-$D.db'"`.

Проверить содержимое любого бэкапа (например `story.db`):
```bash
sqlite3 /opt/mytra/story.db \
  "SELECT name FROM sqlite_master WHERE type='table';
   SELECT 'story_afl', COUNT(*) FROM story_afl;
   SELECT 'consumers', COUNT(*) FROM consumers;
   SELECT 'report', MIN(report), MAX(report) FROM story_afl WHERE report IS NOT NULL;"
```

## VACUUM после архивации (авто, cron)

После «Отправить в архив» бэкенд ставит флаг `.vacuum_needed` (в `main_afl` остались
свободные страницы после `DELETE`). Cron в 23:59, если флаг есть, останавливает бэкенд,
гоняет VACUUM и поднимает обратно. Фронт не трогаем — БД держит только бэкенд.

`/opt/mytra/vacuum_if_needed.sh`:
```bash
#!/bin/bash
set -e
DIR=/opt/mytra
FLAG="$DIR/.vacuum_needed"
DB="$DIR/mytra.db"
[ -f "$FLAG" ] || exit 0
systemctl stop mytra
trap 'systemctl start mytra' EXIT
sudo -u mytra sqlite3 "$DB" "VACUUM"
rm -f "$FLAG"
```

Cron (root), 23:59 серверного времени:
```
59 23 * * * /opt/mytra/vacuum_if_needed.sh >> /var/log/mytra-vacuum.log 2>&1
```
`chmod +x /opt/mytra/vacuum_if_needed.sh`. При нужде в UTC добавь `CRON_TZ=UTC` в crontab.
Для локальной проверки на Windows есть `_vacuum.py` (`uv run python _scratch/_vacuum.py`; gitignored,
на сервер не нужен — там `sqlite3` CLI).

## Частые проблемы
- **404 на `/dashboard`, `/main-afl`** — не настроена раздача статики (DocumentRoot на `build/` + `RewriteRule` SPA-fallback, см. §6).
- **`/api` 404 / Connection refused** — не запущен uvicorn, не включены модули `proxy proxy_http`,
  либо в `ProxyPass`/`ProxyPassReverse` пропущен `/api` в целевом URL (тогда Apache срезает
  префикс и бэкенд не находит маршрут — см. §6).
- **413 / «файл слишком большой» при загрузке xlsx** — упёрлись в `request_max_body_size=65 МБ`
  в `app.py`, а не в Apache.
- **«no such table: users»** — не положен `mytra.db` или он пустой.
- **Логин не проходит** — при первом входе пароль = табельному номеру; пользователь должен быть в базе.
- **Права на БД** — `mytra.db` должен принадлежать пользователю `mytra`.
- **`status=203/EXEC`** — `uv` создал venv на своём Python внутри `/home/<юзер>`, куда сервису
  `mytra` нет доступа. Лечится системным Python 3.11 (§1) и `uv sync --python-preference only-system`.
- **Сборка Svelte падает: `lightningcss` / `--spacing()` / «unsupported syntax»** — старый
  Node или старый bun. Проверь `node -v` (нужно ≥20.19) и обнови `bun` (§1). Не «лечи»
  даунгрейдом до Tailwind v3 — проект заточен под v4, после v3 стили не генерируются и
  страница рендерится без CSS.

## Бэкап sand.db (A/B по ночам)

Ночной бэкап в **два файла по кругу** (`A`/`B`): слот берётся из файла состояния
`.last_slot` — пишем в **противоположный** последнему. Так чередование гарантировано
на каждый запуск (не зависит от календаря). Цель — не глубина истории, а страховка:
если свежий бэкап побился или зафиксировал плохое состояние, остаётся копия с прошлой ночи.

```bash
# скрипт лежит в scripts/backup.sh
DB_DIR=/opt/mytra BK_DIR=/opt/mytra/backups /opt/mytra/scripts/backup.sh
```

Cron (UTC):
```text
21 21 * * * /opt/mytra/scripts/backup.sh >> /opt/mytra/backup.log 2>&1
```
Если крон не умеет `CRON_TZ`, а сервер в MSK (UTC+3): `21 0 * * *` (00:21 MSK = 21:21 UTC).

Бэкапит только `sand.db` через `sqlite3 .backup` (WAL-безопасно, не `cp`).
У `mytra.db` свой бэкап. Храни бэкапы **на другом диске**.

Восстановление (под рукой):
```bash
# 1) какой слот свежее
sudo ls -l /opt/mytra/backups/sand_A.db /opt/mytra/backups/sand_B.db

# 2) остановить сервис
systemctl stop mytra            # или pkill -f 'uvicorn app:app'

# 3) заменить базу свежим слотом (A или B — по mtime)
sudo cp /opt/mytra/backups/sand_B.db /opt/mytra/sand.db

# 4) убрать старый WAL/SHM, иначе он «докатит» поверх восстановленной базы
sudo rm -f /opt/mytra/sand.db-wal /opt/mytra/sand.db-shm

# 5) проверить целостность и запустить
sudo sqlite3 /opt/mytra/sand.db 'PRAGMA integrity_check;'
systemctl start mytra
```
Права: файл `sand.db` должен принадлежать пользователю сервиса (`mytra`), иначе
`sudo chown mytra:mytra /opt/mytra/sand.db`.
