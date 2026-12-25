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


GAP_PCT = 3.0       # recibo mostra que entrou mais do que o nível subiu: a diferença foi gasta sem o carro avisar


class RefuelLog:
    """Abastecimentos informados por recibo, foto da bomba ou mensagem: {t, gal, total, preco, estimado, em}."""

    def __init__(self, path: Path | None = None):
        self.path = path or DATA_DIR / "abastecimentos.json"
        self._lock = threading.Lock()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = [r for r in data if isinstance(r, dict) and {"t", "gal", "total", "preco"} <= set(r)]
        except (OSError, ValueError, TypeError):
            self.rows = []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.rows, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, row: dict, now: datetime) -> bool:
        """Guarda. O mesmo abastecimento mandado de novo em até 3 h (foto e depois a correção) troca o anterior."""
        with self._lock:
            trocou = False
            if self.rows:
                u = self.rows[-1]
                perto = abs(datetime.fromisoformat(u["t"]) - datetime.fromisoformat(row["t"])) < timedelta(hours=6)
                if perto and now - datetime.fromisoformat(u["em"]) < timedelta(hours=3):
                    self.rows.pop()
                    trocou = True
            self.rows.append({**row, "em": now.isoformat(timespec="seconds")})
            self._save()
        return trocou

    def pop(self) -> dict | None:
        with self._lock:
            r = self.rows.pop() if self.rows else None
            if r:
                self._save()
        return r


def price_at(recibos, end: datetime, default: float) -> float:
    """Preço do galão num dia: o do último recibo até ali; sem recibo, o preço médio do .env."""
    antes = [r for r in recibos if not r.get("estimado") and datetime.fromisoformat(r["t"]) < end]
    return max(antes, key=lambda r: datetime.fromisoformat(r["t"]))["preco"] if antes else default


def _walk(seq: list[dict], recibos=(), tank_l: float = 0):
    """Junta as leituras do carro com os recibos. Devolve (quedas, abastecimentos [(antes, depois, recibo ou None)])."""
    drops, events = _pass(seq, {}, [])
    if not recibos or not tank_l or not seq:
        return drops, events
    w = lambda r: datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
    pct = lambda r: r["gal"] * L_PER_GAL / tank_l * 100
    casados, soltos, usados = {}, [], set()
    for r in recibos:
        t = w(r)
        # a leitura do carro pode chegar antes ou depois da mensagem com o recibo
        perto = [(abs((w(b) - t).total_seconds()), id(b)) for a, b, _ in events
                 if id(b) not in usados and w(a) - timedelta(hours=1) <= t <= w(b) + timedelta(hours=12)]
        if perto:
            i = min(perto)[1]
            usados.add(i)
            casados[i] = (r, pct(r))
        else:
            soltos.append((t, r, pct(r)))
    return _pass(seq, casados, sorted(soltos, key=lambda x: x[0]))


def _pass(seq: list[dict], casados: dict, soltos: list):
    """Percorre as leituras com zona morta: devolve (quedas [(linha, pct)], abastecimentos).

    A conta é "valor anterior menos o atual". Ao abastecer, fecha o gasto até a última leitura antes da
    bomba e recomeça do nível novo, então encher o tanque no meio do dia não esconde o que já foi gasto.
    """
    if not seq:
        return [], []
    level = seq[0]["fuel"]
    drops, refuels = [], []
    prev = seq[0]
    w = lambda r: datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
    for r in seq[1:]:
        f = r["fuel"]
        for t, rec, p in soltos:  # recibo que o sensor não mostrou como subida (pouco combustível)
            if w(prev) < t <= w(r):
                level = min(100.0, level + p)
                refuels.append((prev, r, rec))
        if f - level >= REFUEL_PCT or f - prev["fuel"] >= REFUEL_PCT:
            if level > prev["fuel"]:  # o restinho que ainda estava na zona morta
                drops.append((prev, level - prev["fuel"]))
            rec, p = casados.get(id(r), (None, 0))
            # Tanque cheio não serve: o ponteiro para em 100% e a conta sairia errada.
            if rec and f < 97 and prev["fuel"] + p - f >= GAP_PCT:
                drops.append((r, prev["fuel"] + p - f))
            refuels.append((prev, r, rec))
            level = f
        elif level - f > DEADBAND_PCT:
            drops.append((r, level - f))
            level = f
        prev = r
    return drops, refuels


def day_usage(rows: list[dict], day: datetime, tz: ZoneInfo, tank_l: float, price_gal: float, recibos=()) -> dict[str, Any]:
    """Consumo num dia (00:00–24:00 local): soma das quedas do tanque e km rodados.

    Percorre o histórico todo e conta só as quedas do dia: assim o nível não recomeça à meia-noite
    (uma oscilação do sensor na virada não vira gasto, e nada se perde entre um dia e outro).
    """
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    end = start + timedelta(days=1)
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    before = [r for r in ordered if _when(r, tz) < start]
    inside = [r for r in ordered if start <= _when(r, tz) < end]
    seq = before[-1:] + inside
    price_gal = price_at(recibos, end, price_gal)
    drops, fills = _walk(ordered, recibos, tank_l)
    drop = sum(pct for r, pct in drops if start <= _when(r, tz) < end)
    fills = [_fill(*x, tank_l, price_gal) for x in fills]
    fills = [x for x in fills if start <= datetime.fromisoformat(x["quando"].replace("Z", "+00:00")) < end]
    kms = [r["km"] for r in seq if r.get("km") is not None]
    km = max(0.0, kms[-1] - kms[0]) if len(kms) >= 2 else 0.0
    liters = drop / 100 * tank_l
    gal = liters / L_PER_GAL
    return {
        "dia": start.date().isoformat(), "leituras": len(inside), "tem_base": bool(before),
        "pct": round(drop, 1), "litros": round(liters, 1), "galoes": round(gal, 2),
        "custo_usd": round(gal * price_gal, 2), "km": round(km),
        "inicio_pct": seq[0]["fuel"] if seq else None, "fim_pct": seq[-1]["fuel"] if seq else None,
        "abasteceu_galoes": round(sum(x["galoes"] for x in fills), 2),
        "abasteceu_usd": round(sum(x["usd"] for x in fills), 2), "preco_galao_usd": price_gal,
        "km_por_litro": round(km / liters, 1) if liters >= 0.5 and km else None,
        "mpg": round((km / 1.609) / gal, 1) if gal >= 0.15 and km else None,
    }


def _fill(a: dict, b: dict, rec: dict | None, tank_l: float, price: float) -> dict:
    """Um abastecimento: com recibo, os valores de verdade; sem, a estimativa pela subida do nível."""
    gal = rec["gal"] if rec else (b["fuel"] - a["fuel"]) / 100 * tank_l / L_PER_GAL
    return {"quando": rec["t"] if rec else b["t"], "de_pct": a["fuel"], "para_pct": b["fuel"],
            "litros": round(gal * L_PER_GAL, 1), "galoes": round(gal, 2),
            "usd": round(rec["total"] if rec else gal * price, 2), "recibo": bool(rec)}


def refuels(rows: list[dict], tz: ZoneInfo, tank_l: float, last: int = 5, price_gal: float = 0, recibos=()) -> list[dict]:
    """Últimos abastecimentos: quando, de quanto para quanto, litros, galões e dólares."""
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    _, ev = _walk(ordered, recibos, tank_l)
    return [_fill(a, b, rec, tank_l, price_at(recibos, _when(b, tz), price_gal)) for a, b, rec in ev[-last:]]


def week_summary(rows: list[dict], tz_name: str, tank_l: float, price_gal: float, recibos=(), now: datetime | None = None) -> dict:
    """Os 7 dias completos até ontem, com o total e a comparação com os 7 anteriores (se houver dados de todos)."""
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    dias = [day_usage(rows, noon - timedelta(days=k), tz, tank_l, price_gal, recibos) for k in range(14, 0, -1)]
    antes, dias = dias[:7], dias[7:]
    soma = lambda ds, k: round(sum(d[k] for d in ds), 2)
    com = [d for d in dias if d["leituras"]]
    return {"de": dias[0]["dia"], "ate": dias[-1]["dia"], "dias": dias, "dias_com_leitura": len(com),
            "galoes": soma(dias, "galoes"), "custo_usd": soma(dias, "custo_usd"),
            "abasteceu_galoes": soma(dias, "abasteceu_galoes"), "abasteceu_usd": soma(dias, "abasteceu_usd"),
            "maior": max(com, key=lambda d: d["custo_usd"]) if com else None,
            "anterior_usd": soma(antes, "custo_usd") if all(d["leituras"] for d in antes) else None}


def weekly(rows: list[dict], tz: ZoneInfo, tank_l: float, price_gal: float, now: datetime, days: int = 7,
           recibos=()) -> dict:
    """Média móvel dos últimos dias completos (só conta dias que têm leitura)."""
    used = []
    for k in range(1, days + 1):
        d = day_usage(rows, now - timedelta(days=k), tz, tank_l, price_gal, recibos)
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


def summary(rows: list[dict], tz_name: str, tank_l: float, price_gal: float, now: datetime | None = None,
            recibos=()) -> dict:
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    week = weekly(rows, tz, tank_l, price_gal, now, recibos=recibos)
    ordered = clean(sorted(rows, key=lambda r: _when(r, tz)))
    level = ordered[-1]["fuel"] if ordered else None
    return {
        "ontem": day_usage(rows, now - timedelta(days=1), tz, tank_l, price_gal, recibos),
        "hoje": day_usage(rows, now, tz, tank_l, price_gal, recibos),
        "media_7d": week,
        "abastecimentos": refuels(rows, tz, tank_l, price_gal=price_gal, recibos=recibos),
        "previsao": forecast(level, week["litros_dia"], tank_l),
        "tanque_l": tank_l, "preco_galao_usd": price_at(recibos, now, price_gal),
        "desde": rows[0]["t"] if rows else None,
    }
