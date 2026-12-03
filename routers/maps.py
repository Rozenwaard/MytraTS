"""Территориальные пакеты карт для MytraGo."""
import json
from pathlib import Path

from litestar import Router, get
from litestar.response import File, Response

BASE_DIR = Path(__file__).resolve().parent.parent
MAPS_DIR = BASE_DIR / "apk_data" / "maps"
MAPS_DIR.mkdir(parents=True, exist_ok=True)

TITLES = {
    "vsevolozhsk": "Всеволожск",
    "vsevolozhsk-z15": "Всеволожск z15 (тест)",
    "vyborg": "Выборг",
    "gatchina": "Гатчина",
    "kingisepp": "Кингисепп",
    "kurort": "Курорт",
    "luga": "Луга",
    "novaya-ladoga": "Новая Ладога",
    "petrodvorets": "Петродворец",
    "priozersk": "Приозерск",
    "pushkin": "Пушкин",
    "sertolovo": "Сертолово",
    "tikhvin": "Тихвин",
    "tosno": "Тосно",
}


@get("/maps/manifest")
async def api_maps_manifest() -> Response:
    packs = []
    for slug, title in TITLES.items():
        path = MAPS_DIR / f"{slug}.pmtiles"
        if not path.is_file():
            continue
        packs.append({
            "slug": slug,
            "title": title,
            "size": path.stat().st_size,
            "url": f"/api/maps/{slug}.pmtiles",
        })
    return Response(content=json.dumps({"packs": packs}, ensure_ascii=False),
                    media_type="application/json")


@get("/maps/{filename:str}")
async def api_map_pack(filename: str) -> File | Response:
    if not filename.endswith(".pmtiles"):
        return Response(content=json.dumps({"error": "not found"}, ensure_ascii=False),
                        media_type="application/json", status_code=404)
    slug = filename[:-len(".pmtiles")]
    if slug not in TITLES:
        return Response(content=json.dumps({"error": "not found"}, ensure_ascii=False),
                        media_type="application/json", status_code=404)
    path = MAPS_DIR / filename
    if not path.is_file():
        return Response(content=json.dumps({"error": "not found"}, ensure_ascii=False),
                        media_type="application/json", status_code=404)
    return File(path=str(path), media_type="application/octet-stream", filename=filename)


maps_router = Router(path="/api", route_handlers=[api_maps_manifest, api_map_pack])
