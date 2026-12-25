"""Configuração lida de variáveis de ambiente (arquivo .env opcional)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Carrega um .env simples (CHAVE=valor) sem sobrescrever o ambiente."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# Moedas do painel: símbolo exibido -> id no CoinGecko
DEFAULT_COINS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "POL": "polygon-ecosystem-token",
    "UNI": "uniswap",
    "DOT": "polkadot",
    "LINK": "chainlink",
}


def _parse_coins(raw: str | None) -> dict[str, str]:
    """Formato: "BTC:bitcoin,ETH:ethereum"."""
    if not raw:
        return dict(DEFAULT_COINS)
    coins: dict[str, str] = {}
    for item in raw.split(","):
        if ":" in item:
            symbol, cg_id = item.split(":", 1)
            coins[symbol.strip().upper()] = cg_id.strip()
    return coins or dict(DEFAULT_COINS)


@dataclass
class Settings:
    city_name: str = "Lowell, MA"
    latitude: float = 42.6334
    longitude: float = -71.3162
    timezone: str = "America/New_York"
    coins: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COINS))
    coingecko_api_key: str | None = None
    weather_ttl: int = 3600
    crypto_ttl: int = 30           # o iPad decide o ritmo: 30 s com a tela ligada, 30 min à noite
    usdtbrl_ttl: int = 1800
    tcg_ttl: int = 1800           # coleções de cartas (o bot recalcula a cada 10 min)
    car_ttl: int = 300            # carro: último estado que ele mandou (não acorda o carro)
    car_tank_l: float = 71.2      # Hyundai Santa Fe 2022: 18,8 galões
    car_fresh_min: int = 60       # pede o estado ao carro (acorda o carro) a cada N min, das 6h às 23h (em uso, a cada 15); 0 desliga
    car_fresh_bat: int = 65       # …mas não com a bateria de 12 V abaixo disso (%)
    fuel_price_gal: float = 3.40  # US$ por galão (média em Lowell, dez/2026); ajuste no .env
    news_ttl: int = 1800
    news_regions: str | None = None
    chart_ttl: int = 3600
    wallet_ttl: int = 600          # saldos dos endereços da carteira
    aave_warn: float = 1.5         # fator de saúde da Aave: abaixo disso avisa (atenção)
    aave_danger: float = 1.2       # abaixo disso avisa de novo (perigo de liquidação)
    camera_refresh: int = 60      # o iPad recarrega a foto das câmeras a cada N s
    camera_snap: int = 900        # foto nova das câmeras do painel a cada N s (0 = desliga); a IA compara as fotos
    bot_dir: str = r"C:\fichario-tcg\fichario-tcg-main\bot"  # pasta do bot: os .json dele entram na cópia da noite
    pessoas: str = "Wender,Rafaela"   # quem mora na casa (mesmos nomes de PESSOAS_NOMES no bot)
    pessoa_tela: str = "Wender"       # quem costuma falar com o iPad
    embed_model: str = "qwen3-embedding:0.6b"  # memória por significado (Ollama); sem ele, busca por palavras
    carro_frio_c: float = -5.0        # abaixo disso, com compromisso de manhã, pergunta se aquece o carro
    saida_min: int = 30               # minutos antes do compromisso em que vocês costumam sair
    ollama_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen3:8b"
    vision_model: str = "qwen2.5vl:7b"
    whisper_model: str = "large-v3-turbo"
    idle_minutes: int = 10   # IA e Whisper saem da placa de vídeo depois desse tempo sem uso
    tts_voice: str = "pf_dora"   # voz feminina pt-BR do Kokoro
    tts_speed: float = 1.05
    tts_engine: str = "edge"      # "edge" (Microsoft, natural) ou "kokoro" (só local)
    edge_voice: str = "pt-BR-FranciscaNeural"
    # Agente que vigia a Sexta e ensina a IA local (processo à parte: python -m sexta.agente)
    agente_professor: str = ""       # modelo que corrige as respostas de madrugada; vazio = o mesmo da conversa, pensando
    agente_hora_aula: int = 3        # hora da aula (GPU livre)
    agente_hora_relatorio: int = 9   # hora do relatório do dia no WhatsApp (-1 = não manda)
    agente_aprovar: bool = True      # lição nova só vale depois que um dono disser "ok"
    agente_max_licoes: int = 6       # no máximo N lições por noite
    agente_prova: bool = True        # prova de madrugada com perguntas fixas (nota de 0 a 10)

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        _load_dotenv(env_file or Path.cwd() / ".env")
        env = os.environ
        return cls(
            city_name=env.get("SEXTA_CITY_NAME", cls.city_name),
            latitude=float(env.get("SEXTA_LATITUDE", cls.latitude)),
            longitude=float(env.get("SEXTA_LONGITUDE", cls.longitude)),
            timezone=env.get("SEXTA_TIMEZONE", cls.timezone),
            coins=_parse_coins(env.get("SEXTA_COINS")),
            coingecko_api_key=env.get("COINGECKO_API_KEY") or None,
            weather_ttl=int(env.get("SEXTA_WEATHER_TTL", cls.weather_ttl)),
            crypto_ttl=int(env.get("SEXTA_CRYPTO_TTL", cls.crypto_ttl)),
            usdtbrl_ttl=int(env.get("SEXTA_USDTBRL_TTL", cls.usdtbrl_ttl)),
            tcg_ttl=int(env.get("SEXTA_TCG_TTL", cls.tcg_ttl)),
            car_ttl=int(env.get("SEXTA_CAR_TTL", cls.car_ttl)),
            car_tank_l=float(env.get("SEXTA_CAR_TANK_L", cls.car_tank_l)),
            car_fresh_min=int(env.get("SEXTA_CARRO_ATUALIZA_MIN", cls.car_fresh_min)),
            car_fresh_bat=int(env.get("SEXTA_CARRO_BATERIA_MIN", cls.car_fresh_bat)),
            fuel_price_gal=float(env.get("SEXTA_FUEL_PRICE", cls.fuel_price_gal)),
            news_ttl=int(env.get("SEXTA_NEWS_TTL", cls.news_ttl)),
            news_regions=env.get("SEXTA_NEWS") or None,
            chart_ttl=int(env.get("SEXTA_CHART_TTL", cls.chart_ttl)),
            wallet_ttl=int(env.get("SEXTA_WALLET_TTL", cls.wallet_ttl)),
            aave_warn=float(env.get("SEXTA_AAVE_AVISO", cls.aave_warn)),
            aave_danger=float(env.get("SEXTA_AAVE_PERIGO", cls.aave_danger)),
            camera_refresh=int(env.get("SEXTA_CAMERA_REFRESH", cls.camera_refresh)),
            camera_snap=int(env.get("SEXTA_CAMERA_SNAP", cls.camera_snap)),
            bot_dir=env.get("SEXTA_BOT_DIR", cls.bot_dir),
            pessoas=env.get("SEXTA_PESSOAS", cls.pessoas),
            pessoa_tela=env.get("SEXTA_PESSOA_TELA", cls.pessoa_tela),
            embed_model=env.get("SEXTA_EMBED_MODEL", cls.embed_model),
            carro_frio_c=float(env.get("SEXTA_CARRO_FRIO", cls.carro_frio_c)),
            saida_min=int(env.get("SEXTA_SAIDA_MIN", cls.saida_min)),
            ollama_url=env.get("OLLAMA_URL", cls.ollama_url).rstrip("/"),
            chat_model=env.get("SEXTA_CHAT_MODEL", cls.chat_model),
            vision_model=env.get("SEXTA_VISION_MODEL", cls.vision_model),
            whisper_model=env.get("SEXTA_WHISPER_MODEL", cls.whisper_model),
            idle_minutes=int(env.get("SEXTA_IDLE_MINUTES", cls.idle_minutes)),
            tts_voice=env.get("SEXTA_TTS_VOICE", cls.tts_voice),
            tts_speed=float(env.get("SEXTA_TTS_SPEED", cls.tts_speed)),
            tts_engine=env.get("SEXTA_TTS_ENGINE", cls.tts_engine).lower(),
            edge_voice=env.get("SEXTA_EDGE_VOICE", cls.edge_voice),
            agente_professor=env.get("AGENTE_PROFESSOR", cls.agente_professor),
            agente_hora_aula=int(env.get("AGENTE_HORA_AULA", cls.agente_hora_aula)),
            agente_hora_relatorio=int(env.get("AGENTE_HORA_RELATORIO", cls.agente_hora_relatorio)),
            agente_aprovar=env.get("AGENTE_APROVAR", "1").strip().lower() not in ("0", "false", "nao", "não"),
            agente_max_licoes=int(env.get("AGENTE_MAX_LICOES", cls.agente_max_licoes)),
            agente_prova=env.get("AGENTE_PROVA", "1").strip().lower() not in ("0", "false", "nao", "não"),
        )
