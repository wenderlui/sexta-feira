"""Dólar comercial (USD/BRL) de graça e sem chave.

Fonte principal: AwesomeAPI (cotação brasileira, atualiza durante o pregão).
Reserva: Frankfurter (taxa de referência do Banco Central Europeu, 1 vez por dia).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

AWESOME_URL = "https://economia.awesomeapi.com.br/json/last/USD-BRL"
FRANKFURTER_URL = "https://api.frankfurter.dev/v1/latest"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


async def fetch_usdbrl(client: httpx.AsyncClient, _settings=None) -> dict[str, Any]:
    try:
        r = await client.get(AWESOME_URL, timeout=10)
        r.raise_for_status()
        q = r.json()["USDBRL"]
        bid, ask = _num(q.get("bid")), _num(q.get("ask"))
        if not bid:
            raise ValueError("cotação vazia")
        return {
            "pair": "USD/BRL", "price": bid, "buy": bid, "sell": ask,
            "high": _num(q.get("high")), "low": _num(q.get("low")),
            "change_24h": _num(q.get("pctChange")),
            "source": "AwesomeAPI", "updated_at": _now_iso(),
        }
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        r = await client.get(FRANKFURTER_URL, params={"base": "USD", "symbols": "BRL"}, timeout=10)
        r.raise_for_status()
        data = r.json()
        return {
            "pair": "USD/BRL", "price": float(data["rates"]["BRL"]), "change_24h": None,
            "source": "Frankfurter (BCE)", "updated_at": _now_iso(), "date": data.get("date"),
        }


# ---------------------------------------------------------------- gráfico de 7 dias
COINGECKO_CHART = "https://api.coingecko.com/api/v3/coins/{id}/market_chart"
# Moedas do gráfico: símbolo -> (id no CoinGecko, moeda). USDT contra o real, que é o que interessa.
CHART_COINS = {"BTC": ("bitcoin", "usd"), "ETH": ("ethereum", "usd"),
               "POL": ("polygon-ecosystem-token", "usd"), "USDT": ("tether", "brl")}


def _thin(points: list, n: int = 84) -> list:
    if len(points) <= n:
        return points
    step = len(points) / n
    return [points[int(i * step)] for i in range(n - 1)] + [points[-1]]


def merge_chart(old: dict | None, new: dict) -> tuple[dict, bool]:
    """Moeda que falhou agora continua com a linha de antes, se ela tiver menos de um dia."""
    limit = (datetime.now(timezone.utc).timestamp() - 86400) * 1000
    before = {s["symbol"]: s for s in (old or {}).get("series", []) if s["points"] and s["points"][-1][0] > limit}
    series = [before.get(s["symbol"], s) if s.get("erro") else s for s in new["series"]]
    return {**new, "series": series}, not any(s.get("erro") for s in new["series"])


async def fetch_chart(client: httpx.AsyncClient, settings) -> dict[str, Any]:
    headers = {"x-cg-demo-api-key": settings.coingecko_api_key} if settings.coingecko_api_key else {}
    series, ok = [], False
    for sym, (cid, vs) in CHART_COINS.items():
        try:
            r = await client.get(COINGECKO_CHART.format(id=cid), params={"vs_currency": vs, "days": 7},
                                 headers=headers, timeout=15)
            r.raise_for_status()
            pts = [(int(t), float(p)) for t, p in r.json().get("prices", []) if p is not None]
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            series.append({"symbol": sym, "vs": vs, "points": [], "erro": True})
            continue
        if len(pts) < 2:
            series.append({"symbol": sym, "vs": vs, "points": []})
            continue
        ok = True
        pts = _thin(pts)
        first, last = pts[0][1], pts[-1][1]
        series.append({"symbol": sym, "vs": vs, "points": pts, "last": last,
                       "change_7d": round((last / first - 1) * 100, 2) if first else None})
    if not ok:
        raise httpx.HTTPError("gráfico indisponível")
    return {"series": series, "days": 7, "source": "CoinGecko", "updated_at": _now_iso()}


# ---------------------------------------------------------------- carteira e trades
def portfolio(entries: list[dict], crypto: dict | None, usdbrl: float | None) -> dict[str, Any]:
    """Valor da carteira com os preços do painel. Cada item: symbol, qtd, preco_medio (US$), tipo.

    Também diz quanto cada moeda subiu ou caiu em 24 h e o efeito disso na carteira (var_24h_usd).
    """
    coins = {c["symbol"]: c for c in (crypto or {}).get("coins", [])}
    prices = {s: c.get("usd") for s, c in coins.items()}
    chg = {s: c.get("change_24h") for s, c in coins.items()}
    if crypto and crypto.get("usdt_brl") and usdbrl:
        prices.setdefault("USDT", crypto["usdt_brl"] / usdbrl)
    prices.setdefault("USDT", 1.0)
    for stable in ("USDC", "DAI"):
        prices.setdefault(stable, 1.0)
    rows, total, cost, day = [], 0.0, 0.0, 0.0
    for e in entries:
        p = prices.get(e["symbol"])
        if p is None:
            p = e.get("preco_usd")  # token fora do painel: preço do Blockscout
        value = p * e["qtd"] if p is not None else None
        paid = e["preco_medio"] * e["qtd"] if e.get("preco_medio") else None
        c24 = chg.get(e["symbol"])
        d24 = value - value / (1 + c24 / 100) if value is not None and isinstance(c24, (int, float)) and c24 > -100 else None
        row = {**e, "preco": p, "valor_usd": round(value, 2) if value is not None else None,
               "lucro_usd": round(value - paid, 2) if value is not None and paid else None,
               "lucro_pct": round((value / paid - 1) * 100, 2) if value is not None and paid else None,
               "var_24h_pct": round(c24, 2) if isinstance(c24, (int, float)) else None,
               "var_24h_usd": round(d24, 2) if d24 is not None else None}
        rows.append(row)
        if value is not None:
            total += value
            cost += paid or value
            day += d24 or 0
    moved = [r for r in rows if r["var_24h_pct"] is not None and (r["valor_usd"] or 0) >= 1]
    up = max(moved, key=lambda r: r["var_24h_pct"], default=None)
    down = min(moved, key=lambda r: r["var_24h_pct"], default=None)
    return {"itens": rows, "total_usd": round(total, 2),
            "total_brl": round(total * usdbrl, 2) if usdbrl else None,
            "lucro_usd": round(total - cost, 2) if rows else None,
            "var_24h_usd": round(day, 2) if rows else None,
            "var_24h_pct": round(day / (total - day) * 100, 2) if rows and total - day > 0 else None,
            "maior_alta": {"symbol": up["symbol"], "pct": up["var_24h_pct"]} if up and up["var_24h_pct"] > 0 else None,
            "maior_queda": {"symbol": down["symbol"], "pct": down["var_24h_pct"]} if down and down["var_24h_pct"] < 0 else None}


def clean_entry(raw: dict) -> dict:
    sym = str(raw.get("symbol") or "").strip().upper()
    if not sym or len(sym) > 10 or not sym.isalnum():
        raise ValueError("símbolo inválido")
    qtd = float(raw.get("qtd"))
    if not 0 < qtd < 1e12:
        raise ValueError("quantidade inválida")
    pm = raw.get("preco_medio")
    pm = float(pm) if pm not in (None, "") else None
    if pm is not None and not 0 <= pm < 1e9:
        raise ValueError("preço médio inválido")
    tipo = raw.get("tipo") or "carteira"
    if tipo not in ("carteira", "trade"):
        raise ValueError("tipo: carteira ou trade")
    out = {"symbol": sym, "qtd": qtd, "preco_medio": pm, "tipo": tipo}
    if raw.get("nota"):
        out["nota"] = str(raw["nota"])[:60]
    return out
