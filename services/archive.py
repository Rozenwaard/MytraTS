"""Архивация строк периода: mytra.main_afl → story.story_afl → story.consumers.

Ручной перенос по кнопке «Отправить в архив» в Финотчёте (для старых периодов).
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import STORY_DB_PATH
from data.story_models import StoryAfl

# Колонки story_afl без id — зеркало main_afl (минус 18 «лишних»).
STORY_AFL_COLUMNS = [c.name for c in StoryAfl.__table__.columns if c.name != 'id']

# Поля consumers (без id и metering_point).
CONSUMER_FIELDS = [
    'address', 'municipal_district', 'house_type', 'personal_account',
    'contract_status', 'contract_created_at', 'service_object_type',
    'subscriber_name', 'subscriber_type', 'subscriber_phone',
    'meter_model', 'meter_serial_number', 'manufacture_year',
    'last_verification_date', 'meter_tariff_rate', 'integer_capacity',
    'fractional_capacity', 'calibration_interval', 'rated_current',
    'rated_voltage', 'meter_installation_place', 'meter_status',
    'meter_ownership', 'seals',
]

_CHUNK = 900


async def archive_period_to_story(
    main_session: AsyncSession,
    period_fmt: str,
    story_db_path: str = STORY_DB_PATH,
) -> tuple[int, list[str]]:
    """Переносит строки периода (report = 'ГГГГ ММ') из main_afl в story_afl и удаляет из main_afl.

    Кросс-БД перенос через ATTACH: `INSERT … SELECT` + `DELETE` в одной транзакции
    (атомарно). Возвращает (число перенесённых строк, список metering_point).
    """
    cols = ", ".join(STORY_AFL_COLUMNS)

    mps = (await main_session.execute(
        text("SELECT DISTINCT metering_point FROM main_afl "
             "WHERE report = :p AND metering_point IS NOT NULL AND metering_point != ''"),
        {"p": period_fmt})).scalars().all()

    await main_session.execute(text("ATTACH DATABASE :path AS story_db"), {"path": story_db_path})
    try:
        ins = await main_session.execute(
            text(f"INSERT OR IGNORE INTO story_db.story_afl ({cols}) "
                 f"SELECT {cols} FROM main_afl WHERE report = :p"),
            {"p": period_fmt})
        await main_session.execute(text("DELETE FROM main_afl WHERE report = :p"), {"p": period_fmt})
        await main_session.commit()
    except Exception:
        await main_session.rollback()
        raise
    finally:
        await main_session.execute(text("DETACH DATABASE story_db"))
        await main_session.commit()

    return int(ins.rowcount or 0), list(mps)


async def archive_new_sources_to_story(
    main_session: AsyncSession,
    sand_session: AsyncSession,
    period_fmt: str,
    story_db_path: str = STORY_DB_PATH,
) -> int:
    """Переносит MytraGo, РКС и Балансы периода в общий story_afl."""
    moved = 0
    latest = (
        "(SELECT r2.rowid FROM rks_mobile_reports r2 "
        "WHERE r2.task_number = {alias}.task_number "
        "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1)"
    )
    await main_session.execute(text("ATTACH DATABASE :path AS story_db"), {"path": story_db_path})
    try:
        result = await main_session.execute(text(
            "INSERT OR IGNORE INTO story_db.story_afl ("
            "task_number, task_source, task_type, work_type_in_task, created_at, address, "
            "municipal_district, personal_account, meter_serial_number, metering_point, phase, "
            "work_type, status, customer, task_report, region, grid, done_day, "
            "reestr_number, reestr_date, report, norm, executor, executor_organization, comment"
            ") SELECT CAST(id AS TEXT), 'Балансы', act_type, work_type, loaded_at, address, "
            "district, eo_number, meter_number, tu_code, phase, work_type, status, 'РЛЭ', "
            "task_report, region, grid, act_date, reestr_number, reestr_date, report, norm, "
            "executor, department, co_executors "
            "FROM mobnuis WHERE report = :period ORDER BY id"), {"period": period_fmt})
        moved += int(result.rowcount or 0)
        await main_session.execute(text("DELETE FROM mobnuis WHERE report = :period"), {"period": period_fmt})
        await main_session.commit()
    finally:
        await main_session.execute(text("DETACH DATABASE story_db"))
        await main_session.commit()

    await sand_session.execute(text("ATTACH DATABASE :path AS story_db"), {"path": story_db_path})
    try:
        own_sql = (
            "INSERT OR IGNORE INTO story_db.story_afl ("
            "task_number, task_source, task_type, work_type_in_task, created_at, due_date, address, "
            "municipal_district, house_type, personal_account, subscriber_name, subscriber_type, "
            "subscriber_phone, metering_point, meter_model, meter_serial_number, meter_tariff_rate, "
            "rated_current, rated_voltage, meter_installation_place, phase, seals, work_type, status, "
            "customer, task_report, region, grid, done_day, reestr_number, reestr_date, report, norm, "
            "executor, executor_organization"
            ") SELECT o.task_number, 'MytraGo', o.task_type, o.work_type, o.created_at, o.due_date, "
            "o.address, o.district, o.house_type, o.contract_number, o.consumer_name, o.fl_yul, "
            "o.phone_mobile, o.tu_id, o.meter_model, o.meter_serial, o.tariff_count, o.current_rating, "
            "o.voltage_rating, o.meter_installation_place, o.phase, o.seal_number, o.work_type, "
            "o.status, 'РЛЭ', r.task_report, o.region, o.grid, r.done_day, o.reestr_number, "
            "o.reestr_date, o.report, r.norm, o.assignee, o.department "
            "FROM owntask o LEFT JOIN rks_mobile_reports r ON r.rowid = " +
            latest.format(alias="o") +
            " WHERE o.report = :period AND o.status IN ('Выполнено','Отправлено') ORDER BY o.id"
        )
        result = await sand_session.execute(text(own_sql), {"period": period_fmt})
        moved += int(result.rowcount or 0)
        rks_sql = (
            "INSERT OR IGNORE INTO story_db.story_afl ("
            "task_number, task_source, task_type, work_type_in_task, created_at, due_date, address, "
            "municipal_district, personal_account, subscriber_name, subscriber_type, subscriber_phone, "
            "meter_model, meter_serial_number, phase, work_type, status, customer, task_report, region, "
            "grid, done_day, reestr_number, reestr_date, report, norm, executor, executor_organization"
            ") SELECT t.task_number, 'РКС', t.task_type, t.work_type, t.created_at, t.due_date, "
            "p.address, p.municipal_district, COALESCE(NULLIF(TRIM(c.energy_object_code), ''), c.contract_number), "
            "c.consumer_name, c.fl_yul, c.phone, p.meter_model, p.meter_serial, p.phase, t.work_type, "
            "t.status, 'РЛЭ', r.task_report, p.region, t.grid, r.done_day, t.reestr_number, "
            "t.reestr_date, t.report, r.norm, t.assignee, c.department "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "LEFT JOIN rks_mobile_reports r ON r.rowid = " + latest.format(alias="t") +
            " WHERE t.report = :period AND t.status IN ('Выполнено','Отправлено') ORDER BY t.id"
        )
        result = await sand_session.execute(text(rks_sql), {"period": period_fmt})
        moved += int(result.rowcount or 0)
        await sand_session.execute(text("DELETE FROM owntask WHERE report = :period"), {"period": period_fmt})
        await sand_session.execute(text("DELETE FROM rks_task WHERE report = :period"), {"period": period_fmt})
        await sand_session.commit()
    finally:
        await sand_session.execute(text("DETACH DATABASE story_db"))
        await sand_session.commit()
    return moved


async def fill_consumers(story_session: AsyncSession, metering_points: list[str]) -> int:
    """Для каждого metering_point берёт самую свежую строку story_afl и апсёртит в consumers."""
    if not metering_points:
        return 0

    upsert_sql = (
        f"INSERT INTO consumers (metering_point, {', '.join(CONSUMER_FIELDS)}) "
        f"VALUES (:mp, {', '.join(':f_' + f for f in CONSUMER_FIELDS)}) "
        f"ON CONFLICT(metering_point) DO UPDATE SET "
        f"{', '.join(f + ' = excluded.' + f for f in CONSUMER_FIELDS)}"
    )

    total = 0
    for i in range(0, len(metering_points), _CHUNK):
        chunk = metering_points[i:i + _CHUNK]
        ph = ", ".join(f":mp{j}" for j in range(len(chunk)))
        params = {f"mp{j}": v for j, v in enumerate(chunk)}

        rows = (await story_session.execute(
            text(
                f"SELECT metering_point, {', '.join(CONSUMER_FIELDS)} FROM ("
                f"SELECT metering_point, {', '.join(CONSUMER_FIELDS)}, "
                f"ROW_NUMBER() OVER (PARTITION BY metering_point "
                f"ORDER BY done_day DESC, created_at DESC, work_end_date DESC) AS rn "
                f"FROM story_afl WHERE metering_point IN ({ph})"
                f") WHERE rn = 1"
            ), params)).fetchall()

        for row in rows:
            d = dict(row._mapping)
            await story_session.execute(
                text(upsert_sql),
                {"mp": d["metering_point"], **{f"f_{f}": d[f] for f in CONSUMER_FIELDS}}
            )
        total += len(rows)

    await story_session.commit()
    return total
