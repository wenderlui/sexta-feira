"""Agente vigia e professor da Sexta-feira.

Roda no mesmo PC, num processo à parte (python -m sexta.agente), para continuar de olho mesmo se o
servidor cair. O iniciar.ps1 liga junto com o servidor, e o servidor religa o agente se ele parar.
Só um agente roda por vez (trava na porta 127.0.0.1:8797).

VIGIA (a cada minuto)
- Servidor (/api/health) e IA local (Ollama): 3 minutos fora → avisa no WhatsApp do Wender; quando volta,
  avisa quanto tempo ficou fora. Ollama fora → tenta abrir de novo (no máximo a cada 15 min).
- A cada 10 min lê a Saúde (/api/saude): item vermelho duas vezes seguidas → avisa (uma vez a cada 6 h).
- Lê o logs/servidor.log e junta os erros parecidos, para o relatório.
- Conta tempo no ar, conversas e respostas lentas.

PROFESSOR (de madrugada, com a GPU livre)
- Relê as conversas do dia (data/memoria.db) e acha onde ela foi mal: a pessoa corrigiu ("não, ..."),
  repetiu a pergunta, ela disse que não sabia, respondeu longo demais para voz, com markdown ou em inglês.
- Para cada caso, um modelo professor (AGENTE_PROFESSOR; vazio = o mesmo modelo, com raciocínio ligado)
  escreve uma lição curta ("Quando ..., ...") e a resposta que ela deveria ter dado.
- As lições vão para data/licoes.db. Com AGENTE_APROVAR=1 só valem depois de "lições ok" no WhatsApp ou ✓ em
  Ajustes › AGENTE. Aprovadas, entram no prompt quando a pergunta for parecida (licoes.py) e viram exemplos de
  treino em data/treino/exemplos.jsonl para um ajuste fino no futuro.
- Prova: perguntas fixas com conferência automática; a nota de 0 a 10 mostra se ela está melhorando.

RELATÓRIO (de manhã, AGENTE_HORA_RELATORIO): tempo no ar, quedas, conversas, erros, nota da prova e as
lições novas para aprovar.

Nada aqui paga, compra, apaga ou manda mensagem para outras pessoas: só avisa o dono.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

import httpx

from .assistant import SYSTEM_PROMPT
from .bot import DEFAULT_URL as BOT_URL, Bot
from .config import Settings
from .licoes import Lessons, jaccard, plain
from .memoria import ollama_embedder
from .store import DATA_DIR, Store

log = logging.getLogger("sexta.agente")

ROOT = Path(__file__).resolve().parents[2]
SERVER = os.environ.get("SEXTA_URL", "http://127.0.0.1:8000").rstrip("/")
LOCK_PORT = 8797
DOWN_AFTER = 3          # minutos seguidos fora para avisar
SLOW_MS = 25_000        # resposta lenta

# ====================================================================== análise das conversas (puro)
CORRECAO = re.compile(
    r"^\s*(n[aã]o[,.!]|n[aã]o\s+(?:[eé]|foi|era|t[aá]|est[aá])\b|errad|t[aá]\s+errad|est[aá]\s+errad|voc[eê]\s+n[aã]o\s+entendeu|"
    r"n[aã]o\s+entendeu|nada\s+a\s+ver|mentira|de\s+novo|repete|ainda\s+n[aã]o|negativo|incorret|"
    r"isso\s+n[aã]o|n[aã]o\s+(?:perguntei|pedi)|que\s+isso|para\s+de|pare\s+de)", re.IGNORECASE)
NAO_SOUBE = re.compile(r"\b(n[aã]o\s+(?:sei|encontrei|achei|consegui|tenho\s+(?:essa|acesso|como|informa))|"
                       r"desculp[ae],?\s+(?:mas\s+)?n[aã]o)", re.IGNORECASE)
MARKDOWN = re.compile(r"(\*\*|__|^#{1,4}\s|^\s*[-*•]\s|^\s*\d+\.\s|\|.+\|)", re.MULTILINE)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
EN_WORDS = set("the and you your is are what with this that for have from will would there their about which".split())
PT_WORDS = set("que de não nao um uma para com por mais como mas está esta são sao você voce isso ele ela hoje".split())

GRAVE = {"correcao": 3, "repetiu": 2, "nao_soube": 2, "formato": 1, "longa": 1, "ingles": 2, "vazia": 2}
ROTULO = {"correcao": "a pessoa corrigiu", "repetiu": "a pessoa repetiu a pergunta", "nao_soube": "disse que não sabia",
          "formato": "markdown ou emoji numa resposta falada", "longa": "longa demais para voz",
          "ingles": "respondeu em inglês", "vazia": "resposta vazia", "lenta": "demorou"}


def sentences(t: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", (t or "").strip()) if len(s) > 2])


def english(t: str) -> bool:
    ws = re.findall(r"[a-zà-ú]+", (t or "").lower())
    if len(ws) < 6:
        return False
    en, pt = sum(w in EN_WORDS for w in ws), sum(w in PT_WORDS for w in ws)
    return en >= 3 and en > pt


def pairs(turns: list[dict]) -> list[dict]:
    """Conversas (linhas da tabela conversas, em ordem) → [{pessoa, canal, pergunta, resposta, quando, ms,
    ferramentas, seguinte, seguinte_em}], onde 'seguinte' é a próxima fala da pessoa no mesmo canal."""
    out: list[dict] = []
    last_q: dict[tuple, dict] = {}
    open_pair: dict[tuple, dict] = {}
    for t in turns:
        key = (t.get("pessoa"), t.get("canal"))
        if t.get("papel") == "user":
            prev = open_pair.pop(key, None)
            if prev is not None and prev.get("seguinte") is None:
                prev["seguinte"], prev["seguinte_em"] = t.get("texto") or "", float(t["quando"]) - float(prev["quando"])
            last_q[key] = t
        elif t.get("papel") == "assistant" and key in last_q:
            q = last_q.pop(key)
            p = {"pessoa": key[0], "canal": key[1], "pergunta": q.get("texto") or "", "resposta": t.get("texto") or "",
                 "quando": float(q["quando"]), "ms": t.get("ms"), "ferramentas": t.get("ferramentas") or "",
                 "seguinte": None, "seguinte_em": None}
            out.append(p)
            open_pair[key] = p
    return out


def problems(p: dict) -> list[str]:
    """Onde a resposta foi mal (lista de motivos; vazia = tudo certo)."""
    r, q = p.get("resposta") or "", p.get("pergunta") or ""
    out = []
    nxt, gap = p.get("seguinte"), p.get("seguinte_em")
    if nxt is not None and gap is not None and gap <= 180:
        if CORRECAO.search(nxt):
            out.append("correcao")
        elif jaccard(nxt, q) >= 0.6:
            out.append("repetiu")
    if not r.strip():
        out.append("vazia")
        return out
    if NAO_SOUBE.search(r):
        out.append("nao_soube")
    if english(r):
        out.append("ingles")
    if p.get("canal") == "tela":  # resposta lida em voz alta
        if MARKDOWN.search(r) or EMOJI.search(r):
            out.append("formato")
        if len(r) > 450 or sentences(r) > 4:
            out.append("longa")
    if (p.get("ms") or 0) > SLOW_MS:
        out.append("lenta")
    return out


def worst(ps: list[dict], n: int) -> list[dict]:
    """Os n casos mais graves que valem uma aula (lentidão sozinha não vira lição), sem perguntas repetidas."""
    cands = []
    for p in ps:
        motivos = [m for m in problems(p) if m != "lenta"]
        if motivos:
            cands.append((sum(GRAVE.get(m, 1) for m in motivos), p, motivos))
    cands.sort(key=lambda x: (x[0], x[1]["quando"]), reverse=True)
    out: list[dict] = []
    for _, p, motivos in cands:
        if any(jaccard(p["pergunta"], o["pergunta"]) >= 0.7 for o in out):
            continue
        out.append({**p, "motivos": motivos})
        if len(out) >= n:
            break
    return out


# ====================================================================== registro do servidor (puro)
LOG_ERR = re.compile(r"\b(ERROR|CRITICAL)\b")
# última linha de um Traceback: "ConnectionResetError: [WinError 10054] ..." (é ela que diz qual foi o erro)
LOG_EXC = re.compile(r"^(?:[\w.]+\.)?\w*(?:Error|Exception|Exit|Interrupt)\b(?::|$)")
LOG_WARN = re.compile(r"\bWARNING\b")


def signature(line: str) -> str:
    """Linha de erro sem data, números e caminhos, para juntar os parecidos."""
    t = re.sub(r"^\d{4}-\d{2}-\d{2}[ T]\S+ ", "", line.strip())   # data e hora do logging
    t = re.sub(r"[A-Za-z]:\\[^\s'\"]+|/[\w./-]{6,}", "<arq>", t)
    t = re.sub(r"0x[0-9a-f]+|\b\d+(?:[.,:]\d+)*\b", "#", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t)[:140]


def scan_log(path: Path, offset: int, max_bytes: int = 2_000_000) -> tuple[int, list[tuple[str, str]]]:
    """Lê o que entrou no registro desde offset. Devolve (novo offset, [(nível, assinatura)])."""
    try:
        size = path.stat().st_size
    except OSError:
        return offset, []
    if size < offset:           # registro girou (virou servidor-AAAA-MM-DD.log)
        offset = 0
    if size - offset > max_bytes:
        offset = size - max_bytes
    with path.open("rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n") + 1     # só linhas completas
    out = []
    in_tb = False
    for raw in data[:end].decode("utf-8", "replace").splitlines():
        if raw.startswith("Traceback (most recent"):
            in_tb = True
            continue
        if in_tb:
            if raw.startswith((" ", "\t")) or not raw.strip() or raw.startswith(("During handling", "The above exception")):
                continue
            in_tb = False
            if LOG_EXC.match(raw):
                out.append(("erro", signature(raw)))
                continue
        if LOG_ERR.search(raw):
            out.append(("erro", signature(raw)))
        elif LOG_WARN.search(raw):
            out.append(("aviso", signature(raw)))
    return offset + end, out


# ====================================================================== prova (puro)
NUM_WORDS = ["zero", "uma", "duas", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze",
             "meio-dia", "treze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove", "vinte",
             "vinte e uma", "vinte e duas", "vinte e três"]


@dataclass
class Questao:
    id: str
    pergunta: str
    confere: Callable[[str, dict, dict], bool]   # (texto, saída do /api/chat, dados do painel) → acertou?
    precisa: tuple[str, ...] = ()                # dados do painel que ela precisa (sem eles, pula)


def _hora_ok(t: str, out: dict, d: dict) -> bool:
    h = d["agora"].hour
    tt = plain(t)
    cands = {str(h), f"{h:02d}", str(h % 12 or 12), plain(NUM_WORDS[h]), plain(NUM_WORDS[h % 12 or 12])}
    if h == 0:
        cands |= {"meia-noite", "meia noite"}
    return any(re.search(rf"(?<![\d]){re.escape(c)}(?![\d])", tt) for c in cands)


def _clima_ok(t: str, out: dict, d: dict) -> bool:
    temp = d.get("temperatura")
    nums = [float(x.replace(",", ".")) for x in re.findall(r"-?\d+(?:[.,]\d+)?", t)]
    return temp is not None and any(abs(n - temp) <= 1.5 for n in nums)


def _btc_ok(t: str, out: dict, d: dict) -> bool:
    usd = d.get("btc")
    if not usd:
        return False
    mil = int(usd // 1000)
    nums = [float(x.replace(".", "").replace(",", ".")) for x in re.findall(r"\d[\d.,]*", t)]
    return any(abs(n - usd) / usd < 0.03 or abs(n - mil) <= 1 for n in nums)


QUESTOES = [
    Questao("hora", "Que horas são agora?", _hora_ok),
    Questao("clima", "Como está o tempo lá fora agora?", _clima_ok, ("temperatura",)),
    Questao("btc", "Quanto está o bitcoin em dólar?", _btc_ok, ("btc",)),
    Questao("capital", "Qual é a capital da Austrália?", lambda t, o, d: bool(re.search(r"camberra|canberra", plain(t)))),
    Questao("busca", "Qual foi o resultado do último jogo do Flamengo?",
            lambda t, o, d: any(x in (o.get("tools") or []) for x in ("buscar_web", "buscar_noticias"))),
    Questao("conta", "Quanto é 17 vezes 23?", lambda t, o, d: bool(re.search(r"(?<!\d)391(?!\d)|trezentos e noventa e um", plain(t)))),
]


def grade(q: Questao, out: dict, dados: dict) -> dict:
    """Nota de uma questão: 6 pontos pelo conteúdo, 4 pela forma (português, curto, sem markdown, rápido)."""
    t = out.get("text") or ""
    certo = bool(t) and q.confere(t, out, dados)
    forma = {"portugues": not english(t), "curta": len(t) <= 450 and sentences(t) <= 4,
             "sem_markdown": not (MARKDOWN.search(t) or EMOJI.search(t)), "rapida": (out.get("ms") or 0) <= SLOW_MS}
    nota = (6 if certo else 0) + sum(forma.values())
    return {"id": q.id, "pergunta": q.pergunta, "resposta": t[:300], "certo": certo, **forma, "nota": nota,
            "ms": out.get("ms")}


# ====================================================================== textos
PROFESSOR = """Você é o professor da Sexta-feira, uma assistente pessoal de voz que roda num modelo de linguagem pequeno,
no computador da casa. Ela segue estas regras:
---
{regras}
---
Abaixo está um trecho de conversa em que ela foi mal ({motivos}). Seu trabalho:
1. Diga se há uma lição útil e GERAL que evite esse erro em perguntas parecidas. Se o erro foi da pessoa, se a
   conversa é ambígua demais ou se a resposta dela estava certa, devolva vale=false.
2. A lição: até 40 palavras, no imperativo, começando com "Quando". Ela fala de COMO responder (que ferramenta usar,
   formato, tom, quando perguntar de volta), nunca de fatos sobre as pessoas (isso é da memória dela).
3. resposta_melhor: o que ela deveria ter respondido, curto e falado. Não invente dados que não estão no trecho:
   se precisava de dado atual, diga o que ela faria (ex.: "vou buscar") ou admita que não achou.
4. gatilho: o tipo de pergunta em poucas palavras (ex.: "placar de jogo de futebol").
Ferramentas que ela tem: buscar_web, buscar_noticias, controlar_casa, lembrar, esquecer, o_que_voce_sabe, lembrete,
lista_compras, agenda, encomendas, quem_esta_em_casa. Os dados do painel (clima, cripto, dólar, carro, carteira,
notícias) já vêm no prompt dela.
Responda só JSON."""

PROF_SCHEMA = {"type": "object", "properties": {
    "vale": {"type": "boolean"}, "gatilho": {"type": "string"}, "licao": {"type": "string"},
    "resposta_melhor": {"type": "string"}, "motivo": {"type": "string"}},
    "required": ["vale", "gatilho", "licao", "resposta_melhor"]}


def pct(ok: int, total: int) -> str:
    return "—" if not total else f"{100 * ok / total:.1f}".replace(".", ",") + "%"


def fmt_min(s: float) -> str:
    m = max(1, round(s / 60))
    return f"{m} min" if m < 90 else f"{m / 60:.1f} h".replace(".", ",")


# ====================================================================== o agente
@dataclass
class Alvo:
    nome: str
    fora_desde: float | None = None
    falhas: int = 0
    avisou: bool = False


class Agent:
    def __init__(self, settings: Settings, data_dir: Path = DATA_DIR, log_path: Path | None = None,
                 client: httpx.AsyncClient | None = None, server: str = SERVER,
                 send: Callable[[str], Awaitable[bool]] | None = None,
                 restart_ollama: Callable[[], bool] | None = None):
        self.s = settings
        self.tz = ZoneInfo(settings.timezone)
        self.data_dir = data_dir
        self.log_path = log_path or ROOT / "logs" / "servidor.log"
        self.client = client or httpx.AsyncClient()
        self.server = server.rstrip("/")
        self._send = send
        self._restart = restart_ollama or restart_ollama_windows
        self.store_path = data_dir / "ajustes.json"
        self.status_path = data_dir / "agente.json"
        self.lessons = Lessons(data_dir / "licoes.db",
                               embed=ollama_embedder(self.client, settings.ollama_url, settings.embed_model))
        try:
            self.st: dict[str, Any] = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.st = {}
        self.alvos = {"servidor": Alvo("servidor"), "ollama": Alvo("IA local (Ollama)")}
        self._saude_ruim: dict[str, int] = {}
        self._next_saude = 0.0
        self._last_restart = 0.0

    # ------------------------------------------------------------------ estado
    def save(self) -> None:
        self.st["atualizado"] = time.time()
        self.st["licoes_pendentes"] = self.lessons.stats().get("pendente", 0)
        self.st["servidor_ok"] = self.alvos["servidor"].fora_desde is None
        self.st["ollama_ok"] = self.alvos["ollama"].fora_desde is None
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.st, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.status_path)
        except OSError as exc:
            log.warning("Não consegui salvar o estado do agente: %s", exc)

    def _day(self, now: datetime) -> dict:
        """Contadores das últimas 24 h, em fatias de 1 h (guarda 48 fatias)."""
        h = now.strftime("%Y-%m-%dT%H")
        horas = self.st.setdefault("horas", {})
        if h not in horas:
            horas[h] = {"servidor": [0, 0], "ollama": [0, 0], "erros": 0, "avisos": 0}
            for k in sorted(horas)[:-48]:
                horas.pop(k, None)
        return horas[h]

    def last24(self, now: datetime) -> dict:
        lim = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H")
        tot = {"servidor": [0, 0], "ollama": [0, 0], "erros": 0, "avisos": 0}
        for k, v in (self.st.get("horas") or {}).items():
            if k > lim:
                for a in ("servidor", "ollama"):
                    tot[a][0] += v[a][0]; tot[a][1] += v[a][1]
                tot["erros"] += v["erros"]; tot["avisos"] += v["avisos"]
        return tot

    # ------------------------------------------------------------------ avisos
    def _ajustes(self) -> Store:
        return Store(self.store_path)

    async def send(self, texto: str) -> bool:
        """WhatsApp do dono pelo bot; se o bot não estiver, recado no iPad pelo servidor."""
        if self._send:
            return await self._send(texto)
        st = self._ajustes()
        c = st.connection("bot")
        if c.get("token"):
            try:
                await Bot(self.client, c.get("url") or BOT_URL, c["token"]).avisar(texto, self.s.pessoa_tela)
                return True
            except Exception as exc:
                log.info("WhatsApp falhou (%s); tentando o painel", exc)
        tok = st.prefs.get("inbox_token")
        if tok:
            try:
                r = await self.client.post(f"{self.server}/api/inbox", headers={"X-Sexta-Token": tok}, timeout=10,
                                           json={"texto": texto[:1900], "de": "Agente"})
                return r.status_code < 400
            except httpx.HTTPError:
                pass
        log.warning("Aviso não entregue: %s", texto[:120])
        return False

    # ------------------------------------------------------------------ vigia
    async def _up(self, url: str) -> bool:
        try:
            r = await self.client.get(url, timeout=6)
            return r.status_code < 500
        except httpx.HTTPError:
            return False

    async def _track(self, key: str, ok: bool, now: float, day: dict) -> None:
        a = self.alvos[key]
        day[key][1] += 1
        if ok:
            day[key][0] += 1
            if a.fora_desde is not None:
                fora = now - a.fora_desde
                if a.avisou:
                    await self.send(f"✅ {a.nome.capitalize()} voltou (ficou fora {fmt_min(fora)}).")
                self.st.setdefault("quedas", []).append({"alvo": key, "inicio": a.fora_desde, "fim": now})
                self.st["quedas"] = self.st["quedas"][-50:]
            a.fora_desde, a.falhas, a.avisou = None, 0, False
            return
        a.falhas += 1
        if a.fora_desde is None:
            a.fora_desde = now
        if key == "ollama" and a.falhas >= DOWN_AFTER and now - self._last_restart > 900:
            self._last_restart = now
            tentou = await asyncio.to_thread(self._restart)
            log.warning("Ollama fora há %d min; %s", a.falhas, "tentei abrir de novo" if tentou else "não achei o programa")
        if a.falhas == DOWN_AFTER and not a.avisou:
            a.avisou = True
            extra = (" O Windows tenta religar sozinho; se não voltar em 10 min, olhe o PC." if key == "servidor"
                     else " Tentei abrir o Ollama de novo.")
            await self.send(f"⚠️ {a.nome.capitalize()} não responde há {DOWN_AFTER} min.{extra}")

    async def check(self, now: datetime | None = None) -> None:
        now = now or datetime.now(self.tz)
        t = time.time()
        day = self._day(now)
        srv = await self._up(f"{self.server}/api/health")
        oll = await self._up(f"{self.s.ollama_url}/api/tags")
        await self._track("servidor", srv, t, day)
        await self._track("ollama", oll, t, day)
        # registro do servidor
        if "log_offset" not in self.st:  # primeira vez: começa do fim (erros antigos não contam)
            try:
                self.st["log_offset"] = self.log_path.stat().st_size
            except OSError:
                self.st["log_offset"] = 0
        off, found = await asyncio.to_thread(scan_log, self.log_path, int(self.st.get("log_offset") or 0))
        self.st["log_offset"] = off
        if found:
            sigs = self.st.setdefault("assinaturas", {})
            for nivel, sig in found:
                day["erros" if nivel == "erro" else "avisos"] += 1
                s = sigs.setdefault(sig, {"n": 0, "nivel": nivel, "primeiro": t})
                s["n"] += 1
                s["ultimo"] = t
            # guarda as 40 mais recentes
            for k in sorted(sigs, key=lambda k: sigs[k]["ultimo"])[:-40]:
                sigs.pop(k, None)
        if srv and t >= self._next_saude:
            self._next_saude = t + 600
            await self._saude(t)
        self.save()

    async def _saude(self, t: float) -> None:
        try:
            r = await self.client.get(f"{self.server}/api/saude", timeout=30)
            itens = r.json().get("itens", [])
        except (httpx.HTTPError, ValueError, AttributeError):
            return
        ruins = {i["nome"] for i in itens if i.get("estado") == "erro" and not i["nome"].startswith("Agente")}
        avisos = self.st.setdefault("saude_avisada", {})
        for nome in list(self._saude_ruim):
            if nome not in ruins:
                self._saude_ruim.pop(nome)
        for i in itens:
            if i["nome"] not in ruins:
                continue
            n = self._saude_ruim[i["nome"]] = self._saude_ruim.get(i["nome"], 0) + 1
            if n == 2 and t - avisos.get(i["nome"], 0) > 6 * 3600:
                avisos[i["nome"]] = t
                await self.send(f"🔴 {i['nome']}: {i.get('detalhe') or 'parado'}.")

    # ------------------------------------------------------------------ conversas
    def turns(self, since: float) -> list[dict]:
        db = self.data_dir / "memoria.db"
        if not db.exists():
            return []
        try:
            con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=10)
            con.row_factory = sqlite3.Row
            try:
                cols = {r[1] for r in con.execute("PRAGMA table_info(conversas)")}
                extra = ", ms, ferramentas" if {"ms", "ferramentas"} <= cols else ""
                rows = con.execute(f"SELECT pessoa, canal, quando, papel, texto{extra} FROM conversas "
                                   "WHERE quando >= ? ORDER BY quando, id", (since,)).fetchall()
            finally:
                con.close()
        except sqlite3.Error as exc:
            log.info("Não consegui ler as conversas: %s", exc)
            return []
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ professor
    async def _models(self) -> list[str]:
        try:
            r = await self.client.get(f"{self.s.ollama_url}/api/tags", timeout=6)
            return [m["name"] for m in r.json().get("models", [])]
        except (httpx.HTTPError, ValueError, KeyError):
            return []

    async def professor_model(self) -> str:
        want = self.s.agente_professor.strip()
        if want:
            have = await self._models()
            if any(h == want or h.split(":")[0] == want or h.startswith(want + ":") for h in have):
                return want
            log.info("Professor %s não está no Ollama; uso %s", want, self.s.chat_model)
        return self.s.chat_model

    async def _ask_teacher(self, model: str, caso: dict) -> dict | None:
        trecho = (f"Pessoa ({caso['pessoa']}, pelo {'iPad, em voz' if caso['canal'] == 'tela' else caso['canal']}): "
                  f"{caso['pergunta'][:800]}\nSexta-feira: {caso['resposta'][:1200]}")
        if caso.get("seguinte"):
            trecho += f"\nPessoa, logo depois: {caso['seguinte'][:400]}"
        motivos = ", ".join(ROTULO.get(m, m) for m in caso["motivos"])
        body: dict[str, Any] = {
            "model": model, "stream": False, "format": PROF_SCHEMA, "keep_alive": "3m",
            "options": {"temperature": 0.2, "num_ctx": 8192},
            "messages": [{"role": "system", "content": PROFESSOR.format(regras=SYSTEM_PROMPT, motivos=motivos)},
                         {"role": "user", "content": trecho}]}
        if model.startswith("qwen3"):
            body["think"] = True   # o professor pensa antes de responder (mais lento, de madrugada tudo bem)
        for _ in range(2):
            try:
                r = await self.client.post(f"{self.s.ollama_url}/api/chat", json=body, timeout=600)
                if r.status_code == 400 and body.pop("think", None):   # Ollama antigo: sem raciocínio
                    continue
                r.raise_for_status()
                return json.loads(r.json()["message"]["content"])
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                log.info("Professor não respondeu (%s)", exc.__class__.__name__)
                return None
        return None

    async def _unload(self, model: str) -> None:
        try:
            await self.client.post(f"{self.s.ollama_url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=30)
        except httpx.HTTPError:
            pass

    async def lesson(self, now: datetime | None = None) -> dict:
        """A aula: relê as conversas das últimas 24 h, ensina e faz a prova. Devolve o resumo."""
        now = now or datetime.now(self.tz)
        ps = pairs(self.turns(now.timestamp() - 24 * 3600))
        casos = worst(ps, self.s.agente_max_licoes)
        model = await self.professor_model()
        novas, reforcos = [], 0
        for caso in casos:
            d = await self._ask_teacher(model, caso)
            if not d or not d.get("vale"):
                continue
            licao = str(d.get("licao") or "").strip()
            r = await self.lessons.add(str(d.get("gatilho") or caso["pergunta"][:80]), licao,
                                       exemplo=str(d.get("resposta_melhor") or ""),
                                       motivo=", ".join(ROTULO.get(m, m) for m in caso["motivos"]),
                                       pergunta=caso["pergunta"], resposta_antiga=caso["resposta"],
                                       ativa=not self.s.agente_aprovar)
            if r["acao"] == "nova":
                novas.append(r["id"])
            elif r["acao"] == "reforcou":
                reforcos += 1
        if model != self.s.chat_model:
            await self._unload(model)
        lentas = sum(1 for p in ps if (p.get("ms") or 0) > SLOW_MS)
        ms = [p["ms"] for p in ps if p.get("ms")]
        aula = {"quando": time.time(), "conversas": len(ps), "problemas": len(casos), "novas": novas,
                "reforcos": reforcos, "professor": model, "lentas": lentas,
                "media_ms": int(sum(ms) / len(ms)) if ms else None,
                "motivos": _count(m for p in ps for m in problems(p))}
        self.st["aula"] = aula
        try:
            n = await asyncio.to_thread(self.lessons.export_training, self.data_dir / "treino" / "exemplos.jsonl",
                                        SYSTEM_PROMPT)
            aula["exemplos_treino"] = n
        except OSError as exc:
            log.info("Exemplos de treino não salvos: %s", exc)
        if self.s.agente_prova:
            await self.exam(now)
        self.save()
        return aula

    # ------------------------------------------------------------------ prova
    async def _panel_data(self, now: datetime) -> dict:
        d: dict[str, Any] = {"agora": now}
        try:
            w = (await self.client.get(f"{self.server}/api/weather", timeout=30)).json()
            d["temperatura"] = float(w["temperature"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        try:
            c = (await self.client.get(f"{self.server}/api/crypto", timeout=30)).json()
            d["btc"] = next(float(x["usd"]) for x in c["coins"] if x["symbol"] == "BTC")
        except (httpx.HTTPError, ValueError, KeyError, TypeError, StopIteration):
            pass
        return d

    async def exam(self, now: datetime | None = None) -> dict | None:
        fixed = now is not None
        now = now or datetime.now(self.tz)
        tok = self._ajustes().prefs.get("inbox_token") or ""
        if not tok:
            return None
        dados = await self._panel_data(now)
        res = []
        for q in QUESTOES:
            if any(k not in dados for k in q.precisa):
                continue
            try:
                r = await self.client.post(f"{self.server}/api/chat", headers={"X-Sexta-Agente": tok}, timeout=240,
                                           json={"messages": [{"role": "user", "content": q.pergunta}]})
                out = r.json() if r.status_code < 400 else {}
            except (httpx.HTTPError, ValueError):
                out = {}
            dados["agora"] = now if fixed else datetime.now(self.tz)  # hora em que ela respondeu
            res.append(grade(q, out, dados))
        if not res:
            return None
        nota = round(sum(x["nota"] for x in res) / len(res), 1)
        prova = {"quando": time.time(), "nota": nota, "questoes": res}
        hist = self.st.setdefault("provas", [])
        hist.append({"quando": prova["quando"], "nota": nota})
        self.st["provas"] = hist[-30:]
        self.st["prova"] = prova
        self.save()
        return prova

    # ------------------------------------------------------------------ relatório
    def report(self, now: datetime | None = None) -> str:
        now = now or datetime.now(self.tz)
        t24 = self.last24(now)
        lim = now.timestamp() - 24 * 3600
        quedas = [q for q in self.st.get("quedas", []) if q["fim"] >= lim]
        linhas = [f"🛰️ Relatório da Sexta-feira (últimas 24 h)"]
        for key, nome in (("servidor", "Servidor"), ("ollama", "IA local")):
            ok, tot = t24[key]
            qs = [q for q in quedas if q["alvo"] == key]
            extra = ""
            if qs:
                extra = f" ({len(qs)} queda{'s' if len(qs) > 1 else ''}, a maior de {fmt_min(max(q['fim'] - q['inicio'] for q in qs))})"
            linhas.append(f"• {nome}: no ar {pct(ok, tot)}{extra}")
        ps = pairs(self.turns(lim))
        if ps:
            ms = [p["ms"] for p in ps if p.get("ms")]
            media = (", média " + f"{sum(ms) / len(ms) / 1000:.1f}".replace(".", ",") + " s") if ms else ""
            lentas = sum(1 for p in ps if (p.get("ms") or 0) > SLOW_MS)
            ruins = sum(1 for p in ps if [m for m in problems(p) if m != "lenta"])
            linhas.append(f"• Conversas: {len(ps)}{media}" + (f", {lentas} lenta(s)" if lentas else "")
                          + (f", {ruins} com problema" if ruins else ""))
        else:
            linhas.append("• Conversas: nenhuma")
        if t24["erros"]:
            sigs = self.st.get("assinaturas", {})
            top = sorted((v["n"], k) for k, v in sigs.items() if v.get("nivel") == "erro" and v.get("ultimo", 0) >= lim)
            linhas.append(f"• Erros no registro: {t24['erros']}" + (f" (mais comum: {top[-1][1][:90]})" if top else ""))
        prova = self.st.get("prova")
        if prova and prova["quando"] >= lim:
            ant = [p["nota"] for p in self.st.get("provas", [])[:-1]]
            comp = f" (antes {str(ant[-1]).replace('.', ',')})" if ant else ""
            erradas = [q["id"] for q in prova["questoes"] if not q["certo"]]
            linhas.append(f"• Prova: nota {str(prova['nota']).replace('.', ',')}/10{comp}"
                          + (f"; errou: {', '.join(erradas)}" if erradas else ""))
        aula = self.st.get("aula")
        pend = self.lessons.pending_review()
        if aula and aula["quando"] >= lim:
            linhas.append(f"• Aula: {aula['problemas']} caso(s) estudado(s), {len(aula['novas'])} lição(ões) nova(s)"
                          + (f", {aula['reforcos']} reforçada(s)" if aula.get("reforcos") else ""))
        if pend and self.s.agente_aprovar:
            pend = pend[:8]
            linhas.append("\n📚 Lições para aprovar:")
            linhas += [f"{i}. {p['licao']}" for i, p in enumerate(pend, 1)]
            linhas.append("\nResponda *lições ok* para valerem, ou *lições tira 2* (os números errados).")
            self.lessons.meta("revisao", {"ids": [p["id"] for p in pend], "ate": time.time() + 20 * 3600})
            with self.lessons._lock:
                for p in pend:
                    self.lessons.db.execute("UPDATE licoes SET revisado=1 WHERE id=?", (p["id"],))
                self.lessons.db.commit()
        elif aula and aula["quando"] >= lim and aula["novas"] and not self.s.agente_aprovar:
            linhas.append("\n📚 Aprendi:")
            linhas += [f"- {self.lessons.get(i)['licao']}" for i in aula["novas"] if self.lessons.get(i)]
        return "\n".join(linhas)

    # ------------------------------------------------------------------ agenda do agente
    def last_talk(self) -> float:
        ts = self.turns(time.time() - 3600)
        return max((float(t["quando"]) for t in ts), default=0.0)

    async def scheduled(self, now: datetime | None = None) -> None:
        now = now or datetime.now(self.tz)
        hoje = now.date().isoformat()
        h0 = self.s.agente_hora_aula
        if h0 <= now.hour < h0 + 3 and self.st.get("aula_dia") != hoje and self.alvos["ollama"].fora_desde is None \
                and time.time() - self.last_talk() > 600:
            self.st["aula_dia"] = hoje
            self.save()
            log.info("Aula começou")
            aula = await self.lesson(now)
            log.info("Aula terminou: %s", {k: v for k, v in aula.items() if k != "motivos"})
        hr = self.s.agente_hora_relatorio
        if hr >= 0 and now.hour == hr and self.st.get("relatorio_dia") != hoje:
            self.st["relatorio_dia"] = hoje
            await self.send(self.report(now))
            self.save()

    async def run(self) -> None:
        log.info("Agente vigia e professor ligado")
        while True:
            try:
                await self.check()
                await self.scheduled()
            except Exception as exc:  # nunca para de vigiar
                log.warning("Rodada do agente falhou: %s", exc, exc_info=True)
            await asyncio.sleep(60)


def _count(it) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


def restart_ollama_windows() -> bool:
    """Abre o Ollama de novo (só no Windows; nos outros sistemas o serviço cuida disso)."""
    if os.name != "nt":
        return False
    exe = shutil.which("ollama") or next((str(p) for p in (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",) if p.exists()), None)
    if not exe:
        return False
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([exe, "serve"], creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def spawn_agent() -> bool:
    """O servidor chama isto quando o agente parou: abre outro (escondido). A trava evita dois."""
    if os.name != "nt":
        return False
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "server")}
    subprocess.Popen([str(pyw if pyw.exists() else py), "-m", "sexta.agente"], cwd=str(ROOT), env=env,
                     creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def _single_instance() -> socket.socket | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def main() -> None:
    (ROOT / "logs").mkdir(exist_ok=True)
    h = RotatingFileHandler(ROOT / "logs" / "agente.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger("sexta")
    root.addHandler(h)
    root.setLevel(logging.INFO)
    if len(sys.argv) > 1 and sys.argv[1] in ("aula", "prova", "relatorio"):
        # Uso manual: python -m sexta.agente aula | prova | relatorio
        agent = Agent(Settings.from_env(ROOT / ".env"))
        coro = {"aula": agent.lesson, "prova": agent.exam}.get(sys.argv[1])
        if coro:
            print(json.dumps(asyncio.run(coro()), ensure_ascii=False, indent=1, default=str))
        else:
            print(agent.report())
        return
    lock = _single_instance()
    if lock is None:
        log.info("Outro agente já está rodando; este sai.")  # sem print: o pythonw não tem console
        return
    try:
        asyncio.run(Agent(Settings.from_env(ROOT / ".env")).run())
    finally:
        lock.close()


if __name__ == "__main__":
    main()
