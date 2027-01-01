"""Точка входа приложения MytraTS.

Собирает Litestar-приложение из тематических роутеров (см. routers/).
"""

import json

from dotenv import load_dotenv
from litestar import Litestar
from litestar.config.compression import CompressionConfig
from litestar.config.cors import CORSConfig
from litestar.exceptions import NotFoundException
from litestar.middleware.session.client_side import CookieBackendConfig
from litestar.response import Response

from data.config import sqlalchemy_plugin, SECRET_KEY
from routers.auth import auth_router
from routers.dashboard import dashboard_router
from routers.fin_report import fin_report_router
from routers.fin_report_mytrago import fin_report_mytrago_router
from routers.help import help_router
from routers.lookups import lookups_router
from routers.main_afl import main_afl_router
from routers.premium import premium_router
from routers.reestr import reestr_router
from routers.report import report_router
from routers.rle import rle_router
from routers.sla import sla_router
from routers.story import story_router
from routers.tickets import tickets_router
from routers.ulr import ulr_router
from routers.rks import rks_router
from routers.rks_uploads import rks_uploads_router
from routers.rks_mobile import mobile_router
from routers.owntask import own_task_router
from routers.mytrago_update import mytrago_update_router
from routers.maps import maps_router
from routers.upload import upload_router
from routers.balances import balances_router
from routers.users import users_router
from middleware import CustomerAccessMiddleware

load_dotenv()
session_config = CookieBackendConfig(secret=SECRET_KEY.encode())

cors_config = CORSConfig(
    allow_origins=[
        "http://localhost:5174",   # dev (Vite)
        "http://localhost",        # Capacitor Android (по умолчанию)
        "https://localhost",       # Capacitor Android (androidScheme: 'https')
        "capacitor://localhost",   # Capacitor iOS
    ],
    allow_credentials=True,
)

app = Litestar(
    route_handlers=[
        auth_router,
        upload_router,
        users_router,
        main_afl_router,
        premium_router,
        reestr_router,
        report_router,
        rle_router,
        sla_router,
        story_router,
        tickets_router,
        dashboard_router,
        lookups_router,
        fin_report_router,
        fin_report_mytrago_router,
        help_router,
        ulr_router,
        rks_router,
        rks_uploads_router,
        own_task_router,
        mobile_router,
        mytrago_update_router,
        maps_router,
        balances_router,
    ],
    plugins=[sqlalchemy_plugin],
    middleware=[session_config.middleware, CustomerAccessMiddleware],
    cors_config=cors_config,
    compression_config=CompressionConfig(backend="gzip"),
    exception_handlers={NotFoundException: lambda r, e: Response(content=json.dumps({"error": "Not found"}), media_type="application/json", status_code=404)},
    request_max_body_size=120 * 1024 * 1024,
)
