"""Gasto de combustível do carro por dia, a partir do nível do tanque e do hodômetro que o carro manda.

O carro (Bluelink) não informa litros gastos, só o nível do tanque em % e o hodômetro. O painel
guarda cada leitura nova em data/carro.jsonl e soma as quedas do tanque (ignora abastecimentos).
Tanque padrão: Hyundai Santa Fe 2022, 18,8 galões (71,2 L). Preço em US$/galão (.env).
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .store import DATA_DIR

L_PER_GAL = 3.78541


def _valid(row: Any) -> bool:
    try:
        datetime.fromisoformat(row["t"].replace("Z", "+00:00"))
        return isinstance(row["fuel"], (int, float)) and isinstance(row.get("km"), (int, float, type(None)))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


class FuelLog:
    def __init__(self, path: Path | None = None, keep: int = 3000):
        self.path = path or DATA_DIR / "carro.jsonl"
        self.keep = keep
        self._lock = threading.Lock()
        self.rows: list[dict] = self._load()

    def _load(self) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = []
        for line in lines[-self.keep:]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if _valid(row):
                rows.append(row)
        return rows

    def record(self, car: dict) -> bool:
        """Guarda a leitura se for nova (o carro mandou um estado diferente)."""
        t, fuel, km = car.get("atualizado"), car.get("combustivel"), car.get("hodometro_km")
        if not t or fuel is None:
            return False
        try:
            row = {"t": t, "fuel": float(fuel), "km": float(km) if km is not None else None}
        except (TypeError, ValueError):
            return False
        if not _valid(row):
            return False
        with self._lock:
            if self.rows and self.rows[-1]["t"] == t:
                return False
            self.rows.append(row)
            self.rows = self.rows[-self.keep:]
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
            except OSError as exc:  # disco cheio ou arquivo preso: o quadro do carro continua
                logging.getLogger("sexta").warning("Leitura do carro não foi gravada: %s", exc)
        return True


def _when(row: dict, tz: ZoneInfo) -> datetime:
    return datetime.fromisoformat(row["t"].replace("Z", "+00:00")).astimezone(tz)


def day_usage(rows: list[dict], day: datetime, tz: ZoneInfo, tank_l: float, price_gal: float) -> dict[str, Any]:
    """Consumo num dia (00:00–24:00 local): soma das quedas do tanque e km rodados."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    end = start + timedelta(days=1)
    ordered = sorted(rows, key=lambda r: _when(r, tz))
    before = [r for r in ordered if _when(r, tz) < start]
    inside = [r for r in ordered if start <= _when(r, tz) < end]
    seq = before[-1:] + inside
    drop = sum(max(0.0, a["fuel"] - b["fuel"]) for a, b in zip(seq, seq[1:]))
    kms = [r["km"] for r in seq if r.get("km") is not None]
    km = max(0.0, kms[-1] - kms[0]) if len(kms) >= 2 else 0.0
    liters = drop / 100 * tank_l
    gal = liters / L_PER_GAL
    return {
        "dia": start.date().isoformat(), "leituras": len(inside), "tem_base": bool(before),
        "pct": round(drop, 1), "litros": round(liters, 1), "galoes": round(gal, 2),
        "custo_usd": round(gal * price_gal, 2), "km": round(km),
        "km_por_litro": round(km / liters, 1) if liters >= 0.5 and km else None,
        "mpg": round((km / 1.609) / gal, 1) if gal >= 0.15 and km else None,
    }


def summary(rows: list[dict], tz_name: str, tank_l: float, price_gal: float, now: datetime | None = None) -> dict:
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    return {
        "ontem": day_usage(rows, now - timedelta(days=1), tz, tank_l, price_gal),
        "hoje": day_usage(rows, now, tz, tank_l, price_gal),
        "tanque_l": tank_l, "preco_galao_usd": price_gal,
        "desde": rows[0]["t"] if rows else None,
    }
