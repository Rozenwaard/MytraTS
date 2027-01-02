"""Разметка дублей отчётного периода.

Правило sources:
- Алькор — только по совпадению `task_number`; несколько строк на один ЭО
  у Алькора легитимны и не считаются дублями.
- MytraGo, РКС и Балансы — по номеру ЭО; в группе остаётся строка с большим
  нормативом work_catalog, при равном нормативе — Балансы → РКС → MytraGo.
- Патовая группа ФЛ (равный норматив внутри источника): выбирается строка с
  более свежей плановой датой, затем с более ранней датой работ.
- Группы ЮЛ с равным нормативом внутри источника не размечаются автоматически:
  они выводятся в отчёт для обсуждения. Остальные строки-дубли помечаются
  `duplicate_of`, вид работ становится «Дубль отчёта», реестр и отчёт
  обнуляются; строки больше не попадают в новые реестры/отчёты.

Запуск (dry-run по умолчанию):
    python scripts/migrate_report_duplicates.py --mytra mytra.db --sand sand.db
Применение:
    python scripts/migrate_report_duplicates.py --mytra mytra.db --sand sand.db --apply

В конце отчётные метки периода снимаются со всех четырёх таблиц.
"""
from __future__ import annotations

import argparse
import calendar
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

SOURCE_LABELS = {
    "alkor": "Алькор",
    "balances": "Балансы",
    "rks": "РКС",
    "mytrago": "Митраго",
}
SOURCE_RANK = {"alkor": 0, "balances": 1, "rks": 2, "mytrago": 3}
VALID_REESTR = "trim(coalesce(reestr_number, '')) <> '' AND trim(reestr_number) <> 'Отклонён'"


@dataclass
class Row:
    source: str
    id: int
    task_number: str | None
    eo: str
    customer: str | None
    task_report: str
    done_day: str
    norm: int
    report_rowid: int | None = None
    subject: str = ""
    planned: str = ""

    @property
    def label(self) -> str:
        return SOURCE_LABELS[self.source]

    @property
    def ref(self) -> str:
        return str(self.task_number or self.id)


def _period_end(period: str) -> str:
    year, month = (int(x) for x in period.split("-"))
    return f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"


def _period_fmt(period: str) -> str:
    return period.replace("-", " ")


def _add_column(con: sqlite3.Connection, table: str, column: str) -> bool:
    cols = {r[1] for r in con.execute(f"PRAGMA table_info('{table}')")}
    if column not in cols:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        return True
    return False


def _work_catalog_norms(con: sqlite3.Connection):
    rows = con.execute(
        "SELECT customer, short, title, norm FROM work_catalog"
    ).fetchall()
    exact: dict[tuple[str, str], int] = {}
    fallback: dict[str, int] = {}
    for customer, short, title, norm in rows:
        value = int(norm or 0)
        for key in (short, title):
            if not key:
                continue
            fallback.setdefault(str(key), value)
            if customer:
                exact[(str(customer), str(key))] = value
    return exact, fallback


def _norm(exact, fallback, customer: str | None, task_report: str | None) -> int:
    if not task_report:
        return 0
    return exact.get(((customer or "").strip(), str(task_report)),
                     fallback.get(str(task_report), 0))


def _collect(mytra: sqlite3.Connection, sand: sqlite3.Connection, period: str, end: str):
    rows: list[Row] = []
    fmt = _period_fmt(period)

    for r in mytra.execute(
        "SELECT id, task_number, personal_account, customer, task_report, done_day "
        "FROM main_afl WHERE coalesce(trim(duplicate_of), '') = '' AND ("
        "report = ? OR (coalesce(trim(report), '') = '' "
        "AND status IN ('Завершено','Закрыто') "
        f"AND {VALID_REESTR} AND done_day IS NOT NULL AND done_day <= ?))",
        (fmt, end),
    ):
        rows.append(Row("alkor", r[0], r[1], str(r[2] or "").strip(), r[3],
                        str(r[4] or ""), str(r[5] or ""), 0))
    for r in mytra.execute(
        "SELECT id, eo_number, task_report, act_date, status, report, "
        f"{VALID_REESTR} AS valid_reestr, duplicate_of, fl_yul, planned_date "
        "FROM mobnuis WHERE coalesce(trim(duplicate_of), '') = '' AND ("
        "report = ? OR (coalesce(trim(report), '') = '' AND status = 'Отправлено' "
        f"AND {VALID_REESTR} AND act_date IS NOT NULL AND act_date <= ?))",
        (fmt, end),
    ):
        if (r[5] or "").strip() and not r[6]:
            continue
        rows.append(Row("balances", r[0], None, str(r[1] or "").strip(), "РЛЭ",
                        str(r[2] or ""), str(r[3] or ""), 0, None,
                        str(r[8] or "").strip(), str(r[9] or "").strip()))

    report_sub = (
        "(SELECT r2.rowid FROM rks_mobile_reports r2 "
        "WHERE r2.task_number = t.task_number "
        "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1)"
    )
    for source, table, eo_expr, subject_expr, join in (
        ("mytrago", "owntask", "t.contract_number", "t.fl_yul",
         ""),
        ("rks", "rks_task", "c.energy_object_code", "c.fl_yul",
         "JOIN rks_consumer_point p ON p.id = t.point_id "
         "JOIN rks_consumer c ON c.id = p.consumer_id "),
    ):
        sql = (
            "SELECT t.id, t.task_number, "
            f"{eo_expr}, t.customer, r.task_report, r.done_day, r.rowid, "
            "t.status, t.report, "
            f"{VALID_REESTR.replace('reestr_number', 't.reestr_number')}, "
            f"{subject_expr}, t.due_date "
            f"FROM {table} t {join}"
            "LEFT JOIN rks_mobile_reports r ON r.rowid = " + report_sub + " "
            "WHERE coalesce(trim(t.duplicate_of), '') = '' AND ("
            "t.report = ? OR (coalesce(trim(t.report), '') = '' "
            "AND t.status = 'Отправлено' "
            f"AND {VALID_REESTR.replace('reestr_number', 't.reestr_number')} "
            "AND r.done_day IS NOT NULL AND r.done_day <= ?))"
        )
        for r in sand.execute(sql, (fmt, end)):
            rows.append(Row(source, r[0], r[1], str(r[2] or "").strip(), r[3],
                            str(r[4] or ""), str(r[5] or ""), 0, r[6],
                            str(r[10] or "").strip(), str(r[11] or "").strip()))
    return rows


def _planned_order(value: str):
    raw = (value or "").strip()
    if not raw:
        return (1, 0)
    try:
        return (0, -date.fromisoformat(raw[:10]).toordinal())
    except ValueError:
        return (1, 0)


def _sort_key(row: Row):
    # Сначала норматив, затем приоритет источника, затем более свежая
    # плановая дата, затем более ранняя дата работ.
    return (
        -row.norm,
        SOURCE_RANK[row.source],
        _planned_order(row.planned),
        row.done_day or "9999-12-31",
        row.ref,
    )


def _same_norm_date_tie(group: list[Row]) -> bool:
    """Верхние две строки не разводятся плановой датой и датой работ."""
    if len(group) < 2:
        return False
    first, second = group[0], group[1]
    return (
        first.source == second.source
        and first.norm == second.norm
        and _planned_order(first.planned) == _planned_order(second.planned)
        and (first.done_day or "9999-12-31") == (second.done_day or "9999-12-31")
    )


def _build_groups(rows: list[Row]):
    """Алькор группируем по task_number, новые источники — по ЭО."""
    al = defaultdict(list)
    by_eo = defaultdict(list)
    for row in rows:
        if row.source == "alkor":
            if row.task_number:
                al[row.task_number].append(row)
        elif row.eo:
            by_eo[row.eo].append(row)
    return [(group, False) for group in al.values()] + [
        (group, True) for group in by_eo.values()
    ]


def _equal_norm_inside_source(group: list[Row]) -> bool:
    counts = Counter((row.source, row.norm) for row in group)
    return any(count > 1 for count in counts.values())


def migrate(mytra_path: str, sand_path: str, period: str, apply: bool) -> None:
    mytra = sqlite3.connect(mytra_path)
    sand = sqlite3.connect(sand_path)
    try:
        if apply:
            for table in ("main_afl", "mobnuis"):
                _add_column(mytra, table, "duplicate_of")
            for table in ("owntask", "rks_task"):
                _add_column(sand, table, "duplicate_of")
            mytra.commit()
            sand.commit()
        else:
            for con, tables in ((mytra, ("main_afl", "mobnuis")), (sand, ("owntask", "rks_task"))):
                for table in tables:
                    cols = {r[1] for r in con.execute(f"PRAGMA table_info('{table}')")}
                    if "duplicate_of" not in cols:
                        raise SystemExit(
                            f"Нет колонки {table}.duplicate_of — сначала запусти с --apply"
                        )

        exact, fallback = _work_catalog_norms(mytra)
        end = _period_end(period)
        rows = _collect(mytra, sand, period, end)
        for row in rows:
            row.norm = _norm(exact, fallback, row.customer, row.task_report)
        groups = _build_groups(rows)
        duplicates = []
        tie_groups = []
        for group, by_eo in groups:
            if len(group) < 2:
                continue
            group.sort(key=_sort_key)
            if by_eo and _equal_norm_inside_source(group):
                all_fl = all((row.subject or "").strip() == "ФЛ" for row in group)
                if not all_fl or _same_norm_date_tie(group):
                    tie_groups.append(group)
                    continue
            original = group[0]
            for row in group[1:]:
                duplicates.append((row, original))

        duplicate_group_count = sum(1 for group, _ in groups if len(group) > 1)
        candidate_duplicates = len(duplicates) + sum(len(g) - 1 for g in tie_groups)
        print(
            f"Период: {period}; кандидатов: {len(rows)}; групп дублей: {duplicate_group_count}; "
            f"строк-дублей по правилу: {candidate_duplicates}; "
            f"равный норматив внутри источника: {len(tie_groups)} групп / "
            f"{sum(len(g) - 1 for g in tie_groups)} строк; будет помечено: {len(duplicates)}"
        )
        if not apply:
            for row, original in duplicates[:10]:
                print(f"  {row.label} {row.ref} -> оригинал {original.label} {original.ref} "
                      f"(норма {original.norm})")
            if tie_groups:
                print("  На обсуждение (не размечаю):")
                for group in tie_groups[:10]:
                    values = ", ".join(
                        f"{row.label} {row.ref} (норма {row.norm})" for row in group
                    )
                    print(f"    ЭО {group[0].eo}: {values}")
            return

        for row, original in duplicates:
            marker = f"Дубль отчёта, оригинал {original.label} {original.ref}"
            if row.source == "alkor":
                mytra.execute(
                    "UPDATE main_afl SET duplicate_of = ?, task_report = 'Дубль отчёта', "
                    "reestr_number = NULL, reestr_date = NULL, report = NULL WHERE id = ?",
                    (marker, row.id),
                )
            elif row.source == "balances":
                mytra.execute(
                    "UPDATE mobnuis SET duplicate_of = ?, task_report = 'Дубль отчёта', "
                    "reestr_number = NULL, reestr_date = NULL, report = NULL, "
                    "status = 'Выполнено' WHERE id = ?",
                    (marker, row.id),
                )
            elif row.source == "mytrago":
                sand.execute(
                    "UPDATE owntask SET duplicate_of = ?, work_type = 'Дубль отчёта', "
                    "reestr_number = NULL, reestr_date = NULL, report = NULL, "
                    "status = 'Выполнено' WHERE id = ?",
                    (marker, row.id),
                )
                if row.report_rowid is not None:
                    sand.execute(
                        "UPDATE rks_mobile_reports SET task_report = 'Дубль отчёта' "
                        "WHERE rowid = ?", (row.report_rowid,),
                    )
            else:
                sand.execute(
                    "UPDATE rks_task SET duplicate_of = ?, work_type = 'Дубль отчёта', "
                    "reestr_number = NULL, reestr_date = NULL, report = NULL, "
                    "status = 'Выполнено' WHERE id = ?",
                    (marker, row.id),
                )
                if row.report_rowid is not None:
                    sand.execute(
                        "UPDATE rks_mobile_reports SET task_report = 'Дубль отчёта' "
                        "WHERE rowid = ?", (row.report_rowid,),
                    )

        fmt = _period_fmt(period)
        for con, tables in ((mytra, ("main_afl", "mobnuis")),
                            (sand, ("owntask", "rks_task"))):
            for table in tables:
                con.execute(f"UPDATE {table} SET report = NULL WHERE report = ?", (fmt,))
        mytra.commit()
        sand.commit()
        print(
            f"Помечено дублей: {len(duplicates)}; "
            f"групп на обсуждение: {len(tie_groups)} (не изменены); "
            f"метки отчёта {fmt} сняты."
        )
    finally:
        mytra.close()
        sand.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mytra", required=True)
    parser.add_argument("--sand", required=True)
    parser.add_argument("--period", default="2026-12")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    migrate(args.mytra, args.sand, args.period, args.apply)
