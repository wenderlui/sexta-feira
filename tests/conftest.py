import math
import json

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from sexta.app import create_app
from sexta.config import Settings

WEATHER = {
    "current": {
        "temperature_2m": 8.4,
        "apparent_temperature": 5.9,
        "relative_humidity_2m": 71,
        "weather_code": 3,
        "wind_speed_10m": 14.2,
    },
    "daily": {
        "time": ["2026-11-07", "2026-11-08", "2026-11-09"],
        "weather_code": [3, 61, 0],
        "temperature_2m_max": [11.0, 9.5, 12.1],
        "temperature_2m_min": [2.0, 4.1, 1.3],
        "precipitation_probability_max": [10, 80, 0],
        "sunrise": ["2026-11-07T06:28", "2026-11-08T06:29", "2026-11-09T06:31"],
        "sunset": ["2026-11-07T16:24", "2026-11-08T16:23", "2026-11-09T16:22"],
    },
}

CRYPTO = {
    "bitcoin": {"usd": 101000.5, "brl": 545000.0, "usd_24h_change": 1.5},
    "ethereum": {"usd": 3500.0, "brl": 18900.0, "usd_24h_change": -2.1},
    "polygon-ecosystem-token": {"usd": 0.2345, "brl": 1.27, "usd_24h_change": 0.3},
    "uniswap": {"usd": 7.1, "brl": 38.3, "usd_24h_change": 0.0},
    "polkadot": {"usd": 3.2, "brl": 17.3, "usd_24h_change": 4.0},
    "chainlink": {"usd": 14.5, "brl": 78.3, "usd_24h_change": -0.5},
    "tether": {"usd": 1.0, "brl": 5.41, "brl_24h_change": 0.12},
}


HA_STATES = [
    {"entity_id": "light.sala", "state": "off", "attributes": {"friendly_name": "Luz da sala"}},
    {"entity_id": "media_player.tv_samsung", "state": "on", "attributes": {"friendly_name": "TV Samsung"}},
    {"entity_id": "climate.ar_quarto", "state": "cool", "attributes": {"friendly_name": "Ar do quarto"}},
    {"entity_id": "sensor.temperatura", "state": "21", "attributes": {}},
    {"entity_id": "switch.velha", "state": "unavailable", "attributes": {}},
]


class FakeUpstream:
    """Simula Open-Meteo, CoinGecko e Binance e conta as chamadas."""

    def __init__(self):
        self.calls: dict[str, int] = {}
        self.fail: set[str] = set()
        self.binance_status = 200
        self.last_request: dict[str, httpx.Request] = {}
        # Respostas do Ollama, em ordem; cada uma é o "message" devolvido.
        self.ollama_replies: list[dict] = []
        self.ollama_bodies: list[dict] = []
        self.ha_calls: list = []
        self.ollama_generate: list[dict] = []
        self.ollama_loaded: list[str] = []
        self.govee_calls: list = []
        self.bot_calls = []
        self.bing_rss: str | None = None  # RSS do Bing Notícias (fotos); None = fora do ar
        self.hyperliquid: dict = {}  # tipo da consulta -> resposta; vazio = conta sem nada

    bot_calls: list

    def bot(self, request: httpx.Request) -> httpx.Response:
        self.bot_calls.append((request.method, request.url.path))
        if request.headers.get("x-painel-token") != "ponte-secreta-123":
            return httpx.Response(401, json={"erro": "token"})
        path = request.url.path
        if path == "/saude":
            return httpx.Response(200, json={"ok": True, "carro": True, "blink": True, "colecoes": True})
        if path == "/carro":
            return httpx.Response(200, json={"configurado": True, "nome": "Santa Fe", "travado": False, "motor": False,
                                             "combustivel": 28, "autonomia_km": 300, "portas_abertas": [],
                                             "atualizado": "2026-12-16T10:00:00Z", "local": {"lat": 42.6, "lon": -71.3}})
        if path == "/cameras":
            return httpx.Response(200, json={"configurado": True, "sistemas": [{"id": 7, "nome": "Casa", "armado": True}],
                                             "cameras": [{"id": "42", "nome": "Garage", "ativa": True, "bateria": "ok",
                                                          "temperatura_f": 68, "foto_em": "2026-12-16T15:00:00Z"}]})
        if path == "/cameras/42/foto":
            return httpx.Response(200, content=b"\xff\xd8GUARDADA", headers={"content-type": "image/jpeg"})
        if path == "/cameras/42/foto-nova" and request.method == "POST":
            return httpx.Response(200, content=b"\xff\xd8NOVA", headers={"content-type": "image/jpeg"})
        if path.startswith("/carro/") and request.method == "POST" and path[7:] in ("travar", "destravar", "ligar", "desligar"):
            self.bot_calls.append(("cmd", path[7:], request.url.params.get("c")))
            return httpx.Response(200, json={"ok": True, "acao": path[7:], "mensagem": "🚗 ✅ Feito"})
        if path in ("/cameras/armar", "/cameras/desarmar"):
            return httpx.Response(200, json={"ok": True, "texto": path})
        if path == "/colecoes":
            return httpx.Response(200, json={"configurado": True, "jogos": {
                "pokemon": {"total_usd": 201.11, "copias": 4, "unicas": 3, "top": [{"nome": "Charizard ex", "usd": 100}]},
                "lorcana": None}})
        return httpx.Response(404, json={"erro": "rota"})

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.calls[host] = self.calls.get(host, 0) + 1
        self.last_request[host] = request
        if host in self.fail or (host == "127.0.0.1" and request.url.port == 8787 and "bot" in self.fail):
            return httpx.Response(503)
        if host == "127.0.0.1" and request.url.port == 8787:
            return self.bot(request)
        if host == "api.hyperliquid.xyz":
            kind = json.loads(request.content)["type"]
            empty = {"clearinghouseState": {"marginSummary": {"accountValue": "0.0"}, "assetPositions": []},
                     "spotClearinghouseState": {"balances": []}, "userAbstraction": "default"}
            return httpx.Response(200, json=self.hyperliquid.get(kind, empty.get(kind)))
        if host == "economia.awesomeapi.com.br":
            return httpx.Response(200, json={"USDBRL": {"bid": "5.4321", "ask": "5.4400", "high": "5.5",
                                                        "low": "5.4", "pctChange": "-0.35"}})
        if host.endswith("publicnode.com"):
            # Ethereum: 1 ETH e nenhum token; Polygon: 100 POL, 250 USDT, Aave e uma posição Uniswap v3
            calls = json.loads(request.content)
            eth = host.startswith("ethereum")
            return httpx.Response(200, json=[{"jsonrpc": "2.0", "id": c["id"], "result": fake_rpc(c, eth)} for c in calls])
        if host in ("eth.blockscout.com", "polygon.blockscout.com"):
            return fake_blockscout(request, host.startswith("eth."))
        if host == "mempool.space":
            return httpx.Response(200, json={"chain_stats": {"funded_txo_sum": 3_000_000, "spent_txo_sum": 1_000_000},
                                             "mempool_stats": {"funded_txo_sum": 0, "spent_txo_sum": 0}})
        if host == "translate.googleapis.com":
            q = request.url.params["q"]
            return httpx.Response(200, json=[[[f"PT: {q}", q, None, None]], None, "en"])
        if host == "news.google.com":
            region = "Bebedouro" if "Bebedouro" in request.url.params["q"] else "Lowell"
            rss = ("<rss><channel>"
                   f"<item><title>Notícia antiga de {region} - Jornal A</title><link>https://a.com/1</link>"
                   "<pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><source>Jornal A</source></item>"
                   f"<item><title>Notícia nova de {region} - Jornal B</title><link>https://b.com/2</link>"
                   "<pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate><source>Jornal B</source></item>"
                   f"<item><title>Notícia nova de {region} - Jornal C</title><link>https://c.com/3</link>"
                   "<pubDate>Wed, 16 Dec 2026 09:00:00 GMT</pubDate><source>Jornal C</source></item>"
                   "<item><title>sem link</title><link>javascript:x</link></item>"
                   "</channel></rss>")
            return httpx.Response(200, text=rss)
        if host == "api.coingecko.com" and "/market_chart" in request.url.path:
            base = {"bitcoin": 100000, "ethereum": 3500, "polygon-ecosystem-token": 0.25, "tether": 5.4}[request.url.path.split("/")[4]]
            return httpx.Response(200, json={"prices": [[1765000000000 + i * 3600000, base * (1 + i / 1000)] for i in range(169)]})
        if host == "api.frankfurter.dev":
            return httpx.Response(200, json={"base": "USD", "date": "2026-12-16", "rates": {"BRL": 5.41}})
        if host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [
                {"name": "Bebedouro", "admin1": "São Paulo", "country": "Brasil", "latitude": -20.949, "longitude": -48.479,
                 "timezone": "America/Sao_Paulo"},
                {"name": "Sem coordenada"}]})
        if host == "api.open-meteo.com":
            return httpx.Response(200, json=WEATHER)
        if host == "www.bing.com" and self.bing_rss is not None:
            return httpx.Response(200, text=self.bing_rss)
        if host == "api.coingecko.com":
            ids = request.url.params["ids"].split(",")
            return httpx.Response(200, json={k: v for k, v in CRYPTO.items() if k in ids})
        if host == "127.0.0.1" and request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        if host == "127.0.0.1" and request.url.path == "/api/generate":
            self.ollama_generate.append(json.loads(request.content))
            return httpx.Response(200, json={"done": True})
        if host == "127.0.0.1" and request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": m} for m in self.ollama_loaded]})
        if host == "127.0.0.1" and request.url.path == "/api/chat":
            self.ollama_bodies.append(json.loads(request.content))
            msg = self.ollama_replies.pop(0) if self.ollama_replies else {
                "role": "assistant", "content": "Olá, Wender."}
            return httpx.Response(200, json={"message": msg, "done": True})
        if host == "exemplo.com":
            page = "<html><body><nav>menu</nav><article><p>" + "O Flamengo venceu o jogo por 2 a 1 no Maracanã. " * 10 + "</p></article></body></html>"
            return httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"})
        if host == "ha.local":
            if request.headers.get("authorization") != "Bearer tok-ha-1234":
                return httpx.Response(401)
            if request.url.path == "/api/":
                return httpx.Response(200, json={"message": "API running."})
            if request.url.path == "/api/states":
                return httpx.Response(200, json=HA_STATES)
            if request.url.path.startswith("/api/camera_proxy/"):
                return httpx.Response(200, content=b"\xff\xd8JPEG-FALSO\xff\xd9",
                                      headers={"content-type": "image/jpeg"})
            if request.url.path.startswith("/api/services/"):
                self.ha_calls.append((request.url.path, json.loads(request.content)))
                return httpx.Response(200, json=[])
        if host == "openapi.api.govee.com":
            if request.headers.get("govee-api-key") != "gv-key-9876":
                return httpx.Response(401)
            if request.url.path.endswith("/user/devices"):
                return httpx.Response(200, json={"code": 200, "data": [
                    {"sku": "H6199", "device": "AA:BB", "deviceName": "LED do quarto", "type": "light"}]})
            if request.url.path.endswith("/device/control"):
                self.govee_calls.append(json.loads(request.content))
                return httpx.Response(200, json={"code": 200})
        if host == "api.binance.com":
            if self.binance_status != 200:
                return httpx.Response(self.binance_status, json={"code": 0, "msg": "restricted"})
            return httpx.Response(200, json={"symbol": "USDTBRL", "price": "5.4230"})
        return httpx.Response(404)


@pytest.fixture
def upstream():
    return FakeUpstream()


class FakeSearch:
    def __init__(self):
        self.queries: list[str] = []

    async def __call__(self, query: str):
        self.queries.append(query)
        return [{"title": "Resultado", "body": "Flamengo venceu por 2 a 1.",
                 "href": "https://exemplo.com/jogo"}]


class FakeEars:
    available = True
    error = None
    loaded = False
    last_used = 0.0
    warmed = 0

    async def warm_up(self):
        self.warmed += 1
        self.loaded = True

    async def transcribe(self, audio: bytes):
        return {"text": "qual a temperatura agora", "duration": 1.2}


class FakeMouth:
    available = True
    error = None

    def __init__(self):
        self.said = []

    async def speak(self, text: str) -> bytes:
        self.said.append(text)
        return b"RIFF....WAVEfmt ", "audio/wav"


@pytest.fixture
def search():
    return FakeSearch()


class FakeNews(FakeSearch):
    async def __call__(self, query: str):
        self.queries.append(query)
        return [{"title": "Copom mantém juros", "body": "Decisão unânime.", "source": "g1",
                 "date": "2026-11-07", "href": "https://g1.globo.com/economia/copom"}]


@pytest.fixture
def news():
    return FakeNews()


@pytest.fixture
def store(tmp_path):
    from sexta.store import Store
    return Store(tmp_path / "ajustes.json")


@pytest.fixture
def alerts(tmp_path):
    from sexta.cameras import Alerts
    return Alerts(tmp_path / "alertas")


@pytest.fixture
def inbox(tmp_path):
    from sexta.inbox import Inbox
    return Inbox(tmp_path / "recados")


@pytest.fixture
def fuel_log(tmp_path):
    from sexta.fuel import FuelLog
    return FuelLog(tmp_path / "carro.jsonl")


@pytest.fixture
def client(upstream, search, news, store, alerts, inbox, fuel_log):
    http = httpx.AsyncClient(transport=httpx.MockTransport(upstream.handler))
    app = create_app(settings=Settings(), client=http, search=search, news=news,
                     transcriber=FakeEars(), speaker=FakeMouth(), store=store, alerts=alerts, inbox=inbox,
                     fuel_log=fuel_log)
    with TestClient(app) as c:
        yield c


# ---------------- Rede (RPC) e Blockscout falsos para a carteira ----------------
W = lambda v: format(v % (1 << 256), "064x")
USDC_POLY, WETH_POLY = "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359", "0x7ceb23fd6bc0add59e62ac25578270cff1b9f619"
NPM, FACTORY, POOL = "0xc36442b4a4522e871399cd717abdd847ab11fe88", "0x1f98431c8ad98523631ae4a59f267346ea31f984", "0x" + "ab" * 20
AAVE_POLY = "0x794a61358d6845594f94dc1db02a252b5b4814ad"
# preço do WETH em USDC = 3500 -> preço bruto token1/token0 = 1e12 / 3500
_TICK = int(math.log(1e12 / 3500) / math.log(1.0001))
_SQRT = int(math.sqrt(1.0001 ** _TICK) * 2 ** 96)
_TL, _TU = (_TICK // 10 - 100) * 10, (_TICK // 10 + 100) * 10


def _abi_string(txt):
    b = txt.encode().hex()
    return "0x" + W(32) + W(len(txt)) + b.ljust(64, "0")


def fake_rpc(c, eth):
    if c["method"] == "eth_getBalance":
        return hex(10**18) if eth else hex(100 * 10**18)
    to, data = c["params"][0]["to"].lower(), c["params"][0]["data"]
    zero = "0x" + "0" * 64
    if eth:
        return zero
    if to == "0xc2132d05d31c914a87c6611c10748aeb04b58e8f" and data.startswith("0x70a08231"):
        return "0x" + W(250 * 10**6)
    if to == AAVE_POLY and data.startswith("0xbf92857c"):
        return "0x" + "".join(W(v) for v in (1000 * 10**8, 400 * 10**8, 300 * 10**8, 8000, 7500, int(1.85e18)))
    if to == NPM and data.startswith("0x70a08231"):
        return "0x" + W(1)
    if to == NPM and data.startswith("0x2f745c59"):
        return "0x" + W(777)
    if to == NPM and data.startswith("0x99fbab88"):
        return "0x" + "".join(W(v) for v in (0, 0, int(USDC_POLY, 16), int(WETH_POLY, 16), 500, _TL, _TU, 10**15, 0, 0, 2 * 10**6, 0))
    if to == FACTORY and data.startswith("0x1698ee82"):
        return "0x" + W(int(POOL, 16))
    if to == POOL and data.startswith("0x3850c7bd"):
        return "0x" + W(_SQRT) + W(_TICK) + "0" * 64 * 5
    if to in (USDC_POLY, WETH_POLY) and data.startswith("0x313ce567"):
        return "0x" + W(6 if to == USDC_POLY else 18)
    if to in (USDC_POLY, WETH_POLY) and data.startswith("0x95d89b41"):
        return _abi_string("USDC" if to == USDC_POLY else "WETH")
    return zero


def fake_blockscout(request, eth):
    path = request.url.path
    if path.endswith("/token-balances"):
        if eth:
            return httpx.Response(200, json=[])
        tok = lambda sym, name, dec, rate=None, typ="ERC-20", addr="0x" + "11" * 20: {
            "address": addr, "symbol": sym, "name": name, "decimals": str(dec), "type": typ, "exchange_rate": rate}
        return httpx.Response(200, json=[
            {"token": tok("USDT", "Tether USD", 6, "1.0"), "value": str(250 * 10**6)},
            {"token": tok("aPolWETH", "Aave Polygon WETH", 18), "value": str(5 * 10**17)},
            {"token": tok("variableDebtPolUSDC", "Aave Polygon Variable Debt USDC", 6), "value": str(400 * 10**6)},
            {"token": tok("FREE-AIRDROP", "Visit spam.site", 18), "value": str(10**24)},
            {"token": tok("UNI-V3-POS", "Uniswap V3 Positions NFT-V1", 0, typ="ERC-721"), "value": "1", "token_id": "777"},
        ])
    return httpx.Response(200, json={"coin_balance": str(10**18 if eth else 100 * 10**18), "exchange_rate": "3500" if eth else "0.25"})


@pytest.fixture(autouse=True)
def _sem_pausa_no_rpc(monkeypatch):
    """Nos testes, a segunda tentativa da rede não espera."""
    from sexta import onchain
    monkeypatch.setattr(onchain, "RPC_PAUSE", 0)
