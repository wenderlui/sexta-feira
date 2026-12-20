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
BING_NEWS = "https://www.bing.com/news/search"  # RSS grátis, com foto da notícia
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
        src = it.find("source")
        site = _domain(src.get("url") if src is not None else "")
        if title and link.startswith(("http://", "https://")):
            items.append({"titulo": re.sub(r"\s+", " ", title), "fonte": source, "link": link, "data": date,
                          "site": site, "imagem": None})
    items.sort(key=lambda x: x["data"] or "", reverse=True)
    seen, out = set(), []
    for i in items:
        key = i["titulo"].lower()[:60]
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out[:limit]


def _domain(url: str | None) -> str:
    m = re.match(r"https?://(?:www\.)?([^/:?#]+)", url or "")
    return m.group(1).lower() if m else ""


def parse_bing(xml_text: str, limit: int = 10) -> list[dict[str, Any]]:
    """RSS do Bing Notícias: manchete, link direto (tirado do apiclick), veículo e foto."""
    from urllib.parse import parse_qs, urlparse

    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        title = re.sub(r"\s+", " ", (it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        real = (parse_qs(urlparse(link).query).get("url") or [link])[0]
        img = src = None
        for child in it:
            tag = child.tag.rsplit("}", 1)[-1].lower()
            if tag == "image" and (child.text or "").startswith("http"):
                # o Bing manda http://, que o iPad bloqueia numa página https
                img = re.sub(r"^http://", "https://", child.text.strip())
            elif tag == "source":
                src = (child.text or "").strip()
        desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
        if img and "bing.com/th" in img and "&w=" not in img:
            img += "&w=240&h=160&c=7"
        date = None
        try:
            date = parsedate_to_datetime(it.findtext("pubDate") or "").isoformat()
        except (TypeError, ValueError):
            pass
        if title and real.startswith(("http://", "https://")):
            out.append({"titulo": title, "fonte": src or _domain(real), "link": real, "data": date, "resumo": desc[:300],
                        "site": _domain(real), "imagem": img if img and img.startswith("https://") else None})
    return out[:limit]


def _plain(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def about(item: dict, place: str) -> bool:
    """A notícia cita a cidade no título ou no resumo? (o Bing traz muita coisa só parecida)"""
    city = _plain(place.split(",")[0]).strip()
    return not city or city in _plain(item.get("titulo", "") + " " + item.get("resumo", ""))


def merge_items(google: list[dict], bing: list[dict], limit: int = 6) -> list[dict]:
    """Junta as duas fontes: mais novas primeiro, sem repetir manchete, e com foto quando o Bing tiver."""
    def key(i):
        return re.sub(r"[^a-z0-9]", "", i["titulo"].lower())[:40]
    imgs = {key(b): b["imagem"] for b in bing if b.get("imagem")}
    seen, out = set(), []
    for i in sorted(google + bing, key=lambda x: x["data"] or "", reverse=True):
        k = key(i)
        if k in seen:
            continue
        seen.add(k)
        out.append({k2: v for k2, v in {**i, "imagem": i.get("imagem") or imgs.get(k)}.items() if k2 != "resumo"})
    return out[:limit]


GOOGLE_TRANSLATE = "https://translate.googleapis.com/translate_a/single"
_translated: dict[str, str] = {}  # memória: a mesma manchete não é traduzida duas vezes


async def _google(client: httpx.AsyncClient, text: str) -> str:
    r = await client.get(GOOGLE_TRANSLATE, params={"client": "gtx", "sl": "en", "tl": "pt", "dt": "t", "q": text}, timeout=10)
    r.raise_for_status()
    return "".join(part[0] for part in r.json()[0] if part and part[0]).strip()


async def _ollama(client: httpx.AsyncClient, url: str, model: str, text: str) -> str:
    r = await client.post(f"{url}/api/generate", timeout=25, json={
        "model": model, "stream": False, "think": False, "options": {"temperature": 0},
        "prompt": "Traduza esta manchete para português do Brasil. Responda só com a tradução.\n\n" + text})
    r.raise_for_status()
    return (r.json().get("response") or "").strip().strip('"')


async def translate_titles(client: httpx.AsyncClient, itens: list[dict], ollama: tuple[str, str] | None = None) -> None:
    """Traduz as manchetes em inglês (Google grátis; se falhar, a IA local). Sem tradução, fica o original.

    Se a IA local também falhar uma vez, as outras manchetes não tentam de novo (não trava o painel)."""
    ia_ok = ollama is not None
    for it in itens:
        orig = it["titulo"]
        pt = _translated.get(orig)
        if pt is None:
            for engine in (_google, _ollama) if ia_ok else (_google,):
                try:
                    pt = await (engine(client, orig) if engine is _google else engine(client, *ollama, orig))
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    pt = None
                    if engine is _ollama:
                        ia_ok = False
                if pt:
                    break
            if pt:
                if len(_translated) > 500:
                    _translated.clear()
                _translated[orig] = pt
        if pt:
            it.update(titulo=pt, original=orig, traduzido=True)


def merge_news(old: dict | None, new: dict) -> tuple[dict, bool]:
    """Região que falhou agora continua com as manchetes de antes (elas mostram a própria data)."""
    before = {r["nome"]: r for r in (old or {}).get("regioes", []) if r.get("itens")}
    regs = [{**r, "itens": before[r["nome"]]["itens"]} if r.get("erro") and r["nome"] in before else r
            for r in new["regioes"]]
    return {**new, "regioes": regs}, not any(r.get("erro") for r in new["regioes"])


async def fetch_news(client: httpx.AsyncClient, regions: list[dict], ollama: tuple[str, str] | None = None) -> dict[str, Any]:
    out, ok = [], False
    for r in regions:
        params = {"q": f"{r['q']} when:7d", **LOCALES[r["lang"]]}
        try:
            resp = await client.get(GOOGLE_NEWS, params=params, timeout=12)
            resp.raise_for_status()
            itens = parse_rss(resp.text, limit=12)
            try:  # fotos: o Bing é um extra; se falhar, as manchetes do Google seguem sem foto
                loc = LOCALES[r["lang"]]
                b = await client.get(BING_NEWS, params={"q": r["q"], "format": "rss", "setlang": loc["hl"],
                                                        "cc": loc["gl"], "qft": 'interval="8"'}, timeout=10)
                b.raise_for_status()
                itens = merge_items(itens, [x for x in parse_bing(b.text) if about(x, r["nome"])], limit=24)
            except (httpx.HTTPError, ET.ParseError, ValueError):
                pass
            # só o que cita a cidade (o Google também traz coisa só parecida); se sobrar pouco, fica tudo
            certos = [x for x in itens if about(x, r["nome"])]
            from .news_rank import dedupe
            itens = dedupe(certos if len(certos) >= 2 else itens)[:12]  # a ordem final vem do gosto (news_rank)
            if r["lang"] != "pt":
                await translate_titles(client, itens, ollama)
            out.append({"nome": r["nome"], "itens": itens})
            ok = True
        except (httpx.HTTPError, ET.ParseError) as exc:
            out.append({"nome": r["nome"], "itens": [], "erro": exc.__class__.__name__})
    if not ok:
        raise httpx.HTTPError("nenhuma região respondeu")
    return {"regioes": out, "fonte": "Google Notícias e Bing"}
