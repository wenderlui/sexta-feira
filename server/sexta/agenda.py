"""Agenda do dia pelo Google Agenda (ou iCloud, Outlook), sem login no painel.

O Google dá um "Endereço secreto no formato iCal" para cada agenda (Configurações da agenda ›
Integrar agenda). Esse link vai em Ajustes › CONEXÕES › Agenda e fica só no PC. Dá para pôr mais
de um (o seu e o da Rafaela), um por linha. Eventos repetidos (toda semana etc.) entram certos.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx


def parse_ics(text: str, tz: ZoneInfo, start: datetime, end: datetime, dono: str = "") -> list[dict[str, Any]]:
    import icalendar
    import recurring_ical_events

    cal = icalendar.Calendar.from_ical(text)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        s, e = ev.get("DTSTART"), ev.get("DTEND")
        s = s.dt if s else None
        e = e.dt if e else None
        if s is None:
            continue
        all_day = isinstance(s, date) and not isinstance(s, datetime)
        if all_day:
            sdt = datetime(s.year, s.month, s.day, tzinfo=tz)
            edt = datetime(e.year, e.month, e.day, tzinfo=tz) if isinstance(e, date) else sdt + timedelta(days=1)
        else:
            sdt = s if s.tzinfo else s.replace(tzinfo=tz)
            sdt = sdt.astimezone(tz)
            edt = (e if e and e.tzinfo else (e.replace(tzinfo=tz) if e else sdt + timedelta(hours=1))).astimezone(tz)
        if str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        out.append({
            "titulo": str(ev.get("SUMMARY", "") or "(sem título)")[:200],
            "inicio": sdt.isoformat(timespec="minutes"), "fim": edt.isoformat(timespec="minutes"),
            "dia_todo": all_day, "local": str(ev.get("LOCATION", "") or "")[:200], "agenda": dono,
        })
    out.sort(key=lambda x: (x["inicio"], not x["dia_todo"]))
    return out


def _clean_url(url: str) -> str:
    u = (url or "").strip()
    if u.startswith("webcal://"):
        u = "https://" + u[len("webcal://"):]
    return u


async def fetch_agenda(client: httpx.AsyncClient, feeds: list[dict], tz_name: str, days: int = 7,
                       now: datetime | None = None) -> dict[str, Any]:
    """feeds: [{"url": ..., "nome": "Wender"}]. Devolve eventos de hoje até `days` dias."""
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days)
    eventos, erros = [], []
    for f in feeds:
        url = _clean_url(f.get("url", ""))
        if not url.startswith("https://"):
            erros.append(f"{f.get('nome') or 'agenda'}: endereço inválido")
            continue
        try:
            r = await client.get(url, timeout=20, follow_redirects=True)
            r.raise_for_status()
            eventos += parse_ics(r.text, tz, start, end, f.get("nome", ""))
        except Exception as exc:
            erros.append(f"{f.get('nome') or 'agenda'}: {exc.__class__.__name__}")
    if feeds and not eventos and len(erros) == len(feeds):
        raise httpx.HTTPError("; ".join(erros))
    eventos.sort(key=lambda x: (x["inicio"], not x["dia_todo"]))
    return {"eventos": eventos, "erros": erros, "atualizado": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def today(events: list[dict], tz_name: str, now: datetime | None = None) -> list[dict]:
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    d = now.date().isoformat()
    return [e for e in events if e["inicio"][:10] == d or (e["dia_todo"] and e["inicio"][:10] <= d < e["fim"][:10])]


def first_timed_today(events: list[dict], tz_name: str, now: datetime | None = None,
                      after_hour: int = 6, before_hour: int = 14) -> dict | None:
    """Primeiro compromisso com hora hoje de manhã/começo da tarde (para o carro no frio)."""
    for e in today(events, tz_name, now):
        if e["dia_todo"]:
            continue
        h = int(e["inicio"][11:13])
        if after_hour <= h < before_hour:
            return e
    return None
