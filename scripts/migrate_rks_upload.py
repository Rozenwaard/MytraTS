"""Добавляет таблицу пакетов загрузки РКС и поля задания.

Запуск:
    python scripts/migrate_rks_upload.py /opt/mytra/sand.db

Скрипт идемпотентный: повторный запуск безопасен.
"""
import sqlite3
import sys
from pathlib import Path


def migrate(target_path: Path) -> None:
    if not target_path.exists():
        raise SystemExit(f"Нет файла: {target_path}")
    db = sqlite3.connect(target_path)
    cur = db.cursor()

    cols = {r[1] for r in cur.execute("PRAGMA table_info('rks_task')")}
    if not cols:
        raise SystemExit("В базе нет таблицы rks_task")
    if "upload_id" not in cols:
        cur.execute("ALTER TABLE rks_task ADD COLUMN upload_id INTEGER")
        print("rks_task.upload_id: добавлена")
    if "task_text" not in cols:
        cur.execute("ALTER TABLE rks_task ADD COLUMN task_text TEXT")
        print("rks_task.task_text: добавлена")
    for name in ("customer", "grid", "tag", "planned_at"):
        if name not in cols:
            cur.execute(f"ALTER TABLE rks_task ADD COLUMN {name} TEXT")
            print(f"rks_task.{name}: добавлена")

    cur.execute(
        "CREATE TABLE IF NOT EXISTS rks_upload ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "created_at TEXT, created_by INTEGER, "
        "source_format TEXT, source_filename TEXT, source_sha256 TEXT, "
        "request_number TEXT, letter_number TEXT, work_type TEXT, "
        "customer TEXT, grid TEXT, "
        "rows_total INTEGER DEFAULT 0, rows_imported INTEGER DEFAULT 0, "
        "rows_skipped INTEGER DEFAULT 0, errors_json TEXT)"
    )
    upload_cols = {r[1] for r in cur.execute("PRAGMA table_info('rks_upload')")}
    for name in ("customer", "grid"):
        if name not in upload_cols:
            cur.execute(f"ALTER TABLE rks_upload ADD COLUMN {name} TEXT")
            print(f"rks_upload.{name}: добавлена")

    point_cols = {r[1] for r in cur.execute("PRAGMA table_info('rks_consumer_point')")}
    if point_cols:
        for name, kind in (
            ("object_type", "TEXT"), ("apartment", "TEXT"),
            ("admin_district", "TEXT"), ("admin_rayon", "TEXT"),
        ):
            if name not in point_cols:
                cur.execute(f"ALTER TABLE rks_consumer_point ADD COLUMN {name} {kind}")
                print(f"rks_consumer_point.{name}: добавлена")
        cur.execute("UPDATE rks_consumer_point SET object_type='ИЖС', apartment=NULL")

    report_cols = {r[1] for r in cur.execute("PRAGMA table_info('rks_mobile_reports')")}
    if report_cols:
        for name in ("mpi", "mpi_expired"):
            if name not in report_cols:
                cur.execute(f"ALTER TABLE rks_mobile_reports ADD COLUMN {name} TEXT")
                print(f"rks_mobile_reports.{name}: добавлена")

    cur.execute(
        "CREATE TABLE IF NOT EXISTS rks_duty_executors ("
        "assignee TEXT PRIMARY KEY, sort_order INTEGER DEFAULT 0, updated_at TEXT)"
    )
    cur.execute("CREATE INDEX IF NOT EXISTS ix_rks_task_upload_id ON rks_task(upload_id)")
    db.commit()
    db.close()
    print(f"Готово: {target_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Укажите путь к sand.db")
    migrate(Path(sys.argv[1]))
