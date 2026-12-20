"""Правила сокращения адреса inbound.

Документ-источник: docs/АДРЕСА-И-РАЙОНЫ.md.
"""
import re

INDEX_RE = re.compile(r'^\s*\d{6}\b\s*,?\s*')
REGION_RE = re.compile(
    r'^(?:Ленинградская\s+(?:обл\.?|область)|обл\.?\s*Ленинградская'
    r'|г\.?\s*Санкт-Петербург|Санкт-Петербург|СПб|ЛО)\s*$',
    re.IGNORECASE,
)


def shorten_address(value: str | None) -> str:
    """Убирает ведущий 6-значный индекс и субъект РФ в начале адреса.

    Район, населённый пункт, улица и дом сохраняются. Субъект РФ хранится
    отдельно в `incoming_tasks.region`, исходная строка — в `raw_json`.
    """
    if not value:
        return value or ''
    parts = [p.strip() for p in str(value).split(',')]
    if parts:
        parts[0] = INDEX_RE.sub('', parts[0]).strip()
    while parts and (not parts[0] or REGION_RE.match(parts[0])):
        parts.pop(0)
    return ', '.join(p for p in parts if p)
