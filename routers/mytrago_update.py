"""Обновление мобильного APK через бэкофис.

Админ загружает APK в разделе MytraGo; бэкенд хранит файл и version.json,
приложение проверяет версию и ставит обновление поверх (данные сохраняются).
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from litestar import Router, get, post
from litestar.connection import Request
from litestar.exceptions import NotAuthorizedException
from litestar.response import File, Response
from sqlalchemy.ext.asyncio import AsyncSession

from deps import get_current_user, require_auth

ADMIN_ROLES = ("администратор", "специалист")
BASE_DIR = Path(__file__).resolve().parent.parent
APK_DIR = BASE_DIR / "apk_data"
APK_DIR.mkdir(exist_ok=True)
APK_FILE = APK_DIR / "mytrago.apk"
VERSION_FILE = APK_DIR / "version.json"
MAX_SIZE = 120 * 1024 * 1024


def _json(payload: dict, status: int = 200) -> Response:
    return Response(content=json.dumps(payload, ensure_ascii=False),
                    media_type="application/json", status_code=status)


@get("/mytrago/version")
async def api_app_version(request: Request) -> Response:
    if not VERSION_FILE.exists():
        return _json({"versionCode": 0, "versionName": None})
    data = json.loads(VERSION_FILE.read_text(encoding="utf-8"))
    base = str(request.base_url).rstrip("/")
    data["url"] = f"{base}/api/mytrago/apk"
    return _json(data)


@get("/mytrago/apk")
async def api_app_apk() -> File:
    if not APK_FILE.exists():
        return _json({"error": "APK ещё не загружен"}, 404)
    return File(path=str(APK_FILE),
                media_type="application/vnd.android.package-archive",
                filename="MytraGo.apk")


@post("/mytrago/apk", guards=[require_auth])
async def api_app_upload(request: Request, db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    if not user or user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()

    form = await request.form()
    file = form.get("file")
    if file is None:
        return _json({"error": "Не передан файл APK"}, 400)

    version_name = str(form.get("versionName") or "").strip() or datetime.now().strftime("%Y-%m-%d %H:%M")
    filename = str(getattr(file, "filename", "") or "")
    match = re.match(r"^(\d+)", filename)
    version_code_raw = str(form.get("versionCode") or "").strip()
    if version_code_raw:
        try:
            version_code = int(version_code_raw)
        except ValueError:
            return _json({"error": "versionCode должен быть числом"}, 400)
    elif match:
        version_code = int(match.group(1))
        version_name = match.group(1)
    else:
        version_code = int(datetime.now().timestamp())
        if VERSION_FILE.exists():
            try:
                prev = json.loads(VERSION_FILE.read_text(encoding="utf-8")).get("versionCode") or 0
                version_code = max(version_code, int(prev) + 1)
            except (ValueError, json.JSONDecodeError):
                pass
    notes = str(form.get("notes") or "").strip()

    content = await file.read()
    if not content:
        return _json({"error": "Пустой файл"}, 400)
    if len(content) > MAX_SIZE:
        return _json({"error": "APK больше 120 МБ"}, 413)

    sha = hashlib.sha256(content).hexdigest()
    APK_FILE.write_bytes(content)
    meta = {
        "versionName": version_name,
        "versionCode": version_code,
        "sha256": sha,
        "size": len(content),
        "notes": notes,
        "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    VERSION_FILE.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return _json({"success": True, **meta})


mytrago_update_router = Router("/api", route_handlers=[
    api_app_version, api_app_apk, api_app_upload,
])
