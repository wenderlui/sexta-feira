"""Gasto de combustível do carro por dia, a partir do nível do tanque e do hodômetro que o carro manda.

O carro (Bluelink) não informa litros gastos, só o nível do tanque em % e o hodômetro. O painel
guarda cada leitura nova em data/carro.jsonl e soma as quedas do tanque.

Leituras ruins do Bluelink (um valor solto que pula e volta) são descartadas, e oscilações pequenas
não contam: o nível só "cai" quando fica mais de 1% abaixo do último nível aceito, e só é
abastecimento quando sobe 8% ou mais. Com isso, a média de 7 dias e a previsão de quando abastecer
não oscilam.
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


REFUEL_PCT = 8.0   # subiu isso ou mais de uma leitura para outra: abasteceu
DEADBAND_PCT = 1.0  # quedas menores que isso (somadas) são ruído do sensor
SPIKE_PCT = 4.0     # leitura solta que foge mais que isso das vizinhas (que concordam entre si): descartada


def clean(rows: list[dict]) -> list[dict]:
    """Tira leituras soltas: a do meio foge das duas vizinhas, que concordam entre si."""
    out = list(rows)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1]["fuel"], out[i]["fuel"], out[i + 1]["fuel"]
        if abs(a - c) <= SPIKE_PCT / 2 and abs(b - a) > SPIKE_PCT and abs(b - c) > SPIKE_PCT:
            del out[i]
            continue
        i += 1
    return out


def _walk(seq: list[dict]):
    """Percorre as leituras com zona morta: devolve (queda_total_pct, abastecimentos [(linha_antes, linha_depois)])."""
    if not seq:
        return 0.0, []
    level = seq[0]["fuel"]
    drop, refuels = 0.0, []
    prev = seq[0]
    for r in seq[1:]:
        f = r["fuel"]
        if f - level >= REFUEL_PCT or f - prev["fuel"] >= REFUEL_PCT:
            refuels.append((prev, r))
            level = f
        elif level - f > DEADBAND_PCT:
            drop += level - f
            level = f
        prev = r
    return drop, refuels


def day_usage(rows: list[dict], day: datetime, tz: ZoneInfo, tank_l: float, price_gal: float) -> dict[str, Any]:
    """Consumo num dia (00:00–24:00 local): soma das quedas do tanque e km rodados."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    end = start + timedelta(days=1)
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    before = [r for r in ordered if _when(r, tz) < start]
    inside = [r for r in ordered if start <= _when(r, tz) < end]
    seq = before[-1:] + inside
    drop, _ = _walk(seq)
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


def refuels(rows: list[dict], tz: ZoneInfo, tank_l: float, last: int = 5) -> list[dict]:
    """Últimos abastecimentos: quando, de quanto para quanto, litros e galões colocados."""
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    _, ev = _walk(ordered)
    out = []
    for a, b in ev[-last:]:
        liters = (b["fuel"] - a["fuel"]) / 100 * tank_l
        out.append({"quando": b["t"], "de_pct": a["fuel"], "para_pct": b["fuel"],
                    "litros": round(liters, 1), "galoes": round(liters / L_PER_GAL, 2)})
    return out


def weekly(rows: list[dict], tz: ZoneInfo, tank_l: float, price_gal: float, now: datetime, days: int = 7) -> dict:
    """Média móvel dos últimos dias completos (só conta dias que têm leitura)."""
    used = []
    for k in range(1, days + 1):
        d = day_usage(rows, now - timedelta(days=k), tz, tank_l, price_gal)
        if d["leituras"] or d["tem_base"]:
            used.append(d)
    if not used:
        return {"dias": 0, "litros_dia": None, "galoes_dia": None, "custo_dia_usd": None, "km_dia": None, "custo_semana_usd": None}
    n = len(used)
    liters = sum(d["litros"] for d in used) / n
    return {"dias": n, "litros_dia": round(liters, 2), "galoes_dia": round(liters / L_PER_GAL, 2),
            "custo_dia_usd": round(sum(d["custo_usd"] for d in used) / n, 2),
            "km_dia": round(sum(d["km"] for d in used) / n), "custo_semana_usd": round(sum(d["custo_usd"] for d in used) / n * 7, 2)}


def forecast(level_pct: float | None, liters_day: float | None, tank_l: float, reserve_pct: float = 15.0) -> dict | None:
    """Quando abastecer: dias até chegar na reserva (15%) gastando a média dos últimos 7 dias."""
    if level_pct is None:
        return None
    if level_pct <= reserve_pct:
        return {"dias": 0.0, "quando": "hoje", "texto": f"Abasteça hoje: o tanque está em {level_pct:.0f}%."}
    if not liters_day or liters_day < 0.3:
        return {"dias": None, "quando": None, "texto": ""}
    days = (level_pct - reserve_pct) / 100 * tank_l / liters_day
    if days < 1:
        quando, texto = "hoje", "Abasteça hoje: chega na reserva antes de amanhã."
    elif days < 2:
        quando, texto = "amanhã", "Abasteça amanhã: no ritmo da semana, chega na reserva em menos de 2 dias."
    else:
        quando, texto = f"em {int(days)} dias", f"Tanque dura uns {int(days)} dias no ritmo da semana."
    return {"dias": round(days, 1), "quando": quando, "texto": texto}


def summary(rows: list[dict], tz_name: str, tank_l: float, price_gal: float, now: datetime | None = None) -> dict:
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    week = weekly(rows, tz, tank_l, price_gal, now)
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    level = ordered[-1]["fuel"] if ordered else None
    return {
        "ontem": day_usage(rows, now - timedelta(days=1), tz, tank_l, price_gal),
        "hoje": day_usage(rows, now, tz, tank_l, price_gal),
        "media_7d": week,
        "abastecimentos": refuels(rows, tz, tank_l),
        "previsao": forecast(level, week["litros_dia"], tank_l),
        "tanque_l": tank_l, "preco_galao_usd": price_gal,
        "desde": rows[0]["t"] if rows else None,
    }
