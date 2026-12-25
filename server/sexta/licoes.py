"""Lições da Sexta-feira: o que o agente professor ensinou à IA local.

A memória (memoria.py) guarda fatos sobre as pessoas ("o Wender toma café sem açúcar"). As lições
guardam jeitos de responder ("quando perguntarem o placar de um jogo, use buscar_web e diga a fonte;
se não achar, diga que não achou"). Elas nascem de madrugada, quando o agente (agente.py) relê as
conversas do dia, acha onde ela errou e pede a um modelo professor uma regra curta e uma resposta melhor.

- Tudo fica no PC, em data/licoes.db (SQLite). O servidor lê; o agente escreve.
- Uma lição nasce "pendente". Com AGENTE_APROVAR=1 (padrão) ela só entra nas conversas depois que um
  dono responder "lições ok" no WhatsApp ou tocar em ✓ em Ajustes › AGENTE.
- Em cada pergunta entram no máximo 3 lições ativas parecidas com ela (palavras + significado).
- Lição repetida não duplica: reforça a que já existe.
- As lições aprovadas, com a pergunta e a resposta melhor, viram exemplos de treino em
  data/treino/exemplos.jsonl (formato de chat), para um ajuste fino (LoRA) no futuro.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
import unicodedata
from array import array
from pathlib import Path
from typing import Any, Awaitable, Callable

from .memoria import SENSIVEL

PENDENTE, ATIVA, RECUSADA = "pendente", "ativa", "recusada"
ESTADOS = (PENDENTE, ATIVA, RECUSADA)

Embedder = Callable[[list[str]], Awaitable[list[list[float]] | None]]

_STOP = set("que com para por uma uns umas dos das nos nas ele ela isso esse essa este esta voce qual quais quando "
            "onde como porque pra pro tem ter foi sao estou the and you what sexta feira assistente pergunta "
            "perguntar perguntarem responda responder resposta use usar sobre".split())


def plain(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


def words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", plain(t)) if w not in _STOP}


def jaccard(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def parse_lesson_reply(text: str) -> dict | None:
    """'lições ok' aprova todas; 'lições tira 2', 'lição não 1 e 3' recusa as citadas. None se não for isso."""
    t = plain(text).strip()
    m = re.match(r"^(?:licoes|licao|aulas?)\s*[:,]?\s*(.*)$", t)
    if not m:
        return None
    rest = m.group(1).strip(" .!")
    if re.fullmatch(r"(ok|okay|certo|tudo certo|sim|aprovo|aprovadas?|pode|blz|beleza|👍)?", rest):
        return {"acao": "aprovar"}
    m = re.match(r"^(?:tira|tirar|remove|apaga|nao|errad[ao]s?|recusa|recuso)\s+(?:a\s+|as\s+)?([\d ,e]+)$", rest)
    if m:
        nums = [int(n) for n in re.findall(r"\d+", m.group(1))]
        return {"acao": "recusar", "numeros": nums} if nums else None
    return None


class Lessons:
    def __init__(self, path: Path, embed: Embedder | None = None):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embed = embed
        self._lock = threading.RLock()
        # timeout alto: o agente (outro processo) pode estar gravando no mesmo instante
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS licoes (
                    id INTEGER PRIMARY KEY, criado REAL NOT NULL, atualizado REAL NOT NULL,
                    gatilho TEXT NOT NULL, licao TEXT NOT NULL, exemplo TEXT DEFAULT '',
                    motivo TEXT DEFAULT '', pergunta TEXT DEFAULT '', resposta_antiga TEXT DEFAULT '',
                    estado TEXT NOT NULL DEFAULT 'pendente', usos INTEGER DEFAULT 0, reforcos INTEGER DEFAULT 0,
                    revisado INTEGER DEFAULT 0, emb BLOB);
                CREATE INDEX IF NOT EXISTS lic_estado ON licoes(estado);
                CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT);
            """)
            self.db.commit()

    # ------------------------------------------------------------------ básico
    @staticmethod
    def _row(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d.pop("emb", None)
        return d

    def get(self, lid: int) -> dict | None:
        with self._lock:
            r = self.db.execute("SELECT * FROM licoes WHERE id=?", (lid,)).fetchone()
        return self._row(r) if r else None

    def list(self, estado: str | None = None, limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM licoes", []
        if estado:
            sql += " WHERE estado=?"; args.append(estado)
        sql += " ORDER BY CASE estado WHEN 'pendente' THEN 0 WHEN 'ativa' THEN 1 ELSE 2 END, atualizado DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [self._row(r) for r in self.db.execute(sql, args).fetchall()]

    def set_state(self, lid: int, estado: str) -> bool:
        if estado not in ESTADOS:
            raise ValueError("estado desconhecido")
        with self._lock:
            n = self.db.execute("UPDATE licoes SET estado=?, revisado=1, atualizado=? WHERE id=?",
                                (estado, time.time(), lid)).rowcount
            self.db.commit()
        return n > 0

    def edit(self, lid: int, licao: str) -> dict | None:
        licao = re.sub(r"\s+", " ", licao or "").strip()[:400]
        if not licao or SENSIVEL.search(licao):
            raise ValueError("texto vazio ou com dado sensível")
        with self._lock:
            self.db.execute("UPDATE licoes SET licao=?, atualizado=? WHERE id=?", (licao, time.time(), lid))
            self.db.commit()
        return self.get(lid)

    def delete(self, lid: int) -> bool:
        with self._lock:
            n = self.db.execute("DELETE FROM licoes WHERE id=?", (lid,)).rowcount
            self.db.commit()
        return n > 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            rows = self.db.execute("SELECT estado, COUNT(*) n FROM licoes GROUP BY estado").fetchall()
        out = {e: 0 for e in ESTADOS}
        out.update({r["estado"]: r["n"] for r in rows})
        return out

    def meta(self, chave: str, valor: Any = ...) -> Any:
        """Lê (sem valor) ou grava um valor JSON pequeno (ex.: a revisão em andamento no WhatsApp)."""
        with self._lock:
            if valor is ...:
                r = self.db.execute("SELECT valor FROM meta WHERE chave=?", (chave,)).fetchone()
                try:
                    return json.loads(r["valor"]) if r else None
                except ValueError:
                    return None
            if valor is None:
                self.db.execute("DELETE FROM meta WHERE chave=?", (chave,))
            else:
                self.db.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)",
                                (chave, json.dumps(valor, ensure_ascii=False)))
            self.db.commit()
        return valor

    # ------------------------------------------------------------------ guardar (agente)
    async def add(self, gatilho: str, licao: str, exemplo: str = "", motivo: str = "", pergunta: str = "",
                  resposta_antiga: str = "", ativa: bool = False) -> dict:
        """Guarda uma lição nova ou reforça uma igual. Devolve {acao: nova|reforcou|recusada, id}."""
        gatilho = re.sub(r"\s+", " ", gatilho or "").strip()[:200]
        licao = re.sub(r"\s+", " ", licao or "").strip()[:400]
        if len(licao) < 12 or not gatilho:
            return {"acao": "recusada", "motivo": "curta demais"}
        if SENSIVEL.search(licao) or SENSIVEL.search(exemplo or ""):
            return {"acao": "recusada", "motivo": "tem dado sensível"}
        emb = None
        if self.embed:
            v = await self.embed([f"{gatilho}. {licao}"])
            emb = v[0] if v else None
        # parecida com uma que já existe (não recusada)? reforça
        best, best_s = None, 0.0
        with self._lock:
            rows = self.db.execute("SELECT * FROM licoes WHERE estado != 'recusada'").fetchall()
        for r in rows:
            s = max(jaccard(licao, r["licao"]), 0.8 * jaccard(gatilho + " " + licao, r["gatilho"] + " " + r["licao"]))
            if emb and r["emb"]:
                vec = array("f"); vec.frombytes(r["emb"])
                s = max(s, _cos(vec, emb) - 0.08)
            if s > best_s:
                best, best_s = r, s
        if best is not None and best_s >= 0.6:
            with self._lock:
                self.db.execute("UPDATE licoes SET reforcos=reforcos+1, atualizado=? WHERE id=?", (time.time(), best["id"]))
                self.db.commit()
            return {"acao": "reforcou", "id": best["id"]}
        now = time.time()
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO licoes (criado, atualizado, gatilho, licao, exemplo, motivo, pergunta, resposta_antiga, estado, emb) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (now, now, gatilho, licao, (exemplo or "")[:800], (motivo or "")[:200], (pergunta or "")[:500],
                 (resposta_antiga or "")[:800], ATIVA if ativa else PENDENTE,
                 array("f", emb).tobytes() if emb else None))
            self.db.commit()
        return {"acao": "nova", "id": cur.lastrowid}

    def pending_review(self) -> list[dict]:
        with self._lock:
            return [self._row(r) for r in self.db.execute(
                "SELECT * FROM licoes WHERE estado='pendente' AND revisado=0 ORDER BY id").fetchall()]

    # ------------------------------------------------------------------ usar (servidor)
    async def relevant(self, query: str, k: int = 3) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM licoes WHERE estado='ativa'").fetchall()
        if not rows or not (query or "").strip():
            return []
        qv = None
        if self.embed and any(r["emb"] for r in rows):
            v = await self.embed([query])
            qv = v[0] if v else None
        scored = []
        for r in rows:
            s_kw = max(jaccard(query, r["gatilho"]), 0.7 * jaccard(query, r["licao"]))
            s_kw = max(s_kw, 0.9 * len(words(query) & words(r["gatilho"])) / (len(words(r["gatilho"])) or 1))
            s_sem = 0.0
            if qv is not None and r["emb"]:
                vec = array("f"); vec.frombytes(r["emb"])
                s_sem = _cos(vec, qv)
            s = max(s_kw, s_sem - 0.1) if qv is not None else s_kw
            if s >= 0.4:
                scored.append((s, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = [{**self._row(r), "score": round(s, 3)} for s, r in scored[:k]]
        if out:
            with self._lock:
                for m in out:
                    self.db.execute("UPDATE licoes SET usos=usos+1 WHERE id=?", (m["id"],))
                self.db.commit()
        return out

    async def context(self, query: str) -> str:
        hits = await self.relevant(query)
        if not hits:
            return ""
        return ("Lições que você aprendeu com erros passados (siga quando a pergunta for parecida):\n"
                + "\n".join(f"- {h['licao']}" for h in hits))

    # ------------------------------------------------------------------ treino futuro
    def export_training(self, out: Path, system: str) -> int:
        """Exemplos (pergunta → resposta melhor) das lições ativas, em JSONL de chat. Devolve quantos."""
        n = 0
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for r in self.list(ATIVA, limit=5000):
                if r["pergunta"] and r["exemplo"]:
                    f.write(json.dumps({"messages": [{"role": "system", "content": system},
                                                     {"role": "user", "content": r["pergunta"]},
                                                     {"role": "assistant", "content": r["exemplo"]}]},
                                       ensure_ascii=False) + "\n")
                    n += 1
        tmp.replace(out)
        return n
