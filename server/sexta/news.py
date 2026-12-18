"""Notícias das regiões do Wender, pelo RSS do Google Notícias (grátis, sem chave).

Padrão: Lowell, MA (em inglês, onde ele mora) e Bebedouro, SP (em português).
SEXTA_NEWS=Nome|consulta|idioma;... troca a lista (idioma: pt ou en).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

GOOGLE_NEWS = "https://news.google.com/rss/search"
DEFAULT_REGIONS = [
    {"nome": "Lowell, MA", "q": '"Lowell" Massachusetts', "lang": "en"},
    {"nome": "Bebedouro, SP", "q": "Bebedouro SP", "lang": "pt"},
]
LOCALES = {
    "pt": {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"},
    "en": {"hl": "en-US", "gl": "US", "ceid": "US:en"},
}


def parse_regions(raw: str | None) -> list[dict]:
    if not raw:
        return [dict(r) for r in DEFAULT_REGIONS]
    out = []
    for part in raw.split(";"):
        bits = [b.strip() for b in part.split("|")]
        if len(bits) >= 2 and bits[0] and bits[1]:
            out.append({"nome": bits[0], "q": bits[1], "lang": bits[2] if len(bits) > 2 and bits[2] in LOCALES else "pt"})
    return out or [dict(r) for r in DEFAULT_REGIONS]


def parse_rss(xml_text: str, limit: int = 6) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        source = (it.findtext("source") or "").strip()
        # O Google põe " - Veículo" no fim do título
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].strip()
        date = None
        try:
            date = parsedate_to_datetime(it.findtext("pubDate") or "").isoformat()
        except (TypeError, ValueError):
            pass
        link = (it.findtext("link") or "").strip()
        if title and link.startswith(("http://", "https://")):
            items.append({"titulo": re.sub(r"\s+", " ", title), "fonte": source, "link": link, "data": date})
    items.sort(key=lambda x: x["data"] or "", reverse=True)
    seen, out = set(), []
    for i in items:
        key = i["titulo"].lower()[:60]
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out[:limit]


async def fetch_news(client: httpx.AsyncClient, regions: list[dict]) -> dict[str, Any]:
    out, ok = [], False
    for r in regions:
        params = {"q": f"{r['q']} when:7d", **LOCALES[r["lang"]]}
        try:
            resp = await client.get(GOOGLE_NEWS, params=params, timeout=12)
            resp.raise_for_status()
            out.append({"nome": r["nome"], "itens": parse_rss(resp.text)})
            ok = True
        except (httpx.HTTPError, ET.ParseError) as exc:
            out.append({"nome": r["nome"], "itens": [], "erro": exc.__class__.__name__})
    if not ok:
        raise httpx.HTTPError("nenhuma região respondeu")
    return {"regioes": out, "fonte": "Google Notícias"}
