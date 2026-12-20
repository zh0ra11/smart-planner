"""
holiday_store.py — user-managed holiday calendars for Smart Planner.

Stores holiday occurrences in ``data/holidays.json``:

* several countries may be enabled at once (Belarus/Russia offline packs plus
  any country from the open Nager.Date public-holiday API);
* every occurrence can be enabled/disabled, edited, deleted (deleted source
  entries leave tombstones so a later update does not resurrect them) or added
  manually as a custom holiday;
* custom web calendars are supported as ICS (iCalendar) or simple JSON URLs;
* updates fetch the current and neighbouring years and merge them while
  preserving user choices.

Only the Python standard library is used for networking/parsing.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, Optional
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .config import get_data_dir
from .holidays import (
    HOLIDAY_NAMES_BY,
    HOLIDAY_NAMES_RU,
    PRODUCTION_CALENDARS,
    orthodox_easter,
    radonitsa,
)
from .i18n import current_language
from .json_io import backup_corrupt_file, save_json_atomic

NAGER_BASE_URL = "https://date.nager.at/api/v3"
BUILTIN_COUNTRIES = ("BY", "RU")
HTTP_TIMEOUT_SECONDS = 10.0
HTTP_MAX_BYTES = 2_000_000
MAX_URL_HOLIDAYS = 5000
EUROPEAN_UNION = None  # kept out of the API surface

# English names for the offline Belarus/Russia packs.
BUILTIN_EN_NAMES = {
    "Новый год": "New Year's Day",
    "Новый год (нерабочий)": "New Year Holiday (non-working)",
    "Рождество Христово": "Orthodox Christmas",
    "День женщин": "Women's Day",
    "День труда": "Labour Day",
    "Праздник труда": "Labour Day",
    "День Победы": "Victory Day",
    "День Независимости РБ": "Independence Day of Belarus",
    "День Независимости": "Independence Day of Belarus",
    "День Октябрьской революции": "October Revolution Day",
    "Рождество Христово (католическое)": "Catholic Christmas",
    "Новогодние каникулы": "New Year Holidays",
    "День защитника Отечества": "Defender of the Fatherland Day",
    "Международный женский день": "International Women's Day",
    "День Весны и Труда": "Spring and Labour Day",
    "День России": "Russia Day",
    "День народного единства": "National Unity Day",
    "Пасха Христова": "Orthodox Easter",
    "Радуница": "Radunitsa",
    "Перенесённый выходной": "Transferred day off",
    "Выходной (перенос)": "Day off (transferred)",
    "Новогодние каникулы (перенос)": "New Year Holidays (transferred)",
    "Международный женский день (перенос)": "International Women's Day (transferred)",
    "День Победы (перенос)": "Victory Day (transferred)",
}


WORLD_COUNTRIES: dict[str, str] = {'AD': 'Andorra',
 'AG': 'Antigua and Barbuda',
 'AI': 'Anguilla',
 'AL': 'Albania',
 'AM': 'Armenia',
 'AO': 'Angola',
 'AR': 'Argentina',
 'AT': 'Austria',
 'AU': 'Australia',
 'AW': 'Aruba',
 'AX': 'Åland Islands',
 'BA': 'Bosnia and Herzegovina',
 'BB': 'Barbados',
 'BD': 'Bangladesh',
 'BE': 'Belgium',
 'BF': 'Burkina Faso',
 'BG': 'Bulgaria',
 'BH': 'Bahrain',
 'BI': 'Burundi',
 'BJ': 'Benin',
 'BL': 'Saint Barthélemy',
 'BM': 'Bermuda',
 'BO': 'Bolivia',
 'BQ': 'Caribbean Netherlands',
 'BR': 'Brazil',
 'BS': 'Bahamas',
 'BW': 'Botswana',
 'BY': 'Belarus',
 'BZ': 'Belize',
 'CA': 'Canada',
 'CC': 'Cocos (Keeling) Islands',
 'CD': 'DR Congo',
 'CF': 'Central African Republic',
 'CG': 'Congo',
 'CH': 'Switzerland',
 'CI': 'Ivory Coast',
 'CK': 'Cook Islands',
 'CL': 'Chile',
 'CM': 'Cameroon',
 'CN': 'China',
 'CO': 'Colombia',
 'CR': 'Costa Rica',
 'CU': 'Cuba',
 'CV': 'Cape Verde',
 'CW': 'Curaçao',
 'CX': 'Christmas Island',
 'CY': 'Cyprus',
 'CZ': 'Czechia',
 'DE': 'Germany',
 'DJ': 'Djibouti',
 'DK': 'Denmark',
 'DM': 'Dominica',
 'DO': 'Dominican Republic',
 'DZ': 'Algeria',
 'EC': 'Ecuador',
 'EE': 'Estonia',
 'EG': 'Egypt',
 'ER': 'Eritrea',
 'ES': 'Spain',
 'ET': 'Ethiopia',
 'FI': 'Finland',
 'FK': 'Falkland Islands',
 'FM': 'Micronesia',
 'FO': 'Faroe Islands',
 'FR': 'France',
 'GA': 'Gabon',
 'GB': 'United Kingdom',
 'GD': 'Grenada',
 'GE': 'Georgia',
 'GF': 'French Guiana',
 'GG': 'Guernsey',
 'GH': 'Ghana',
 'GI': 'Gibraltar',
 'GL': 'Greenland',
 'GM': 'Gambia',
 'GN': 'Guinea',
 'GP': 'Guadeloupe',
 'GQ': 'Equatorial Guinea',
 'GR': 'Greece',
 'GT': 'Guatemala',
 'GW': 'Guinea-Bissau',
 'GY': 'Guyana',
 'HK': 'Hong Kong',
 'HN': 'Honduras',
 'HR': 'Croatia',
 'HT': 'Haiti',
 'HU': 'Hungary',
 'ID': 'Indonesia',
 'IE': 'Ireland',
 'IM': 'Isle of Man',
 'IQ': 'Iraq',
 'IS': 'Iceland',
 'IT': 'Italy',
 'JE': 'Jersey',
 'JM': 'Jamaica',
 'JP': 'Japan',
 'KE': 'Kenya',
 'KH': 'Cambodia',
 'KI': 'Kiribati',
 'KM': 'Comoros',
 'KN': 'Saint Kitts and Nevis',
 'KR': 'South Korea',
 'KY': 'Cayman Islands',
 'KZ': 'Kazakhstan',
 'LC': 'Saint Lucia',
 'LI': 'Liechtenstein',
 'LR': 'Liberia',
 'LS': 'Lesotho',
 'LT': 'Lithuania',
 'LU': 'Luxembourg',
 'LV': 'Latvia',
 'LY': 'Libya',
 'MA': 'Morocco',
 'MC': 'Monaco',
 'MD': 'Moldova',
 'ME': 'Montenegro',
 'MF': 'Saint Martin',
 'MG': 'Madagascar',
 'MH': 'Marshall Islands',
 'MK': 'North Macedonia',
 'ML': 'Mali',
 'MN': 'Mongolia',
 'MP': 'Northern Mariana Islands',
 'MQ': 'Martinique',
 'MR': 'Mauritania',
 'MS': 'Montserrat',
 'MT': 'Malta',
 'MW': 'Malawi',
 'MX': 'Mexico',
 'MZ': 'Mozambique',
 'NA': 'Namibia',
 'NC': 'New Caledonia',
 'NE': 'Niger',
 'NF': 'Norfolk Island',
 'NG': 'Nigeria',
 'NI': 'Nicaragua',
 'NL': 'Netherlands',
 'NO': 'Norway',
 'NR': 'Nauru',
 'NU': 'Niue',
 'NZ': 'New Zealand',
 'PA': 'Panama',
 'PE': 'Peru',
 'PF': 'French Polynesia',
 'PG': 'Papua New Guinea',
 'PH': 'Philippines',
 'PL': 'Poland',
 'PM': 'Saint Pierre and Miquelon',
 'PN': 'Pitcairn Islands',
 'PR': 'Puerto Rico',
 'PT': 'Portugal',
 'PW': 'Palau',
 'PY': 'Paraguay',
 'RO': 'Romania',
 'RS': 'Serbia',
 'RU': 'Russia',
 'RW': 'Rwanda',
 'SB': 'Solomon Islands',
 'SC': 'Seychelles',
 'SD': 'Sudan',
 'SE': 'Sweden',
 'SG': 'Singapore',
 'SH': 'Saint Helena, Ascension and Tristan da Cunha',
 'SI': 'Slovenia',
 'SJ': 'Svalbard and Jan Mayen',
 'SK': 'Slovakia',
 'SL': 'Sierra Leone',
 'SM': 'San Marino',
 'SN': 'Senegal',
 'SO': 'Somalia',
 'SR': 'Suriname',
 'SS': 'South Sudan',
 'ST': 'São Tomé and Príncipe',
 'SV': 'El Salvador',
 'SX': 'Sint Maarten',
 'SY': 'Syria',
 'SZ': 'Eswatini',
 'TC': 'Turks and Caicos Islands',
 'TD': 'Chad',
 'TG': 'Togo',
 'TK': 'Tokelau',
 'TN': 'Tunisia',
 'TO': 'Tonga',
 'TR': 'Türkiye',
 'TT': 'Trinidad and Tobago',
 'TV': 'Tuvalu',
 'TZ': 'Tanzania',
 'UA': 'Ukraine',
 'UG': 'Uganda',
 'US': 'United States',
 'UY': 'Uruguay',
 'VA': 'Vatican City',
 'VC': 'Saint Vincent and the Grenadines',
 'VE': 'Venezuela',
 'VG': 'British Virgin Islands',
 'VI': 'United States Virgin Islands',
 'VN': 'Vietnam',
 'VU': 'Vanuatu',
 'WF': 'Wallis and Futuna',
 'WS': 'Samoa',
 'YE': 'Yemen',
 'ZA': 'South Africa',
 'ZM': 'Zambia',
 'ZW': 'Zimbabwe'}


class HolidayFetchError(RuntimeError):
    """Raised when a world source or custom web calendar cannot be fetched."""


@dataclass
class Holiday:
    id: str
    date: str
    name: str
    name_en: str = ""
    country: str = "CUSTOM"
    source: str = "custom"       # builtin | nager | url | custom
    source_id: str = "custom"    # country code, url source id or "custom"
    enabled: bool = True
    edited: bool = False
    source_key: str = ""

    def display_name(self, language: Optional[str] = None) -> str:
        lang = language or current_language()
        if lang == "en":
            return self.name_en or self.name
        return self.name or self.name_en

    def key_name(self) -> str:
        # Stable source identity survives user renames (edited entries).
        return self.source_key or _name_key(self.name_en or self.name)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "date": self.date,
            "name": self.name,
            "name_en": self.name_en,
            "country": self.country,
            "source": self.source,
            "source_id": self.source_id,
            "enabled": bool(self.enabled),
            "edited": bool(self.edited),
            "source_key": self.source_key,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Optional["Holiday"]:
        if not isinstance(data, dict):
            return None
        date_text = _valid_iso_date(data.get("date"))
        name = str(data.get("name") or data.get("name_en") or "").strip()
        if not date_text or not name:
            return None
        source = str(data.get("source") or "custom")
        if source not in ("builtin", "nager", "url", "custom"):
            source = "custom"
        source_id = str(data.get("source_id") or data.get("country") or "custom")
        country = str(data.get("country") or (source_id if source in ("builtin", "nager") else "CUSTOM"))
        return cls(
            id=str(data.get("id") or _new_id("h")),
            date=date_text,
            name=name,
            name_en=str(data.get("name_en") or "").strip(),
            country=country,
            source=source,
            source_id=source_id,
            enabled=bool(data.get("enabled", True)),
            edited=bool(data.get("edited", False)),
            source_key=str(data.get("source_key") or ""),
        )


def _new_id(prefix: str = "h") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _name_key(name: str) -> str:
    return " ".join((name or "").split()).casefold()


def _valid_iso_date(value) -> Optional[str]:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def target_years(today: Optional[date] = None) -> list[int]:
    """Years fetched/seeded by default: previous, current and next."""
    base = today or date.today()
    return [base.year - 1, base.year, base.year + 1]


def _builtin_record(code: str, date_str: str, name: str) -> dict:
    return {
        "date": date_str,
        "name": name,
        "name_en": BUILTIN_EN_NAMES.get(name, name),
    }


def generate_builtin_records(code: str, years: Iterable[int]) -> list[dict]:
    """Build offline holiday occurrences for BY/RU for the requested years."""
    code = str(code).upper()
    if code not in BUILTIN_COUNTRIES:
        return []
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for raw_year in years:
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            continue
        year_key = str(year)
        prod = PRODUCTION_CALENDARS.get(year_key, {}).get(code)
        if prod:
            dates = set(prod.get("holidays", set())) | set(
                prod.get("transferred_off", set())
            )
            names = prod.get("names", {})
            for date_str in sorted(dates):
                if not _valid_iso_date(date_str):
                    continue
                name = names.get(date_str, "")
                if not name:
                    name = (
                        "Перенесённый выходной"
                        if date_str in prod.get("transferred_off", set())
                        else "Праздник"
                    )
                dedup = (date_str, _name_key(name))
                if dedup in seen:
                    continue
                seen.add(dedup)
                records.append(_builtin_record(code, date_str, name))
            continue

        mapping = HOLIDAY_NAMES_BY if code == "BY" else HOLIDAY_NAMES_RU
        for mm_dd, name in mapping.items():
            date_str = f"{year:04d}-{mm_dd}"
            if not _valid_iso_date(date_str):
                continue
            dedup = (date_str, _name_key(name))
            if dedup in seen:
                continue
            seen.add(dedup)
            records.append(_builtin_record(code, date_str, name))

        try:
            easter = orthodox_easter(year).isoformat()
        except Exception:
            easter = ""
        if easter:
            dedup = (easter, _name_key("Пасха Христова"))
            if dedup not in seen:
                seen.add(dedup)
                records.append(_builtin_record(code, easter, "Пасха Христова"))
        if code == "BY":
            try:
                rad = radonitsa(year).isoformat()
            except Exception:
                rad = ""
            if rad:
                dedup = (rad, _name_key("Радуница"))
                if dedup not in seen:
                    seen.add(dedup)
                    records.append(_builtin_record(code, rad, "Радуница"))
    return records


# ─── HTTP and calendar parsing ──────────────────────────────────────────────


def _valid_web_url(url: str) -> str:
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HolidayFetchError("URL must start with http:// or https://")
    return text


def http_get_bytes(
    url: str,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    max_bytes: int = HTTP_MAX_BYTES,
) -> tuple[bytes, str]:
    """Download a URL with a bounded size and friendly errors."""
    clean = _valid_web_url(url)
    request = Request(
        clean,
        headers={
            "User-Agent": "SmartPlanner/1.0 (holiday calendar)",
            "Accept": "application/json, text/calendar, text/plain, */*",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "") or ""
            data = response.read(max_bytes + 1)
    except HolidayFetchError:
        raise
    except Exception as exc:  # noqa: BLE001 — urllib raises many types
        raise HolidayFetchError(str(exc) or exc.__class__.__name__) from exc
    if len(data) > max_bytes:
        raise HolidayFetchError("Response is too large")
    return data, content_type


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def fetch_world_holidays(code: str, years: Iterable[int]) -> list[dict]:
    """Fetch public holidays for a country code from Nager.Date."""
    code = str(code or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", code):
        raise HolidayFetchError(f"Unknown country code: {code}")
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for year in sorted(set(int(y) for y in years)):
        url = f"{NAGER_BASE_URL}/PublicHolidays/{year}/{code}"
        data, _content_type = http_get_bytes(url)
        try:
            payload = json.loads(_decode_text(data))
        except (ValueError, TypeError) as exc:
            raise HolidayFetchError("World holiday service returned invalid JSON") from exc
        if not isinstance(payload, list):
            raise HolidayFetchError("World holiday service returned an unexpected response")
        for item in payload:
            if not isinstance(item, dict):
                continue
            date_text = _valid_iso_date(item.get("date"))
            local_name = str(item.get("localName") or item.get("name") or "").strip()
            en_name = str(item.get("name") or local_name).strip()
            if not date_text or not (local_name or en_name):
                continue
            local_name = local_name or en_name
            key = (date_text, _name_key(en_name or local_name))
            if key in seen:
                continue
            seen.add(key)
            records.append({
                "date": date_text,
                "name": local_name,
                "name_en": en_name,
            })
    return records


def _parse_json_holidays(payload, years: Optional[Iterable[int]] = None) -> list[dict]:
    items = payload
    if isinstance(payload, dict):
        for key in ("holidays", "events", "items", "data"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
        else:
            items = []
    if not isinstance(items, list):
        raise HolidayFetchError("JSON calendar must contain a list of holidays")
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in items[:MAX_URL_HOLIDAYS]:
        if not isinstance(item, dict):
            continue
        raw_date = (
            item.get("date")
            or item.get("start")
            or item.get("day")
            or item.get("when")
            or ""
        )
        if isinstance(raw_date, dict):
            raw_date = raw_date.get("date") or raw_date.get("dateTime") or ""
        raw_date = str(raw_date).strip()
        date_text = _valid_iso_date(raw_date[:10] if len(raw_date) >= 10 else raw_date)
        if not date_text and len(raw_date) == 8 and raw_date.isdigit():
            date_text = _valid_iso_date(
                f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
            )
        if not date_text:
            continue
        name_en = str(
            item.get("name")
            or item.get("title")
            or item.get("summary")
            or item.get("localName")
            or ""
        ).strip()
        local_name = str(
            item.get("localName")
            or item.get("local_name")
            or name_en
        ).strip() or name_en
        if not name_en:
            name_en = local_name
        if not local_name or not name_en:
            continue
        key = (date_text, _name_key(name_en))
        if key in seen:
            continue
        seen.add(key)
        records.append({"date": date_text, "name": local_name, "name_en": name_en})
    return records


def _ics_unescape(text: str) -> str:
    return (
        text.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def _parse_ics_date(value: str) -> Optional[date]:
    raw = (value or "").strip().strip('"')
    if not raw:
        return None
    match = re.search(r"(\d{4})-?(\d{2})-?(\d{2})", raw)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _parse_ics_holidays(text: str, years: Optional[Iterable[int]] = None) -> list[dict]:
    target = sorted(set(int(y) for y in (years or target_years())))
    unfolded = text.replace("\r\n", "\n").replace("\r", "\n")
    unfolded = re.sub(r"\n[ \t]", "", unfolded)
    events: list[dict[str, str]] = []
    current: Optional[dict[str, str]] = None
    for raw_line in unfolded.split("\n"):
        line = raw_line.rstrip("\r")
        if not line.strip():
            continue
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            current = {}
            continue
        if upper == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
            continue
        if current is None:
            continue
        colon = line.find(":")
        if colon < 0:
            continue
        left = line[:colon]
        value = line[colon + 1:]
        prop = left.split(";", 1)[0].strip().upper()
        if prop in ("SUMMARY", "DTSTART", "RRULE", "UID"):
            current[prop] = value.strip()
    records: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for event in events:
        summary = _ics_unescape(event.get("SUMMARY", "")).strip()
        if not summary:
            continue
        start = _parse_ics_date(event.get("DTSTART", ""))
        if start is None:
            continue
        occurrences: list[date] = []
        rrule = event.get("RRULE", "")
        parts: dict[str, str] = {}
        for part in rrule.split(";"):
            if "=" in part:
                key, val = part.split("=", 1)
                parts[key.strip().upper()] = val.strip()
        if parts.get("FREQ", "").upper() == "YEARLY":
            try:
                interval = max(1, int(parts.get("INTERVAL", "1")))
            except ValueError:
                interval = 1
            count = None
            if parts.get("COUNT"):
                try:
                    count = max(0, int(parts["COUNT"]))
                except ValueError:
                    count = None
            until = None
            if parts.get("UNTIL"):
                until = _parse_ics_date(parts["UNTIL"])
            for year in target:
                if year < start.year:
                    continue
                step = year - start.year
                if step % interval != 0:
                    continue
                ordinal = step // interval + 1
                if count is not None and ordinal > count:
                    continue
                try:
                    candidate = date(year, start.month, start.day)
                except ValueError:
                    continue
                if until is not None and candidate > until:
                    continue
                occurrences.append(candidate)
        elif start.year in target or not years:
            occurrences.append(start)
        elif not target:
            occurrences.append(start)
        else:
            # A plain dated event from the feed is kept regardless of its
            # year; the target-year filter is only needed for yearly rules.
            occurrences.append(start)
        for occurrence in occurrences:
            date_text = occurrence.isoformat()
            key = (date_text, _name_key(summary))
            if key in seen:
                continue
            seen.add(key)
            records.append({"date": date_text, "name": summary, "name_en": summary})
            if len(records) >= MAX_URL_HOLIDAYS:
                return records
    return records


def parse_calendar_payload(
    data: bytes,
    content_type: str = "",
    years: Optional[Iterable[int]] = None,
) -> list[dict]:
    """Parse a custom calendar from JSON or ICS bytes into holiday records."""
    text = _decode_text(data).strip()
    if not text:
        raise HolidayFetchError("Calendar is empty")
    looks_json = (
        "json" in (content_type or "").lower()
        or text.startswith("{")
        or text.startswith("[")
    )
    if looks_json:
        try:
            payload = json.loads(text)
        except (ValueError, TypeError):
            payload = None
        if payload is not None:
            return _parse_json_holidays(payload, years)
    if "BEGIN:VCALENDAR" in text.upper() or "BEGIN:VEVENT" in text.upper():
        return _parse_ics_holidays(text, years)
    # Last resort: JSON may be served with a strange content type.
    try:
        payload = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise HolidayFetchError("Unsupported calendar format (expected ICS or JSON)") from exc
    return _parse_json_holidays(payload, years)


# ─── Store ───────────────────────────────────────────────────────────────────


class HolidayStore:
    """Persistent holiday calendars and per-holiday user settings."""

    VERSION = 1

    def __init__(
        self,
        data_file: Optional[str] = None,
        default_country: str = "BY",
    ):
        self._file = data_file or os.path.join(get_data_dir(), "holidays.json")
        self._countries: dict[str, dict] = {}
        self._url_sources: list[dict] = []
        self._holidays: list[Holiday] = []
        self._tombstones: list[dict] = []
        self._loaded_existing = os.path.exists(self._file)
        if self._loaded_existing:
            self._load()
        else:
            self._seed_default(default_country)

    # ── persistence ────────────────────────────────────────────────────────

    def _empty_data(self) -> dict:
        return {
            "version": self.VERSION,
            "countries": {},
            "url_sources": [],
            "holidays": [],
            "tombstones": [],
        }

    def _seed_default(self, country: str) -> None:
        code = str(country or "BY").strip().upper()
        if code not in BUILTIN_COUNTRIES:
            code = "BY"
        records = generate_builtin_records(code, target_years())
        self._countries[code] = {
            "name": WORLD_COUNTRIES.get(code, code),
            "source": "builtin",
            "enabled": True,
            "updated": date.today().isoformat(),
            "years": target_years(),
            "last_error": "",
        }
        self._append_records(code, records, "builtin", code, set(target_years()))
        self._save()

    def _load(self) -> None:
        try:
            with open(self._file, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if not isinstance(raw, dict):
                raise ValueError("holidays.json: object expected")
        except (OSError, ValueError, TypeError, UnicodeDecodeError):
            backup_corrupt_file(self._file)
            self._seed_default("BY")
            return

        countries_raw = raw.get("countries")
        if isinstance(countries_raw, dict):
            for code, meta in countries_raw.items():
                code = str(code).upper()
                if not re.fullmatch(r"[A-Z]{2}", code) or not isinstance(meta, dict):
                    continue
                source = str(meta.get("source") or ("builtin" if code in BUILTIN_COUNTRIES else "nager"))
                if source not in ("builtin", "nager"):
                    source = "builtin" if code in BUILTIN_COUNTRIES else "nager"
                years: list[int] = []
                for year in meta.get("years", []) or []:
                    try:
                        years.append(int(year))
                    except (TypeError, ValueError):
                        continue
                self._countries[code] = {
                    "name": str(meta.get("name") or WORLD_COUNTRIES.get(code, code)),
                    "source": source,
                    "enabled": bool(meta.get("enabled", False)),
                    "updated": str(meta.get("updated") or ""),
                    "years": sorted(set(years)),
                    "last_error": str(meta.get("last_error") or ""),
                }

        url_raw = raw.get("url_sources")
        if isinstance(url_raw, list):
            for item in url_raw:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "").strip()
                if not url:
                    continue
                self._url_sources.append({
                    "id": str(item.get("id") or _new_id("url")),
                    "name": str(item.get("name") or urlparse(url).netloc or "Calendar"),
                    "url": url,
                    "enabled": bool(item.get("enabled", True)),
                    "updated": str(item.get("updated") or ""),
                    "last_error": str(item.get("last_error") or ""),
                })

        holidays_raw = raw.get("holidays")
        if isinstance(holidays_raw, list):
            for item in holidays_raw:
                holiday = Holiday.from_dict(item)
                if holiday is not None:
                    self._holidays.append(holiday)

        tombstones_raw = raw.get("tombstones")
        if isinstance(tombstones_raw, list):
            for item in tombstones_raw:
                if not isinstance(item, dict):
                    continue
                source_id = str(item.get("source_id") or "")
                date_text = _valid_iso_date(item.get("date"))
                name = _name_key(str(item.get("name") or ""))
                if source_id and date_text and name:
                    self._tombstones.append({
                        "source_id": source_id,
                        "date": date_text,
                        "name": name,
                    })
        if not self._countries and not self._url_sources and not self._holidays:
            # An intentionally emptied file: keep it empty only when it had
            # data sections; a structurally blank file is treated fresh.
            if not any(key in raw for key in ("countries", "url_sources", "holidays")):
                self._seed_default("BY")

    def _data_dict(self) -> dict:
        return {
            "version": self.VERSION,
            "countries": self._countries,
            "url_sources": self._url_sources,
            "holidays": [holiday.to_dict() for holiday in self._holidays],
            "tombstones": self._tombstones,
        }

    def _save(self) -> None:
        save_json_atomic(self._file, self._data_dict())

    # ── metadata helpers ───────────────────────────────────────────────────

    @staticmethod
    def _tombstone_key(source_id: str, date_str: str, name_key: str) -> tuple[str, str, str]:
        return (source_id, date_str, _name_key(name_key))

    def _tombstone_set(self, source_id: Optional[str] = None) -> set[tuple[str, str, str]]:
        result = set()
        for item in self._tombstones:
            if source_id is not None and item["source_id"] != source_id:
                continue
            result.add((item["source_id"], item["date"], item["name"]))
        return result

    def _has_tombstone(self, source_id: str, date_str: str, name_key: str) -> bool:
        key = self._tombstone_key(source_id, date_str, name_key)
        return key in self._tombstone_set(source_id)

    def _add_tombstone(self, source_id: str, date_str: str, name_key: str) -> None:
        key = self._tombstone_key(source_id, date_str, name_key)
        if key not in self._tombstone_set(source_id):
            self._tombstones.append({
                "source_id": key[0],
                "date": key[1],
                "name": key[2],
            })

    def _append_records(
        self,
        source_id: str,
        records: Iterable[dict],
        source: str,
        country: str,
        replace_years: Optional[set[int]] = None,
        replace_all: bool = False,
    ) -> int:
        """Merge fetched records into the source, preserving user choices."""
        records = list(records)
        existing = [h for h in self._holidays if h.source_id == source_id]
        by_key: dict[tuple[str, str], Holiday] = {}
        edited_by_name: dict[str, Holiday] = {}
        for holiday in existing:
            key = (holiday.date, holiday.key_name())
            by_key.setdefault(key, holiday)
            if holiday.edited:
                edited_by_name.setdefault(holiday.key_name(), holiday)

        tombstones = self._tombstone_set(source_id)
        touched_ids: set[str] = set()
        changed = 0
        for record in records:
            date_str = _valid_iso_date(record.get("date"))
            if not date_str:
                continue
            name = str(record.get("name") or record.get("name_en") or "").strip()
            name_en = str(record.get("name_en") or name).strip()
            if not name:
                continue
            key_name = _name_key(name_en)
            key = (date_str, key_name)
            current = by_key.get(key)
            if current is not None:
                touched_ids.add(current.id)
                if not current.edited:
                    if current.name != name or current.name_en != name_en:
                        current.name = name
                        current.name_en = name_en
                        changed += 1
                if not current.edited and name != name_en and current.name == name_en:
                    # Newly localized display name; keep English field intact.
                    pass
                continue
            if (source_id, date_str, key_name) in tombstones:
                continue
            # A user may have moved an occurrence to another date. Keep the
            # edited occurrence instead of resurrecting the original date.
            edited_match = edited_by_name.get(key_name)
            if edited_match is not None:
                touched_ids.add(edited_match.id)
                continue
            try:
                year = int(date_str[:4])
            except ValueError:
                year = 0
            if replace_years is not None and year not in replace_years:
                # A record from a non-target year is still valid for one-off
                # feeds; include it unless it was explicitly deleted.
                pass
            holiday = Holiday(
                id=_new_id("h"),
                date=date_str,
                name=name,
                name_en=name_en,
                country=country,
                source=source,
                source_id=source_id,
                enabled=True,
                edited=False,
                source_key=key_name,
            )
            self._holidays.append(holiday)
            by_key[key] = holiday
            touched_ids.add(holiday.id)
            changed += 1

        # Remove stale source entries (for the refreshed scope) that are not
        # in the fetched records, while keeping user-edited and custom data.
        fetched_keys = {
            (
                _valid_iso_date(record.get("date")) or "",
                _name_key(str(record.get("name_en") or record.get("name") or "")),
            )
            for record in records
        }
        kept: list[Holiday] = []
        for holiday in self._holidays:
            remove = False
            if holiday.source_id == source_id and holiday.id not in touched_ids:
                if holiday.source == "custom":
                    remove = False
                elif holiday.edited:
                    remove = False
                else:
                    if replace_all:
                        remove = True
                    elif replace_years is not None:
                        try:
                            year = int(holiday.date[:4])
                        except ValueError:
                            year = 0
                        # Keep entries that belong to years outside this
                        # refresh; replace stale records inside refreshed years.
                        if year in replace_years:
                            remove = True
                    if remove:
                        key = (holiday.date, holiday.key_name())
                        if key in fetched_keys:
                            remove = False
            if remove:
                changed += 1
            else:
                kept.append(holiday)
        self._holidays = kept
        return changed

    # ── queries ────────────────────────────────────────────────────────────

    def _source_enabled(self, holiday: Holiday) -> bool:
        if holiday.source in ("builtin", "nager"):
            meta = self._countries.get(holiday.source_id)
            return bool(meta and meta.get("enabled", False))
        if holiday.source == "url":
            source = next(
                (s for s in self._url_sources if s["id"] == holiday.source_id),
                None,
            )
            return bool(source and source.get("enabled", True))
        return True

    def _is_active(self, holiday: Holiday) -> bool:
        return bool(holiday.enabled) and self._source_enabled(holiday)

    def holidays_on(self, date_str: str) -> list[Holiday]:
        valid = _valid_iso_date(date_str)
        if not valid:
            return []
        result = [h for h in self._holidays if h.date == valid and self._is_active(h)]
        result.sort(key=lambda h: h.display_name().casefold())
        return result

    def holidays_between(
        self,
        start: str,
        end: str,
        include_inactive: bool = False,
    ) -> list[Holiday]:
        start_valid = _valid_iso_date(start)
        end_valid = _valid_iso_date(end)
        if not start_valid or not end_valid:
            return []
        if start_valid > end_valid:
            start_valid, end_valid = end_valid, start_valid
        result = [
            h for h in self._holidays
            if start_valid <= h.date <= end_valid
            and (include_inactive or self._is_active(h))
        ]
        result.sort(
            key=lambda h: (h.date, h.display_name().casefold())
        )
        return result

    def is_holiday(self, date_str: str) -> bool:
        return bool(self.holidays_on(date_str))

    def holiday_label(self, date_str: str) -> str:
        names: list[str] = []
        seen: set[str] = set()
        for holiday in self.holidays_on(date_str):
            name = holiday.display_name().strip()
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                names.append(name)
        return " · ".join(names)

    def holiday_dates(self, start: str, end: str) -> set[str]:
        return {h.date for h in self.holidays_between(start, end)}

    def all_holidays(self, include_inactive: bool = True) -> list[Holiday]:
        items = [
            h for h in self._holidays
            if include_inactive or self._is_active(h)
        ]
        items.sort(
            key=lambda h: (
                h.date,
                self.source_label(h),
                h.display_name().casefold(),
            )
        )
        return items

    def countries(self) -> dict[str, dict]:
        return {code: dict(meta) for code, meta in self._countries.items()}

    def added_countries(self) -> list[str]:
        return sorted(self._countries, key=lambda c: self._countries[c].get("name", c).casefold())

    def enabled_countries(self) -> list[str]:
        return [c for c, meta in self._countries.items() if meta.get("enabled")]

    def url_sources(self) -> list[dict]:
        return [dict(item) for item in self._url_sources]

    def get_url_source(self, source_id: str) -> Optional[dict]:
        for item in self._url_sources:
            if item["id"] == source_id:
                return dict(item)
        return None

    def source_label(self, holiday: Holiday) -> str:
        if holiday.source in ("builtin", "nager"):
            meta = self._countries.get(holiday.source_id)
            base = (meta or {}).get("name") or WORLD_COUNTRIES.get(holiday.source_id, holiday.source_id)
            return f"{base} ({holiday.source_id})"
        if holiday.source == "url":
            source = next(
                (s for s in self._url_sources if s["id"] == holiday.source_id),
                None,
            )
            if source:
                return source.get("name") or source.get("url") or holiday.source_id
            return holiday.source_id
        return "Custom"

    def source_for_id(self, source_id: str) -> Optional[dict]:
        if source_id in self._countries:
            meta = self._countries[source_id]
            return {
                "kind": "country",
                "id": source_id,
                "name": meta.get("name", source_id),
                "source": meta.get("source", "builtin"),
                "enabled": bool(meta.get("enabled", False)),
                "updated": meta.get("updated", ""),
                "last_error": meta.get("last_error", ""),
            }
        for source in self._url_sources:
            if source["id"] == source_id:
                result = dict(source)
                result["kind"] = "url"
                return result
        if source_id == "custom":
            return {
                "kind": "custom",
                "id": "custom",
                "name": "Custom",
                "source": "custom",
                "enabled": True,
                "updated": "",
                "last_error": "",
            }
        return None

    def count_source(self, source_id: str, active_only: bool = False) -> int:
        if active_only:
            return sum(
                1 for h in self._holidays
                if h.source_id == source_id and self._is_active(h)
            )
        return sum(1 for h in self._holidays if h.source_id == source_id)

    def active_count(self) -> int:
        return sum(1 for h in self._holidays if self._is_active(h))

    # ── country management ─────────────────────────────────────────────────

    def enable_country(self, code: str) -> bool:
        code = str(code or "").strip().upper()
        if code not in WORLD_COUNTRIES:
            raise HolidayFetchError(f"Unknown country code: {code}")
        if code in self._countries:
            self._countries[code]["enabled"] = True
            self._countries[code]["last_error"] = ""
            self._save()
            return True
        years = target_years()
        source = "builtin" if code in BUILTIN_COUNTRIES else "nager"
        try:
            if source == "builtin":
                records = generate_builtin_records(code, years)
            else:
                records = fetch_world_holidays(code, years)
        except HolidayFetchError:
            raise
        self._countries[code] = {
            "name": WORLD_COUNTRIES.get(code, code),
            "source": source,
            "enabled": True,
            "updated": date.today().isoformat(),
            "years": list(years),
            "last_error": "",
        }
        self._append_records(
            code, records, source, code, replace_years=set(years)
        )
        self._save()
        return True

    def disable_country(self, code: str) -> bool:
        code = str(code or "").strip().upper()
        if code not in self._countries:
            return False
        self._countries[code]["enabled"] = False
        self._save()
        return True

    def remove_country(self, code: str) -> bool:
        code = str(code or "").strip().upper()
        if code not in self._countries:
            return False
        del self._countries[code]
        self._holidays = [h for h in self._holidays if h.source_id != code]
        self._tombstones = [t for t in self._tombstones if t["source_id"] != code]
        self._save()
        return True

    def _refresh_builtin(self, code: str, years: list[int]) -> int:
        records = generate_builtin_records(code, years)
        changed = self._append_records(
            code,
            records,
            "builtin",
            code,
            replace_years=set(years),
        )
        meta = self._countries[code]
        meta["years"] = sorted(set(meta.get("years", [])) | set(years))
        meta["updated"] = date.today().isoformat()
        meta["last_error"] = ""
        return changed

    def _refresh_nager(self, code: str, years: list[int]) -> int:
        records = fetch_world_holidays(code, years)
        changed = self._append_records(
            code,
            records,
            "nager",
            code,
            replace_years=set(years),
        )
        meta = self._countries[code]
        meta["years"] = sorted(set(meta.get("years", [])) | set(years))
        meta["updated"] = date.today().isoformat()
        meta["last_error"] = ""
        return changed

    def update_country(self, code: str) -> int:
        code = str(code or "").strip().upper()
        if code not in self._countries:
            raise HolidayFetchError(f"Country is not added: {code}")
        years = target_years()
        try:
            if self._countries[code].get("source") == "builtin":
                changed = self._refresh_builtin(code, years)
            else:
                changed = self._refresh_nager(code, years)
        except HolidayFetchError as exc:
            self._countries[code]["last_error"] = str(exc)
            self._save()
            raise
        self._save()
        return changed

    # ── per-holiday management ─────────────────────────────────────────────

    def get_holiday(self, holiday_id: str) -> Optional[Holiday]:
        for holiday in self._holidays:
            if holiday.id == holiday_id:
                return holiday
        return None

    def add_custom(self, date_str: str, name: str) -> Holiday:
        valid = _valid_iso_date(date_str)
        clean_name = " ".join((name or "").split()).strip()
        if not valid:
            raise ValueError("Invalid date (YYYY-MM-DD expected)")
        if not clean_name:
            raise ValueError("Holiday name is required")
        holiday = Holiday(
            id=_new_id("h"),
            date=valid,
            name=clean_name,
            name_en=clean_name,
            country="CUSTOM",
            source="custom",
            source_id="custom",
            enabled=True,
            edited=True,
            source_key=_name_key(clean_name),
        )
        self._holidays.append(holiday)
        self._save()
        return holiday

    # Alias used by UI/tests.
    add_holiday = add_custom

    def update_holiday(
        self,
        holiday_id: str,
        date_str: Optional[str] = None,
        name: Optional[str] = None,
        enabled: Optional[bool] = None,
    ) -> Optional[Holiday]:
        holiday = self.get_holiday(holiday_id)
        if holiday is None:
            return None
        if date_str is not None:
            valid = _valid_iso_date(date_str)
            if not valid:
                raise ValueError("Invalid date (YYYY-MM-DD expected)")
            holiday.date = valid
        if name is not None:
            clean = " ".join(str(name).split()).strip()
            if not clean:
                raise ValueError("Holiday name is required")
            holiday.name = clean
            holiday.name_en = clean
            holiday.edited = True
        if holiday.source == "custom" and (date_str is not None or name is not None):
            holiday.edited = True
        if enabled is not None:
            holiday.enabled = bool(enabled)
        self._save()
        return holiday

    def set_holiday_enabled(self, holiday_id: str, enabled: bool) -> bool:
        holiday = self.get_holiday(holiday_id)
        if holiday is None:
            return False
        holiday.enabled = bool(enabled)
        self._save()
        return True

    def delete_holiday(self, holiday_id: str) -> bool:
        holiday = self.get_holiday(holiday_id)
        if holiday is None:
            return False
        self._holidays = [h for h in self._holidays if h.id != holiday_id]
        if holiday.source != "custom":
            self._add_tombstone(
                holiday.source_id, holiday.date, holiday.key_name()
            )
        self._save()
        return True

    # ── custom web calendar URLs ───────────────────────────────────────────

    def add_url_source(self, url: str, name: str = "") -> dict:
        clean_url = _valid_web_url(url)
        years = target_years()
        data, content_type = http_get_bytes(clean_url)
        records = parse_calendar_payload(data, content_type, years)
        if not records:
            raise HolidayFetchError("No holidays found at this URL")
        source_name = " ".join((name or "").split()).strip()
        if not source_name:
            source_name = urlparse(clean_url).netloc or "Custom calendar"
        source_id = _new_id("url")
        source = {
            "id": source_id,
            "name": source_name,
            "url": clean_url,
            "enabled": True,
            "updated": date.today().isoformat(),
            "last_error": "",
        }
        self._url_sources.append(source)
        self._append_records(
            source_id, records, "url", source_id, replace_all=True
        )
        self._save()
        return dict(source)

    def set_url_enabled(self, source_id: str, enabled: bool) -> bool:
        for source in self._url_sources:
            if source["id"] == source_id:
                source["enabled"] = bool(enabled)
                self._save()
                return True
        return False

    def remove_url_source(self, source_id: str) -> bool:
        before = len(self._url_sources)
        self._url_sources = [s for s in self._url_sources if s["id"] != source_id]
        if len(self._url_sources) == before:
            return False
        self._holidays = [h for h in self._holidays if h.source_id != source_id]
        self._tombstones = [t for t in self._tombstones if t["source_id"] != source_id]
        self._save()
        return True

    def update_url_source(self, source_id: str) -> int:
        source = next((s for s in self._url_sources if s["id"] == source_id), None)
        if source is None:
            raise HolidayFetchError("Calendar source not found")
        years = target_years()
        try:
            data, content_type = http_get_bytes(source["url"])
            records = parse_calendar_payload(data, content_type, years)
            if not records:
                raise HolidayFetchError("No holidays found at this URL")
            changed = self._append_records(
                source_id, records, "url", source_id, replace_all=True
            )
        except HolidayFetchError as exc:
            source["last_error"] = str(exc)
            self._save()
            raise
        source["updated"] = date.today().isoformat()
        source["last_error"] = ""
        self._save()
        return changed

    # ── bulk refresh ───────────────────────────────────────────────────────

    def update_all(self) -> tuple[int, list[str]]:
        """Refresh every enabled country pack and web calendar."""
        updated = 0
        errors: list[str] = []
        codes = [
            code for code, meta in self._countries.items()
            if meta.get("enabled", False)
        ]
        url_ids = [
            source["id"] for source in self._url_sources
            if source.get("enabled", True)
        ]
        for code in sorted(codes):
            try:
                self.update_country(code)
                updated += 1
            except HolidayFetchError as exc:
                meta = self._countries.get(code, {})
                label = meta.get("name", code)
                errors.append(f"{label} ({code}): {exc}")
        for source_id in url_ids:
            label = next(
                (s.get("name") or s.get("url") or source_id for s in self._url_sources if s["id"] == source_id),
                source_id,
            )
            try:
                self.update_url_source(source_id)
                updated += 1
            except HolidayFetchError as exc:
                errors.append(f"{label}: {exc}")
        return updated, errors

    def needs_world_sync(self, today: Optional[date] = None) -> list[str]:
        """Added world countries whose cache lags behind target years."""
        base = today or date.today()
        wanted = set(target_years(base))
        missing: list[str] = []
        for code, meta in self._countries.items():
            if meta.get("source") == "nager":
                years = set(int(y) for y in meta.get("years", []) if str(y).isdigit())
                if wanted - years:
                    missing.append(code)
        return sorted(missing)


# Alias for callers that prefer the explicit name.
HolidayCalendarStore = HolidayStore

