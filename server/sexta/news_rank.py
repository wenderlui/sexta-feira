"""Notícias sem repetição e na ordem do que interessa ao Wender.

1) Agrupa a mesma notícia contada por veículos diferentes: compara as palavras das manchetes
   (sem acento, sem palavras vazias). Fica a mais completa (com foto, mais nova) e as outras viram
   "também em: G1, EPTV".
2) Aprende com o que ele toca: cada toque soma peso às palavras e ao veículo da manchete; o peso
   cai pela metade a cada 14 dias, para o gosto acompanhar o tempo. Guardado em data/interesses.json.
3) Ordem = novidade (perde metade do valor a cada 12 h) + interesse.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from .store import DATA_DIR

STOP = set("""
a o os as um uma uns umas de do da dos das em no na nos nas por pelo pela para pra com sem que se e ou mas
ao aos à às é foi ser são está estão ter tem após sobre contra entre até mais menos muito já não sim seu sua
the a an of in on at to for from by with and or but is are was were be been has have had will after over
into as its it this that new says said say says how why what who when where than up out about he she they
nesta neste esta este essa esse hoje ontem amanha segunda terca quarta quinta sexta sabado domingo feira
today yesterday monday tuesday wednesday thursday friday saturday sunday
""".split())
HALF_LIFE_DAYS = 14
FRESH_HALF_LIFE_H = 12


def _plain(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


def words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _plain(title)) if len(w) > 2 and w not in STOP}


def same_story(a: set[str], b: set[str]) -> bool:
    if not a or not b:
        return False
    inter = len(a & b)
    return inter >= 3 and (inter / len(a | b) >= 0.35 or inter / min(len(a), len(b)) >= 0.6)


def dedupe(items: list[dict]) -> list[dict]:
    """Junta manchetes da mesma notícia. A que fica guarda as outras fontes em "tambem"."""
    groups: list[tuple[set[str], list[dict]]] = []
    # palavras que aparecem em quase todas (o nome da cidade) não servem para dizer que é a mesma notícia
    bags = [words(it.get("original") or it.get("titulo", "")) for it in items]
    df: dict[str, int] = {}
    for b in bags:
        for w in b:
            df[w] = df.get(w, 0) + 1
    common = {w for w, n in df.items() if n > max(2, 0.4 * len(items))}
    for it, bag in zip(items, bags):
        w = bag - common
        for gw, g in groups:
            if same_story(w, gw):
                g.append(it)
                gw |= w
                break
        else:
            groups.append((set(w), [it]))
    out = []
    for _, g in groups:
        best = max(g, key=lambda i: (bool(i.get("imagem")), i.get("data") or ""))
        others = [i.get("fonte") for i in g if i is not best and i.get("fonte") and i.get("fonte") != best.get("fonte")]
        out.append({**best, "tambem": list(dict.fromkeys(others))} if others else dict(best))
    return out


class Interests:
    def __init__(self, path: Path | None = None):
        self.path = path or DATA_DIR / "interesses.json"
        self._lock = threading.Lock()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.words: dict[str, list[float]] = d.get("palavras", {})   # palavra → [peso, quando]
        self.sources: dict[str, list[float]] = d.get("fontes", {})
        self.clicks = int(d.get("toques", 0))

    @staticmethod
    def _decayed(entry: list[float], now: float) -> float:
        w, t = entry
        return w * 0.5 ** ((now - t) / (HALF_LIFE_DAYS * 86400))

    def click(self, title: str, source: str = "", now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            for w in words(title):
                self.words[w] = [self._decayed(self.words.get(w, [0, now]), now) + 1, now]
            if source:
                s = _plain(source)
                self.sources[s] = [self._decayed(self.sources.get(s, [0, now]), now) + 1, now]
            self.clicks += 1
            if len(self.words) > 3000:  # esquece as mais fracas
                keep = sorted(self.words.items(), key=lambda kv: self._decayed(kv[1], now), reverse=True)[:2000]
                self.words = dict(keep)
            self._save()

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"palavras": self.words, "fontes": self.sources, "toques": self.clicks}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def score(self, item: dict, now: float | None = None) -> float:
        now = time.time() if now is None else now
        ws = words(item.get("original") or item.get("titulo", "")) | words(item.get("titulo", ""))
        s = sum(math.log1p(self._decayed(self.words[w], now)) for w in ws if w in self.words)
        src = _plain(item.get("fonte") or "")
        if src in self.sources:
            s += 0.5 * math.log1p(self._decayed(self.sources[src], now))
        return s


def freshness(item: dict, now: float | None = None) -> float:
    now = time.time() if now is None else now
    try:
        t = datetime.fromisoformat(str(item.get("data")).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0
    return 0.5 ** (max(0.0, now - t) / 3600 / FRESH_HALF_LIFE_H)


def rank(items: list[dict], interests: Interests, now: float | None = None, limit: int = 8) -> list[dict]:
    """Mais nova e mais do seu gosto primeiro. Sem toques ainda, é só a ordem de novidade."""
    scored = [(2.0 * freshness(i, now) + 0.6 * interests.score(i, now), i) for i in dedupe(items)]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [i for _, i in scored[:limit]]
