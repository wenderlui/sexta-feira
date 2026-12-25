"""Painel em widgets: notícias da região, gráfico de 7 dias, carteira, gasto de combustível e câmeras."""
import json

import httpx
from datetime import datetime
from zoneinfo import ZoneInfo

from sexta.fuel import FuelLog, day_usage, summary
from sexta.news import parse_regions

TZ = ZoneInfo("America/New_York")


def test_news_two_regions_newest_first(client, upstream):
    d = client.get("/api/news").json()
    assert [r["nome"] for r in d["regioes"]] == ["Lowell, MA", "Bebedouro, SP"]
    lowell = d["regioes"][0]["itens"]
    # Lowell vem em inglês: a manchete é traduzida e o original fica guardado
    assert lowell[0]["titulo"] == "PT: Notícia nova de Lowell" and lowell[0]["fonte"] == "Jornal B"
    assert lowell[0]["traduzido"] and lowell[0]["original"] == "Notícia nova de Lowell"
    assert all(i["link"].startswith("https://") for i in lowell)
    # a mesma manchete em dois jornais aparece uma vez só
    assert [i["original"] for i in lowell] == ["Notícia nova de Lowell", "Notícia antiga de Lowell"]
    assert not any(i.get("traduzido") for i in d["regioes"][1]["itens"])  # Bebedouro já é em português
    # a última região pedida (Bebedouro) foi em português
    assert upstream.last_request["news.google.com"].url.params["hl"] == "pt-BR"


def test_news_regions_from_env():
    r = parse_regions("Bebedouro|Bebedouro SP|pt;Boston|Boston MA|en")
    assert r == [{"nome": "Bebedouro", "q": "Bebedouro SP", "lang": "pt"}, {"nome": "Boston", "q": "Boston MA", "lang": "en"}]
    assert parse_regions("")[0]["nome"] == "Lowell, MA"


def test_chart_7_days(client):
    d = client.get("/api/chart").json()
    syms = {s["symbol"]: s for s in d["series"]}
    assert set(syms) == {"BTC", "ETH", "POL", "USDT"}
    assert syms["USDT"]["vs"] == "brl"
    assert len(syms["BTC"]["points"]) <= 84 and syms["BTC"]["change_7d"] > 0


def test_portfolio_save_and_value(client):
    r = client.put("/api/portfolio", json={"itens": [
        {"symbol": "btc", "qtd": 0.1, "preco_medio": 90000},
        {"symbol": "ETH", "qtd": 2, "tipo": "trade", "nota": "long"},
        {"symbol": "USDT", "qtd": 1000}]})
    assert r.status_code == 200 and r.json()["itens"][0]["symbol"] == "BTC"
    p = client.get("/api/portfolio").json()
    btc = p["itens"][0]
    assert btc["valor_usd"] == 10100.05 and btc["lucro_usd"] == 1100.05
    assert p["itens"][1]["tipo"] == "trade" and p["itens"][1]["valor_usd"] == 7000
    assert p["total_usd"] > 18000 and p["total_brl"] > p["total_usd"]
    assert client.put("/api/portfolio", json={"itens": [{"symbol": "BTC", "qtd": -1}]}).status_code == 422


def test_fuel_yesterday_ignores_refuel():
    rows = [
        {"t": "2026-12-16T22:00:00-05:00", "fuel": 80, "km": 1000},   # base (antes de ontem acabar)
        {"t": "2026-12-17T08:30:00-05:00", "fuel": 75, "km": 1040},
        {"t": "2026-12-17T12:00:00-05:00", "fuel": 70, "km": 1080},
        {"t": "2026-12-17T13:00:00-05:00", "fuel": 100, "km": 1082},  # abasteceu
        {"t": "2026-12-17T19:00:00-05:00", "fuel": 95, "km": 1120},
        {"t": "2026-12-18T09:00:00-05:00", "fuel": 90, "km": 1160},
    ]
    d = day_usage(rows, datetime(2026, 12, 17, 15, tzinfo=TZ), TZ, 71.2, 3.10)
    assert d["pct"] == 15 and d["litros"] == 10.7 and d["km"] == 120
    assert d["galoes"] == 2.82 and d["custo_usd"] == 8.75 and d["km_por_litro"] == 11.2
    s = summary(rows, "America/New_York", 71.2, 3.10, now=datetime(2026, 12, 18, 10, tzinfo=TZ))
    assert s["ontem"]["dia"] == "2026-12-17" and s["hoje"]["pct"] == 5


def test_fuel_log_records_only_new_readings(tmp_path):
    log = FuelLog(tmp_path / "c.jsonl")
    car = {"atualizado": "2026-12-17T08:30:00Z", "combustivel": 50, "hodometro_km": 10}
    assert log.record(car) and not log.record(car)
    assert not log.record({"atualizado": None, "combustivel": 50})
    assert len(FuelLog(tmp_path / "c.jsonl").rows) == 1


def test_car_route_adds_fuel_summary(client, fuel_log):
    client.put("/api/connections/bot", json={"values": {"url": "http://127.0.0.1:8787", "token": "ponte-secreta-123"}})
    c = client.get("/api/car").json()
    assert "ontem" in c["consumo"] and c["consumo"]["tanque_l"] == 71.2
    assert len(fuel_log.rows) == 1


def test_widget_cameras_saved(client):
    assert client.get("/api/widgets").json()["cameras"] == []
    assert client.put("/api/widgets", json={"cameras": ["blink:1", "blink:2"]}).json()["cameras"] == ["blink:1", "blink:2"]
    assert client.get("/api/widgets").json()["cameras"] == ["blink:1", "blink:2"]
    assert client.put("/api/widgets", json={"cameras": ["../x"]}).status_code == 422


def test_ai_knows_news(client, upstream):
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "notícias de Bebedouro"}]})
    system = upstream.ollama_bodies[-1]["messages"][0]["content"]
    assert "Notícias de Bebedouro, SP: Notícia nova de Bebedouro (Jornal B)" in system


# ---------------- Carteira pelo endereço (só leitura) ----------------
ADDR = "0x" + "ab" * 20


def test_wallet_address_validation(client):
    r = client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": "minha seed palavra palavra"}]})
    assert r.status_code == 422
    r = client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR, "nome": "MetaMask"}]})
    assert r.status_code == 200
    assert r.json()["enderecos"][0]["curto"] == "0xabab…abab"


def test_wallet_reads_chain_balances(client, upstream):
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}, {"endereco": "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh"}]})
    client.put("/api/portfolio", json={"itens": [{"symbol": "ETH", "qtd": 0.5, "tipo": "trade"}], "precos": {"BTC": 50000}})
    p = client.get("/api/portfolio").json()
    by = {(i["symbol"], i["fonte"]): i for i in p["itens"]}
    # Ethereum: 1 ETH nativo; Polygon: 100 POL nativo e 250 USDT
    assert by[("ETH", "endereço")]["qtd"] == 1.0
    assert by[("POL", "endereço")]["qtd"] == 100.0
    assert by[("USDT", "endereço")]["qtd"] == 250.0 and by[("USDT", "endereço")]["redes"] == ["Polygon"]
    # Bitcoin pelo mempool.space: 0,02 BTC, com o preço médio informado
    btc = by[("BTC", "endereço")]
    assert btc["qtd"] == 0.02 and btc["preco_medio"] == 50000 and btc["lucro_usd"] is not None
    assert by[("ETH", "manual")]["tipo"] == "trade"
    assert p["var_24h_usd"] is not None and p["maior_alta"]["symbol"]


def test_wallet_goes_to_ai(client, upstream):
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "como está minha carteira?"}]})
    prompt = json.dumps(upstream.ollama_bodies[-1], ensure_ascii=False)
    assert "Carteira de cripto do usuário" in prompt and "POL 100.0" in prompt


def test_car_commands(client, upstream):
    from test_painel_novo import connect_bot
    assert client.post("/api/car/travar").status_code == 400  # sem o bot ligado
    connect_bot(client)
    r = client.post("/api/car/ligar?c=40")
    assert r.status_code == 200
    assert ("cmd", "ligar", "32") in upstream.bot_calls  # temperatura limitada a 32 °C
    assert client.post("/api/car/explodir").status_code == 404


def test_hourly_snapshot_only_updates_panel(client, upstream):
    from test_painel_novo import connect_bot
    connect_bot(client)
    # a foto guardada (2026-12-16) é velha: tira uma nova
    done = client.portal.call(client.app.state.snap_widget_cams)
    assert done == ["blink:42"]
    assert ("POST", "/cameras/42/foto-nova") in upstream.bot_calls
    # a foto nova já aparece no painel
    assert client.get("/api/cameras/blink:42/image").content == b"\xff\xd8NOVA"


# ---------------- Contingência: nada pode derrubar o painel ----------------
def test_wallet_survives_rpc_down(client, upstream):
    """RPC público e mempool fora do ar: mostra o cadastrado à mão e avisa do endereço."""
    upstream.fail.update({"ethereum-rpc.publicnode.com", "eth.llamarpc.com", "1rpc.io", "mempool.space", "blockstream.info",
                          "polygon-bor-rpc.publicnode.com", "polygon-rpc.com", "eth.blockscout.com", "polygon.blockscout.com"})
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR, "nome": "MetaMask"}, {"endereco": "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh"}]})
    client.put("/api/portfolio", json={"itens": [{"symbol": "BTC", "qtd": 0.1, "tipo": "trade"}]})
    r = client.get("/api/portfolio")
    assert r.status_code == 200
    p = r.json()
    assert any(i["fonte"] == "manual" for i in p["itens"])
    assert any("MetaMask" in e for e in p["erros"]) and any("Bitcoin" in e for e in p["erros"])


def test_wallet_survives_crypto_prices_down(client, upstream):
    upstream.fail.add("api.coingecko.com")
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    p = client.get("/api/portfolio").json()
    assert p["itens"] and p["var_24h_usd"] == 0  # sem preço: valores vazios, sem erro
    assert client.get("/api/chart").status_code in (200, 502)


def test_news_survives_translation_down(client, upstream):
    from sexta import news
    news._translated.clear()  # sem traduções guardadas de outro teste
    upstream.fail.add("translate.googleapis.com")
    d = client.get("/api/news").json()
    lowell = d["regioes"][0]["itens"]
    assert lowell and all(not i.get("traduzido") for i in lowell)  # fica o original em inglês


def test_news_one_region_down(client, upstream):
    upstream.fail.add("news.google.com")
    assert client.get("/api/news").status_code == 502  # o widget mostra "Sem notícias agora"


def test_bot_down_everything_answers(client, upstream):
    from test_painel_novo import connect_bot
    connect_bot(client)
    upstream.fail.add("bot")
    assert client.post("/api/car/travar").status_code == 502
    assert client.get("/api/cameras").json()["cameras"] == []
    assert client.post("/api/cameras/blink:42/refresh").status_code == 400
    assert client.portal.call(client.app.state.snap_widget_cams) == []
    assert client.get("/api/portfolio").status_code == 200
    assert client.get("/api/weather").status_code == 200


def test_ai_context_survives_everything_down(client, upstream):
    upstream.fail.update({"api.coingecko.com", "news.google.com", "api.open-meteo.com", "economia.awesomeapi.com.br", "api.frankfurter.dev"})
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "oi"}]})
    assert r.status_code == 200


def test_invalid_inputs_rejected(client):
    assert client.put("/api/portfolio", json={"itens": [], "precos": {"BTC": -1}}).status_code == 422
    assert client.put("/api/portfolio", json={"itens": [], "precos": {"B-T": 10}}).status_code == 422
    assert client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": "0x123"}]}).status_code == 422
    assert client.post("/api/car/ligar?c=abc").status_code == 422


def test_translation_gives_up_on_local_ai_quickly(client, upstream):
    """Google e IA local fora do ar: tenta a IA uma vez só e mostra o original."""
    from sexta import news
    news._translated.clear()
    upstream.fail.update({"translate.googleapis.com", "127.0.0.1"})
    before = upstream.calls.get("127.0.0.1", 0)
    d = client.get("/api/news").json()
    assert all(not i.get("traduzido") for i in d["regioes"][0]["itens"])
    assert upstream.calls.get("127.0.0.1", 0) - before == 1


def test_snapshot_skips_recent_photo(client, upstream, monkeypatch):
    """Reiniciar o painel não tira foto se a última tem menos de uma hora."""
    from datetime import datetime, timezone
    from test_painel_novo import connect_bot
    connect_bot(client)
    real = upstream.bot
    def bot(request):
        r = real(request)
        if request.url.path == "/cameras":
            d = r.json(); d["cameras"][0]["foto_em"] = datetime.now(timezone.utc).isoformat()
            return httpx.Response(200, json=d)
        return r
    monkeypatch.setattr(upstream, "bot", bot)
    assert client.portal.call(client.app.state.snap_widget_cams) == []
    assert ("POST", "/cameras/42/foto-nova") not in upstream.bot_calls


def test_wallet_reads_aave_and_pools(client, upstream):
    """Tudo do endereço: tokens (Blockscout), Aave (depósito, dívida, saúde) e posição Uniswap v3."""
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    p = client.get("/api/portfolio").json()
    syms = {i["symbol"] for i in p["itens"]}
    assert {"ETH", "POL", "USDT"} <= syms
    assert "aPolWETH" not in syms and "variableDebtPolUSDC" not in syms  # vão para a seção Aave
    spam = next(i for i in p["itens"] if i["symbol"] == "FREE-AIRDROP")
    assert spam["oculto"]  # sem preço: escondido por padrão
    (aave,) = p["aave"]
    assert aave["rede"] == "Polygon" and aave["saude"] == 1.85 and aave["divida_usd"] == 400
    assert aave["depositos"][0]["symbol"] == "ETH" and aave["dividas"][0]["symbol"] == "USDC"
    assert aave["dividas"][0]["usd"] == 400.0
    (pool,) = p["pools"]
    assert (pool["sym0"], pool["sym1"], pool["dentro"], pool["taxa_pct"]) == ("USDC", "WETH", True, 0.05)
    assert pool["usd"] > 0 and pool["taxas_usd"] == 2.0
    assert p["patrimonio_usd"] > 600  # tokens + (1000 - 400 do Aave) + pool


def test_wallet_view_hides_items(client, upstream):
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    p = client.get("/api/portfolio").json()
    usdt = next(i for i in p["itens"] if i["symbol"] == "USDT")
    pool = p["pools"][0]
    r = client.put("/api/wallet/view", json={"ocultos": [usdt["chave"], pool["chave"]], "min_usd": 0})
    assert r.json()["min_usd"] == 0
    p2 = client.get("/api/portfolio").json()
    assert next(i for i in p2["itens"] if i["symbol"] == "USDT")["oculto"]
    assert p2["pools"][0]["oculto"]
    assert p2["patrimonio_usd"] < p["patrimonio_usd"]
    assert client.put("/api/wallet/view", json={"min_usd": -5}).status_code == 422


def test_wallet_blockscout_down_uses_rpc(client, upstream):
    upstream.fail.update({"eth.blockscout.com", "polygon.blockscout.com"})
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    p = client.get("/api/portfolio").json()
    syms = {i["symbol"] for i in p["itens"]}
    assert {"ETH", "POL", "USDT"} <= syms
    assert p["aave"][0]["saude"] == 1.85 and p["pools"]  # Aave e pools vêm direto da rede
    assert any("lista completa indisponível" in e for e in p["erros"])


def test_news_region_failure_retries_sooner(client, upstream):
    """Se uma região falhar, a busca seguinte (depois de 5 min, não 30) já tenta de novo."""
    from sexta import news
    news._translated.clear()
    upstream.fail.add("translate.googleapis.com")
    orig = news.fetch_news
    calls = {"n": 0}
    async def flaky(client_, regions, ollama=None):
        calls["n"] += 1
        d = await orig(client_, regions, ollama)
        if calls["n"] == 1:
            d["regioes"][0] = {"nome": d["regioes"][0]["nome"], "itens": [], "erro": "HTTPStatusError"}
        return d
    news.fetch_news = flaky
    try:
        assert client.get("/api/news").json()["regioes"][0]["itens"] == []
        cache = client.app.state.cache
        now = [cache._clock()]
        cache._clock = lambda: now[0]
        now[0] += 60
        assert client.get("/api/news").json()["cached"] is True  # 1 min depois: ainda do cache
        now[0] += 300
        d = client.get("/api/news").json()  # 6 min depois: busca de novo (não espera 30 min)
        assert d["cached"] is False and d["regioes"][0]["itens"] and calls["n"] == 2
    finally:
        news.fetch_news = orig


def _row(t, fuel, km=None):
    return {"t": t, "fuel": fuel, "km": km}


def test_fuel_ignores_bad_bluelink_reading_and_noise():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/New_York")
    rows = [
        _row("2026-12-16T22:00:00-05:00", 60),
        _row("2026-12-17T08:00:00-05:00", 59.5),  # ruído (menos de 1%)
        _row("2026-12-17T09:00:00-05:00", 60),    # volta: não é abastecimento
        _row("2026-12-17T10:00:00-05:00", 20),    # leitura solta do Bluelink
        _row("2026-12-17T11:00:00-05:00", 58),
        _row("2026-12-17T18:00:00-05:00", 55),
    ]
    d = day_usage(rows, datetime(2026, 12, 17, 12, tzinfo=tz), tz, 71.2, 3.4)
    assert d["pct"] == 5.0  # 60 → 55, sem contar o 20 nem o vai-e-volta


def test_fuel_refuel_midday_and_midnight_noise():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/New_York")
    rows = [
        _row("2026-12-22T17:00:00-05:00", 56),
        _row("2026-12-22T22:00:00-05:00", 58),  # oscilou para cima antes da meia-noite: não é gasto
        _row("2026-12-23T08:00:00-05:00", 56),
        _row("2026-12-23T10:00:00-05:00", 45),
        _row("2026-12-23T11:00:00-05:00", 44),  # 1% que ficava de fora da conta
        _row("2026-12-23T14:00:00-05:00", 99),  # abasteceu
        _row("2026-12-23T18:00:00-05:00", 85),
    ]
    d = day_usage(rows, datetime(2026, 12, 23, 12, tzinfo=tz), tz, 71.2, 3.4)
    assert d["pct"] == 26.0  # (56 - 44) + (99 - 85)
    assert d["galoes"] == 4.89 and d["custo_usd"] == 16.63
    assert d["abasteceu_galoes"] == 10.34 and d["fim_pct"] == 85


def test_fuel_weekly_average_refuels_and_forecast():
    from zoneinfo import ZoneInfo
    from sexta.fuel import forecast
    tz = ZoneInfo("America/New_York")
    rows, level = [], 90.0
    for day in range(10, 20):  # 5% por dia, abastece no dia 15
        if day == 15:
            rows.append(_row(f"2026-12-{day}T07:00:00-05:00", level))
            level = 95.0
        rows.append(_row(f"2026-12-{day}T08:00:00-05:00", level))
        level -= 5
        rows.append(_row(f"2026-12-{day}T20:00:00-05:00", level))
    s = summary(rows, "America/New_York", 71.2, 3.4, now=datetime(2026, 12, 20, 9, tzinfo=tz))
    assert s["media_7d"]["dias"] == 7
    assert abs(s["media_7d"]["litros_dia"] - 0.05 * 71.2) < 0.05
    assert len(s["abastecimentos"]) == 1 and s["abastecimentos"][0]["para_pct"] == 95.0
    assert s["previsao"]["quando"] == "em 10 dias"  # tanque em 70%: (70 - 15) / 5% por dia
    assert forecast(19, 3.56, 71.2)["quando"] == "hoje"      # (19-15)% = 2,8 L: menos de 1 dia
    assert forecast(22, 3.56, 71.2)["quando"] == "amanhã"
    assert forecast(12, None, 71.2)["quando"] == "hoje"
