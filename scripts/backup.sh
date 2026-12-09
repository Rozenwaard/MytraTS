#!/bin/bash
# Ночной бэкап: два файла по кругу (A/B).
# Слот выбираем по состоянию: читаем последний слот и пишем В ДРУГОЙ.
# Так чередование гарантировано на каждый запуск (и не зависит от календаря:
# двойной запуск, смена года/месяца и т.п. не ломают пару «последняя/предыдущая»).
#
# Cron (UTC):  21 21 * * *   -> 00:21 MSK
# Если крон не умеет CRON_TZ и сервер в MSK:  21 0 * * *
#
# Использование:
#   DB_DIR=/opt/mytra BK_DIR=/opt/mytra/backups ./backup.sh
set -euo pipefail

DB_DIR="${DB_DIR:-/opt/mytra}"
BK_DIR="${BK_DIR:-/opt/mytra/backups}"
DBS=(sand inbound mytra)

STATE_FILE="$BK_DIR/.last_slot"
LAST=$(cat "$STATE_FILE" 2>/dev/null || true)
if [ "$LAST" = "A" ]; then SLOT=B; else SLOT=A; fi

mkdir -p "$BK_DIR"
TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)

for db in "${DBS[@]}"; do
  src="$DB_DIR/$db.db"
  [ -f "$src" ] || continue
  dst="$BK_DIR/${db}_${SLOT}.db"
  sqlite3 "$src" ".backup '$dst'"
  echo "$TS $db -> ${db}_${SLOT}.db"
done

echo "$SLOT" > "$STATE_FILE"
