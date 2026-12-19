"""Carteira lida direto da rede: posições novas da Uniswap e moedas da Aave sem o Blockscout."""

import pytest

import conftest
from conftest import AAVE_POLY, NPM, USDC_POLY, W, WETH_POLY

ADDR = "0x" + "a" * 40
PROV, DATA, ORACLE = ("0x" + x * 20 for x in ("c1", "c2", "c3"))


@pytest.fixture
def rede(monkeypatch):
    """Troca respostas da rede falsa: rede[(contrato, seletor)] = função(dados) -> retorno."""
    extra, orig = {}, conftest.fake_rpc

    def rpc(c, eth):
        if c["method"] == "eth_call" and not eth:
            call = c["params"][0]
            f = extra.get((call["to"].lower(), call["data"][:10]))
            if f:
                return f(call["data"])
        return orig(c, eth)
    monkeypatch.setattr(conftest, "fake_rpc", rpc)
    return extra


def _ler(client):
    client.put("/api/wallet/addresses", json={"enderecos": [{"endereco": ADDR}]})
    return client.get("/api/portfolio").json()


def test_posicao_nova_aparece_depois_de_muitas_encerradas(client, upstream, rede):
    aberta = conftest.fake_rpc({"method": "eth_call", "params": [{"to": NPM, "data": "0x99fbab88"}]}, False)
    rede[NPM, "0x70a08231"] = lambda d: "0x" + W(60)
    rede[NPM, "0x2f745c59"] = lambda d: "0x" + W(1000 + int(d[-64:], 16))
    rede[NPM, "0x99fbab88"] = lambda d: aberta if int(d[-64:], 16) == 1059 else "0x" + W(0) * 12
    assert [p["id"] for p in _ler(client)["pools"]] == [1059]


def test_aave_mostra_as_moedas_sem_o_blockscout(client, upstream, rede):
    upstream.fail.add("polygon.blockscout.com")
    rede[AAVE_POLY, "0x0542975c"] = lambda d: "0x" + W(int(PROV, 16))
    rede[AAVE_POLY, "0xd1946dbc"] = lambda d: "0x" + W(32) + W(2) + W(int(WETH_POLY, 16)) + W(int(USDC_POLY, 16))
    rede[PROV, "0xe860accb"] = lambda d: "0x" + W(int(DATA, 16))
    rede[PROV, "0xfca513a8"] = lambda d: "0x" + W(int(ORACLE, 16))
    # 0,5 WETH depositado; em USDC, 1 unidade mínima de depósito (poeira) e 400 de dívida
    rede[DATA, "0x28dd2d01"] = lambda d: "0x" + "".join(
        W(v) for v in ((5 * 10**17, 0, 0) if WETH_POLY[2:] in d else (1, 0, 400 * 10**6))) + W(0) * 6
    rede[ORACLE, "0xb3596f07"] = lambda d: "0x" + W((3500 if WETH_POLY[2:] in d else 1) * 10**8)
    (aave,) = _ler(client)["aave"]
    assert [(x["symbol"], x["qtd"]) for x in aave["depositos"]] == [("ETH", 0.5)]
    assert aave["depositos"][0]["usd"] > 0
    assert [(x["symbol"], x["qtd"], x["usd"]) for x in aave["dividas"]] == [("USDC", 400.0, 400.0)]


CAIU = {"eth.blockscout.com", "polygon.blockscout.com", "ethereum-rpc.publicnode.com", "eth.llamarpc.com", "1rpc.io",
        "polygon-bor-rpc.publicnode.com", "polygon-rpc.com", "api.hyperliquid.xyz", "polygon.llamarpc.com"}


def test_queda_de_internet_nao_zera_a_carteira(client, upstream, monkeypatch):
    """A leitura que falhou não substitui a boa, e não fica guardada os 10 minutos inteiros."""
    cache, agora = client.app.state.cache, [1000.0]
    monkeypatch.setattr(cache, "_clock", lambda: agora[0])
    bom = _ler(client)["patrimonio_usd"]
    assert bom > 600
    upstream.fail.update(CAIU)
    agora[0] += 700
    p = client.get("/api/portfolio").json()
    assert p["patrimonio_usd"] == pytest.approx(bom, rel=0.01) and not p["incompleto"]
    assert p["erros"][0].startswith("Sem leitura nova da carteira")
    upstream.fail.difference_update(CAIU)
    agora[0] += 130  # 2 minutos depois já leu de novo
    assert not any("Sem leitura nova" in e for e in client.get("/api/portfolio").json()["erros"])


def test_queda_sem_leitura_anterior_mostra_traco(client, upstream):
    upstream.fail.update(CAIU)
    p = _ler(client)
    assert p["incompleto"] and p["patrimonio_usd"] is None and p["patrimonio_brl"] is None


def test_rpc_tenta_de_novo_quando_so_o_primeiro_funciona():
    """Os reservas recusam tudo: uma falha de um instante no primeiro não pode derrubar a leitura."""
    import asyncio
    import httpx
    from sexta import onchain
    vistos = []

    def responde(req):
        vistos.append(req.url.host)
        if req.url.host == "bom" and vistos.count("bom") > 1:
            return httpx.Response(200, json=[{"jsonrpc": "2.0", "id": 0, "result": "0x1"}])
        if req.url.host == "bom":
            raise httpx.ReadTimeout("lento", request=req)
        return httpx.Response(200, json={"error": "limite"})

    async def vai():
        async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as c:
            return await onchain._rpc_batch(c, ["https://bom", "https://reserva"], [{"method": "eth_blockNumber", "params": []}])

    assert asyncio.run(vai()) == ["0x1"]
    assert vistos == ["bom", "reserva", "bom"]
