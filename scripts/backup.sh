#!/bin/bash
# Ночной бэкап: два файла по кругу (A/B), по чётности дня года (UTC).
# Цель — не глубина истории, а страховка от «плохого» бэкапа.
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

DAY=$(date -u +%j)
if [ $((10#$DAY % 2)) -eq 0 ]; then SLOT=A; else SLOT=B; fi

mkdir -p "$BK_DIR"
TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)

for db in "${DBS[@]}"; do
  src="$DB_DIR/$db.db"
  [ -f "$src" ] || continue
  dst="$BK_DIR/${db}_${SLOT}.db"
  sqlite3 "$src" ".backup '$dst'"
  echo "$TS $db -> ${db}_${SLOT}.db"
done
