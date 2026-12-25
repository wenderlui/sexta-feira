"""Cérebro único: a mesma memória, lembretes e rotina para o iPad e para o WhatsApp.

Junta as peças que vivem em módulos próprios (memoria, lembretes, agenda, encomendas, presenca, olhar)
e faz a rotina de fundo:

- lembretes na hora certa (iPad + WhatsApp de quem pediu);
- presença pelos celulares: quando todos saem, avisa no WhatsApp com o estado do carro e das câmeras e
  oferece armar/trancar; enquanto estão fora, avisa o que chegou e o que as câmeras viram;
- encomendas lidas do Gmail a cada 15 min;
- carro no frio: às 7h, se fizer menos de −5 °C e houver compromisso de manhã, pergunta no WhatsApp se
  liga o aquecimento 10 min antes da saída;
- revisão da memória às 21h30 ("hoje aprendi isto, está certo?") e resumo do dia às 23h50.

Nada aqui paga, compra ou manda mensagem para outras pessoas: só avisa os donos e faz o que eles
responderem "sim".
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

import httpx

from . import agenda as agenda_mod
from . import encomendas as enc_mod
from .lembretes import Reminders, split_items
from .esperto import SEM_MEMORIA
from .licoes import Lessons, parse_lesson_reply
from .memoria import SENSIVEL, TIPOS, Memory, ollama_embedder, parse_review_reply
from .olhar import CameraEyes
from .presenca import Presence, norm_mac, scan_async

log = logging.getLogger("sexta")

CONNECTIONS = ("gmail", "agenda", "presenca")
IP_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
MAC_RE = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")


class CheckError(Exception):
    pass


def parse_phones(text: str) -> list[dict]:
    """'Wender=AA:BB:CC:DD:EE:FF, Rafaela=10.0.0.23' → [{nome, mac}, {nome, ip}]"""
    out = []
    for part in re.split(r"[,;\n]+", text or ""):
        nome, _, alvo = part.partition("=")
        nome, alvo = nome.strip(), alvo.strip()
        if not nome or not alvo:
            continue
        if IP_RE.match(alvo):
            out.append({"nome": nome, "ip": alvo})
        elif MAC_RE.match(norm_mac(alvo)):
            out.append({"nome": nome, "mac": norm_mac(alvo)})
    return out


def _fn(name: str, desc: str, props: dict, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required or []}}}


MEMORY_TOOLS = [
    _fn("lembrar", "Guarda para sempre algo que a pessoa pediu para você lembrar (gosto, fato, rotina, pessoa, "
        "objetivo). Use quando ela disser 'lembra que...', 'guarda isso', 'anota que eu...'.",
        {"texto": {"type": "string", "description": "A lembrança em uma frase completa, ex.: 'O Wender é alérgico a camarão'."},
         "tipo": {"type": "string", "enum": list(TIPOS)}}, ["texto"]),
    _fn("esquecer", "Apaga da memória uma lembrança, quando a pessoa pedir para esquecer algo ou disser que está errado.",
        {"assunto": {"type": "string", "description": "Do que se trata, ex.: 'alergia a camarão'."}}, ["assunto"]),
    _fn("o_que_voce_sabe", "Diz o que você lembra sobre a pessoa ou um assunto (quando ela perguntar o que você sabe).",
        {"assunto": {"type": "string", "description": "Assunto, ou vazio para um resumo geral."}}),
]
RULE_TOOL = _fn("aprender_regra", "Guarda uma correção ou regra de como a pessoa quer que você responda ou faça "
                "daqui para frente. Use quando ela disser que está errado e ensinar o certo.",
                {"regra": {"type": "string", "description": "A regra em uma frase, ex.: 'Mostrar gasolina em galões e dólares'."}},
                ["regra"])
REMINDER_TOOL = _fn(
    "lembrete", "Cria, lista ou cancela lembretes ('me lembra amanhã às 9 de ligar pro médico', "
    "'toda segunda às 8 tirar o lixo', 'quais meus lembretes', 'cancela o lembrete do lixo').",
    {"acao": {"type": "string", "enum": ["criar", "ver", "cancelar"]},
     "texto": {"type": "string", "description": "O que lembrar (sem a parte do quando), ou o lembrete a cancelar."},
     "quando": {"type": "string", "description": "Quando, com as palavras da pessoa: 'amanhã às 9', 'daqui 20 minutos', 'toda segunda às 8'."},
     "para": {"type": "string", "description": "Para quem é o lembrete, se for para outra pessoa da casa (ex.: Rafaela) ou 'todos'."}},
    ["acao"])
SHOP_TOOL = _fn(
    "lista_compras", "Lista de compras da casa, compartilhada: adicionar, ver ou remover itens.",
    {"acao": {"type": "string", "enum": ["adicionar", "ver", "remover"]},
     "itens": {"type": "string", "description": "Itens separados por vírgula, ex.: 'leite, pão, 2 dúzias de ovos'. "
                                                 "Para limpar tudo use 'tudo'."}},
    ["acao"])
AGENDA_TOOL = _fn("agenda", "Compromissos da agenda (hoje ou nos próximos dias).",
                  {"dias": {"type": "integer", "description": "Quantos dias olhar: 1 = só hoje, 2 = hoje e amanhã, até 7."}})
PACKAGES_TOOL = _fn("encomendas", "Encomendas a caminho ou entregues há pouco (lidas dos e-mails das lojas).", {})
PRESENCE_TOOL = _fn("quem_esta_em_casa", "Quem está em casa agora (pelos celulares no Wi-Fi).", {})


def _hhmm(iso: str) -> str:
    return iso[11:16] if len(iso) >= 16 else ""


def _dia(iso: str, tz: ZoneInfo) -> str:
    d = datetime.fromisoformat(iso).astimezone(tz).date()
    hoje = datetime.now(tz).date()
    if d == hoje:
        return "hoje"
    if d == hoje + timedelta(days=1):
        return "amanhã"
    return ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][d.weekday()] + f" {d.day:02d}/{d.month:02d}"


class Brain:
    def __init__(self, settings, store, client: httpx.AsyncClient | None, data_dir: Path,
                 notify: Callable[..., Awaitable[dict]], ask: Callable[..., Awaitable[bool]],
                 hooks: dict[str, Callable[..., Awaitable[Any]]] | None = None,
                 memory: Memory | None = None, learn_delay: float = 120):
        self.s = settings
        self.store = store
        self.client = client
        self.data_dir = data_dir
        self.notify = notify
        self.ask = ask
        self.hooks = hooks or {}
        self.tz = ZoneInfo(settings.timezone)
        self.memory = memory or Memory(data_dir / "memoria.db",
                                       embed=ollama_embedder(client, settings.ollama_url, settings.embed_model) if client else None,
                                       chat=self._chat_json if client else None)
        self.reminders = Reminders(data_dir / "lembretes.json", settings.timezone)
        # lições que o agente professor escreve de madrugada (data/licoes.db)
        self.lessons = Lessons(data_dir / "licoes.db", embed=self.memory.embed)
        self.presence = Presence()
        self.eyes = CameraEyes(self._vision_many if client else None)
        self.learn_delay = learn_delay
        self._learn_tasks: dict[tuple[str, str], asyncio.Task] = {}
        self._state_path = data_dir / "cerebro.json"
        try:
            self.st: dict[str, Any] = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.st = {}
        self.agenda_cache: dict | None = None
        self.agenda_at = 0.0
        self.packages: dict | None = None
        self.packages_at = 0.0
        self.away_log: list[str] = []   # o que aconteceu enquanto todos estavam fora
        self._next_scan = 0.0

    # ------------------------------------------------------------------ estado
    def save(self) -> None:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.st, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self._state_path)
        except OSError as exc:
            log.warning("Cérebro: não consegui salvar o estado (%s)", exc)

    @property
    def people(self) -> list[str]:
        return [p.strip() for p in (self.s.pessoas or "").split(",") if p.strip()] or ["Wender"]

    def person(self, nome: str | None) -> str:
        """Nome como a memória guarda (Wender, Rafaela). Desconhecido → o primeiro dono."""
        n = (nome or "").strip()
        for p in self.people:
            if p.lower() == n.lower() or (n and p.lower().startswith(n.lower().split()[0])):
                return p
        return self.s.pessoa_tela if not n else n.split()[0].capitalize()

    # ------------------------------------------------------------------ IA local (Ollama)
    async def _chat_json(self, messages: list[dict], schema: dict | None) -> str:
        from .assistant import NUM_CTX  # mesmo num_ctx da conversa: o Ollama não recarrega o modelo
        body: dict[str, Any] = {"model": self.s.chat_model, "messages": messages, "stream": False,
                                "format": schema or "json", "keep_alive": f"{self.s.idle_minutes}m",
                                "options": {"temperature": 0, "num_ctx": NUM_CTX}}
        if self.s.chat_model.startswith("qwen3"):
            body["think"] = False
        r = await self.client.post(f"{self.s.ollama_url}/api/chat", json=body, timeout=120)
        r.raise_for_status()
        return r.json()["message"]["content"]

    async def _vision_many(self, images: list[str], prompt: str, schema: dict, num_ctx: int | None = None) -> str:
        body = {"model": self.s.vision_model, "stream": False, "format": schema, "keep_alive": "1m",
                "options": {"temperature": 0, **({"num_ctx": num_ctx} if num_ctx else {})},
                "messages": [{"role": "user", "content": prompt, "images": images}]}
        r = await self.client.post(f"{self.s.ollama_url}/api/chat", json=body, timeout=180)
        r.raise_for_status()
        return r.json()["message"]["content"]

    # ------------------------------------------------------------------ conexões
    def _conn(self, cid: str) -> dict:
        return self.store.connection(cid)

    def feeds(self) -> list[dict]:
        c = self._conn("agenda")
        return [{"nome": c.get(f"nome{i}") or ("Agenda" if i == 1 else "Agenda 2"), "url": c[f"ical{i}"]}
                for i in (1, 2) if c.get(f"ical{i}")]

    def phones(self) -> list[dict]:
        return parse_phones(self._conn("presenca").get("celulares", ""))

    def gmail(self) -> tuple[str, str] | None:
        c = self._conn("gmail")
        return (c["email"], c["password"]) if c.get("email") and c.get("password") else None

    async def check(self, cid: str) -> str:
        try:
            if cid == "gmail":
                g = self.gmail()
                if not g:
                    raise CheckError("falta o e-mail ou a senha de app")
                d = await self.refresh_packages(force=True)
                vem = [e for e in d["encomendas"] if e["status"] != "entregue"]
                return f"Gmail lido ({d['emails_lidos']} e-mails de lojas): {len(vem)} encomenda(s) a caminho."
            if cid == "agenda":
                if not self.feeds():
                    raise CheckError("falta o endereço iCal")
                d = await self.refresh_agenda(force=True)
                extra = f" ({'; '.join(d['erros'])})" if d.get("erros") else ""
                return f"Agenda lida: {len(d['eventos'])} compromisso(s) nos próximos 7 dias.{extra}"
            if cid == "presenca":
                phones = self.phones()
                if not phones:
                    raise CheckError("escreva Nome=endereço, ex.: Wender=AA:BB:CC:DD:EE:FF")
                seen = await scan_async(phones)
                self.presence.update([p["nome"] for p in phones], seen)
                if seen:
                    return "Vi agora no Wi-Fi: " + ", ".join(sorted(seen)) + "."
                return ("Salvo. Não vi nenhum celular agora: o iPhone às vezes dorme no Wi-Fi; "
                        "confira o endereço (Endereço privado do Wi-Fi: Fixo).")
        except CheckError:
            raise
        except Exception as exc:  # IMAP recusou, link errado etc.
            msg = str(exc) or exc.__class__.__name__
            if "AUTHENTICATIONFAILED" in msg.upper() or "Invalid credentials" in msg:
                msg = "o Gmail recusou: confira o e-mail e a senha de app"
            raise CheckError(msg[:200]) from exc
        raise CheckError("conexão desconhecida")

    # ------------------------------------------------------------------ dados
    async def refresh_agenda(self, force: bool = False) -> dict:
        feeds = self.feeds()
        if not feeds:
            return {"configurado": False, "eventos": [], "erros": []}
        if force or not self.agenda_cache or time.time() - self.agenda_at > 900:
            self.agenda_cache = await agenda_mod.fetch_agenda(self.client, feeds, self.s.timezone)
            self.agenda_at = time.time()
        return {"configurado": True, **self.agenda_cache}

    async def refresh_packages(self, force: bool = False) -> dict:
        g = self.gmail()
        if not g:
            return {"configurado": False, "encomendas": []}
        if force or not self.packages or time.time() - self.packages_at > 900:
            old = self.st.get("encomendas")
            d = await enc_mod.fetch_packages(g[0], g[1], self.tz)
            self.packages, self.packages_at = d, time.time()
            news = enc_mod.changes(old, d["encomendas"])
            self.st["encomendas"] = [{"id": e["id"], "status": e["status"]} for e in d["encomendas"]]
            self.save()
            for e in news:
                await self._package_news(e)
        return {"configurado": True, **self.packages}

    async def _package_news(self, e: dict) -> None:
        icon = {"saiu": "🚚", "entregue": "📦", "problema": "⚠️"}[e["status"]]
        quem = e.get("loja") or "Encomenda"
        txt = f"{icon} {quem}: {e.get('item') or 'pedido'} — {enc_mod.ROTULO.get(e['status'], e['status'])}"
        fora = self.presence.everyone_away
        if fora:
            self.away_log.append(txt)
        # No WhatsApp só quando estão fora de casa (ou se deu problema na entrega).
        await self.notify(txt, "encomenda", whatsapp=fora or e["status"] == "problema")

    # ------------------------------------------------------------------ contexto para a conversa
    async def context(self, query: str, pessoa: str, temas: set[str] | None = None) -> str:
        """temas: assuntos da conversa (WhatsApp); com eles, agenda, compras e encomendas só entram se combinarem."""
        cabe = lambda t: temas is None or t in temas
        parts = []
        regras = self.memory.rules(pessoa)
        if regras:
            parts.append("Regras que a pessoa te ensinou (siga sempre):\n" + "\n".join(f"- {r['texto']}" for r in regras))
        try:
            # Buscar por significado troca o modelo na placa de vídeo (~5 s). Quando o assunto já traz os dados
            # (carro, cripto, tempo…), a busca por palavras basta.
            mem = await self.memory.context(query, pessoa, semantico=not (temas and temas <= SEM_MEMORIA))
        except Exception as exc:
            log.info("Memória sem contexto agora: %s", exc)
            mem = ""
        if mem:
            parts.append(mem)
        try:
            lic = await self.lessons.context(query)
        except Exception as exc:  # banco ocupado pelo agente etc.: segue sem as lições
            log.info("Lições indisponíveis agora: %s", exc)
            lic = ""
        if lic:
            parts.append(lic)
        parts.append(f"Quem está falando agora: {pessoa}. Pessoas da casa: {', '.join(self.people)}.")
        try:
            ev = agenda_mod.today((self.agenda_cache or {}).get("eventos", []), self.s.timezone)
            if ev and cabe("lembretes"):
                parts.append("Agenda de hoje: " + "; ".join(
                    f"{'dia todo' if e['dia_todo'] else _hhmm(e['inicio'])} {e['titulo']}"
                    + (f" ({e['agenda']})" if e.get("agenda") else "") for e in ev[:6]))
        except Exception:
            pass
        pend = [r for r in self.reminders.pending(pessoa)
                if datetime.fromisoformat(r["quando"]) <= datetime.now(self.tz) + timedelta(hours=24)]
        if pend and cabe("lembretes"):
            parts.append("Lembretes nas próximas 24 h: " + "; ".join(
                f"{_dia(r['quando'], self.tz)} {_hhmm(r['quando'])} {r['texto']}" for r in pend[:5]))
        if self.reminders.lista and cabe("compras"):
            parts.append(f"Lista de compras tem {len(self.reminders.lista)} itens.")
        vem = [e for e in (self.packages or {}).get("encomendas", []) if e["status"] != "entregue"]
        if vem and cabe("encomendas"):
            parts.append("Encomendas a caminho: " + "; ".join(
                f"{e.get('loja')}: {e.get('item') or 'pedido'} ({enc_mod.ROTULO.get(e['status'])}"
                + (f", previsão {e['previsao']}" if e.get("previsao") else "") + ")" for e in vem[:4]))
        return "\n".join(parts)

    def tools(self) -> list[dict]:
        out = [*MEMORY_TOOLS, REMINDER_TOOL, SHOP_TOOL]
        if self.feeds():
            out.append(AGENDA_TOOL)
        if self.gmail():
            out.append(PACKAGES_TOOL)
        if self.phones():
            out.append(PRESENCE_TOOL)
        return out

    def rule_tools(self) -> list[dict]:
        return [RULE_TOOL]

    TOOL_NAMES = {"aprender_regra", "lembrar", "esquecer", "o_que_voce_sabe", "lembrete", "lista_compras", "agenda", "encomendas",
                  "quem_esta_em_casa"}

    async def run_tool(self, name: str, args: dict, pessoa: str) -> str:
        try:
            return await self._run_tool(name, args or {}, pessoa)
        except ValueError as exc:
            return str(exc)
        except Exception as exc:
            log.warning("Ferramenta %s falhou: %s", name, exc)
            return f"Não consegui agora ({exc.__class__.__name__})."

    async def _run_tool(self, name: str, a: dict, pessoa: str) -> str:
        if name == "lembrar":
            r = await self.memory.remember(str(a.get("texto", "")), pessoa, str(a.get("tipo") or "fato"),
                                           "pedido", confirmado=True)
            return {"nova": "Guardado.", "igual": "Isso eu já sabia (reforcei).",
                    "atualizou": f"Atualizei (antes: {r.get('antiga', '')}).",
                    "recusada": f"Não guardei: {r.get('motivo', '')}."}[r["acao"]]
        if name == "aprender_regra":
            r = await self.memory.remember(str(a.get("regra") or a.get("texto") or ""), pessoa, "regra", "correção", confirmado=True)
            return f"Não guardei: {r.get('motivo', '')}." if r["acao"] == "recusada" else "Regra guardada. Vou seguir daqui para frente."
        if name == "esquecer":
            hits = await self.memory.search(str(a.get("assunto", "")), pessoa, k=3, min_score=0.3)
            if not hits:
                return "Não achei nada parecido na memória."
            self.memory.set_active(hits[0]["id"], False)
            return f"Esqueci: {hits[0]['texto']}"
        if name == "o_que_voce_sabe":
            q = str(a.get("assunto") or "").strip()
            items = await self.memory.search(q, pessoa, k=8, min_score=0.3) if q else self.memory.profile(pessoa, 12)
            return "\n".join(f"- {m['texto']}" for m in items) or "Ainda não sei nada sobre isso."
        if name == "lembrete":
            acao = a.get("acao", "ver")
            if acao == "criar":
                para = self.person(a["para"]) if a.get("para") and str(a["para"]).lower() != "todos" else (
                    "todos" if a.get("para") else pessoa)
                item = self.reminders.add(str(a.get("texto", "")), str(a.get("quando", "")), pessoa, para)
                rep = f", repetindo ({item['repetir']})" if item.get("repetir") else ""
                quem = "" if para == pessoa else f" para {para}"
                return f"Lembrete criado{quem}: {item['texto']} — {_dia(item['quando'], self.tz)} às {_hhmm(item['quando'])}{rep}."
            if acao == "cancelar":
                it = self.reminders.cancel(str(a.get("texto", "")))
                return f"Cancelei: {it['texto']}." if it else "Não achei esse lembrete."
            pend = self.reminders.pending(pessoa)
            return "\n".join(f"- {_dia(r['quando'], self.tz)} {_hhmm(r['quando'])}: {r['texto']}" for r in pend[:10]) \
                or "Nenhum lembrete marcado."
        if name == "lista_compras":
            acao = a.get("acao", "ver")
            itens = split_items(str(a.get("itens", "")))
            if acao == "adicionar":
                novos = self.reminders.shop_add(itens, pessoa)
                return (f"Coloquei na lista: {', '.join(novos)}." if novos else "Já estava tudo na lista.") \
                    + f" A lista tem {len(self.reminders.lista)} itens."
            if acao == "remover":
                fora = self.reminders.shop_remove(itens)
                return f"Tirei: {', '.join(fora)}." if fora else "Não achei esses itens na lista."
            return ("Lista de compras: " + ", ".join(x["item"] for x in self.reminders.lista)) \
                if self.reminders.lista else "A lista de compras está vazia."
        if name == "agenda":
            dias = max(1, min(7, int(a.get("dias") or 1)))
            d = await self.refresh_agenda()
            limite = (datetime.now(self.tz).date() + timedelta(days=dias)).isoformat()
            ev = [e for e in d["eventos"] if e["inicio"][:10] < limite]
            return "\n".join(f"- {_dia(e['inicio'], self.tz)} {'dia todo' if e['dia_todo'] else _hhmm(e['inicio'])}: "
                             f"{e['titulo']}" + (f" ({e['agenda']})" if e.get("agenda") else "")
                             + (f" em {e['local']}" if e.get("local") else "") for e in ev[:15]) \
                or "Nada na agenda nesses dias."
        if name == "encomendas":
            d = await self.refresh_packages()
            return "\n".join(f"- {e.get('loja')}: {e.get('item') or 'pedido'} — {enc_mod.ROTULO.get(e['status'])}"
                             + (f", previsão {e['previsao']}" if e.get("previsao") else "")
                             for e in d["encomendas"][:10]) or "Nenhuma encomenda nos e-mails das últimas 3 semanas."
        if name == "quem_esta_em_casa":
            st = self.presence.status()
            if not st["pessoas"]:
                return "Ainda não olhei os celulares."
            return "; ".join(f"{p['nome']}: {'em casa' if p['em_casa'] else 'fora'}" for p in st["pessoas"])
        return "Ferramenta desconhecida."

    # ------------------------------------------------------------------ depois de cada conversa
    def after_turn(self, pessoa: str, canal: str, pergunta: str, resposta: str, ms: int | None = None,
                   ferramentas: list[str] | None = None) -> None:
        """Guarda a conversa e, 2 min depois da última fala, aprende o que valer a pena (uma vez por conversa)."""
        try:
            self.memory.log_turn(pessoa, canal, "user", pergunta)
            if resposta:
                self.memory.log_turn(pessoa, canal, "assistant", resposta, ms, ferramentas)
        except Exception as exc:
            log.info("Memória: conversa não registrada (%s)", exc)
            return
        key = (pessoa, canal)
        old = self._learn_tasks.get(key)
        if old and not old.done():
            old.cancel()
        try:
            self._learn_tasks[key] = asyncio.get_running_loop().create_task(self._learn_later(pessoa, canal))
        except RuntimeError:
            pass

    async def _learn_later(self, pessoa: str, canal: str) -> None:
        await asyncio.sleep(self.learn_delay)
        conversa = self.memory.recent_history(pessoa, canal, minutes=40, n=12)
        novas = await self.memory.learn(pessoa, conversa, fonte=canal)
        if novas:
            log.info("Memória aprendeu %d coisa(s) de %s", len(novas), pessoa)

    def lesson_reply(self, texto: str) -> str | None:
        """Resposta à revisão das lições do agente ('lições ok' / 'lições tira 2'). None se não for isso."""
        r = parse_lesson_reply(texto)
        if not r:
            return None
        rev = self.lessons.meta("revisao") or {}
        ids = [i for i in rev.get("ids", []) if self.lessons.get(i)] if rev.get("ate", 0) >= time.time() else []
        if not ids:
            return "Não tenho lições esperando resposta agora. Elas ficam em Ajustes › AGENTE."
        self.lessons.meta("revisao", None)
        tirar = [ids[n - 1] for n in r.get("numeros", []) if 1 <= n <= len(ids)] if r["acao"] == "recusar" else []
        for lid in ids:
            self.lessons.set_state(lid, "recusada" if lid in tirar else "ativa")
        if r["acao"] == "recusar" and not tirar:
            return "Não achei esses números; aprovei todas."
        ok = len(ids) - len(tirar)
        return f"📚 Combinado: {ok} lição(ões) valendo" + (f" e {len(tirar)} descartada(s)." if tirar else ".")

    def review_reply(self, pessoa: str, texto: str) -> str | None:
        """Resposta à revisão da noite ('ok' / 'esquece 2') ou das lições. None se não for isso."""
        lic = self.lesson_reply(texto)
        if lic:
            return lic
        rev = (self.st.get("revisao") or {}).get(pessoa)
        if not rev or rev.get("ate", 0) < time.time():
            return None
        r = parse_review_reply(texto)
        if not r:
            return None
        ids = rev["ids"]
        self.st["revisao"].pop(pessoa, None)
        self.save()
        if r["acao"] == "confirmar":
            self.memory.confirm(ids)
            return "👍 Guardado. Obrigada!"
        tirar = [ids[n - 1] for n in r["numeros"] if 1 <= n <= len(ids)]
        for mid in tirar:
            self.memory.set_active(mid, False)
        self.memory.confirm([i for i in ids if i not in tirar])
        return f"🗑️ Esqueci {len(tirar)} e guardei o resto." if tirar else "Não achei esses números; guardei tudo."

    # ------------------------------------------------------------------ câmeras
    async def saw_camera(self, cam_id: str, nome: str, jpeg: bytes) -> dict | None:
        ev = await self.eyes.look(cam_id, nome, jpeg)
        if not ev or not CameraEyes.important(ev):
            return ev
        txt = CameraEyes.text(ev)
        fora = self.presence.everyone_away
        if fora:
            self.away_log.append(txt)
        await self.notify(txt, "camera", whatsapp=fora)
        return ev

    # ------------------------------------------------------------------ rotina de fundo
    async def loop(self) -> None:
        await asyncio.sleep(45)
        while True:
            try:
                await self.tick()
            except Exception as exc:  # nunca derruba o servidor
                log.warning("Rotina do cérebro falhou: %s", exc)
            await asyncio.sleep(60)

    async def tick(self, now: datetime | None = None) -> None:
        now = now or datetime.now(self.tz)
        await self._reminders_due(now)
        await self._run_scheduled(now)
        if self.phones() and time.time() >= self._next_scan:
            self._next_scan = time.time() + 120
            await self._presence()
        for name, fn in (("agenda", self.refresh_agenda), ("encomendas", self.refresh_packages)):
            try:
                await fn()
            except Exception as exc:
                log.info("%s sem leitura agora: %s", name.capitalize(), exc)
        await self._cold_car(now)
        await self._review(now)
        await self._day_summary(now)

    async def _reminders_due(self, now: datetime) -> None:
        for r in self.reminders.due(now):
            quem = r.get("pessoa")
            de = f" (de {quem})" if quem and quem != r["para"] and r["para"] != "todos" else ""
            await self.notify(f"⏰ Lembrete{de}: {r['texto']}", "lembrete",
                              para="donos" if r["para"] == "todos" else r["para"])

    async def _run_scheduled(self, now: datetime) -> None:
        jobs = self.st.get("agendado") or []
        keep = []
        for j in jobs:
            if datetime.fromisoformat(j["quando"]) > now:
                keep.append(j)
                continue
            if j["acao"] == "aquecer" and "car_cmd" in self.hooks:
                try:
                    await self.hooks["car_cmd"]("ligar", int(j.get("c", 26)))
                    await self.notify(f"🔥 Liguei o aquecimento do carro ({j.get('c', 26)} °C). Boa saída!", "carro")
                except Exception as exc:
                    await self.notify(f"⚠️ Não consegui ligar o aquecimento do carro: {exc}", "carro")
        if len(keep) != len(jobs):
            self.st["agendado"] = keep
            self.save()

    async def _presence(self) -> None:
        phones = self.phones()
        seen = await scan_async(phones)
        for ev in self.presence.update([p["nome"] for p in phones], seen):
            await self.presence_event(ev)

    async def presence_event(self, ev: dict) -> None:
        if ev["tipo"] == "todos_sairam":
            self.away_log = []
            partes, fazer = ["🚪 Todo mundo saiu de casa."], []
            car = await self._safe("car_status")
            if car and car.get("travado") is False:
                partes.append("O carro está DESTRANCADO.")
                fazer.append("trancar")
            elif car and car.get("travado"):
                partes.append("Carro trancado 🔒.")
            cams = await self._safe("cameras")
            sist = (cams or {}).get("sistemas") or []
            if sist and not any(s.get("armado") for s in sist):
                partes.append("As câmeras estão desarmadas.")
                fazer.append("armar")
            elif sist:
                partes.append("Câmeras armadas 📷.")
            vem = [e for e in (self.packages or {}).get("encomendas", []) if e["status"] in ("saiu", "enviado")]
            if vem:
                partes.append(f"Tem {len(vem)} encomenda(s) a caminho: eu aviso quando chegar.")
            texto = " ".join(partes)
            if fazer:
                acoes = " e ".join({"trancar": "tranque o carro", "armar": "arme as câmeras"}[f] for f in fazer)
                await self.ask(f"saida-{int(time.time())}", f"{texto}\nQuer que eu {acoes}?",
                               lambda sim, pessoa: self._on_leave_answer(sim, fazer), validade_min=120)
            else:
                await self.notify(texto, "casa")
        elif ev["tipo"] == "alguem_chegou":
            quem = ev.get("pessoa") or "Alguém"
            if self.away_log:
                resumo = "\n".join(f"• {x}" for x in self.away_log[-8:])
                await self.notify(f"🏠 {quem} chegou. Enquanto vocês estavam fora:\n{resumo}", "casa", whatsapp=False)
            self.away_log = []

    async def _on_leave_answer(self, sim: bool, fazer: list[str]) -> str:
        if not sim:
            return "👌 Deixei como está."
        feito, erros = [], []
        for f in fazer:
            try:
                if f == "trancar":
                    await self.hooks["car_cmd"]("travar", 22)
                    feito.append("carro trancado 🔒")
                elif f == "armar":
                    await self.hooks["arm"](True)
                    feito.append("câmeras armadas 📷")
            except Exception as exc:
                erros.append(f"{f}: {exc}")
        return ("✅ " + ", ".join(feito) + "." if feito else "") + (" ⚠️ Não consegui: " + "; ".join(erros) if erros else "")

    async def _safe(self, hook: str, *args):
        fn = self.hooks.get(hook)
        if not fn:
            return None
        try:
            return await fn(*args)
        except Exception as exc:
            log.info("%s indisponível: %s", hook, exc)
            return None

    async def _cold_car(self, now: datetime) -> None:
        """Às 7h: frio forte + compromisso de manhã → pergunta se liga o aquecimento 10 min antes de sair."""
        hoje = now.date().isoformat()
        if not (7 <= now.hour < 9) or self.st.get("frio") == hoje or not self.feeds():
            return
        self.st["frio"] = hoje
        self.save()
        w = await self._safe("weather")
        day = next((d for d in (w or {}).get("days", []) if d.get("date") == hoje), None)
        tmin = min([t for t in ((day or {}).get("min"), (w or {}).get("temperature")) if t is not None], default=None)
        if tmin is None or tmin >= self.s.carro_frio_c:
            return
        ev = agenda_mod.first_timed_today((self.agenda_cache or {}).get("eventos", []), self.s.timezone, now)
        if not ev:
            return
        inicio = datetime.fromisoformat(ev["inicio"]).astimezone(self.tz)
        saida = inicio - timedelta(minutes=self.s.saida_min)
        ligar = saida - timedelta(minutes=10)
        if ligar <= now:
            return
        texto = (f"🥶 Hoje faz {round(tmin)} °C e você tem \"{ev['titulo']}\" às {inicio:%H:%M}. "
                 f"Quer que eu ligue o aquecimento do carro às {ligar:%H:%M} (10 min antes de sair às {saida:%H:%M})?")

        async def fazer(sim: bool, pessoa: str) -> str:
            if not sim:
                return "👌 Tudo bem, não ligo."
            self.st.setdefault("agendado", []).append({"quando": ligar.isoformat(), "acao": "aquecer", "c": 26})
            self.save()
            return f"👍 Combinado: ligo o aquecimento às {ligar:%H:%M}."

        await self.ask(f"frio-{hoje}", texto, fazer, validade_min=max(10, int((ligar - now).total_seconds() // 60)))

    async def _review(self, now: datetime) -> None:
        hoje = now.date().isoformat()
        if not (now.hour == 21 and now.minute >= 30 or now.hour == 22) or self.st.get("revisao_dia") == hoje:
            return
        self.st["revisao_dia"] = hoje
        since = time.time() - 26 * 3600
        for p in self.people:
            itens = [m for m in self.memory.pending_review(since, p) if m["pessoa"] == p][:8]
            if not itens:
                continue
            linhas = "\n".join(f"{i}. {m['texto']}" for i, m in enumerate(itens, 1))
            await self.notify(f"🧠 {p}, hoje aprendi isto:\n{linhas}\n\nEstá certo? Responda *ok* ou *esquece 2* "
                              "(os números errados).", "memoria", para=p)
            self.memory.mark_reviewed([m["id"] for m in itens])
            self.st.setdefault("revisao", {})[p] = {"ids": [m["id"] for m in itens], "ate": time.time() + 12 * 3600}
        self.save()

    async def _day_summary(self, now: datetime) -> None:
        hoje = now.date().isoformat()
        if not (now.hour == 23 and now.minute >= 50) or self.st.get("resumo_dia") == hoje:
            return
        self.st["resumo_dia"] = hoje
        self.save()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        for p in self.people:
            await self.memory.summarize_day(p, start, f"{now.day:02d}/{now.month:02d}")

    # ------------------------------------------------------------------ para a tela
    def camera_news(self, limit: int = 20) -> list[dict]:
        return list(reversed(self.eyes.events[-limit:]))
