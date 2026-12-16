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
        return {
            "pair": "USD/BRL", "price": bid, "buy": bid, "sell": ask,
            "high": _num(q.get("high")), "low": _num(q.get("low")),
            "change_24h": _num(q.get("pctChange")),
            "source": "AwesomeAPI", "updated_at": _now_iso(),
        }
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        r = await client.get(FRANKFURTER_URL, params={"base": "USD", "symbols": "BRL"}, timeout=10)
        r.raise_for_status()
        data = r.json()
        return {
            "pair": "USD/BRL", "price": float(data["rates"]["BRL"]), "change_24h": None,
            "source": "Frankfurter (BCE)", "updated_at": _now_iso(), "date": data.get("date"),
        }
