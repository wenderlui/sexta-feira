"""Memória de longo prazo da Sexta-feira: o que ela sabe sobre o Wender, a Rafaela e a casa.

Tudo fica no PC, em data/memoria.db (SQLite). Nada vai para a nuvem.

Como funciona
- Cada lembrança é uma frase curta em terceira pessoa ("O Wender toma café sem açúcar"), com
  tipo (fato, preferencia, pessoa, rotina, objetivo, evento), de quem é (pessoa) e de onde veio.
- Busca híbrida: palavras (SQLite FTS5, BM25) + significado (embeddings do Ollama, ex.
  qwen3-embedding:0.6b). Sem o modelo de embeddings, funciona só por palavras.
- Aprende sozinha: depois de cada conversa, a IA local separa só o que é duradouro e pessoal
  (filtro rígido: nada de clima, preço, senha, cartão, CPF). Antes de guardar, compara com o que
  já sabe: igual reforça, mudou substitui (a antiga fica desligada, não apagada), nova entra.
- Usa só quando ajuda: em cada pergunta entram as lembranças mais parecidas + um "perfil" curto
  com as mais confirmadas e usadas.
- Revisão: o que aprendeu no dia vai para o WhatsApp à noite; "esquece 2" desliga, "ok" confirma.
- Privacidade: a lembrança de uma pessoa só aparece para ela; as de tipo "casa" aparecem para todos.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import sqlite3
import threading
import time
import unicodedata
from array import array
from pathlib import Path
from typing import Any, Awaitable, Callable

from .store import DATA_DIR

log = logging.getLogger("sexta")

TIPOS = ("fato", "preferencia", "pessoa", "rotina", "objetivo", "evento", "casa", "regra")
REGRA = "regra"  # correções: como a pessoa quer que a Sexta responda; entram em toda conversa dela
APRENDE = tuple(t for t in TIPOS if t != REGRA)  # regra só nasce de pedido, nunca do aprendizado automático
CASA = "casa"  # lembranças da casa: valem para todo mundo

# nunca guardar: números de cartão, CPF, senhas, códigos
SENSIVEL = re.compile(
    r"(senha|password|pin\b|cvv|c[oó]digo de seguran|token|chave (?:api|privada|secreta)|seed|frase de recupera|"
    r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|\b(?:\d[ -]?){13,19}\b|0x[0-9a-f]{40,})", re.IGNORECASE)
# coisas que mudam toda hora: não são memória
PASSAGEIRO = re.compile(r"\b(clima|temperatura|previs[aã]o|cota[cç][aã]o|pre[cç]o (?:do|da|de) (?:bitcoin|btc|eth|d[oó]lar)|"
                        r"agora (?:est[aá]|t[aá]) (?:chovendo|nevando))\b", re.IGNORECASE)

Embedder = Callable[[list[str]], Awaitable[list[list[float]] | None]]
Chat = Callable[[list[dict], dict | None], Awaitable[str]]


def _plain(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


def _fts_query(text: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]{3,}", _plain(text)) if w not in _STOP]
    return " OR ".join(f'"{w}"' for w in words[:16])


_STOP = set("que com para por uma uns umas dos das nos nas ele ela eles elas meu minha seu sua isso esse essa este "
            "esta voce vc qual quais quando onde como porque pra pro tem ter foi sao esta estou the and you what".split())


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _pack(v: list[float] | None) -> bytes | None:
    return array("f", v).tobytes() if v else None


def _unpack(b: bytes | None) -> array | None:
    if not b:
        return None
    a = array("f")
    a.frombytes(b)
    return a


def ollama_embedder(client, url: str, model: str) -> Embedder:
    """Embeddings pelo Ollama (/api/embed). Se o modelo não existir ou o Ollama cair, devolve None."""
    state = {"off_until": 0.0}

    async def embed(texts: list[str]) -> list[list[float]] | None:
        if not texts or time.time() < state["off_until"]:
            return None
        try:
            r = await client.post(f"{url}/api/embed", json={"model": model, "input": texts, "keep_alive": "30m"}, timeout=60)
            r.raise_for_status()
            out = r.json().get("embeddings")
            if not out or len(out) != len(texts):
                return None
            return out
        except Exception as exc:  # modelo não baixado, Ollama fechado: tenta de novo em 5 min
            state["off_until"] = time.time() + 300
            log.info("Embeddings indisponíveis (%s): memória busca só por palavras", exc.__class__.__name__)
            return None
    return embed


class Memory:
    def __init__(self, path: Path | None = None, embed: Embedder | None = None, chat: Chat | None = None):
        self.path = path or DATA_DIR / "memoria.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embed = embed
        self.chat = chat
        self._lock = threading.RLock()
        self._learn_lock = asyncio.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._setup()
        self._vecs: dict[int, array] | None = None  # cache dos vetores das lembranças ativas

    # ------------------------------------------------------------------ banco
    def _setup(self) -> None:
        with self._lock:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS memorias (
                    id INTEGER PRIMARY KEY, pessoa TEXT NOT NULL, tipo TEXT NOT NULL, texto TEXT NOT NULL,
                    criado REAL NOT NULL, atualizado REAL NOT NULL, fonte TEXT DEFAULT '', ativo INTEGER DEFAULT 1,
                    confirmado INTEGER DEFAULT 0, usos INTEGER DEFAULT 0, ultimo_uso REAL, substitui INTEGER,
                    revisado INTEGER DEFAULT 0, emb BLOB, emb_modelo TEXT);
                CREATE INDEX IF NOT EXISTS mem_ativo ON memorias(ativo, pessoa);
                CREATE TABLE IF NOT EXISTS conversas (
                    id INTEGER PRIMARY KEY, pessoa TEXT, canal TEXT, quando REAL, papel TEXT, texto TEXT);
                CREATE INDEX IF NOT EXISTS conv_quando ON conversas(quando);
            """)
            cols = {r[1] for r in self.db.execute("PRAGMA table_info(conversas)").fetchall()}
            # tempo da resposta e ferramentas usadas: o agente vigia usa para achar respostas lentas ou erradas
            if "ms" not in cols:
                self.db.execute("ALTER TABLE conversas ADD COLUMN ms INTEGER")
            if "ferramentas" not in cols:
                self.db.execute("ALTER TABLE conversas ADD COLUMN ferramentas TEXT")
            try:
                self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts USING fts5(texto, content='', tokenize='unicode61 remove_diacritics 2')")
                self.fts = True
            except sqlite3.OperationalError:  # SQLite sem FTS5: busca por LIKE
                self.fts = False
            self.db.commit()

    def _row(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d.pop("emb", None)
        d["ativo"], d["confirmado"] = bool(d["ativo"]), bool(d["confirmado"])
        return d

    def get(self, mid: int) -> dict | None:
        with self._lock:
            r = self.db.execute("SELECT * FROM memorias WHERE id=?", (mid,)).fetchone()
        return self._row(r) if r else None

    def list(self, pessoa: str | None = None, ativo: bool | None = True, q: str = "", limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM memorias WHERE 1=1", []
        if ativo is not None:
            sql += " AND ativo=?"; args.append(int(ativo))
        if pessoa:
            sql += " AND pessoa IN (?, ?)"; args += [pessoa, CASA]
        if q:
            sql += " AND texto LIKE ?"; args.append(f"%{q}%")
        sql += " ORDER BY atualizado DESC LIMIT ?"; args.append(limit)
        with self._lock:
            return [self._row(r) for r in self.db.execute(sql, args).fetchall()]

    def _insert(self, pessoa: str, tipo: str, texto: str, fonte: str, confirmado: bool, emb, emb_model: str,
                substitui: int | None = None) -> int:
        now = time.time()
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO memorias (pessoa, tipo, texto, criado, atualizado, fonte, confirmado, substitui, emb, emb_modelo) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (pessoa, tipo, texto, now, now, fonte, int(confirmado), substitui, _pack(emb), emb_model if emb else None))
            mid = cur.lastrowid
            if self.fts:
                self.db.execute("INSERT INTO mem_fts(rowid, texto) VALUES (?, ?)", (mid, _plain(texto)))
            self.db.commit()
        if self._vecs is not None and emb:
            self._vecs[mid] = array("f", emb)
        return mid

    def set_active(self, mid: int, on: bool) -> bool:
        with self._lock:
            n = self.db.execute("UPDATE memorias SET ativo=?, atualizado=? WHERE id=?", (int(on), time.time(), mid)).rowcount
            self.db.commit()
        self._vecs = None
        return n > 0

    def confirm(self, ids: list[int]) -> int:
        with self._lock:
            n = sum(self.db.execute("UPDATE memorias SET confirmado=1, revisado=1 WHERE id=?", (i,)).rowcount for i in ids)
            self.db.commit()
        return n

    def mark_reviewed(self, ids: list[int]) -> None:
        with self._lock:
            for i in ids:
                self.db.execute("UPDATE memorias SET revisado=1 WHERE id=?", (i,))
            self.db.commit()

    async def edit(self, mid: int, texto: str | None = None, tipo: str | None = None, pessoa: str | None = None) -> dict | None:
        old = self.get(mid)
        if not old:
            return None
        texto = (texto or old["texto"]).strip()[:400]
        emb = None
        if texto != old["texto"] and self.embed:
            v = await self.embed([texto])
            emb = v[0] if v else None
        with self._lock:
            self.db.execute("UPDATE memorias SET texto=?, tipo=?, pessoa=?, atualizado=?, confirmado=1" +
                            (", emb=?" if emb else "") + " WHERE id=?",
                            (texto, tipo if tipo in TIPOS else old["tipo"], pessoa or old["pessoa"], time.time(),
                             *((_pack(emb),) if emb else ()), mid))
            if self.fts and texto != old["texto"]:
                self.db.execute("INSERT INTO mem_fts(mem_fts, rowid, texto) VALUES ('delete', ?, ?)", (mid, _plain(old["texto"])))
                self.db.execute("INSERT INTO mem_fts(rowid, texto) VALUES (?, ?)", (mid, _plain(texto)))
            self.db.commit()
        self._vecs = None
        return self.get(mid)

    def delete(self, mid: int) -> bool:
        old = self.get(mid)
        if not old:
            return False
        with self._lock:
            self.db.execute("DELETE FROM memorias WHERE id=?", (mid,))
            if self.fts:
                self.db.execute("INSERT INTO mem_fts(mem_fts, rowid, texto) VALUES ('delete', ?, ?)", (mid, _plain(old["texto"])))
            self.db.commit()
        self._vecs = None
        return True

    # ------------------------------------------------------------------ busca
    def _vectors(self) -> dict[int, array]:
        if self._vecs is None:
            with self._lock:
                rows = self.db.execute("SELECT id, emb FROM memorias WHERE ativo=1 AND emb IS NOT NULL").fetchall()
            self._vecs = {r["id"]: _unpack(r["emb"]) for r in rows}
        return self._vecs

    def _keyword(self, query: str, limit: int = 30) -> dict[int, float]:
        q = _fts_query(query)
        if not q:
            return {}
        with self._lock:
            if self.fts:
                try:
                    rows = self.db.execute("SELECT rowid, bm25(mem_fts) AS s FROM mem_fts WHERE mem_fts MATCH ? ORDER BY s LIMIT ?",
                                           (q, limit)).fetchall()
                except sqlite3.OperationalError:
                    rows = []
                if not rows:
                    return {}
                # bm25 do SQLite: mais negativo = melhor. Normaliza para 0..1
                best = min(r["s"] for r in rows)
                return {r["rowid"]: (r["s"] / best if best else 0.0) for r in rows}
            words = [w.strip('"') for w in q.split(" OR ")]
            out: dict[int, float] = {}
            for r in self.db.execute("SELECT id, texto FROM memorias WHERE ativo=1").fetchall():
                t = _plain(r["texto"])
                hits = sum(1 for w in words if w in t)
                if hits:
                    out[r["id"]] = hits / len(words)
            return out

    async def search(self, query: str, pessoa: str | None = None, k: int = 6, min_score: float = 0.42,
                     touch: bool = True, semantico: bool = True) -> list[dict]:
        """Lembranças que combinam com a pergunta (palavras + significado), da pessoa ou da casa."""
        kw = self._keyword(query)
        sem: dict[int, float] = {}
        if semantico and self.embed and query.strip():
            v = await self.embed([query])
            if v:
                qv = v[0]
                vecs = self._vectors()
                try:
                    import numpy as np  # rápido quando existe (no PC vem com o Whisper)
                    if vecs:
                        ids = list(vecs)
                        m = np.array([vecs[i] for i in ids], dtype="float32")
                        q = np.array(qv, dtype="float32")
                        sims = m @ q / ((np.linalg.norm(m, axis=1) * (np.linalg.norm(q) or 1)) + 1e-9)
                        sem = {i: float(s) for i, s in zip(ids, sims)}
                except ImportError:
                    sem = {i: _cos(vec, qv) for i, vec in vecs.items()}
        ids = set(kw) | {i for i, s in sem.items() if s >= 0.3}
        if not ids:
            return []
        with self._lock:
            rows = {r["id"]: r for r in self.db.execute(
                f"SELECT * FROM memorias WHERE ativo=1 AND id IN ({','.join('?' * len(ids))})", list(ids)).fetchall()}
        now = time.time()
        scored = []
        for i, r in rows.items():
            if pessoa and r["pessoa"] not in (pessoa, CASA):
                continue
            s_sem, s_kw = sem.get(i, 0.0), kw.get(i, 0.0)
            # sem embeddings, palavras valem mais
            score = (0.7 * s_sem + 0.3 * s_kw) if sem else s_kw * 0.8 + 0.2
            score += 0.04 * bool(r["confirmado"]) + 0.03 * math.exp(-(now - r["atualizado"]) / (90 * 86400))
            if score >= min_score or (s_kw >= 0.99 and s_sem >= 0.35):
                scored.append((score, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = [{**self._row(r), "score": round(s, 3)} for s, r in scored[:k]]
        if touch and out:
            with self._lock:
                for m in out:
                    self.db.execute("UPDATE memorias SET usos=usos+1, ultimo_uso=? WHERE id=?", (now, m["id"]))
                self.db.commit()
        return out

    def rules(self, pessoa: str, n: int = 12) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM memorias WHERE ativo=1 AND tipo=? AND pessoa IN (?, ?) "
                                   "ORDER BY atualizado DESC LIMIT ?", (REGRA, pessoa, CASA, n)).fetchall()
        return [self._row(r) for r in rows]

    def profile(self, pessoa: str | None, n: int = 8) -> list[dict]:
        """Perfil curto: as lembranças mais confirmadas e mais usadas (preferências e pessoas primeiro)."""
        sql = ("SELECT * FROM memorias WHERE ativo=1 AND tipo IN ('preferencia','pessoa','rotina','objetivo','casa','fato')"
               + (" AND pessoa IN (?, ?)" if pessoa else "") +
               " ORDER BY confirmado DESC, usos DESC, atualizado DESC LIMIT ?")
        with self._lock:
            rows = self.db.execute(sql, ((pessoa, CASA, n) if pessoa else (n,))).fetchall()
        return [self._row(r) for r in rows]

    async def context(self, query: str, pessoa: str | None, semantico: bool = True) -> str:
        """Texto para o prompt: perfil + o que combina com a pergunta. Vazio se não sabe nada."""
        hits = [h for h in await self.search(query, pessoa, semantico=semantico) if h["tipo"] != REGRA]
        prof = [p for p in self.profile(pessoa) if p["id"] not in {h["id"] for h in hits}]
        lines = [f"- {m['texto']}" for m in hits + prof[: max(0, 10 - len(hits))]]
        if not lines:
            return ""
        return ("O que você lembra sobre as pessoas da casa (use só se ajudar na resposta, sem listar tudo; "
                "se algo parecer desatualizado, pergunte):\n" + "\n".join(lines))

    # ------------------------------------------------------------------ guardar
    async def remember(self, texto: str, pessoa: str, tipo: str = "fato", fonte: str = "conversa",
                       confirmado: bool = False) -> dict:
        """Guarda uma lembrança, comparando com as parecidas. Devolve {acao: nova|igual|atualizou|recusada, id}."""
        texto = re.sub(r"\s+", " ", (texto or "").strip())[:400]
        tipo = tipo if tipo in TIPOS else "fato"
        if len(texto) < 6:
            return {"acao": "recusada", "motivo": "curta demais"}
        if SENSIVEL.search(texto):
            return {"acao": "recusada", "motivo": "parece senha, cartão, CPF ou chave: isso eu não guardo"}
        if tipo == CASA:
            pessoa = CASA
        emb = None
        if self.embed:
            v = await self.embed([texto])
            emb = v[0] if v else None
        near = await self._neighbors(texto, emb, pessoa)
        if near:
            best_sim, best = near[0]
            if best_sim >= 0.93 or _plain(best["texto"]) == _plain(texto):
                with self._lock:
                    self.db.execute("UPDATE memorias SET atualizado=?, usos=usos+1, confirmado=MAX(confirmado, ?) WHERE id=?",
                                    (time.time(), int(confirmado), best["id"]))
                    self.db.commit()
                return {"acao": "igual", "id": best["id"]}
            verdict = await self._judge(texto, [m for _, m in near[:4]]) if self.chat else None
            if verdict and verdict.get("acao") == "igual":
                return {"acao": "igual", "id": verdict["id"]}
            if verdict and verdict.get("acao") == "atualiza":
                old = next((m for _, m in near if m["id"] == verdict["id"]), None)
                if old:
                    self.set_active(old["id"], False)
                    mid = self._insert(pessoa, tipo, texto, fonte, confirmado, emb, "ollama", substitui=old["id"])
                    return {"acao": "atualizou", "id": mid, "antiga": old["texto"]}
        mid = self._insert(pessoa, tipo, texto, fonte, confirmado, emb, "ollama")
        return {"acao": "nova", "id": mid}

    async def _neighbors(self, texto: str, emb, pessoa: str) -> list[tuple[float, dict]]:
        cands: dict[int, float] = {}
        if emb:
            for i, vec in self._vectors().items():
                s = _cos(vec, emb)
                if s >= 0.75:
                    cands[i] = s
        for i, s in self._keyword(texto, 10).items():
            if s >= 0.6:
                cands[i] = max(cands.get(i, 0), 0.5 + 0.3 * s)
        out = []
        for i, s in cands.items():
            m = self.get(i)
            if m and m["ativo"] and m["pessoa"] in (pessoa, CASA):
                out.append((s, m))
        out.sort(key=lambda x: x[0], reverse=True)
        return out

    async def _judge(self, nova: str, antigas: list[dict]) -> dict | None:
        lista = "\n".join(f"[{m['id']}] {m['texto']}" for m in antigas)
        prompt = ("Compare uma informação nova com o que já está guardado.\n"
                  f"Nova: {nova}\nGuardadas:\n{lista}\n\n"
                  "Responda só JSON: {\"acao\": \"igual\" | \"atualiza\" | \"nova\", \"id\": número da guardada ou null}.\n"
                  "igual = diz a mesma coisa; atualiza = é sobre o mesmo assunto mas mudou (a nova substitui); "
                  "nova = assunto diferente.")
        try:
            raw = await self.chat([{"role": "user", "content": prompt}], {"type": "object", "properties": {
                "acao": {"type": "string", "enum": ["igual", "atualiza", "nova"]}, "id": {"type": ["integer", "null"]}},
                "required": ["acao"]})
            d = json.loads(raw)
            if d.get("acao") in ("igual", "atualiza") and not any(m["id"] == d.get("id") for m in antigas):
                return None
            return d
        except Exception as exc:
            log.info("Memória: comparação falhou (%s)", exc)
            return None

    # ------------------------------------------------------------------ aprender com a conversa
    EXTRACT_PROMPT = (
        "Você cuida da memória de longo prazo de uma assistente pessoal. Leia a conversa e devolva SÓ o que vale "
        "lembrar por meses sobre as pessoas: preferências, gostos, pessoas próximas (nomes, relação, aniversários), "
        "rotina, saúde que a pessoa contou, trabalho, objetivos, coisas da casa (aparelhos, carro, pets), decisões.\n"
        "NÃO guarde: clima, preços, notícias, coisas do momento ('estou com fome'), perguntas, o que a assistente "
        "disse, senhas, números de cartão, CPF, chaves, endereços de carteira. Na dúvida, não guarde.\n"
        "Escreva cada lembrança como uma frase curta em terceira pessoa com o nome da pessoa (ex.: 'O {pessoa} "
        "prefere café sem açúcar'). Tipos: fato, preferencia, pessoa, rotina, objetivo, evento, casa.\n"
        "Se não houver nada, devolva lista vazia.")

    async def learn(self, pessoa: str, conversa: list[dict], fonte: str = "conversa") -> list[dict]:
        """Separa da conversa o que vale lembrar e guarda (uma de cada vez, para não brigar pela GPU)."""
        if not self.chat:
            return []
        falas = [m for m in conversa if m.get("role") in ("user", "assistant")][-6:]
        if not any(m["role"] == "user" and len(m.get("content", "")) >= 12 for m in falas):
            return []
        txt = "\n".join(f"{pessoa if m['role'] == 'user' else 'Assistente'}: {m['content'][:800]}" for m in falas)
        schema = {"type": "object", "properties": {"memorias": {"type": "array", "items": {"type": "object", "properties": {
            "texto": {"type": "string"}, "tipo": {"type": "string", "enum": list(APRENDE)}}, "required": ["texto", "tipo"]}}},
            "required": ["memorias"]}
        async with self._learn_lock:
            try:
                raw = await self.chat([{"role": "system", "content": self.EXTRACT_PROMPT.replace("{pessoa}", pessoa)},
                                       {"role": "user", "content": txt}], schema)
                items = json.loads(raw).get("memorias") or []
            except Exception as exc:
                log.info("Memória: não consegui aprender agora (%s)", exc)
                return []
            out = []
            for it in items[:5]:
                t = str(it.get("texto", "")).strip()
                if not t or PASSAGEIRO.search(t):
                    continue
                r = await self.remember(t, pessoa, str(it.get("tipo", "fato")), fonte)
                if r["acao"] in ("nova", "atualizou"):
                    out.append({**r, "texto": t})
            return out

    # ------------------------------------------------------------------ conversas (para o resumo do dia)
    def log_turn(self, pessoa: str, canal: str, papel: str, texto: str, ms: int | None = None,
                 ferramentas: list[str] | None = None) -> None:
        with self._lock:
            self.db.execute("INSERT INTO conversas (pessoa, canal, quando, papel, texto, ms, ferramentas) VALUES (?,?,?,?,?,?,?)",
                            (pessoa, canal, time.time(), papel, (texto or "")[:2000], ms,
                             ",".join(ferramentas) if ferramentas else None))
            # guarda 60 dias de conversa
            self.db.execute("DELETE FROM conversas WHERE quando < ?", (time.time() - 60 * 86400,))
            self.db.commit()

    def turns_since(self, since: float, pessoa: str | None = None) -> list[dict]:
        sql = "SELECT * FROM conversas WHERE quando >= ?" + (" AND pessoa=?" if pessoa else "") + " ORDER BY quando"
        with self._lock:
            return [dict(r) for r in self.db.execute(sql, (since, pessoa) if pessoa else (since,)).fetchall()]

    def recent_history(self, pessoa: str, canal: str, minutes: int = 30, n: int = 10) -> list[dict]:
        """Conversa curta (últimos 30 min) para o WhatsApp lembrar do que acabou de falar."""
        with self._lock:
            rows = self.db.execute("SELECT papel, texto FROM conversas WHERE pessoa=? AND canal=? AND quando>=? "
                                   "ORDER BY quando DESC LIMIT ?", (pessoa, canal, time.time() - minutes * 60, n)).fetchall()
        return [{"role": r["papel"], "content": r["texto"]} for r in reversed(rows)]

    async def summarize_day(self, pessoa: str, since: float, dia: str) -> dict | None:
        """Resumo do dia em uma lembrança de tipo evento ('Em 20/12 o Wender ...')."""
        turns = [t for t in self.turns_since(since, pessoa) if t["papel"] == "user"]
        if len(turns) < 2 or not self.chat:
            return None
        txt = "\n".join(f"- {t['texto'][:300]}" for t in turns[-40:])
        try:
            raw = await self.chat([{"role": "user", "content":
                f"Resuma em UMA frase curta (até 30 palavras) os assuntos que {pessoa} tratou com a assistente em {dia}. "
                f"Comece com 'Em {dia}, {pessoa}'. Sem dados sensíveis. Mensagens:\n{txt}\n\nResponda só JSON: {{\"resumo\": \"...\"}}"}],
                {"type": "object", "properties": {"resumo": {"type": "string"}}, "required": ["resumo"]})
            resumo = json.loads(raw).get("resumo", "").strip()
        except Exception:
            return None
        if not resumo:
            return None
        return await self.remember(resumo, pessoa, "evento", "resumo do dia", confirmado=True)

    def pending_review(self, since: float, pessoa: str | None = None) -> list[dict]:
        sql = "SELECT * FROM memorias WHERE ativo=1 AND revisado=0 AND confirmado=0 AND criado>=? AND tipo != 'evento'"
        args: list = [since]
        if pessoa:
            sql += " AND pessoa IN (?, ?)"; args += [pessoa, CASA]
        with self._lock:
            return [self._row(r) for r in self.db.execute(sql + " ORDER BY id", args).fetchall()]

    def stats(self) -> dict:
        with self._lock:
            r = self.db.execute("SELECT COUNT(*) n, SUM(ativo) a, SUM(confirmado) c, SUM(emb IS NOT NULL) e FROM memorias").fetchone()
        return {"total": r["n"] or 0, "ativas": r["a"] or 0, "confirmadas": r["c"] or 0, "com_significado": r["e"] or 0}


def parse_review_reply(text: str) -> dict | None:
    """Resposta da revisão no WhatsApp: 'ok' confirma tudo; 'esquece 2', 'apaga 1 e 3', 'errado 2' desliga."""
    t = _plain(text).strip()
    if re.fullmatch(r"(ok|okay|certo|tudo certo|isso|sim|confirmo|blz|beleza|👍)[!. ]*", t):
        return {"acao": "confirmar"}
    m = re.match(r"^(?:esquece|esqueca|apaga|apague|errado|errada|remove|tira)\s+(?:a\s+|o\s+)?([\d ,e]+)$", t)
    if m:
        nums = [int(n) for n in re.findall(r"\d+", m.group(1))]
        return {"acao": "esquecer", "numeros": nums} if nums else None
    return None
