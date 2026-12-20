from typing import Optional
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import Float, Text, Integer, LargeBinary

ROLES = ("администратор", "специалист", "менеджер", "оператор", "работник", "заказчик")
FIELD_ROLES = ("оператор", "работник")
ADMIN_ROLES = ("администратор", "специалист")


class Base(DeclarativeBase):
    pass


class RawAfl(Base):
    __tablename__ = 'raw_afl'

    id: Mapped[Optional[int]] = mapped_column(Integer, primary_key=True)
    task_number: Mapped[Optional[str]] = mapped_column(Text)
    task_source: Mapped[Optional[str]] = mapped_column(Text)
    task_type: Mapped[Optional[str]] = mapped_column(Text)
    work_type_in_task: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[Optional[str]] = mapped_column(Text)
    address: Mapped[Optional[str]] = mapped_column(Text)
    municipal_district: Mapped[Optional[str]] = mapped_column(Text)
    house_type: Mapped[Optional[str]] = mapped_column(Text)
    personal_account: Mapped[Optional[str]] = mapped_column(Text)
    contract_status: Mapped[Optional[str]] = mapped_column(Text)
    contract_created_at: Mapped[Optional[str]] = mapped_column(Text)
    debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date: Mapped[Optional[str]] = mapped_column(Text)
    disconnection_reconnection_debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date_1: Mapped[Optional[str]] = mapped_column(Text)
    notification_debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date_2: Mapped[Optional[float]] = mapped_column(Float)
    due_date: Mapped[Optional[str]] = mapped_column(Text)
    service_object_type: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_name: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_type: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_phone: Mapped[Optional[str]] = mapped_column(Text)
    metering_point: Mapped[Optional[str]] = mapped_column(Text)
    meter_type: Mapped[Optional[str]] = mapped_column(Text)
    meter_model: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval: Mapped[Optional[float]] = mapped_column(Float)
    rated_current: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place: Mapped[Optional[str]] = mapped_column(Text)
    meter_status: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership: Mapped[Optional[str]] = mapped_column(Text)
    active_disconnection: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t1_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t2_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t3_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_estimated_readings_date: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t1_control: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t2_control: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t3_control: Mapped[Optional[str]] = mapped_column(Text)
    last_control_readings_date: Mapped[Optional[str]] = mapped_column(Text)
    seals: Mapped[Optional[str]] = mapped_column(Text)
    has_current_transformer: Mapped[Optional[str]] = mapped_column(Text)
    has_voltage_transformer: Mapped[Optional[str]] = mapped_column(Text)
    meter_inspection_results: Mapped[Optional[str]] = mapped_column(Text)
    meter_type_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_model_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number_1: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year_1: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate_1: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity_1: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity_1: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval_1: Mapped[Optional[float]] = mapped_column(Float)
    rated_current_1: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership_1: Mapped[Optional[str]] = mapped_column(Text)
    seals_1: Mapped[Optional[str]] = mapped_column(Text)
    t1: Mapped[Optional[str]] = mapped_column(Text)
    t2: Mapped[Optional[str]] = mapped_column(Text)
    t3: Mapped[Optional[str]] = mapped_column(Text)
    violations: Mapped[Optional[str]] = mapped_column(Text)
    meter_status_date: Mapped[Optional[str]] = mapped_column(Text)
    meter_malfunction: Mapped[Optional[str]] = mapped_column(Text)
    unauthorized_interference: Mapped[Optional[str]] = mapped_column(Text)
    unauthorized_connection: Mapped[Optional[str]] = mapped_column(Text)
    additional_violations: Mapped[Optional[str]] = mapped_column(Text)
    unsuccessful_inspection_reason: Mapped[Optional[str]] = mapped_column(Text)
    work_type: Mapped[Optional[str]] = mapped_column(Text)
    work_result: Mapped[Optional[str]] = mapped_column(Text)
    meter_type_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_model_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number_2: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year_2: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate_2: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity_2: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity_2: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval_2: Mapped[Optional[float]] = mapped_column(Float)
    rated_current_2: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership_2: Mapped[Optional[str]] = mapped_column(Text)
    seals_2: Mapped[Optional[str]] = mapped_column(Text)
    t1_1: Mapped[Optional[str]] = mapped_column(Text)
    t2_1: Mapped[Optional[str]] = mapped_column(Text)
    t3_1: Mapped[Optional[str]] = mapped_column(Text)
    final_meter_status: Mapped[Optional[str]] = mapped_column(Text)
    acts: Mapped[Optional[str]] = mapped_column(Text)
    comment: Mapped[Optional[str]] = mapped_column(Text)
    work_start_date: Mapped[Optional[str]] = mapped_column(Text)
    work_end_date: Mapped[Optional[str]] = mapped_column(Text)
    sent_to_billing: Mapped[Optional[str]] = mapped_column(Text)
    billing_sent_at: Mapped[Optional[str]] = mapped_column(Text)
    task_organization: Mapped[Optional[str]] = mapped_column(Text)
    third_party_organization: Mapped[Optional[str]] = mapped_column(Text)
    assignee: Mapped[Optional[str]] = mapped_column(Text)
    executor: Mapped[Optional[str]] = mapped_column(Text)
    executor_organization: Mapped[Optional[str]] = mapped_column(Text)
    visit_reason: Mapped[Optional[str]] = mapped_column(Text)
    verified: Mapped[Optional[str]] = mapped_column(Text)
    verified_at: Mapped[Optional[str]] = mapped_column(Text)
    verified_by: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[Optional[str]] = mapped_column(Text)
    work_result_1: Mapped[Optional[str]] = mapped_column(Text)
    status_changed_at: Mapped[Optional[str]] = mapped_column(Text)
    task_link: Mapped[Optional[str]] = mapped_column(Text)
    customer: Mapped[Optional[str]] = mapped_column(Text)
    task_output: Mapped[Optional[str]] = mapped_column(Text)
    task_report: Mapped[Optional[str]] = mapped_column(Text)
    task_detail: Mapped[Optional[str]] = mapped_column(Text)
    region: Mapped[Optional[str]] = mapped_column(Text)
    grid: Mapped[Optional[str]] = mapped_column(Text)
    task_report_id: Mapped[Optional[str]] = mapped_column(Text)
    done_day: Mapped[Optional[str]] = mapped_column(Text)
    done_day_type: Mapped[Optional[str]] = mapped_column(Text)
    phase: Mapped[Optional[str]] = mapped_column(Text)  # 1ф/3ф (по meter_model_phase)


class MainAfl(Base):
    __tablename__ = 'main_afl'

    id: Mapped[Optional[int]] = mapped_column(Integer, primary_key=True)
    task_number: Mapped[Optional[str]] = mapped_column(Text, index=True)
    task_source: Mapped[Optional[str]] = mapped_column(Text)
    task_type: Mapped[Optional[str]] = mapped_column(Text)
    work_type_in_task: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[Optional[str]] = mapped_column(Text)
    address: Mapped[Optional[str]] = mapped_column(Text)
    municipal_district: Mapped[Optional[str]] = mapped_column(Text)
    house_type: Mapped[Optional[str]] = mapped_column(Text)
    personal_account: Mapped[Optional[str]] = mapped_column(Text)
    contract_status: Mapped[Optional[str]] = mapped_column(Text)
    contract_created_at: Mapped[Optional[str]] = mapped_column(Text)
    debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date: Mapped[Optional[str]] = mapped_column(Text)
    disconnection_reconnection_debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date_1: Mapped[Optional[str]] = mapped_column(Text)
    notification_debt_amount: Mapped[Optional[float]] = mapped_column(Float)
    debt_calculation_date_2: Mapped[Optional[float]] = mapped_column(Float)
    due_date: Mapped[Optional[str]] = mapped_column(Text)
    service_object_type: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_name: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_type: Mapped[Optional[str]] = mapped_column(Text)
    subscriber_phone: Mapped[Optional[str]] = mapped_column(Text)
    metering_point: Mapped[Optional[str]] = mapped_column(Text)
    meter_type: Mapped[Optional[str]] = mapped_column(Text)
    meter_model: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval: Mapped[Optional[float]] = mapped_column(Float)
    rated_current: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place: Mapped[Optional[str]] = mapped_column(Text)
    meter_status: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership: Mapped[Optional[str]] = mapped_column(Text)
    active_disconnection: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t1_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t2_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t3_estimated: Mapped[Optional[str]] = mapped_column(Text)
    last_estimated_readings_date: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t1_control: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t2_control: Mapped[Optional[str]] = mapped_column(Text)
    last_readings_t3_control: Mapped[Optional[str]] = mapped_column(Text)
    last_control_readings_date: Mapped[Optional[str]] = mapped_column(Text)
    seals: Mapped[Optional[str]] = mapped_column(Text)
    has_current_transformer: Mapped[Optional[str]] = mapped_column(Text)
    has_voltage_transformer: Mapped[Optional[str]] = mapped_column(Text)
    meter_inspection_results: Mapped[Optional[str]] = mapped_column(Text)
    meter_type_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_model_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number_1: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year_1: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate_1: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity_1: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity_1: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval_1: Mapped[Optional[float]] = mapped_column(Float)
    rated_current_1: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place_1: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership_1: Mapped[Optional[str]] = mapped_column(Text)
    seals_1: Mapped[Optional[str]] = mapped_column(Text)
    t1: Mapped[Optional[str]] = mapped_column(Text)
    t2: Mapped[Optional[str]] = mapped_column(Text)
    t3: Mapped[Optional[str]] = mapped_column(Text)
    violations: Mapped[Optional[str]] = mapped_column(Text)
    meter_status_date: Mapped[Optional[str]] = mapped_column(Text)
    meter_malfunction: Mapped[Optional[str]] = mapped_column(Text)
    unauthorized_interference: Mapped[Optional[str]] = mapped_column(Text)
    unauthorized_connection: Mapped[Optional[str]] = mapped_column(Text)
    additional_violations: Mapped[Optional[str]] = mapped_column(Text)
    unsuccessful_inspection_reason: Mapped[Optional[str]] = mapped_column(Text)
    work_type: Mapped[Optional[str]] = mapped_column(Text)
    work_result: Mapped[Optional[str]] = mapped_column(Text)
    meter_type_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_model_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_serial_number_2: Mapped[Optional[str]] = mapped_column(Text)
    manufacture_year_2: Mapped[Optional[float]] = mapped_column(Float)
    last_verification_date_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_tariff_rate_2: Mapped[Optional[str]] = mapped_column(Text)
    integer_capacity_2: Mapped[Optional[float]] = mapped_column(Float)
    fractional_capacity_2: Mapped[Optional[float]] = mapped_column(Float)
    calibration_interval_2: Mapped[Optional[float]] = mapped_column(Float)
    rated_current_2: Mapped[Optional[str]] = mapped_column(Text)
    rated_voltage_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_installation_place_2: Mapped[Optional[str]] = mapped_column(Text)
    meter_ownership_2: Mapped[Optional[str]] = mapped_column(Text)
    seals_2: Mapped[Optional[str]] = mapped_column(Text)
    t1_1: Mapped[Optional[str]] = mapped_column(Text)
    t2_1: Mapped[Optional[str]] = mapped_column(Text)
    t3_1: Mapped[Optional[str]] = mapped_column(Text)
    final_meter_status: Mapped[Optional[str]] = mapped_column(Text)
    acts: Mapped[Optional[str]] = mapped_column(Text)
    comment: Mapped[Optional[str]] = mapped_column(Text)
    work_start_date: Mapped[Optional[str]] = mapped_column(Text)
    work_end_date: Mapped[Optional[str]] = mapped_column(Text)
    sent_to_billing: Mapped[Optional[str]] = mapped_column(Text)
    billing_sent_at: Mapped[Optional[str]] = mapped_column(Text)
    task_organization: Mapped[Optional[str]] = mapped_column(Text)
    third_party_organization: Mapped[Optional[str]] = mapped_column(Text)
    assignee: Mapped[Optional[str]] = mapped_column(Text)
    executor: Mapped[Optional[str]] = mapped_column(Text)
    executor_organization: Mapped[Optional[str]] = mapped_column(Text)
    visit_reason: Mapped[Optional[str]] = mapped_column(Text)
    verified: Mapped[Optional[str]] = mapped_column(Text)
    verified_at: Mapped[Optional[str]] = mapped_column(Text)
    verified_by: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[Optional[str]] = mapped_column(Text)
    work_result_1: Mapped[Optional[str]] = mapped_column(Text)
    status_changed_at: Mapped[Optional[str]] = mapped_column(Text)
    task_link: Mapped[Optional[str]] = mapped_column(Text)
    customer: Mapped[Optional[str]] = mapped_column(Text)
    task_output: Mapped[Optional[str]] = mapped_column(Text)
    task_report: Mapped[Optional[str]] = mapped_column(Text)
    task_detail: Mapped[Optional[str]] = mapped_column(Text)
    region: Mapped[Optional[str]] = mapped_column(Text)
    grid: Mapped[Optional[str]] = mapped_column(Text)
    task_report_id: Mapped[Optional[str]] = mapped_column(Text)
    done_day: Mapped[Optional[str]] = mapped_column(Text)
    done_day_type: Mapped[Optional[str]] = mapped_column(Text)
    phase: Mapped[Optional[str]] = mapped_column(Text)  # 1ф/3ф (по meter_model_phase)
    reestr_number: Mapped[Optional[str]] = mapped_column(Text)
    reestr_date: Mapped[Optional[str]] = mapped_column(Text)
    report: Mapped[Optional[str]] = mapped_column(Text)
    errors: Mapped[Optional[str]] = mapped_column(Text)
    errors_seen: Mapped[Optional[str]] = mapped_column(Text)  # снимок последних вычисленных ошибок
    norm: Mapped[Optional[int]] = mapped_column(Integer)  # база (основной вид работ)
    extra: Mapped[Optional[int]] = mapped_column(Integer)  # доп. («Код …», «+5 Алькор»)


class Tabel(Base):
    __tablename__ = 'tabel'

    id: Mapped[Optional[int]] = mapped_column(Integer, primary_key=True)
    staff_id: Mapped[Optional[str]] = mapped_column(Text)   # табельный номер
    period: Mapped[Optional[str]] = mapped_column(Text)     # «ГГГГ ММ» (с пробелом, как report)
    minutes: Mapped[Optional[float]] = mapped_column(Float) # часы × 60
    position: Mapped[Optional[str]] = mapped_column(Text)   # должность из файла (col4), для категорий и missing
    name: Mapped[Optional[str]] = mapped_column(Text)       # ФИО из файла (col3), для missing


class Carte(Base):
    __tablename__ = 'carte'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    absolute: Mapped[Optional[float]] = mapped_column(Float)  # норматив, минуты
    price: Mapped[Optional[float]] = mapped_column(Float)     # цена, ₽
    kind: Mapped[Optional[str]] = mapped_column(Text)         # 'base' | 'replacement' | 'additional'
    planned: Mapped[Optional[float]] = mapped_column(Float)   # норматив при «Плановый» (NULL = как absolute)
    detail: Mapped[Optional[str]] = mapped_column(Text)       # task_detail для кодов/причин (NULL у base)


class WorkCatalog(Base):
    __tablename__ = 'work_catalog'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer: Mapped[Optional[str]] = mapped_column(Text)     # 'ПСК' | 'РЛЭ' (NULL у non-base)
    title: Mapped[str] = mapped_column(Text)                  # полное название работы
    short: Mapped[Optional[str]] = mapped_column(Text)        # короткое = task_report
    norm: Mapped[Optional[int]] = mapped_column(Integer)      # норматив, минуты
    price: Mapped[Optional[float]] = mapped_column(Float)     # стоимость, ₽
    kind: Mapped[Optional[str]] = mapped_column(Text)         # 'base' | 'replacement' | 'additional'
    planned: Mapped[Optional[int]] = mapped_column(Integer)   # норматив при «Плановый» (NULL = как norm)
    detail: Mapped[Optional[str]] = mapped_column(Text)       # task_detail для кодов/причин (NULL у base)


class MeterModelPhase(Base):
    __tablename__ = 'meter_model_phase'

    meter_model: Mapped[str] = mapped_column(Text, primary_key=True)
    phase: Mapped[str] = mapped_column(Text)                  # '1ф' | '3ф'


class House(Base):
    __tablename__ = 'houses'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    region: Mapped[Optional[str]] = mapped_column(Text)       # 'ЛО' | 'СПб'
    city: Mapped[Optional[str]] = mapped_column(Text)         # населённый пункт (нормализованный)
    street: Mapped[Optional[str]] = mapped_column(Text)
    house: Mapped[Optional[str]] = mapped_column(Text)
    corpus: Mapped[Optional[str]] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text, unique=True)       # регион|город|улица|дом|корпус


class Utalo(Base):
    __tablename__ = 'utalo'

    id: Mapped[Optional[int]] = mapped_column(Integer, primary_key=True)
    period: Mapped[Optional[str]] = mapped_column(Text)
    staff_id: Mapped[Optional[str]] = mapped_column(Text)
    full_name: Mapped[Optional[str]] = mapped_column(Text)
    position: Mapped[Optional[str]] = mapped_column(Text)
    dept: Mapped[Optional[str]] = mapped_column(Text)
    task_report: Mapped[Optional[str]] = mapped_column(Text)
    count: Mapped[Optional[int]] = mapped_column(Integer)
    norm_sum: Mapped[Optional[int]] = mapped_column(Integer)


class Calendar(Base):
    __tablename__ = 'calendar'
    
    d: Mapped[str] = mapped_column(Text, primary_key=True)
    dayofweek: Mapped[int] = mapped_column(Integer)
    weekday: Mapped[str] = mapped_column(Text)
    quarter: Mapped[int] = mapped_column(Integer)
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    day: Mapped[int] = mapped_column(Integer)
    week: Mapped[int] = mapped_column(Integer)
    stamp: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)


class User(Base):
    __tablename__ = 'users'
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(Text)
    dept: Mapped[str] = mapped_column(Text)
    locale: Mapped[Optional[str]] = mapped_column(Text)
    position: Mapped[Optional[str]] = mapped_column(Text)
    staff_id: Mapped[Optional[str]] = mapped_column(Text)
    password_hash: Mapped[Optional[str]] = mapped_column(Text)
    temp_password_hash: Mapped[Optional[str]] = mapped_column(Text)  # одноразовый пароль (A3)
    last_seen: Mapped[str] = mapped_column(Text)
    settings: Mapped[Optional[str]] = mapped_column(Text)
    role: Mapped[Optional[str]] = mapped_column(Text)
    executor_name: Mapped[Optional[str]] = mapped_column(Text)  # точное написание ФИО из main_afl.executor
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    @property
    def derived_role(self) -> str:
        if self.dept == "Отдел организации" and self.position == "Директор":
            return "администратор"
        elif self.dept == "Отдел организации":
            return "специалист"
        elif self.position == "Начальник отделения":
            return "менеджер"
        else:
            return "оператор"

    @property
    def effective_role(self) -> str:
        return self.role or self.derived_role


class QuarantineStatus(Base):
    __tablename__ = 'quarantine_status'

    executor: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(Text)  # 'рассмотрение' | 'блок'
    executor_organization: Mapped[Optional[str]] = mapped_column(Text)


class MissingDismissed(Base):
    __tablename__ = 'missing_dismissed'

    staff_id: Mapped[str] = mapped_column(Text, primary_key=True)


class HelpPage(Base):
    __tablename__ = 'help_pages'

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)   # JSON: {"blocks": [...]}
    updated_at: Mapped[Optional[str]] = mapped_column(Text)


class HelpFile(Base):
    __tablename__ = 'help_files'

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    filename: Mapped[str] = mapped_column(Text)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class DiscrepanciesLog(Base):
    __tablename__ = 'discrepancies_log'

    id: Mapped[Optional[int]] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(Text)
    payload: Mapped[str] = mapped_column(Text)   # JSON: {task_number: {task_report, task_detail, reestr_number, reestr_date, report, norm, extra}}
    created_at: Mapped[str] = mapped_column(Text)


class StatusState(Base):
    __tablename__ = 'status_state'

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class AppSetting(Base):
    __tablename__ = 'app_settings'

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Ticket(Base):
    __tablename__ = 'tickets'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_numbers: Mapped[str] = mapped_column(Text)     # JSON-массив номеров заданий
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)           # 'open' | 'closed'
    author_id: Mapped[int] = mapped_column(Integer)     # users.id автора
    author_name: Mapped[str] = mapped_column(Text)      # снапшот ФИО автора
    author_staff_id: Mapped[str] = mapped_column(Text)  # табельный номер автора
    created_at: Mapped[str] = mapped_column(Text)
    answered_at: Mapped[Optional[str]] = mapped_column(Text)
    answered_by: Mapped[Optional[str]] = mapped_column(Text)