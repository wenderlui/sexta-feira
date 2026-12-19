"""Saldos da carteira pelo endereço público (só leitura, sem chave e sem custo).

- Ethereum e Polygon (endereço 0x…): saldo nativo (ETH, POL) e tokens conhecidos
  (USDT, USDC, UNI, LINK, WETH, WBTC) por RPC público, com eth_call balanceOf.
- Bitcoin (bc1…, 1…, 3…): mempool.space, com blockstream.info de reserva.

Nada aqui assina ou move fundos: só o endereço público é usado.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any

import httpx

EVM_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
BTC_RE = re.compile(r"^(bc1[02-9ac-hj-np-z]{11,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$")

# rede: (rpc públicos em ordem, símbolo nativo, tokens: símbolo do painel, contrato, casas)
NETWORKS: dict[str, dict[str, Any]] = {
    "ethereum": {
        "nome": "Ethereum",
        "rpc": ["https://ethereum-rpc.publicnode.com", "https://eth.llamarpc.com", "https://1rpc.io/eth"],
        "nativo": "ETH",
        "tokens": [
            ("USDT", "0xdAC17F958D2ee523a2206206994597C13D831ec7", 6),
            ("USDC", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", 6),
            ("UNI", "0x1f9840a85d5aF5bf1D1762F925BDADdC4201F984", 18),
            ("LINK", "0x514910771AF9Ca656af840dff83E8264EcF986CA", 18),
            ("POL", "0x455e53CBB86018Ac2B8092FdCd39d8444aFFC3F6", 18),
            ("BTC", "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599", 8),  # WBTC
        ],
    },
    "polygon": {
        "nome": "Polygon",
        "rpc": ["https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com", "https://1rpc.io/matic"],
        "nativo": "POL",
        "tokens": [
            ("USDT", "0xc2132D05D31c914a87C6611C10748AEb04B58e8F", 6),
            ("USDC", "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359", 6),
            ("USDC", "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174", 6),  # USDC.e
            ("ETH", "0x7ceB23fD6bC0adD59E62ac25578270cFf1b9f619", 18),  # WETH
            ("BTC", "0x1BFD67037B42Cf73acF2047067bd4F2C47D9BfD6", 8),  # WBTC
            ("LINK", "0xb0897686c545045aFc77CF20eC7A532E3120E0F1", 18),
            ("UNI", "0xb33EaAd8d922B1083446DC23f610c2567fB5180f", 18),
        ],
    },
}
BTC_APIS = ["https://mempool.space/api/address/", "https://blockstream.info/api/address/"]


class ChainError(Exception):
    pass


def kind(address: str) -> str | None:
    a = (address or "").strip()
    if EVM_RE.match(a):
        return "evm"
    if BTC_RE.match(a):
        return "btc"
    return None


def short(address: str) -> str:
    return f"{address[:6]}…{address[-4:]}"


def clean_address(raw: dict) -> dict:
    addr = str(raw.get("endereco") or "").strip()
    k = kind(addr)
    if not k:
        raise ValueError("endereço inválido: use um 0x… (Ethereum/Polygon) ou um de Bitcoin")
    out = {"endereco": addr, "tipo": k}
    nome = str(raw.get("nome") or "").strip()[:30]
    if nome:
        out["nome"] = nome
    return out


RPC_RETRIES = 2
RPC_PAUSE = 1.0  # segundos, cresce a cada tentativa


async def _rpc_batch(client: httpx.AsyncClient, urls: list[str], calls: list[dict]) -> list[Any]:
    body = [{"jsonrpc": "2.0", "id": i, **c} for i, c in enumerate(calls)]
    last: Exception | None = None
    # o primeiro às vezes recusa uma consulta e aceita logo depois: tenta de novo antes de desistir
    for n, url in enumerate([*urls, *urls[:1] * RPC_RETRIES]):
        try:
            if n >= len(urls):
                await asyncio.sleep(RPC_PAUSE * (n - len(urls) + 1))
            r = await client.post(url, json=body, timeout=15)
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, list):
                raise ChainError("resposta inesperada do RPC")
            by_id = {d.get("id"): d for d in data}
            return [by_id.get(i, {}).get("result") for i in range(len(calls))]
        except (httpx.HTTPError, ValueError, ChainError) as exc:
            last = exc
    raise ChainError(f"RPC sem resposta: {last.__class__.__name__ if last else '?'}")


def _hex_amount(value: Any, decimals: int) -> float:
    if not isinstance(value, str) or not value.startswith("0x") or value == "0x":
        return 0.0
    return int(value, 16) / 10 ** decimals


async def evm_balances_one(client: httpx.AsyncClient, rede: str, address: str) -> list[dict]:
    """Saldo nativo e dos tokens conhecidos numa rede, direto pelo RPC (reserva do Blockscout)."""
    net = NETWORKS[rede]
    pad = address.lower()[2:].rjust(64, "0")
    calls = [{"method": "eth_getBalance", "params": [address, "latest"]}]
    calls += [{"method": "eth_call", "params": [{"to": c, "data": "0x70a08231" + pad}, "latest"]}
              for _, c, _ in net["tokens"]]
    results = await _rpc_batch(client, net["rpc"], calls)
    amounts = [(net["nativo"], _hex_amount(results[0], 18))]
    amounts += [(sym, _hex_amount(res, dec)) for (sym, _, dec), res in zip(net["tokens"], results[1:])]
    return [{"symbol": sym, "qtd": qtd, "rede": net["nome"]} for sym, qtd in amounts if qtd > 0]


async def evm_balances(client: httpx.AsyncClient, address: str) -> list[dict]:
    out = []
    for rede in NETWORKS:
        out += await evm_balances_one(client, rede, address)
    return out


async def btc_balance(client: httpx.AsyncClient, address: str) -> list[dict]:
    last: Exception | None = None
    for base in BTC_APIS:
        try:
            r = await client.get(base + address, timeout=15)
            r.raise_for_status()
            d = r.json()
            sats = sum((d.get(k) or {}).get("funded_txo_sum", 0) - (d.get(k) or {}).get("spent_txo_sum", 0)
                       for k in ("chain_stats", "mempool_stats"))
            return [{"symbol": "BTC", "qtd": sats / 1e8, "rede": "Bitcoin"}] if sats > 0 else []
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
    raise ChainError(f"Bitcoin sem resposta: {last.__class__.__name__ if last else '?'}")


KEEP_OLD = 3600  # segundos em que a última leitura boa ainda serve


def merge_holdings(old: dict | None, new: dict) -> tuple[dict, bool]:
    """Sem internet a leitura volta vazia ou pela metade: fica a última boa (até 1 h), com aviso, e tenta de novo logo."""
    if not new.get("falhou") and not new.get("parcial"):
        return new, True
    if old and not old.get("falhou") and not old.get("parcial") and time.time() - old.get("lido_em", 0) < KEEP_OLD:
        hora = time.strftime("%H:%M", time.localtime(old["lido_em"]))
        aviso = f"Sem leitura nova da carteira: valores das {hora}"
        return {**old, "erros": [aviso] + [e for e in old["erros"] if not e.startswith("Sem leitura nova")]}, False
    return new, False


async def fetch_holdings(client: httpx.AsyncClient, addresses: list[dict]) -> dict[str, Any]:
    """Tudo dos endereços: tokens somados por moeda, Aave e pools. Um endereço com erro não derruba os outros."""
    from . import defi  # evita import circular

    total: dict[str, dict] = {}
    aave, pools, trades, erros = [], [], [], []

    def add(sym: str, qtd: float, rede: str, preco: float | None = None, nome: str = "", categoria: str = "token"):
        t = total.setdefault(sym, {"symbol": sym, "qtd": 0.0, "redes": [], "preco_usd": None, "nome": nome, "categoria": categoria})
        t["qtd"] += qtd
        if rede not in t["redes"]:
            t["redes"].append(rede)
        if t["preco_usd"] is None and preco is not None:
            t["preco_usd"] = preco

    for a in addresses:
        quem = a.get("nome") or short(a["endereco"])
        if a["tipo"] == "btc":
            try:
                for row in await btc_balance(client, a["endereco"]):
                    add("BTC", row["qtd"], row["rede"])
            except ChainError as exc:
                erros.append(f"{quem}: {exc}")
            continue
        scan = await defi.scan_evm(client, a["endereco"])
        for r in scan["tokens"]:
            sym = r["base"] if r["categoria"] == "token" else r["symbol"]
            add(sym, r["qtd"], r["rede"], r.get("preco_usd"), r.get("nome", ""), r["categoria"])
        aave += [{**x, "endereco": quem} for x in scan["aave"]]
        pools += [{**x, "endereco": quem} for x in scan["pools"]]
        trades += [{**x, "endereco": quem} for x in scan.get("trades", [])]
        erros += [f"{quem}: {e}" for e in scan["erros"]]
    itens = [{**t, "qtd": round(t["qtd"], 8)} for t in total.values()]
    # a lista do Blockscout falhar não conta: os tokens conhecidos, a Aave e as pools vêm direto da rede
    # rede fora do ar: o total sairia errado. Só o trade fora: o total sai sem ele, com aviso (parcial)
    falhou = any("sem resposta" in e for e in erros)
    parcial = any("Trade (Hyperliquid)" in e for e in erros)
    return {"itens": itens, "aave": aave, "pools": pools, "trades": trades, "erros": erros,
            "falhou": falhou, "parcial": parcial, "lido_em": time.time()}
