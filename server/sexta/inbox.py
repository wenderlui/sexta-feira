"""Recados do celular para o painel.

Qualquer coisa que chegue por POST /api/inbox (o bot do WhatsApp, um Atalho do iPhone, um
script) aparece na hora no iPad. Guardado no PC em data/recados.jsonl (+ fotos em data/recados/).
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .store import DATA_DIR

ID_RE = re.compile(r"^[0-9a-f]{16}$")


def _ts(iso) -> float | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


class Inbox:
    def __init__(self, folder: Path | None = None, keep: int = 100):
        self.dir = folder or DATA_DIR / "recados"
        self.log = self.dir.parent / f"{self.dir.name}.jsonl"
        self.keep = keep
        self._lock = threading.Lock()
        self.items: list[dict] = self._load()
        self._listeners: set[asyncio.Queue] = set()

    def _load(self) -> list[dict]:
        try:
            lines = self.log.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines[-self.keep:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def _rewrite(self) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.log.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in self.items), encoding="utf-8")
        tmp.replace(self.log)

    # ---- eventos ao vivo (Server-Sent Events) ----
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._listeners.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)

    def publish(self, kind: str, data: dict) -> None:
        for q in list(self._listeners):
            try:
                q.put_nowait({"type": kind, "data": data})
            except asyncio.QueueFull:
                pass

    # ---- recados ----
    def add(self, text: str, sender: str = "", link: str = "", jpeg: bytes | None = None,
            kind: str = "nota", pin: bool = False, clima: dict | None = None) -> dict:
        item = {
            "id": secrets.token_hex(8), "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ts": time.time(), "texto": text.strip()[:2000], "de": sender.strip()[:60],
            "link": link.strip()[:500], "tipo": kind, "fixado": bool(pin), "visto": False, "foto": False,
        }
        if clima:
            item["clima"] = clima
        changed: list[dict] = []
        with self._lock:
            if jpeg:
                self.dir.mkdir(parents=True, exist_ok=True)
                (self.dir / f"{item['id']}.jpg").write_bytes(jpeg)
                item["foto"] = True
            if clima and clima.get("id"):
                # aviso novo do mesmo evento (ex.: "vai parar"): o anterior já não precisa ficar na tela
                for old in self.items:
                    if (old.get("clima") or {}).get("id") == clima["id"] and not old.get("visto"):
                        old["visto"] = True
                        changed.append(old)
            self.items.append(item)
            dropped = self.items[:-self.keep]
            self.items = self.items[-self.keep:]
            for old in dropped:
                (self.dir / f"{old['id']}.jpg").unlink(missing_ok=True)
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            if changed:
                self._rewrite()
        for old in changed:
            self.publish("recado_mudou", old)
        self.publish("recado", item)
        return item

    def update(self, item_id: str, **changes) -> dict | None:
        with self._lock:
            for i in self.items:
                if i["id"] == item_id:
                    i.update({k: v for k, v in changes.items() if k in ("visto", "fixado")})
                    self._rewrite()
                    self.publish("recado_mudou", i)
                    return i
        return None

    def remove(self, item_id: str) -> bool:
        with self._lock:
            before = len(self.items)
            self.items = [i for i in self.items if i["id"] != item_id]
            if len(self.items) == before:
                return False
            self._rewrite()
            if ID_RE.match(item_id):
                (self.dir / f"{item_id}.jpg").unlink(missing_ok=True)
        self.publish("recado_apagado", {"id": item_id})
        return True

    def weather_alerts(self, now: float | None = None) -> list[dict]:
        """Alertas de clima que ainda valem (o último aviso de cada evento), do mais próximo ao mais longe."""
        now = time.time() if now is None else now
        last: dict[str, dict] = {}
        for i in self.items:
            c = i.get("clima")
            if isinstance(c, dict) and c.get("id"):
                last[c["id"]] = i
        out = []
        for i in last.values():
            c = i["clima"]
            if c.get("fase") == "cancelado":
                continue
            end = _ts(c.get("fim")) or ((_ts(c.get("inicio")) or i["ts"]) + 6 * 3600)
            if end > now:
                out.append({**c, "texto": i["texto"], "recado": i["id"], "quando": i["quando"]})
        return sorted(out, key=lambda c: _ts(c.get("inicio")) or 0)

    def photo(self, item_id: str) -> Path | None:
        if not ID_RE.match(item_id):
            return None
        p = self.dir / f"{item_id}.jpg"
        return p if p.exists() else None
