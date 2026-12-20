"""Lembretes e lista de compras, da casa toda (Wender e Rafaela).

- Lembrete: "me lembra amanhã às 9 de pagar o seguro", "daqui 20 minutos tirar o bolo",
  "toda segunda às 8 levar o lixo", "dia 25 às 10h consulta". Na hora, avisa no iPad (recado + voz)
  e no WhatsApp de quem pediu. Repetidos (todo dia / toda segunda / todo mês) se remarcam sozinhos.
- Lista de compras: "põe leite e pão na lista", "comprei leite", "o que tem na lista?". Uma lista só,
  compartilhada, com quem pôs cada item.

O horário é calculado aqui, por regras (não pela IA, que erra conta de data). Guardado em
data/lembretes.json.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .store import DATA_DIR

DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
       "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20, "trinta": 30, "quarenta": 40,
       "meia": 30}
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
         "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}


def _plain(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


def _n(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok)
    return NUM.get(tok)


def _hora(t: str) -> tuple[int, int] | None:
    """'9', '9h', '9:30', '9h30', '21h', 'meio-dia', 'meia-noite', '9 da noite', '3 da tarde'."""
    if re.search(r"\bmeio[- ]dia\b", t):
        return 12, 0
    if re.search(r"\bmeia[- ]noite\b", t):
        return 0, 0
    m = re.search(r"\b(?:as|a|para as|pras|pelas|lá pelas)?\s*(\d{1,2})(?:\s*(?:h|:|horas?)\s*(\d{2})?|\s*h\b)?\s*(?:e\s+(meia|\d{1,2}))?\s*(da manha|da tarde|da noite|da madrugada|am|pm)?\b", t)
    cands = []
    for m in re.finditer(r"\b(?:as|a|pras|pelas)\s+(\d{1,2})(?:\s*(?:h|:)\s*(\d{2})?|\s*horas?)?(?:\s+e\s+(meia|\d{1,2}))?(?:\s+(da manha|da tarde|da noite|da madrugada))?", t):
        cands.append(m)
    for m in re.finditer(r"\b(\d{1,2})\s*(?:h|:)\s*(\d{2})?(?:\s+e\s+(meia|\d{1,2}))?(?:\s+(da manha|da tarde|da noite|da madrugada))?", t):
        cands.append(m)
    if not cands:
        return None
    m = cands[0]
    h = int(m.group(1))
    mi = int(m.group(2)) if m.group(2) else (30 if m.group(3) == "meia" else int(m.group(3)) if m.group(3) else 0)
    per = m.group(4)
    if per in ("da tarde", "da noite") and h < 12:
        h += 12
    if per == "da madrugada" and h == 12:
        h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h, mi


def parse_when(text: str, now: datetime) -> dict[str, Any] | None:
    """Frase → {quando: datetime, repetir: None|'diario'|'semanal'|'mensal', dia_semana?}.

    Sem hora dita: 9h (de manhã). Hora que já passou hoje (e sem dia dito): amanhã.
    """
    t = _plain(text)
    if re.search(r"\b(?:daqui a |em |dentro de )?meia hora\b", t):
        return {"quando": now + timedelta(minutes=30), "repetir": None}
    # daqui X minutos/horas/dias
    m = re.search(r"\b(?:daqui(?: a)?|em|dentro de)\s+(\d+|[a-z]+)\s+(minutos?|min|horas?|h|dias?|semanas?)\b", t)
    if m and _n(m.group(1)):
        k, u = _n(m.group(1)), m.group(2)
        delta = (timedelta(minutes=k) if u.startswith("min") else timedelta(hours=k) if u.startswith("h")
                 else timedelta(days=k) if u.startswith("dia") else timedelta(weeks=k))
        return {"quando": now + delta, "repetir": None}
    if re.search(r"\b(?:daqui a |em )?meia hora\b", t):
        return {"quando": now + timedelta(minutes=30), "repetir": None}
    hm = _hora(t)
    h, mi = hm if hm else (9, 0)
    base = now.replace(second=0, microsecond=0)
    # repetidos
    if re.search(r"\b(todo dia(?!\s+\d)|todos os dias|diariamente)\b", t):
        q = base.replace(hour=h, minute=mi)
        return {"quando": q if q > now else q + timedelta(days=1), "repetir": "diario"}
    m = re.search(r"\b(?:toda|todo|todas as|todos os)\s+(segunda|terca|quarta|quinta|sexta|sabado|domingo)s?\b", t)
    if m:
        wd = DIAS[m.group(1)]
        q = base.replace(hour=h, minute=mi) + timedelta(days=(wd - now.weekday()) % 7)
        if q <= now:
            q += timedelta(days=7)
        return {"quando": q, "repetir": "semanal"}
    m = re.search(r"\btodo (?:dia|mes) (\d{1,2})\b|\btodo dia (\d{1,2}) de cada mes\b", t)
    if m:
        d = int(m.group(1) or m.group(2))
        q = _month_day(base, d, h, mi)
        if q <= now:
            q = _month_day(_add_month(base), d, h, mi)
        return {"quando": q, "repetir": "mensal"}
    # dia explícito
    if re.search(r"\bdepois de amanha\b", t):
        return {"quando": (base + timedelta(days=2)).replace(hour=h, minute=mi), "repetir": None}
    if re.search(r"\bamanha\b", t):
        return {"quando": (base + timedelta(days=1)).replace(hour=h, minute=mi), "repetir": None}
    m = re.search(r"\b(?:na |no |nesta |neste |proxima |proximo )?(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:[- ]feira)?\b", t)
    if m and not re.search(r"\bsexta[- ]feira,?\s*(?:me|lembra|lembrete)", t[:20]):  # "Sexta-feira, me lembra" é o nome dela
        wd = DIAS[m.group(1)]
        days = (wd - now.weekday()) % 7
        q = base.replace(hour=h, minute=mi) + timedelta(days=days)
        if q <= now:
            q += timedelta(days=7)
        return {"quando": q, "repetir": None}
    m = re.search(r"\bdia (\d{1,2})(?:/(\d{1,2})| de ([a-z]+))?\b", t) or re.search(r"\b(\d{1,2})/(\d{1,2})\b", t)
    if m:
        d = int(m.group(1))
        mes = None
        if m.lastindex and m.lastindex >= 2 and m.group(2):
            mes = int(m.group(2))
        elif m.lastindex and m.lastindex >= 3 and m.group(3):
            mes = MESES.get(m.group(3))
        try:
            if mes:
                q = base.replace(month=mes, day=d, hour=h, minute=mi)
                if q <= now:
                    q = q.replace(year=q.year + 1)
            else:
                q = _month_day(base, d, h, mi)
                if q <= now:
                    q = _month_day(_add_month(base), d, h, mi)
        except ValueError:
            return None
        return {"quando": q, "repetir": None}
    if re.search(r"\bhoje\b", t) or hm:
        q = base.replace(hour=h, minute=mi)
        if q <= now:
            if re.search(r"\bhoje\b", t) and h < 12 and h + 12 > now.hour:  # "hoje às 8" depois das 8h = 20h
                q = q.replace(hour=h + 12)
            else:
                q += timedelta(days=1)
        return {"quando": q, "repetir": None}
    return None


def _add_month(d: datetime) -> datetime:
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return d.replace(year=y, month=m, day=1)


def _month_day(base: datetime, day: int, h: int, mi: int) -> datetime:
    import calendar
    last = calendar.monthrange(base.year, base.month)[1]
    return base.replace(day=min(day, last), hour=h, minute=mi)


def next_repeat(q: datetime, repetir: str | None) -> datetime | None:
    if repetir == "diario":
        return q + timedelta(days=1)
    if repetir == "semanal":
        return q + timedelta(days=7)
    if repetir == "mensal":
        return _month_day(_add_month(q), q.day, q.hour, q.minute)
    return None


def what_of(text: str) -> str:
    """Tira as palavras de pedido e de tempo: 'me lembra amanhã às 9 de pagar o seguro' → 'pagar o seguro'."""
    t = re.sub(r"^\s*(?:sexta[- ]feira[, ]*)?", "", text.strip(), flags=re.I)
    t = re.sub(r"^(?:por favor[, ]*)?(?:me )?(?:lembr[ae]r?|lembrete|avis[ae]r?|cria(?:r)? um lembrete|anota(?:r)?)(?: (?:pra|para) (?:mim|a rafaela|o wender))?(?: de| que| pra| para)?\s*", "", t, flags=re.I)
    pat = (r"\b(?:daqui(?: a)?|em|dentro de)\s+\S+\s+(?:minutos?|min|horas?|h|dias?|semanas?)\b|\bmeia hora\b|"
           r"\b(?:todo dia|todos os dias|diariamente)\b|\b(?:toda|todo|todas as|todos os)\s+(?:segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)s?\b|"
           r"\bdepois de amanh[aã]\b|\bamanh[aã]\b|\bhoje\b|\b(?:na |no |nesta |neste |pr[oó]xim[ao] )?(?:segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)(?:[- ]feira)?\b|"
           r"\bdia \d{1,2}(?:/\d{1,2}| de [a-zç]+)?\b|\b\d{1,2}/\d{1,2}\b|"
           r"\b(?:[àa]s|pras|pelas)\s+\d{1,2}(?:\s*(?:h|:)\s*\d{0,2}|\s*horas?)?(?:\s+e\s+(?:meia|\d{1,2}))?|\b\d{1,2}\s*(?:h|:)\s*\d{0,2}\b|"
           r"\bda (?:manh[aã]|tarde|noite|madrugada)\b|\bmeio[- ]dia\b|\bmeia[- ]noite\b")
    t = re.sub(pat, " ", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.:;-")
    t = re.sub(r"^(?:de|que|pra|para|a|o)\s+", "", t, flags=re.I)
    return t[:200]


class Reminders:
    def __init__(self, path: Path | None = None, tz: str = "America/New_York"):
        self.path = path or DATA_DIR / "lembretes.json"
        self.tz = ZoneInfo(tz)
        self._lock = threading.Lock()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.items: list[dict] = d.get("lembretes", [])
        self.lista: list[dict] = d.get("compras", [])

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"lembretes": self.items, "compras": self.lista}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def now(self) -> datetime:
        return datetime.now(self.tz)

    # ---------- lembretes
    def add(self, texto: str, quando_frase: str, pessoa: str, para: str | None = None, now: datetime | None = None) -> dict:
        now = now or self.now()
        when = parse_when(quando_frase, now)
        if not when:
            raise ValueError("Não entendi quando. Diga, por exemplo: amanhã às 9, daqui 20 minutos, toda segunda às 8.")
        what = (texto or "").strip() or what_of(quando_frase) or "lembrete"
        item = {"id": secrets.token_hex(4), "texto": what[:200], "quando": when["quando"].isoformat(timespec="minutes"),
                "repetir": when["repetir"], "pessoa": pessoa, "para": para or pessoa,
                "criado": now.isoformat(timespec="seconds"), "feito": False}
        with self._lock:
            self.items.append(item)
            self.items = [i for i in self.items if not i["feito"]][-200:]
            self._save()
        return item

    def pending(self, pessoa: str | None = None) -> list[dict]:
        out = [i for i in self.items if not i["feito"] and (not pessoa or i["para"] in (pessoa, "todos"))]
        return sorted(out, key=lambda i: i["quando"])

    def cancel(self, ref: str) -> dict | None:
        r = _plain(ref).strip()
        with self._lock:
            for i in self.pending():
                if i["id"] == ref or (r and r in _plain(i["texto"])):
                    i["feito"] = True
                    self._save()
                    return i
        return None

    def due(self, now: datetime | None = None) -> list[dict]:
        """Lembretes que chegaram na hora. Os repetidos já ficam marcados para a próxima vez."""
        now = now or self.now()
        out = []
        with self._lock:
            for i in self.items:
                if i["feito"]:
                    continue
                q = datetime.fromisoformat(i["quando"])
                if q <= now:
                    out.append(dict(i))
                    nxt = next_repeat(q, i.get("repetir"))
                    while nxt is not None and nxt <= now:  # PC ficou desligado: pula para a próxima
                        nxt = next_repeat(nxt, i["repetir"])
                    if nxt:
                        i["quando"] = nxt.isoformat(timespec="minutes")
                    else:
                        i["feito"] = True
            if out:
                self._save()
        return out

    # ---------- lista de compras
    def shop_add(self, itens: list[str], pessoa: str) -> list[str]:
        novos = []
        with self._lock:
            have = {_plain(x["item"]) for x in self.lista}
            for it in itens:
                it = it.strip(" .,;").strip()
                if it and _plain(it) not in have:
                    self.lista.append({"item": it[:80], "por": pessoa, "quando": self.now().isoformat(timespec="minutes")})
                    have.add(_plain(it))
                    novos.append(it)
            self._save()
        return novos

    def shop_remove(self, itens: list[str]) -> list[str]:
        tirados = []
        with self._lock:
            for it in itens:
                p = _plain(it).strip()
                if p in ("tudo", "todos", "a lista toda", "lista toda"):
                    tirados += [x["item"] for x in self.lista]
                    self.lista = []
                    break
                for x in list(self.lista):
                    if p and (p == _plain(x["item"]) or p in _plain(x["item"])):
                        self.lista.remove(x)
                        tirados.append(x["item"])
                        break
            self._save()
        return tirados


def split_items(text: str) -> list[str]:
    """'leite, pão e 2 dúzias de ovos' → ['leite', 'pão', '2 dúzias de ovos']"""
    parts = re.split(r",|;|\s+e\s+|\n", text or "")
    return [p.strip(" .") for p in parts if p.strip(" .")]
