"""Conta de trade na Hyperliquid (Perps da OneKey) somada ao patrimônio, sem contar em dobro."""

import pytest

ADDR = "0x" + "a" * 40

PERP = {"marginSummary": {"accountValue": "355.847165", "totalNtlPos": "1615.600608"},
        "assetPositions": [{"type": "oneWay", "position": {
            "coin": "POL", "szi": "27228.0", "leverage": {"type": "cross", "value": 5}, "entryPx": "0.057859",
            "positionValue": "1615.600608", "unrealizedPnl": "40.212778", "returnOnEquity": "0.1276281854",
            "liquidationPx": "0.0478841839", "marginUsed": "323.120121"}}]}
SPOT = {"balances": [{"coin": "USDC", "token": 0, "total": "442.189105", "hold": "323.120121"}]}


def _ler(client):
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    return client.get("/api/portfolio").json()


@pytest.fixture
def sem_trade(client, upstream):
    return _ler(client)["patrimonio_usd"]


def test_conta_unificada_soma_so_o_usdc(client, upstream, sem_trade):
    client.app.state.cache._data.clear()
    upstream.hyperliquid = {"clearinghouseState": PERP, "spotClearinghouseState": SPOT, "userAbstraction": "unifiedAccount"}
    p = _ler(client)
    (t,) = p["trades"]
    assert t["plataforma"] == "Hyperliquid" and t["unificada"] and t["usd"] == 442.19
    (pos,) = t["posicoes"]
    assert (pos["coin"], pos["lado"], pos["tamanho"], pos["alavancagem"]) == ("POL", "COMPRA", 27228.0, 5.0)
    assert pos["pnl_usd"] == pytest.approx(40.21, abs=0.01) and pos["liquidacao"] == pytest.approx(0.04788, abs=1e-5)
    # não soma accountValue, lucro aberto nem o tamanho alavancado
    assert p["patrimonio_usd"] == pytest.approx(sem_trade + 442.19, abs=0.01)


def test_conta_separada_soma_perp_e_spot(client, upstream, sem_trade):
    client.app.state.cache._data.clear()
    spot = {"balances": [{"coin": "USDC", "total": "10.0"}]}
    upstream.hyperliquid = {"clearinghouseState": PERP, "spotClearinghouseState": spot, "userAbstraction": "default"}
    assert _ler(client)["patrimonio_usd"] == pytest.approx(sem_trade + 355.85 + 10, abs=0.01)


def test_posicao_vendida(client, upstream):
    short = {**PERP, "assetPositions": [{"position": {**PERP["assetPositions"][0]["position"], "szi": "-100", "liquidationPx": None}}]}
    upstream.hyperliquid = {"clearinghouseState": short, "spotClearinghouseState": SPOT, "userAbstraction": "unifiedAccount"}
    (pos,) = _ler(client)["trades"][0]["posicoes"]
    assert pos["lado"] == "VENDA" and pos["tamanho"] == 100 and pos["liquidacao"] is None


def test_conta_vazia_nao_aparece(client, upstream):
    assert _ler(client)["trades"] == []


def test_hyperliquid_fora_do_ar_avisa_e_mantem_o_resto(client, upstream):
    upstream.fail.add("api.hyperliquid.xyz")
    p = _ler(client)
    assert p["trades"] == [] and p["aave"] and any("Hyperliquid" in e for e in p["erros"])


def test_esconder_tira_do_total(client, upstream):
    upstream.hyperliquid = {"clearinghouseState": PERP, "spotClearinghouseState": SPOT, "userAbstraction": "unifiedAccount"}
    p = _ler(client)
    key = p["trades"][0]["chave"]
    client.put("/api/wallet/view", json={"ocultos": [key], "min_usd": 1})
    p2 = client.get("/api/portfolio").json()
    assert p2["trades"][0]["oculto"]
    assert p2["patrimonio_usd"] == pytest.approx(p["patrimonio_usd"] - 442.19, abs=0.01)


@pytest.mark.parametrize("resposta", [429, "modoNovo"])
def test_modo_da_conta_incerto_nao_soma_em_dobro(client, upstream, sem_trade, monkeypatch, resposta):
    """Se não der para saber se a conta é unificada, não chuta: avisa que o patrimônio está sem o trade."""
    import httpx
    client.app.state.cache._data.clear()
    upstream.hyperliquid = {"clearinghouseState": PERP, "spotClearinghouseState": SPOT, "userAbstraction": resposta}
    orig = upstream.handler

    def handler(request):
        if request.url.host == "api.hyperliquid.xyz" and resposta == 429 and b"userAbstraction" in request.content:
            return httpx.Response(429)
        return orig(request)
    monkeypatch.setattr(upstream, "handler", handler)
    p = _ler(client)
    assert p["trades"] == []
    assert p["patrimonio_usd"] == pytest.approx(sem_trade, abs=0.01)
    assert any("Hyperliquid" in e and "patrimônio sem a conta de trade" in e for e in p["erros"])
