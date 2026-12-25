"""Turn stored JSON values into display-ready cells for templates."""

from __future__ import annotations

from dataclasses import dataclass

from django.utils import formats
from django.utils.dateparse import parse_date, parse_datetime, parse_time
from django.utils.translation import gettext as _

from .models import FieldType, title_key

# Field keys that conventionally hold where an item is stored.
LOCATION_KEYS = ('ort', 'standort', 'platz', 'lagerort', 'location')

CURRENCY_SYMBOLS = {'EUR': '€', 'USD': '$', 'GBP': '£'}


@dataclass
class Cell:
    kind: str   # 'text' | 'image' | 'file' | 'bool' | 'url' | 'empty'
    value: str = ''
    url: str = ''


def currency_symbol(field) -> str:
    code = (field.config or {}).get('currency') or 'EUR'
    return CURRENCY_SYMBOLS.get(code, code)


def render_cell(field, raw) -> Cell:
    if raw in (None, '', [], {}):
        return Cell('empty', '–')

    t = field.field_type
    if t == FieldType.IMAGE and isinstance(raw, dict):
        return Cell('image', raw.get('name', ''), raw.get('url', ''))
    if t == FieldType.FILE and isinstance(raw, dict):
        return Cell('file', raw.get('name', _('Datei')), raw.get('url', ''))
    if t == FieldType.BOOLEAN:
        return Cell('bool', _('Ja') if raw else _('Nein'))
    if t == FieldType.PRICE:
        currency = currency_symbol(field)
        try:
            amount = formats.number_format(float(raw), decimal_pos=2, force_grouping=True)
            return Cell('text', f'{amount} {currency}')
        except (TypeError, ValueError):
            return Cell('text', f'{raw} {currency}')
    if t == FieldType.URL:
        # Only genuine web URLs become links. Anything else (e.g. a
        # ``javascript:`` scheme smuggled in via file import) renders as plain
        # text — defence in depth on top of the form/import validation.
        text = str(raw)
        if text.lower().startswith(('http://', 'https://')):
            return Cell('url', text, text)
        return Cell('text', text)
    if t == FieldType.MULTICHOICE and isinstance(raw, list):
        return Cell('text', ', '.join(str(v) for v in raw))
    return Cell('text', _localized(t, raw))


# How stored ISO strings become dates/times in the viewer's language.
_DATE_TYPES = {
    FieldType.DATE: (parse_date, 'SHORT_DATE_FORMAT'),
    FieldType.DATETIME: (parse_datetime, 'SHORT_DATETIME_FORMAT'),
    FieldType.TIME: (parse_time, 'TIME_FORMAT'),
}


def _localized(field_type, raw) -> str:
    """Format dates, times and decimals for the active language; anything
    unparsable (e.g. from an old import) is shown exactly as stored."""
    if field_type in _DATE_TYPES and isinstance(raw, str):
        parse, fmt = _DATE_TYPES[field_type]
        try:
            value = parse(raw)
        except ValueError:
            value = None
        if value is not None:
            formatter = formats.time_format if field_type == FieldType.TIME else formats.date_format
            return formatter(value, fmt)
    if field_type == FieldType.DECIMAL and isinstance(raw, (int, float)):
        return formats.localize(raw)
    return str(raw)


def item_summary(item, fields) -> dict:
    """The few facts that identify an item at a glance — used by the card view,
    the compact phone list, search results and the dashboard."""
    values = item.values or {}
    main_key = title_key(fields)
    image = place = price = ''
    subtitle = []
    for fd in fields:
        raw = values.get(fd.key)
        if raw in (None, '', [], {}) or fd.key == main_key:
            continue
        if fd.key in LOCATION_KEYS:
            place = place or str(raw)
        elif fd.field_type == FieldType.IMAGE:
            image = image or render_cell(fd, raw).url
        elif fd.field_type == FieldType.PRICE:
            price = price or render_cell(fd, raw).value
        elif fd.field_type in (FieldType.TEXT, FieldType.YEAR, FieldType.CHOICE) and len(subtitle) < 2:
            subtitle.append(str(raw))
    if not image:
        # No picture in a field: fall back to the first photo of the gallery.
        photo = next(iter(getattr(item, 'gallery_photos', [])), None)
        image = photo.file.url if photo else ''
    return {'title': str((main_key and values.get(main_key)) or item), 'subtitle': ' · '.join(subtitle),
            'image': image, 'place': place, 'price': price}


def item_row(item, fields) -> list[Cell]:
    """List of display cells for an item, one per field (column order)."""
    return [render_cell(fd, (item.values or {}).get(fd.key)) for fd in fields]
