"""Servidor da Sexta-feira: API do painel + app web do iPad."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles

from . import defi, onchain, providers, system
from .assistant import COMANDO, Assistant, wants_vision
from .cache import TTLCache
from .config import Settings
from .speech import Transcriber
from .tts import Speaker
from .store import Store
from .home import CATALOG, CATALOG_BY_ID, Home, HomeError
from .cameras import Alerts, Watchman
from .inbox import Inbox
from . import market, news as news_mod
from . import recibo
from .fuel import FuelLog, RefuelLog, price_at, summary as fuel_summary, week_summary
from . import vigias, news_rank, saude, cerebro
from .bot import BotError
import base64
import binascii
import json
import secrets
from fastapi.responses import FileResponse, StreamingResponse


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    image: str | None = None  # JPEG em base64 (sem o prefixo data:)
    pessoa: str | None = Field(default=None, max_length=40)  # quem fala no iPad (padrão: SEXTA_PESSOA_TELA)

class TtsRequest(BaseModel):
    text: str


EDGE_VOICES = {
    "pt-BR-FranciscaNeural": "Francisca (feminina)",
    "pt-BR-ThalitaMultilingualNeural": "Thalita (feminina)",
    "pt-BR-AntonioNeural": "Antonio (masculina)",
}
KOKORO_VOICES = {"pf_dora": "Dora (feminina)", "pm_alex": "Alex (masculina)", "pm_santa": "Santa (masculina)"}


class Prefs(BaseModel):
    tts_engine: str | None = Field(default=None, pattern="^(edge|kokoro)$")
    edge_voice: str | None = None
    tts_voice: str | None = None
    tts_speed: float | None = Field(default=None, ge=0.8, le=1.3)


class ConnectionIn(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)


class DeviceAction(BaseModel):
    action: str = Field(pattern="^(ligar|desligar|alternar|brilho|temperatura)$")
    value: float | None = None


class CameraEvent(BaseModel):
    camera: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.\- ]+$")
    image: str | None = Field(default=None, max_length=8_000_000)  # JPEG em base64, opcional


class CameraRule(BaseModel):
    start: str | None = None
    end: str | None = None
    objects: list[str] | None = None
    enabled: bool | None = None


class ClientLog(BaseModel):
    msg: str


class ClimaIn(BaseModel):
    id: str = Field(max_length=120)
    fase: str = Field(pattern="^(inicio|fim|cancelado|vigor)$")
    rotulo: str = Field(default="", max_length=80)
    icone: str = Field(default="", max_length=8)
    oficial: bool = False
    inicio: str | None = Field(default=None, max_length=40)
    fim: str | None = Field(default=None, max_length=40)


class InboxIn(BaseModel):
    texto: str = Field(default="", max_length=4000)
    de: str = Field(default="", max_length=60)
    link: str = Field(default="", max_length=500)
    imagem: str | None = Field(default=None, max_length=8_000_000)  # JPEG/PNG em base64
    tipo: str = Field(default="nota", pattern="^(nota|lembrete|link|foto|compra|alerta|clima|cripto)$")
    fixar: bool = False
    clima: ClimaIn | None = None  # alerta de clima do bot: começo e fim do evento


class WalletIn(BaseModel):
    itens: list[dict] = Field(default_factory=list, max_length=100)
    precos: dict[str, float] | None = None  # preço médio (US$) das moedas que vêm dos endereços


MAX_CITIES = 6


class CityIn(BaseModel):
    nome: str = Field(max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    tz: str | None = Field(default=None, max_length=60)


class CitiesIn(BaseModel):
    cidades: list[CityIn] = Field(max_length=20)


class WalletViewIn(BaseModel):
    ocultos: list[str] = Field(default_factory=list, max_length=300)
    min_usd: float = Field(default=1.0, ge=0, le=1_000_000)


class AddressesIn(BaseModel):
    enderecos: list[dict] = Field(default_factory=list, max_length=10)


class WidgetsIn(BaseModel):
    cameras: list[str] = Field(default_factory=list, max_length=4)


class InboxPatch(BaseModel):
    visto: bool | None = None
    fixado: bool | None = None




def _setup_logging() -> None:
    log = logging.getLogger("sexta")
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)


LOG_DIR = Path(__file__).resolve().parents[2] / "logs"


def _keep_last_audio(audio: bytes, content_type: str) -> None:
    # Guarda só o último áudio recebido, no próprio PC, para diagnóstico (logs/ não vai pro Git).
    if not LOG_DIR.is_dir():
        return
    ext = "webm" if "webm" in content_type else "wav" if "wav" in content_type else "mp4"
    try:
        (LOG_DIR / f"ultimo-audio.{ext}").write_bytes(audio)
    except OSError:
        pass


def _apply_prefs(settings: Settings, prefs: dict) -> None:
    for key in ("tts_engine", "edge_voice", "tts_voice", "tts_speed"):
        if prefs.get(key) is not None:
            setattr(settings, key, prefs[key])


WEB_DIR = Path(__file__).resolve().parents[2] / "web"


class NewsTap(BaseModel):
    titulo: str = Field(max_length=400)
    fonte: str = Field("", max_length=120)


class ConversaIn(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)
    pessoa: str = Field(default="", max_length=40)
    canal: str = Field(default="whatsapp", pattern=r"^[a-z]{2,16}$")


class AbasteceuIn(BaseModel):
    texto: str = Field(default="", max_length=1000)
    imagem: str | None = Field(default=None, max_length=12_000_000)


class LeituraIn(BaseModel):
    atualizado: str = Field(max_length=40)
    combustivel: float = Field(ge=0, le=100)
    hodometro_km: float | None = None


class RegistroIn(BaseModel):
    pergunta: str = Field(default="", max_length=4000)
    resposta: str = Field(min_length=1, max_length=8000)
    pessoa: str = Field(default="", max_length=40)
    canal: str = Field(default="whatsapp", pattern=r"^[a-z]{2,16}$")


class MemoriaIn(BaseModel):
    texto: str = Field(min_length=1, max_length=400)
    tipo: str = "fato"
    pessoa: str = Field(default="", max_length=40)


class LicaoPatch(BaseModel):
    estado: str | None = None  # pendente | ativa | recusada
    licao: str | None = Field(default=None, max_length=400)


class MemoriaPatch(BaseModel):
    texto: str | None = Field(default=None, max_length=400)
    tipo: str | None = None
    pessoa: str | None = Field(default=None, max_length=40)
    ativo: bool | None = None


class LembreteIn(BaseModel):
    texto: str = Field(default="", max_length=200)
    quando: str = Field(min_length=1, max_length=120)
    para: str = Field(default="", max_length=40)
    pessoa: str = Field(default="", max_length=40)


class ComprasIn(BaseModel):
    itens: str = Field(min_length=1, max_length=500)
    pessoa: str = Field(default="", max_length=40)


class PresencaIn(BaseModel):
    pessoa: str = Field(min_length=1, max_length=40)
    estado: str = Field(pattern=r"^(chegou|saiu)$")


class AnswerIn(BaseModel):
    id: str = Field(max_length=80)
    resposta: bool
    pessoa: str = Field("", max_length=60)


def create_app(
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    web_dir: Path = WEB_DIR,
    search=None,
    news=None,
    transcriber: Transcriber | None = None,
    speaker: Speaker | None = None,
    store: Store | None = None,
    alerts: Alerts | None = None,
    inbox: Inbox | None = None,
    fuel_log: FuelLog | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = store or Store()
    _apply_prefs(settings, store.prefs)
    _setup_logging()
    cache = TTLCache()
    state: dict = {}
    ears = transcriber or Transcriber(settings)
    mouth = speaker or Speaker(settings)
    inbox = inbox or Inbox()
    fuel_log = fuel_log or FuelLog()
    refuel_log = RefuelLog(fuel_log.path.with_name("abastecimentos.json"))
    fresh = {"tentou": 0.0, "falhas": 0, "dia": "", "total": 0, "paradas": 0}

    async def _reaper():
        log = logging.getLogger("sexta")
        while True:
            await asyncio.sleep(60)
            try:
                if await asyncio.to_thread(ears.unload_if_idle, settings.idle_minutes * 60):
                    log.info("Whisper em espera (fora da placa de vídeo)")
            except Exception as exc:  # nunca derruba o servidor
                log.warning("Falha ao liberar o Whisper: %s", exc)

    async def _car_watch():
        # Lê o carro a cada 15 min, mesmo com o iPad apagado, para o gasto de combustível do dia.
        await asyncio.sleep(30)
        while True:
            try:
                if state["home"].bot():
                    await car()
            except Exception as exc:  # bot fora do ar etc.: tenta de novo depois
                logging.getLogger("sexta").info("Carro sem leitura agora: %s", exc)
            try:
                await _car_fresh()
            except Exception as exc:
                logging.getLogger("sexta").info("O carro não respondeu ao pedido da hora: %s", exc)
            await asyncio.sleep(900)

    async def _car_fresh(agora: datetime | None = None) -> bool:
        """Pede o estado ao carro (isso acorda o carro).
        Em uso (destrancado ou motor ligado: alguém vai usar ou está usando): a cada volta de 15 min, a qualquer hora.
        Parado e trancado: de hora em hora, das 6h às 23h, só com a bateria de 12 V boa.
        Esquecido destrancado (4 leituras sem ligar nem gastar): volta ao ritmo do carro parado.
        Para até amanhã depois de 3 falhas ou 30 pedidos no dia, para não estourar o limite da Hyundai."""
        cada = settings.car_fresh_min * 60
        agora = agora or datetime.now(ZoneInfo(settings.timezone))
        bot = state["home"].bot()
        if cada <= 0 or not bot:
            return False
        if fresh["dia"] != agora.date().isoformat():
            fresh.update(dia=agora.date().isoformat(), falhas=0, total=0)
        folga = 300  # a volta é a cada 15 min: não deixa passar para 1h15
        antes = await car()
        em_uso = bool(antes.get("motor")) or antes.get("travado") is False
        if not em_uso:
            fresh["paradas"] = 0
        em_uso = em_uso and (bool(antes.get("motor")) or fresh["paradas"] < 4)
        if em_uso:
            cada = min(cada, 900)
        elif not 6 <= agora.hour < 23:
            return False
        if fresh["falhas"] >= 3 or fresh["total"] >= 30 or agora.timestamp() - fresh["tentou"] < cada - folga:
            return False
        if fuel_log.rows:
            ultima = datetime.fromisoformat(fuel_log.rows[-1]["t"].replace("Z", "+00:00"))
            if (agora - ultima).total_seconds() < cada - folga:
                return False
        bateria = antes.get("bateria_12v")
        if not em_uso and bateria is not None and bateria < settings.car_fresh_bat:
            return False
        fresh["tentou"] = agora.timestamp()
        fresh["total"] += 1
        try:
            data = await bot.json("/carro/atualizar", method="POST", timeout=170)
        except BotError:
            fresh["falhas"] += 1
            raise
        fresh["falhas"] = 0
        parado = not data.get("motor") and data.get("combustivel") == antes.get("combustivel")
        fresh["paradas"] = fresh["paradas"] + 1 if parado else 0
        fuel_log.record(data)
        _forget("car")
        return True

    app_car_fresh = _car_fresh

    async def _cam_watch():
        # De hora em hora: foto nova da Sala e do Quarto só para o painel.
        if settings.camera_snap <= 0:
            return
        await asyncio.sleep(120)
        while True:
            try:
                if state["home"].bot():
                    await app.state.snap_widget_cams()
            except Exception as exc:  # bot fora do ar etc.
                logging.getLogger("sexta").info("Câmeras sem foto nova agora: %s", exc)
            await asyncio.sleep(settings.camera_snap)

    async def _agent_watch():
        # O agente vigia roda à parte (python -m sexta.agente). Se ele parar, o servidor abre outro (só no Windows).
        if os.environ.get("SEXTA_AGENTE_AUTO", "1") == "0":
            return
        from .agente import spawn_agent
        await asyncio.sleep(90)
        while True:
            try:
                st = _agent_status()
                if time.time() - float(st.get("atualizado") or 0) > 600 and await asyncio.to_thread(spawn_agent):
                    logging.getLogger("sexta").info("Agente vigia estava parado: abri de novo")
            except Exception as exc:
                logging.getLogger("sexta").info("Não consegui abrir o agente: %s", exc)
            await asyncio.sleep(600)

    vstate = vigias.VigiaState(store.path.parent / "vigias.json")

    async def notify(texto: str, tipo: str = "aviso", whatsapp: bool = True, de: str = "Sexta-feira",
                     para: str = "donos") -> dict:
        """Avisa na tela do iPad (recado) e, se pedir, no WhatsApp dos donos pelo bot."""
        item = inbox.add(texto, de, kind=tipo)
        sent = False
        if whatsapp:
            bot = state["home"].bot() if state.get("home") else None
            if bot:
                try:
                    await bot.avisar(texto, para)
                    sent = True
                except Exception as exc:  # bot fora do ar ou versão antiga sem /avisar
                    logging.getLogger("sexta").info("Aviso no WhatsApp falhou: %s", exc)
        return {"recado": item["id"], "whatsapp": sent}

    # Perguntas sim/não feitas no WhatsApp (pelo bot): id → {quando, ate, fazer(resposta, pessoa) → texto}
    questions: dict[str, dict] = {}

    async def ask(pergunta_id: str, texto: str, fazer, validade_min: int = 60, para: str = "donos") -> bool:
        """Pergunta no WhatsApp; quando um dono responder, roda `fazer(sim: bool, pessoa: str)` e o bot
        responde o texto que ela devolver. Sem bot, a pergunta vira só um recado no iPad."""
        questions[pergunta_id] = {"ate": time.time() + validade_min * 60, "fazer": fazer}
        bot = state["home"].bot() if state.get("home") else None
        inbox.add(texto, "Sexta-feira", kind="pergunta")
        if not bot:
            return False
        try:
            await bot.perguntar(texto, pergunta_id, para, validade_min)
            return True
        except Exception as exc:
            logging.getLogger("sexta").info("Pergunta no WhatsApp falhou: %s", exc)
            return False

    async def _vigias():
        # A cada 10 min: Aave (fator de saúde) e combustível (abasteça hoje/amanhã).
        log = logging.getLogger("sexta")
        await asyncio.sleep(90)
        while True:
            try:
                if _addresses():
                    chain = await _holdings()
                    for a in vigias.aave_decide(vstate.data, chain.get("aave") or [],
                                                settings.aave_warn, settings.aave_danger):
                        await notify(a["texto"], "aave")
                        log.info("Aviso da Aave: %s", a["texto"])
            except Exception as exc:
                log.info("Vigia da Aave sem leitura agora: %s", exc)
            try:
                f = _fuel()
                tz = ZoneInfo(settings.timezone)
                today = datetime.now(tz).date().isoformat()
                last = (f.get("abastecimentos") or [{}])[-1].get("quando")
                msg = vigias.fuel_decide(vstate.data, f.get("previsao"), today, last)
                if msg and datetime.now(tz).hour >= 7:
                    await notify(msg, "carro")
                elif msg:  # de madrugada não avisa: deixa para depois das 7h
                    vstate.data["combustivel"].pop("dia", None)
            except Exception as exc:
                log.info("Vigia do combustível falhou: %s", exc)
            # cópia de segurança: uma por noite, depois das 3h
            try:
                now = datetime.now(ZoneInfo(settings.timezone))
                if now.hour >= 3 and vstate.data.get("backup") != now.date().isoformat():
                    out = await saude.backup_async(store.path.parent, [Path(settings.bot_dir)], store.path.parent / "backups")
                    vstate.data["backup"] = now.date().isoformat()
                    log.info("Cópia de segurança: %s", out.name)
            except Exception as exc:
                log.warning("Cópia de segurança falhou: %s", exc)
            vstate.save()
            await asyncio.sleep(600)

    async def _warm():
        log = logging.getLogger("sexta")
        # IA e Whisper sobem juntos, enquanto a pessoa ainda está falando.
        async def chat():
            try:
                await state["assistant"].warm_up()
                log.info("Modelo %s carregado na GPU", settings.chat_model)
            except Exception as exc:  # Ollama ainda subindo etc.: não impede o painel
                log.warning("IA não pré-carregou: %s", exc)

        async def whisper():
            if not hasattr(ears, "warm_up"):
                return
            try:
                if not getattr(ears, "loaded", False):
                    await ears.warm_up()
                    log.info("Whisper carregado na GPU")
                ears.last_used = time.time()
            except Exception as exc:
                log.warning("Whisper não carregou: %s", exc)

        async def voice():
            if speaker is not None or state.get("voice_ready"):
                return
            try:
                await mouth.warm_up()
                state["voice_ready"] = True
                if mouth.available:
                    log.info("Voz pronta: %s", mouth.last_engine)
            except Exception as exc:
                log.warning("Voz não carregou: %s", exc)

        await asyncio.gather(chat(), whisper(), voice())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        own = client is None
        state["client"] = client or httpx.AsyncClient(
            headers={"User-Agent": "sexta-feira/0.1"}
        )
        kwargs = {k: v for k, v in (("search", search), ("news", news)) if v}
        state["home"] = Home(state["client"], store)
        state["brain"] = cerebro.Brain(settings, store, state["client"], store.path.parent, notify, ask, hooks={
            "car_status": lambda: _from_bot("car", settings.car_ttl, "/carro"),
            "cameras": _cameras,
            "car_cmd": _car_cmd,
            "arm": lambda on: _arm(on),
            "weather": weather,
        })
        state["assistant"] = Assistant(state["client"], settings, home=state["home"], brain=state["brain"],
                                       fuel_rows=lambda: fuel_log.rows,
                                       recibos=lambda: refuel_log.rows, **kwargs)
        state["watch"] = Watchman(settings, store, state["home"], alerts or Alerts(), state["assistant"].look)
        # Modo espera: nada é carregado na placa de vídeo ao ligar. A IA e o Whisper sobem
        # quando o iPad avisa que alguém começou a falar (/api/wake) e saem depois de
        # idle_minutes sem uso.
        state["reaper"] = asyncio.create_task(_reaper())
        state["car_watch"] = asyncio.create_task(_car_watch())
        state["cam_watch"] = asyncio.create_task(_cam_watch())
        state["vigias"] = asyncio.create_task(_vigias())
        state["brain_loop"] = asyncio.create_task(state["brain"].loop())
        state["agent_watch"] = asyncio.create_task(_agent_watch())
        try:
            yield
        finally:
            state["reaper"].cancel()
            state["car_watch"].cancel()
            state["cam_watch"].cancel()
            state["vigias"].cancel()
            state["brain_loop"].cancel()
            if own:
                await state["client"].aclose()

    app = FastAPI(title="Sexta-feira", version="0.1.0", lifespan=lifespan)
    app.state.cache = cache  # os testes controlam o relógio
    app.state.notify = notify
    app.state.ask = ask
    app.state.questions = questions
    app.state.vigias = vstate

    @app.middleware("http")
    async def no_stale_web(request: Request, call_next):
        # O iPad guarda arquivos em cache por conta própria; "no-cache" o obriga a
        # conferir com o PC (resposta 304 rápida quando nada mudou).
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "no-store"
        # Cabeçalhos de segurança padrão.
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        return response

    async def _serve(key: str, ttl: int, fetch, merge=None):
        try:
            value, cached = await cache.get_or_fetch(
                key, ttl, lambda: fetch(state["client"], settings), merge
            )
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
            raise HTTPException(status_code=502, detail=f"Falha ao buscar {key}: {exc}")
        return {**value, "cached": cached}

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/saude")
    async def saude_route():
        """Tudo num lugar só: servidor, IA, bot e WhatsApp, Tailscale, disco, carro, cópia da noite."""
        items = [saude.item("Servidor", saude.OK, f"ligado há {system._snapshot()['uptime_s'] // 3600} h")]
        items.append(await saude.ollama(state["client"], settings.ollama_url, [settings.chat_model, settings.vision_model]))
        bot = state["home"].bot()
        if not bot:
            items.append(saude.item("Bot do WhatsApp", saude.ATENCAO, "não ligado ao painel (Ajustes › CONEXÕES)"))
        else:
            try:
                s = await bot.json("/saude", timeout=5)
                items.append(saude.item("Bot do WhatsApp", saude.OK, "respondendo"))
                if "whatsapp" in s:
                    items.append(saude.item("WhatsApp", saude.OK if s["whatsapp"] else saude.ERRO,
                                            "conectado" if s["whatsapp"] else "desconectado: abra a janela do bot e veja se pede QR"))
            except Exception as exc:
                items.append(saude.item("Bot do WhatsApp", saude.ERRO, str(exc)))
        items.append(await asyncio.to_thread(saude.tailscale))
        items.append(saude.disk(store.path.parent))
        if bot:
            items.append(saude.age("Carro (Bluelink)", fuel_log.rows[-1]["t"] if fuel_log.rows else None, 30, 72, "leitura"))
        items.append(saude.agent(_agent_status()))
        items.append(saude.age("Cópia de segurança", saude.last_backup(store.path.parent / "backups"), 30, 72, "cópia"))
        return saude.report(items)

    @app.post("/api/saude/backup")
    async def saude_backup():
        out = await saude.backup_async(store.path.parent, [Path(settings.bot_dir)], store.path.parent / "backups")
        return {"ok": True, "arquivo": out.name}

    def _cities() -> list[dict]:
        """Cidades do clima (AJUSTES); a primeira é a principal. Vazio = a do .env."""
        return [c for c in (store.prefs.get("clima_cidades") or []) if isinstance(c, dict) and "lat" in c][:MAX_CITIES]

    async def _weather_of(city: dict | None) -> dict:
        key = "weather" if city is None else f"weather:{city['lat']},{city['lon']}"
        return await _serve(key, settings.weather_ttl, lambda c, s: providers.fetch_weather(c, s, city))

    @app.get("/api/weather")
    async def weather():
        cities = _cities()
        return await _weather_of(cities[0] if cities else None)

    @app.get("/api/weather/cidades")
    async def weather_cities():
        """Tempo de todas as cidades. Uma que falhar vem com erro, sem derrubar as outras."""
        out = []
        for city in _cities() or [None]:
            try:
                out.append(await _weather_of(city))
            except HTTPException as exc:
                out.append({"city": city["nome"] if city else settings.city_name, "erro": str(exc.detail)})
        return {"cidades": out, "lista": _cities() or [{"nome": settings.city_name, "lat": settings.latitude,
                                                         "lon": settings.longitude, "tz": settings.timezone, "padrao": True}]}

    @app.get("/api/weather/buscar")
    async def weather_search(q: str = ""):
        q = q.strip()[:60]
        if len(q) < 2:
            raise HTTPException(status_code=400, detail="Digite pelo menos 2 letras do nome da cidade.")
        try:
            return {"resultados": await providers.geocode(state["client"], q)}
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=502, detail=f"Busca de cidade indisponível: {exc.__class__.__name__}")

    @app.put("/api/weather/cidades")
    async def weather_cities_save(body: CitiesIn):
        seen, cities = set(), []
        for c in body.cidades[:MAX_CITIES]:
            key = (round(c.lat, 3), round(c.lon, 3))
            if key in seen:
                continue
            seen.add(key)
            cities.append({"nome": c.nome.strip()[:60] or "Cidade", "lat": round(c.lat, 4), "lon": round(c.lon, 4),
                           "tz": (c.tz or "auto")[:40]})
        store.set_prefs({"clima_cidades": cities})
        _forget("weather")
        return {"lista": cities}

    @app.get("/api/crypto")
    async def crypto():
        return await _serve("crypto", settings.crypto_ttl, providers.fetch_crypto)

    @app.get("/api/usdtbrl")
    async def usdtbrl():
        try:
            return await _serve(
                "usdtbrl",
                settings.usdtbrl_ttl,
                lambda c, _s: providers.fetch_binance_usdtbrl(c),
            )
        except HTTPException:
            # Binance indisponível (ex.: bloqueio nos EUA): usa o Tether do CoinGecko.
            crypto_data = await _serve("crypto", settings.crypto_ttl, providers.fetch_crypto)
            try:
                return {**providers.usdtbrl_from_crypto(crypto_data),
                        "cached": crypto_data["cached"]}
            except (KeyError, ValueError, TypeError) as exc:
                raise HTTPException(status_code=502, detail=f"Sem USDT/BRL: {exc}")

    async def _panel() -> dict:
        """Dados do painel para dar contexto à IA (o que falhar fica de fora)."""
        out = {}
        for key, fn in (("weather", weather), ("crypto", crypto), ("usdtbrl", usdtbrl), ("usdbrl", usdbrl),
                        ("car", car), ("tcg", tcg_collections), ("news", news_route),
                        ("carteira", portfolio_route), ("chart", chart)):
            try:
                out[key] = await fn()
            except HTTPException:
                pass
        out["recados"] = [i for i in reversed(inbox.items) if not i.get("visto")][:5]
        return out

    def _from_agent(request: Request) -> bool:
        """Pergunta da prova do agente vigia: não entra no histórico nem na memória."""
        sent = request.headers.get("x-sexta-agente") or ""
        return bool(sent) and secrets.compare_digest(sent, _inbox_token())

    @app.post("/api/chat")
    async def chat(req: ChatRequest, request: Request):
        history = [m.model_dump() for m in req.messages]
        image = req.image if req.image and wants_vision(history[-1]["content"]) else None
        pessoa = state["brain"].person(req.pessoa or settings.pessoa_tela)
        t0 = time.perf_counter()
        try:
            out = await state["assistant"].reply(history, await _panel(), image_b64=image, pessoa=pessoa)
            out["ms"] = ms = int((time.perf_counter() - t0) * 1000)
            if not _from_agent(request):
                state["brain"].after_turn(pessoa, "tela", history[-1]["content"], out.get("text", ""),
                                          ms, out.get("tools"))
            return out
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Não consegui falar com o Ollama em {settings.ollama_url}: {exc}",
            )

    @app.post("/api/transcribe")
    async def transcribe(request: Request):
        if not ears.available:
            raise HTTPException(status_code=503, detail=ears.error)
        audio = await request.body()
        if not audio:
            raise HTTPException(status_code=400, detail="Áudio vazio.")
        if len(audio) > 25 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Áudio muito grande.")
        try:
            result = await ears.transcribe(audio)
        except Exception as exc:
            logging.getLogger("sexta").exception("Falha ao transcrever")
            raise HTTPException(status_code=500, detail=f"Falha ao transcrever: {exc}")
        logging.getLogger("sexta").info(
            "Ouvi (%s, %d bytes, %ss): %r", request.headers.get("content-type"), len(audio),
            result.get("duration"), result.get("text", ""))
        _keep_last_audio(audio, request.headers.get("content-type", ""))
        return result

    @app.post("/api/tts")
    async def tts(req: TtsRequest):
        if not mouth.available:
            raise HTTPException(status_code=503, detail=mouth.error)
        text = req.text.strip()[:1500]
        if not text:
            raise HTTPException(status_code=400, detail="Texto vazio.")
        try:
            audio, media_type = await mouth.speak(text)
        except Exception as exc:
            logging.getLogger("sexta").exception("Falha ao gerar a voz")
            raise HTTPException(status_code=500, detail=f"Falha ao gerar a voz: {exc}")
        return Response(content=audio, media_type=media_type,
                        headers={"X-Sexta-Voz": getattr(mouth, "last_engine", None) or "?"})

    # ---------------- Ajustes (salvos no PC, em data/ajustes.json) ----------------
    def _prefs_view() -> dict:
        return {
            "tts_engine": settings.tts_engine, "edge_voice": settings.edge_voice,
            "tts_voice": settings.tts_voice, "tts_speed": settings.tts_speed,
            "options": {"edge_voice": EDGE_VOICES, "tts_voice": KOKORO_VOICES},
            "saved_at": str(store.path.name),
        }

    @app.get("/api/settings")
    async def get_settings():
        return _prefs_view()

    @app.put("/api/settings")
    async def put_settings(p: Prefs):
        values = {k: v for k, v in p.model_dump().items() if v is not None}
        if "edge_voice" in values and values["edge_voice"] not in EDGE_VOICES:
            raise HTTPException(status_code=422, detail="Voz desconhecida.")
        if "tts_voice" in values and values["tts_voice"] not in KOKORO_VOICES:
            raise HTTPException(status_code=422, detail="Voz desconhecida.")
        store.set_prefs(values)
        _apply_prefs(settings, values)
        return _prefs_view()

    @app.get("/api/connections")
    async def list_connections():
        ha_on = bool(store.connection("homeassistant").get("token"))
        out = []
        for c in CATALOG:
            saved = store.public_connection(c["id"])
            if c["kind"] == "native":
                status = "on" if saved else "off"
            elif c["kind"] == "via_ha":
                status = "via_ha_on" if ha_on else "via_ha_off"
            else:
                status = "soon"
            out.append({**c, "status": status, "saved": saved})
        return {"connections": out}

    @app.put("/api/connections/{cid}")
    async def save_connection(cid: str, body: ConnectionIn):
        meta = CATALOG_BY_ID.get(cid)
        if not meta or meta["kind"] != "native":
            raise HTTPException(status_code=404, detail="Conexão desconhecida.")
        allowed = {f["key"]: f for f in meta["fields"]}
        values = {}
        for k, v in body.values.items():
            if k not in allowed:
                raise HTTPException(status_code=422, detail=f"Campo desconhecido: {k}")
            v = v.strip()
            if len(v) > 2000:
                raise HTTPException(status_code=422, detail=f"{k} muito longo")
            if allowed[k]["type"] == "url" and v and not v.startswith(("http://", "https://")):
                raise HTTPException(status_code=422, detail="O endereço precisa começar com http:// ou https://")
            values[k] = v.rstrip("/") if allowed[k]["type"] == "url" else v
        store.set_connection(cid, values)
        try:
            if cid in cerebro.CONNECTIONS:
                detail = await state["brain"].check(cid)
            else:
                detail = await state["home"].check(cid)
            ok = True
        except (HomeError, cerebro.CheckError) as exc:
            detail, ok = str(exc), False
        return {"ok": ok, "detail": detail, "saved": store.public_connection(cid)}

    @app.delete("/api/connections/{cid}")
    async def delete_connection(cid: str):
        if cid not in CATALOG_BY_ID:
            raise HTTPException(status_code=404, detail="Conexão desconhecida.")
        store.remove_connection(cid)
        return {"ok": True}

    @app.get("/api/home/devices")
    async def home_devices():
        devices, errors = await state["home"].devices()
        return {"devices": devices, "errors": errors}

    @app.post("/api/home/devices/{device_id:path}")
    async def home_action(device_id: str, body: DeviceAction):
        try:
            await state["home"].act(device_id, body.action, body.value)
        except HomeError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True}

    # ---------------- Vigia das câmeras ----------------
    @app.post("/api/cameras/event")
    async def camera_event(ev: CameraEvent, request: Request):
        # Chamado pelo Home Assistant quando uma câmera detecta movimento.
        if not state["watch"].check_token(request.headers.get("x-sexta-token")):
            raise HTTPException(status_code=401, detail="Token do webhook inválido.")
        try:
            result = await state["watch"].event(ev.camera, ev.image)
        except (ValueError, httpx.HTTPError) as exc:
            raise HTTPException(status_code=502, detail=f"Não consegui analisar a câmera: {exc}")
        logging.getLogger("sexta").info("Câmera %s: %s", ev.camera, result.get("motivo") or result.get("objetos"))
        if result.get("alerta"):
            inbox.publish("alerta", result)
        return result

    @app.get("/api/alerts")
    async def list_alerts(limit: int = 20):
        items = state["watch"].alerts.items[-max(1, min(limit, 100)):]
        return {"alerts": list(reversed(items))}

    @app.post("/api/alerts/{alert_id}/ack")
    async def ack_alert(alert_id: str):
        if not state["watch"].alerts.ack(alert_id):
            raise HTTPException(status_code=404, detail="Alerta não encontrado.")
        return {"ok": True}

    @app.get("/api/alerts/{alert_id}.jpg")
    async def alert_photo(alert_id: str):
        path = state["watch"].alerts.photo(alert_id)
        if not path:
            raise HTTPException(status_code=404, detail="Sem foto.")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/cameras/rule")
    async def get_rule():
        return {**state["watch"].rule(), "webhook_token": state["watch"].webhook_token()}

    @app.put("/api/cameras/rule")
    async def put_rule(rule: CameraRule):
        try:
            saved = state["watch"].set_rule({k: v for k, v in rule.model_dump().items() if v is not None})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return saved

    # ---------------- Mercado: dólar comercial ----------------
    @app.get("/api/usdbrl")
    async def usdbrl():
        return await _serve("usdbrl", settings.usdtbrl_ttl, market.fetch_usdbrl)

    # ---------------- Câmeras no painel (Blink pelo bot; outras pelo Home Assistant) ----------------
    def _forget(*keys: str) -> None:
        for k in keys:
            cache._data.pop(k, None)

    async def _cameras_from_bot(bot) -> dict:
        data = await bot.json("/cameras")
        if not data.get("configurado"):
            return {"cameras": [], "sistemas": [], "configured": False,
                    "detail": "Blink ainda não ligada ao bot (npm run casa -- blink)."}
        cams = [{
            "id": f"blink:{c['id']}", "name": c.get("nome"), "online": c.get("ativa", True),
            "live": False, "bateria": c.get("bateria"), "foto_em": c.get("foto_em"),
            "temperatura": round((c["temperatura_f"] - 32) * 5 / 9) if isinstance(c.get("temperatura_f"), (int, float)) else None,
            "wifi": c.get("wifi"), "source": "Blink (bot)",
        } for c in data.get("cameras", [])]
        return {"cameras": cams, "sistemas": data.get("sistemas", []), "configured": True}

    async def _cameras() -> dict:
        bot = state["home"].bot()
        if bot:
            return await _cameras_from_bot(bot)
        cams = await state["home"].cameras()
        return {"cameras": [c for c in cams if not c.get("sistema")],
                "sistemas": [{"id": c["id"], "nome": c["name"], "armado": c["state"] not in ("disarmed", "off")}
                             for c in cams if c.get("sistema")], "configured": True}

    @app.get("/api/cameras")
    async def cameras_list():
        try:
            value, _ = await cache.get_or_fetch("cameras", 30, _cameras)
        except (HomeError, BotError) as exc:
            return {"cameras": [], "sistemas": [], "configured": False, "detail": str(exc)}
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Câmeras não responderam: {exc.__class__.__name__}")
        return value

    CAM_ID = re.compile(r"^(blink:\d{1,20}|camera\.[a-z0-9_]+)$")

    async def _camera_jpeg(cam_id: str) -> bytes | None:
        if cam_id.startswith("blink:"):
            bot = state["home"].bot()
            return await bot.image(f"/cameras/{cam_id[6:]}/foto") if bot else None
        return await state["home"].camera_image(cam_id)

    @app.get("/api/cameras/{cam_id}/image")
    async def camera_image(cam_id: str):
        if not CAM_ID.match(cam_id):
            raise HTTPException(status_code=404, detail="Câmera inválida.")
        try:
            jpeg, _ = await cache.get_or_fetch(f"cam:{cam_id}", 20, lambda: _camera_jpeg(cam_id))
        except (BotError, httpx.HTTPError) as exc:
            raise HTTPException(status_code=502, detail=f"Sem imagem: {exc}")
        if not jpeg:
            raise HTTPException(status_code=404, detail="Sem imagem dessa câmera.")
        return Response(content=jpeg, media_type="image/jpeg")

    async def _snap(cam_id: str) -> bytes | None:
        if cam_id.startswith("blink:"):
            bot = state["home"].bot()
            if not bot:
                raise HomeError("bot do WhatsApp não conectado")
            jpeg = await bot.image(f"/cameras/{cam_id[6:]}/foto-nova", method="POST", timeout=60)
            cache._data[f"cam:{cam_id}"] = (cache._clock(), jpeg)
            return jpeg
        else:
            await state["home"].camera_refresh(cam_id)
            _forget(f"cam:{cam_id}")
        _forget("cameras")

    @app.post("/api/cameras/{cam_id}/refresh")
    async def camera_refresh(cam_id: str):
        """Foto nova agora (na Blink gasta um pouco de bateria, por isso só quando você toca)."""
        if not CAM_ID.match(cam_id):
            raise HTTPException(status_code=404, detail="Câmera inválida.")
        try:
            await _snap(cam_id)
        except (HomeError, BotError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True}

    PREFER_CAMS = (re.compile(r"sala|living|family|lounge", re.I), re.compile(r"quarto|bedroom|bed", re.I))

    def _widget_cams(cams: list[dict]) -> list[str]:
        """As duas câmeras do painel: as escolhidas em Ajustes, senão Sala e Quarto pelo nome (igual ao iPad)."""
        ids = [c["id"] for c in cams]
        picked = [i for i in (store.prefs.get("widget_cameras") or []) if i in ids]
        for rx in PREFER_CAMS:
            for c in cams:
                if len(picked) < 2 and rx.search(c.get("name", "")) and c["id"] not in picked:
                    picked.append(c["id"])
                    break
        for i in ids:
            if len(picked) < 2 and i not in picked:
                picked.append(i)
        return picked[:2]

    def _recent(cam: dict, max_age: float) -> bool:
        try:
            t = datetime.fromisoformat(str(cam.get("foto_em")).replace("Z", "+00:00"))
        except ValueError:
            return False
        return (datetime.now(timezone.utc) - t).total_seconds() < max_age

    async def snap_widget_cams(force: bool = False) -> list[str]:
        """Tira foto nova das câmeras do painel. Só atualiza a tela: nada vai para o WhatsApp.

        Pula a câmera cuja foto tem menos de uma hora (ex.: o painel acabou de reiniciar)."""
        try:
            cams = [c for c in (await _cameras()).get("cameras", []) if not c.get("live")]
        except (HomeError, BotError, httpx.HTTPError) as exc:
            logging.getLogger("sexta").info("Câmeras indisponíveis agora: %s", exc)
            return []
        done = []
        by_id = {c["id"]: c for c in cams}
        for cam_id in _widget_cams(cams):
            if not force and _recent(by_id[cam_id], max(60, settings.camera_snap - 300)):
                continue
            try:
                jpeg = await _snap(cam_id)
                done.append(cam_id)
                if jpeg and state.get("brain"):  # a IA compara com a foto anterior (só chama a visão se mudou)
                    try:
                        await state["brain"].saw_camera(cam_id, by_id[cam_id].get("name", cam_id), jpeg)
                    except Exception as exc:
                        logging.getLogger("sexta").info("Olhar da câmera %s falhou: %s", cam_id, exc)
            except (HomeError, BotError, httpx.HTTPError) as exc:
                logging.getLogger("sexta").info("Foto de %s não saiu: %s", cam_id, exc)
        return done

    app.state.snap_widget_cams = snap_widget_cams

    async def _arm(on: bool) -> dict:
        try:
            return await camera_arm("on" if on else "off")
        except HTTPException as exc:
            raise RuntimeError(exc.detail) from exc

    @app.post("/api/cameras/arm/{on}")
    async def camera_arm(on: str):
        bot = state["home"].bot()
        if not bot:
            raise HTTPException(status_code=400, detail="Armar e desarmar vem pelo bot do WhatsApp.")
        try:
            r = await bot.json("/cameras/armar" if on == "on" else "/cameras/desarmar", method="POST", timeout=60)
        except BotError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        _forget("cameras")
        return r

    @app.get("/api/cameras/{entity}/live")
    async def camera_live(entity: str):
        """Vídeo ao vivo (MJPEG) para câmeras que o Home Assistant transmite (não as Blink)."""
        target = state["home"].camera_stream_request(entity)
        if not target:
            raise HTTPException(status_code=404, detail="Câmera indisponível.")
        url, headers = target
        req = state["client"].build_request("GET", url, headers=headers, timeout=httpx.Timeout(10, read=None))
        upstream = await state["client"].send(req, stream=True)
        if upstream.status_code >= 400:
            await upstream.aclose()
            raise HTTPException(status_code=502, detail="Essa câmera não transmite ao vivo.")

        async def body():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()

        return StreamingResponse(body(), media_type=upstream.headers.get(
            "content-type", "multipart/x-mixed-replace; boundary=frame"))

    # ---------------- Carro e cartas (pelo bot do WhatsApp) ----------------
    async def _from_bot(key: str, ttl: int, path: str) -> dict:
        bot = state["home"].bot()
        if not bot:
            return {"configured": False, "detail": "Conecte o bot do WhatsApp em Ajustes > CONEXÕES."}
        try:
            value, cached = await cache.get_or_fetch(key, ttl, lambda: bot.json(path))
        except BotError as exc:
            raise HTTPException(status_code=502, detail=f"Bot: {exc}")
        return {**value, "configured": value.get("configurado", True), "cached": cached}

    def _fuel() -> dict:
        return fuel_summary(fuel_log.rows, settings.timezone, settings.car_tank_l, settings.fuel_price_gal,
                            recibos=refuel_log.rows)

    @app.get("/api/car")
    async def car():
        data = await _from_bot("car", settings.car_ttl, "/carro")
        if data.get("configured"):
            fuel_log.record(data)
            data = {**data, "consumo": _fuel()}
        return data

    CAR_CMDS = {"travar", "destravar", "ligar", "desligar"}

    @app.post("/api/car/{acao}")
    async def car_command(acao: str, c: int = 22):
        """Trancar, destrancar, ligar o clima (aquecer ou esfriar) e desligar, pelo bot (Bluelink)."""
        if acao not in CAR_CMDS:
            raise HTTPException(status_code=404, detail="Comando desconhecido.")
        bot = state["home"].bot()
        if not bot:
            raise HTTPException(status_code=400, detail="Os comandos do carro vêm pelo bot do WhatsApp.")
        c = max(16, min(32, c))
        try:
            r = await bot.json(f"/carro/{acao}?c={c}", method="POST", timeout=90)
        except BotError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        finally:
            _forget("car")
        if not r.get("ok"):  # sem confirmação, não diz que deu certo
            raise HTTPException(status_code=502, detail="O bot não confirmou o comando. Confira o carro antes de tentar de novo.")
        return r

    async def _car_cmd(acao: str, c: int = 22) -> dict:
        try:
            return await car_command(acao, c)
        except HTTPException as exc:
            raise RuntimeError(exc.detail) from exc

    @app.get("/api/car/fuel")
    async def car_fuel():
        return _fuel()

    app.state.car_fresh = _car_fresh
    app.state.refuel_log = refuel_log
    app.state.forget = _forget

    @app.get("/api/car/fuel/semana")
    async def car_fuel_week():
        return week_summary(fuel_log.rows, settings.timezone, settings.car_tank_l, settings.fuel_price_gal, refuel_log.rows)

    @app.post("/api/leitura-carro")
    async def car_reading(body: LeituraIn, request: Request):
        """O dono pediu "!carro atualizar": a leitura entra na conta na hora, sem esperar a próxima volta."""
        _check_inbox(request)
        try:
            idade = datetime.now(ZoneInfo(settings.timezone)) - datetime.fromisoformat(body.atualizado.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail="Data inválida.")
        if not -600 <= idade.total_seconds() <= 86400:
            return {"ok": False}
        _forget("car")
        return {"ok": fuel_log.record(body.model_dump())}

    @app.post("/api/abastecimento")
    async def refuel_add(body: AbasteceuIn, request: Request):
        """Foto do recibo ou da bomba, ou "abasteci 10 galões, paguei $34". A foto só é lida aqui no PC."""
        _check_inbox(request)
        now = datetime.now(ZoneInfo(settings.timezone))
        fonte = "mensagem"
        if body.imagem:
            try:
                foto = await asyncio.to_thread(recibo.preparar_foto, body.imagem)
                d = json.loads(await state["brain"]._vision_many([foto], recibo.PROMPT, recibo.SCHEMA, num_ctx=8192))
            except ValueError:
                return {"ok": False, "tipo": "outro", "texto": "⛽ Não consegui ler essa foto."}
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=503, detail=f"IA de visão fora do ar: {exc.__class__.__name__}")
            if d.get("tipo") not in ("recibo", "bomba"):
                return {"ok": False, "tipo": "outro", "texto": "⛽ Não reconheci um recibo de combustível nem o visor da bomba nessa foto."}
            fonte = "foto do recibo" if d["tipo"] == "recibo" else "foto da bomba"
        else:
            d = recibo.ler_texto(body.texto)
        tanque = settings.car_tank_l / 3.78541
        try:
            v = recibo.fechar(d.get("galoes"), d.get("total"), d.get("preco_galao"),
                              price_at(refuel_log.rows, now, settings.fuel_price_gal), tanque * 1.08, foto=bool(body.imagem))
        except ValueError as exc:
            return {"ok": False, "tipo": d.get("tipo", "texto"), "texto":
                    f"⛽ {exc} Não anotei nada. Mande assim: *abasteci 10.5 galões, paguei $35.70*"}
        t = recibo.quando(d, body.texto, now)
        trocou = refuel_log.add({"t": t.isoformat(timespec="seconds"), "fonte": fonte, **v}, now)
        _forget("car")
        conta = f"{v['gal']:.2f} gal × ${v['preco']:.3f} = *${v['total']:.2f}*"
        return {"ok": True, "tipo": d.get("tipo", "texto"), "texto": "\n".join([
            f"⛽ *Abastecimento {'corrigido' if trocou else 'anotado'}* ({t:%d/%m %H:%M})", conta,
            "_Completei com o preço conhecido do galão._" if v["estimado"] else f"_Pela {fonte}._",
            "Se algo estiver errado, mande o certo (*abasteci 10.5 galões, paguei $35.70*) ou *apaga o abastecimento*."])}

    @app.delete("/api/abastecimento")
    async def refuel_undo(request: Request):
        _check_inbox(request)
        r = refuel_log.pop()
        _forget("car")
        return {"ok": bool(r), "texto": f"⛽ Apaguei o abastecimento de {r['gal']:.2f} gal (${r['total']:.2f})." if r
                else "⛽ Não há abastecimento anotado para apagar."}

    # ---------------- Notícias da região ----------------
    regions = news_mod.parse_regions(settings.news_regions)

    interests = news_rank.Interests(store.path.parent / "interesses.json")

    @app.get("/api/news")
    async def news_route():
        data = await _serve("news", settings.news_ttl, lambda c, _s: news_mod.fetch_news(c, regions, (settings.ollama_url, settings.chat_model)), news_mod.merge_news)
        # sem repetir a mesma notícia e na ordem do gosto (aprende com os toques em /api/news/toque)
        return {**data, "regioes": [{**r, "itens": news_rank.rank(r.get("itens") or [], interests)} for r in data.get("regioes", [])],
                "toques": interests.clicks}

    @app.post("/api/news/toque")
    async def news_tap(body: NewsTap):
        interests.click(body.titulo, body.fonte)
        return {"ok": True, "toques": interests.clicks}

    # ---------------- Gráfico de 7 dias e carteira ----------------
    @app.get("/api/chart")
    async def chart():
        return await _serve("chart", settings.chart_ttl, market.fetch_chart, market.merge_chart)

    def _wallet() -> list[dict]:
        return list(store.prefs.get("carteira") or [])

    def _addresses() -> list[dict]:
        return list(store.prefs.get("carteira_enderecos") or [])

    async def _holdings() -> dict:
        addrs = _addresses()
        if not addrs:
            return {"itens": [], "erros": []}
        value, _ = await cache.get_or_fetch(
            "onchain", settings.wallet_ttl, lambda: onchain.fetch_holdings(state["client"], addrs), onchain.merge_holdings)
        return value

    @app.get("/api/portfolio")
    async def portfolio_route():
        crypto_data = usd = None
        try:
            crypto_data = await crypto()
        except HTTPException:
            pass
        try:
            usd = (await usdbrl()).get("price")
        except HTTPException:
            pass
        precos = store.prefs.get("precos_medios") or {}
        try:
            chain = await _holdings()
        except Exception as exc:  # RPC fora do ar: mostra só o que foi cadastrado à mão
            chain = {"itens": [], "aave": [], "pools": [], "trades": [], "erros": [str(exc)]}
        entries = [{"symbol": h["symbol"], "qtd": h["qtd"], "preco_medio": precos.get(h["symbol"]),
                    "tipo": "carteira", "fonte": "endereço", "redes": h["redes"], "preco_usd": h.get("preco_usd"),
                    "categoria": h.get("categoria", "token"), "nome": h.get("nome", "")} for h in chain["itens"]]
        entries += [{**e, "fonte": "manual"} for e in _wallet()]
        out = market.portfolio(entries, crypto_data, usd)
        view = _wallet_view()
        hidden, min_usd = set(view["ocultos"]), view["min_usd"]

        # preço de qualquer moeda: painel (CoinGecko) > Blockscout > estável = 1
        price = {c["symbol"]: c.get("usd") for c in (crypto_data or {}).get("coins", [])}
        for i in out["itens"]:
            if i.get("preco") is not None:
                price.setdefault(i["symbol"], i["preco"])

        def px(sym: str, fallback: float | None = None) -> float | None:
            s2 = defi.norm(sym)
            if s2 in defi.STABLE or s2 in ("USDC", "USDT", "DAI"):
                return 1.0
            return price.get(s2) if price.get(s2) is not None else fallback

        for i in out["itens"]:
            i["chave"] = f"{'pool' if i.get('categoria') == 'pool' else 'token'}:{i['symbol']}:{i.get('fonte')}:{i.get('tipo')}"
            small = i["valor_usd"] is None or i["valor_usd"] < min_usd
            i["oculto"] = i["chave"] in hidden or (i.get("fonte") == "endereço" and small)
        aave = []
        for a in chain.get("aave", []):
            for lst in ("depositos", "dividas"):
                for d in a.get(lst, []):
                    p = px(d["symbol"], d.get("preco_usd"))
                    d["usd"] = round(d["qtd"] * p, 2) if p is not None else None
            key = f"aave:{a['rede']}:{a.get('endereco', '')}"
            aave.append({**a, "chave": key, "oculto": key in hidden})
        pools = []
        for p in chain.get("pools", []):
            p0, p1 = px(p["sym0"]), px(p["sym1"])
            v = (p["qtd0"] * p0 if p0 is not None else 0) + (p["qtd1"] * p1 if p1 is not None else 0)
            fees = (p["taxas0"] * (p0 or 0)) + (p["taxas1"] * (p1 or 0))
            key = f"uni:{p['rede']}:{p['id']}"
            pools.append({**p, "usd": round(v, 2) if (p0 is not None or p1 is not None) else None,
                          "taxas_usd": round(fees, 2), "chave": key, "oculto": key in hidden})
        defi_total = sum((a.get("colateral_usd") or 0) - (a.get("divida_usd") or 0) for a in aave if not a["oculto"])
        defi_total += sum(p["usd"] or 0 for p in pools if not p["oculto"])
        trades = []
        for t in chain.get("trades", []):
            key = f"trade:{t['plataforma']}:{t.get('endereco', '')}"
            trades.append({**t, "usd": t.get("conta_usd") or 0,
                           "chave": key, "oculto": key in hidden})
        # conta de trade: o valor da conta já inclui o lucro ou prejuízo das posições abertas
        defi_total += sum(t["usd"] for t in trades if not t["oculto"])
        visible_tokens = sum(i["valor_usd"] or 0 for i in out["itens"] if not i["oculto"])
        patrimonio = round(visible_tokens + defi_total, 2)
        # leitura falhou e não há uma boa recente: mostra "--" em vez de um total errado (ex.: US$ 0)
        incompleto = bool(chain.get("falhou"))
        if incompleto:
            patrimonio = None
        return {**out, "aave": aave, "pools": pools, "trades": trades, "patrimonio_usd": patrimonio, "incompleto": incompleto,
                "patrimonio_brl": round(patrimonio * usd, 2) if usd and patrimonio is not None else None, "visao": view,
                "configured": bool(entries or _addresses()), "enderecos": len(_addresses()),
                "erros": chain["erros"], "precos_medios": precos}

    def _wallet_view() -> dict:
        v = store.prefs.get("carteira_visao") or {}
        return {"ocultos": list(v.get("ocultos") or []), "min_usd": float(v.get("min_usd", 1.0))}

    @app.put("/api/wallet/view")
    async def wallet_view_save(body: WalletViewIn):
        """O que aparece no painel: itens escondidos e o valor mínimo para mostrar um token do endereço."""
        store.set_prefs({"carteira_visao": {"ocultos": [k[:120] for k in body.ocultos][:300], "min_usd": body.min_usd}})
        return _wallet_view()

    @app.put("/api/portfolio")
    async def portfolio_save(body: WalletIn):
        try:
            items = [market.clean_entry(i) for i in body.itens]
            precos = None
            if body.precos is not None:
                precos = {}
                for sym, v in body.precos.items():
                    sym = str(sym).strip().upper()
                    if not sym.isalnum() or len(sym) > 10 or not 0 < float(v) < 1e9:
                        raise ValueError(f"preço médio inválido para {sym}")
                    precos[sym] = float(v)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        prefs = {"carteira": items}
        if precos is not None:
            prefs["precos_medios"] = precos
        store.set_prefs(prefs)
        return {"itens": items, "precos_medios": store.prefs.get("precos_medios") or {}}

    @app.get("/api/wallet/addresses")
    async def addresses_get():
        return {"enderecos": [{**a, "curto": onchain.short(a["endereco"])} for a in _addresses()]}

    @app.put("/api/wallet/addresses")
    async def addresses_save(body: AddressesIn):
        """Endereços públicos da carteira (só leitura). Nunca peça nem guarde frase-semente ou chave privada."""
        try:
            addrs = [onchain.clean_address(a) for a in body.enderecos]
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        store.set_prefs({"carteira_enderecos": addrs})
        _forget("onchain")
        return await addresses_get()

    # ---------------- Widgets: quais câmeras aparecem ----------------
    @app.get("/api/widgets")
    async def widgets_get():
        return {"cameras": list(store.prefs.get("widget_cameras") or [])}

    @app.put("/api/widgets")
    async def widgets_put(body: WidgetsIn):
        if any(not CAM_ID.match(c) for c in body.cameras):
            raise HTTPException(status_code=422, detail="Câmera inválida.")
        store.set_prefs({"widget_cameras": body.cameras[:2]})
        return {"cameras": body.cameras[:2]}

    @app.get("/api/tcg")
    async def tcg_collections():
        return await _from_bot("tcg", settings.tcg_ttl, "/colecoes")

    # ---------------- Recados: celular -> painel ----------------
    def _inbox_token() -> str:
        token = store.prefs.get("inbox_token")
        if not token:
            token = secrets.token_urlsafe(24)
            store.set_prefs({"inbox_token": token})
        return token

    def _check_inbox(request: Request) -> None:
        sent = request.headers.get("x-sexta-token") or ""
        auth = request.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            sent = sent or auth[7:].strip()
        if not sent or not secrets.compare_digest(sent, _inbox_token()):
            raise HTTPException(status_code=401, detail="Token dos recados inválido.")

    @app.post("/api/inbox")
    async def inbox_add(body: InboxIn, request: Request):
        """Para o bot do WhatsApp, Atalhos do iPhone etc. Cabeçalho X-Sexta-Token obrigatório."""
        _check_inbox(request)
        jpeg = None
        if body.imagem:
            raw = body.imagem.split(",", 1)[1] if body.imagem.startswith("data:") else body.imagem
            try:
                jpeg = base64.b64decode(raw, validate=True)
            except (binascii.Error, ValueError):
                raise HTTPException(status_code=422, detail="Imagem em base64 inválida.")
        if not (body.texto.strip() or body.link.strip() or jpeg):
            raise HTTPException(status_code=422, detail="Mande texto, link ou imagem.")
        if body.link and not body.link.startswith(("http://", "https://")):
            raise HTTPException(status_code=422, detail="O link precisa começar com http:// ou https://")
        tipo = body.tipo if body.tipo != "nota" else ("foto" if jpeg else "link" if body.link and not body.texto else "nota")
        item = inbox.add(body.texto, body.de, body.link, jpeg, tipo, body.fixar,
                         body.clima.model_dump() if body.clima else None)
        logging.getLogger("sexta").info("Recado de %s: %s", item["de"] or "?", item["texto"][:80])
        return item

    @app.post("/api/resposta")
    async def answer(body: AnswerIn, request: Request):
        """O bot repassa o "sim"/"não" de um dono para uma pergunta da Sexta (mesmo token dos recados)."""
        _check_inbox(request)
        q = questions.pop(body.id, None)
        if not q or q["ate"] < time.time():
            return {"ok": False, "texto": "⌛ Essa pergunta já passou. Se ainda quiser, peça de novo."}
        try:
            texto = await q["fazer"](body.resposta, body.pessoa)
        except Exception as exc:
            logging.getLogger("sexta").warning("Resposta %s falhou: %s", body.id, exc)
            return {"ok": False, "texto": f"😕 Não consegui: {exc}"}
        return {"ok": True, "texto": texto or ("👍 Combinado." if body.resposta else "👌 Tudo bem.")}

    # ---------------- Cérebro único: conversa do WhatsApp, memória, lembretes, agenda ----------------
    @app.post("/api/conversa")
    async def conversa(body: ConversaIn, request: Request):
        """O bot do WhatsApp manda a conversa dos donos para cá: mesma memória e ferramentas do iPad."""
        _check_inbox(request)
        brain = state["brain"]
        pessoa = brain.person(body.pessoa)
        texto = body.texto.strip()
        rev = brain.review_reply(pessoa, texto)
        if rev:
            return {"texto": rev, "pessoa": pessoa}
        history = brain.memory.recent_history(pessoa, body.canal, minutes=120, n=15) + [{"role": "user", "content": texto}]
        t0 = time.perf_counter()
        try:
            out = await state["assistant"].reply_whatsapp(history, await _panel(), pessoa=pessoa)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail=f"IA local fora do ar: {exc.__class__.__name__}")
        brain.after_turn(pessoa, body.canal, texto, out.get("text", ""), int((time.perf_counter() - t0) * 1000),
                         out.get("tools"))
        return {"texto": out.get("text", ""), "pessoa": pessoa, "fontes": out.get("sources", [])[:3]}

    @app.post("/api/conversa/registro")
    async def conversa_registro(body: RegistroIn, request: Request):
        """O bot respondeu um comando (carro, luz, câmera): entra no histórico para a conversa continuar dali."""
        _check_inbox(request)
        brain = state["brain"]
        pessoa = brain.person(body.pessoa)
        if body.pergunta.strip():
            brain.memory.log_turn(pessoa, body.canal, "user", body.pergunta.strip())
        brain.memory.log_turn(pessoa, body.canal, "assistant", COMANDO + body.resposta.strip()[:1500])
        return {"ok": True}

    def _tipo(t: str | None) -> str:
        if t and t not in cerebro.TIPOS:
            raise HTTPException(status_code=422, detail="Tipo desconhecido.")
        return t or "fato"

    @app.get("/api/memoria")
    async def memoria_list(q: str = "", pessoa: str = "", desligadas: bool = False):
        mem = state["brain"].memory
        items = mem.list(pessoa or None, ativo=None if desligadas else True, q=q[:100])
        return {"memorias": items, "estatisticas": mem.stats(), "pessoas": state["brain"].people + ["casa"],
                "tipos": list(cerebro.TIPOS)}

    @app.post("/api/memoria")
    async def memoria_add(body: MemoriaIn):
        brain = state["brain"]
        pessoa = "casa" if body.pessoa == "casa" else brain.person(body.pessoa or settings.pessoa_tela)
        r = await brain.memory.remember(body.texto, pessoa, _tipo(body.tipo), "ajustes", confirmado=True)
        if r["acao"] == "recusada":
            raise HTTPException(status_code=422, detail=r["motivo"])
        return r

    @app.patch("/api/memoria/{mid}")
    async def memoria_edit(mid: int, body: MemoriaPatch):
        mem = state["brain"].memory
        if not mem.get(mid):
            raise HTTPException(status_code=404, detail="Lembrança não encontrada.")
        if body.ativo is not None:
            mem.set_active(mid, body.ativo)
        if body.texto is not None or body.tipo is not None or body.pessoa is not None:
            if body.texto is not None and cerebro.SENSIVEL.search(body.texto):
                raise HTTPException(status_code=422, detail="Parece senha, cartão, CPF ou chave: isso eu não guardo.")
            await mem.edit(mid, body.texto, _tipo(body.tipo) if body.tipo else None, body.pessoa)
        mem.confirm([mid])
        return mem.get(mid)

    @app.delete("/api/memoria/{mid}")
    async def memoria_delete(mid: int):
        if not state["brain"].memory.delete(mid):
            raise HTTPException(status_code=404, detail="Lembrança não encontrada.")
        return {"ok": True}

    # ---------------- Agente vigia e professor (processo à parte: python -m sexta.agente) ----------------
    def _agent_status() -> dict:
        try:
            return json.loads((store.path.parent / "agente.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    @app.get("/api/agente")
    async def agente_view():
        les = state["brain"].lessons
        st = _agent_status()
        vivo = bool(st) and time.time() - float(st.get("atualizado") or 0) < 300
        return {"vivo": vivo, "status": st, "licoes": les.list(limit=100), "estatisticas": les.stats(),
                "aprovar": settings.agente_aprovar}

    @app.patch("/api/agente/licoes/{lid}")
    async def agente_licao_edit(lid: int, body: LicaoPatch):
        les = state["brain"].lessons
        if not les.get(lid):
            raise HTTPException(status_code=404, detail="Lição não encontrada.")
        try:
            if body.licao is not None:
                les.edit(lid, body.licao)
            if body.estado is not None:
                les.set_state(lid, body.estado)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return les.get(lid)

    @app.delete("/api/agente/licoes/{lid}")
    async def agente_licao_delete(lid: int):
        if not state["brain"].lessons.delete(lid):
            raise HTTPException(status_code=404, detail="Lição não encontrada.")
        return {"ok": True}

    def _reminders_view() -> dict:
        r = state["brain"].reminders
        return {"lembretes": r.pending(), "compras": r.lista}

    @app.get("/api/lembretes")
    async def lembretes_list():
        return _reminders_view()

    @app.post("/api/lembretes")
    async def lembretes_add(body: LembreteIn):
        brain = state["brain"]
        pessoa = brain.person(body.pessoa or settings.pessoa_tela)
        para = "todos" if body.para == "todos" else brain.person(body.para) if body.para else pessoa
        try:
            item = brain.reminders.add(body.texto, body.quando, pessoa, para)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"lembrete": item, **_reminders_view()}

    @app.delete("/api/lembretes/{rid}")
    async def lembretes_cancel(rid: str):
        if not re.fullmatch(r"[0-9a-f]{8}", rid) or not state["brain"].reminders.cancel(rid):
            raise HTTPException(status_code=404, detail="Lembrete não encontrado.")
        return _reminders_view()

    @app.post("/api/compras")
    async def compras_add(body: ComprasIn):
        brain = state["brain"]
        brain.reminders.shop_add(cerebro.split_items(body.itens), brain.person(body.pessoa or settings.pessoa_tela))
        return _reminders_view()

    @app.delete("/api/compras/{item}")
    async def compras_remove(item: str):
        if not state["brain"].reminders.shop_remove([item[:80]]):
            raise HTTPException(status_code=404, detail="Item não está na lista.")
        return _reminders_view()

    @app.get("/api/agenda")
    async def agenda_route():
        try:
            return await state["brain"].refresh_agenda()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Agenda: {exc}")

    @app.get("/api/encomendas")
    async def encomendas_route():
        try:
            return await state["brain"].refresh_packages()
        except Exception as exc:  # IMAP recusou, sem rede
            raise HTTPException(status_code=502, detail=f"Gmail: {exc.__class__.__name__}")

    @app.get("/api/presenca")
    async def presenca_get():
        brain = state["brain"]
        return {"configurado": bool(brain.phones()), **brain.presence.status()}

    @app.post("/api/presenca")
    async def presenca_set(body: PresencaIn, request: Request):
        """Atalho do iPhone (automação 'ao sair/chegar em casa'): mesmo token dos recados."""
        _check_inbox(request)
        brain = state["brain"]
        nome = brain.person(body.pessoa)
        brain.presence.set_manual(nome, body.estado)
        names = [p["nome"] for p in brain.phones()] or brain.people
        for ev in brain.presence.update(names if nome in names else names + [nome], set()):
            await brain.presence_event(ev)
        return brain.presence.status()

    @app.get("/api/cameras/novidades")
    async def camera_news():
        return {"novidades": state["brain"].camera_news()}

    @app.get("/api/inbox")
    async def inbox_list(limit: int = 30):
        items = inbox.items[-max(1, min(limit, 100)):]
        return {"items": list(reversed(items))}

    @app.get("/api/clima/alertas")
    async def weather_alerts():
        """Chuva, neve, vento forte… que o bot avisou e ainda não passou (aparece no bloco do tempo)."""
        return {"alertas": inbox.weather_alerts()}

    @app.get("/api/inbox/token")
    async def inbox_token():
        return {"token": _inbox_token()}

    @app.patch("/api/inbox/{item_id}")
    async def inbox_patch(item_id: str, body: InboxPatch):
        item = inbox.update(item_id, **{k: v for k, v in body.model_dump().items() if v is not None})
        if not item:
            raise HTTPException(status_code=404, detail="Recado não encontrado.")
        return item

    @app.delete("/api/inbox/{item_id}")
    async def inbox_delete(item_id: str):
        if not inbox.remove(item_id):
            raise HTTPException(status_code=404, detail="Recado não encontrado.")
        return {"ok": True}

    @app.get("/api/inbox/{item_id}.jpg")
    async def inbox_photo(item_id: str):
        path = inbox.photo(item_id)
        if not path:
            raise HTTPException(status_code=404, detail="Sem foto.")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/events")
    async def events(request: Request):
        """Eventos ao vivo para o iPad (recados e alertas), sem precisar ficar perguntando."""
        q = inbox.subscribe()

        async def stream():
            try:
                yield "retry: 5000\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=25)
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                        continue
                    yield f"event: {ev['type']}\ndata: {json.dumps(ev['data'], ensure_ascii=False)}\n\n"
            finally:
                inbox.unsubscribe(q)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    @app.post("/api/log")
    async def client_log(entry: ClientLog):
        # Diagnóstico do iPad: aparece no logs/servidor.log do PC.
        logging.getLogger("sexta.ipad").info("%s", entry.msg[:500])
        return {"ok": True}

    @app.post("/api/wake")
    async def wake():
        """O iPad ouviu voz (ou alguém tocou em FALAR/escrever): liga a IA e o Whisper."""
        now = asyncio.get_running_loop().time()
        task = state.get("warm")
        if (task and not task.done()) or now - state.get("woke_at", -1e9) < 30:
            return {"waking": False}
        state["woke_at"] = now
        state["warm"] = asyncio.create_task(_warm())
        return {"waking": True}

    @app.get("/api/assistant/status")
    async def assistant_status():
        return {**await state["assistant"].status(),
                "chat_model": settings.chat_model,
                "vision_model": settings.vision_model,
                "stt_available": ears.available,
                "loaded": {"chat": any(m.startswith(settings.chat_model)
                                       for m in await state["assistant"].loaded()),
                           "whisper": getattr(ears, "loaded", False)},
                "idle_minutes": settings.idle_minutes,
                "tts_available": mouth.available}

    @app.get("/api/system")
    async def system_stats():
        return await system.snapshot()

    @app.get("/api/config")
    async def config():
        return {
            "city": settings.city_name,
            "coins": list(settings.coins.keys()),
            "refresh_seconds": {
                "weather": settings.weather_ttl,
                "crypto": settings.crypto_ttl,
                "usdtbrl": settings.usdtbrl_ttl,
                "usdbrl": settings.usdtbrl_ttl,
                "tcg": settings.tcg_ttl,
                "cameras": settings.camera_refresh,
                "car": settings.car_ttl,
                "news": settings.news_ttl,
                "chart": settings.chart_ttl,
            },
        }

    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app


app = create_app()
