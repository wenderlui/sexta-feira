"""Tudo o que um endereço 0x… tem em Ethereum e Polygon (só leitura, grátis, sem chave).

- Tokens: lista completa pelo Blockscout (API pública). Se ele falhar, cai na lista de
  tokens conhecidos lida direto da rede (onchain.evm_balances).
- Aave v3: depósitos (aTokens), dívidas (variableDebt) e o resumo da conta
  (getUserAccountData: colateral, dívida, quanto ainda pode pegar e fator de saúde).
- Uniswap v3: posições de liquidez (NFT do NonfungiblePositionManager): par, faixa de
  preço, se está dentro da faixa e quanto de cada moeda tem agora.

Nada aqui assina ou move fundos.
"""
from __future__ import annotations

import math
from typing import Any

import httpx

from . import onchain

BLOCKSCOUT = {"ethereum": "https://eth.blockscout.com", "polygon": "https://polygon.blockscout.com"}
AAVE_POOL = {"ethereum": "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2", "polygon": "0x794a61358D6845594F94dc1DB02A252b5b4814aD"}
UNI_NPM = "0xC36442b4a4522E871399CD717aBDD847Ab11FE88"      # mesmo endereço nas duas redes
UNI_FACTORY = "0x1F98431c8aD98523631AE4a59f267346ea31F984"
MAX_POSITIONS = 200  # as mais novas; posição encerrada continua contando no endereço
BATCH = 50            # chamadas por pedido ao RPC

# token "embrulhado" ou estável -> moeda do painel
ALIAS = {"WETH": "ETH", "WBTC": "BTC", "WPOL": "POL", "WMATIC": "POL", "MATIC": "POL", "USDC.E": "USDC", "USDT0": "USDT"}
STABLE = {"USDC", "USDT", "DAI", "USDC.E", "USDT0"}

SEL = {"account": "0xbf92857c", "positions": "0x99fbab88", "getPool": "0x1698ee82", "slot0": "0x3850c7bd",
       "decimals": "0x313ce567", "symbol": "0x95d89b41", "balanceOf": "0x70a08231", "byIndex": "0x2f745c59",
       "provider": "0x0542975c", "reserves": "0xd1946dbc", "dataProvider": "0xe860accb", "oracle": "0xfca513a8",
       "userReserve": "0x28dd2d01", "assetPrice": "0xb3596f07"}


def norm(sym: str) -> str:
    s = (sym or "").upper()
    return ALIAS.get(s, s)


def _word(addr_or_int: Any) -> str:
    if isinstance(addr_or_int, int):
        return format(addr_or_int % (1 << 256), "064x")
    return addr_or_int.lower().removeprefix("0x").rjust(64, "0")


def _words(hexdata: str | None) -> list[int]:
    h = (hexdata or "0x")[2:]
    return [int(h[i:i + 64], 16) for i in range(0, len(h) - len(h) % 64, 64)]


def _signed(v: int, bits: int = 24) -> int:
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def _addr(v: int) -> str:
    return "0x" + format(v, "040x")[-40:]


def _string(hexdata: str | None) -> str:
    """Decodifica um retorno `string` da ABI (ou bytes32, em tokens antigos)."""
    h = (hexdata or "0x")[2:]
    try:
        if len(h) >= 128:
            n = int(h[64:128], 16)
            return bytes.fromhex(h[128:128 + 2 * n]).decode("utf-8", "replace")
        return bytes.fromhex(h).rstrip(b"\0").decode("utf-8", "replace")
    except ValueError:
        return "?"


def classify(sym: str, name: str) -> tuple[str, str]:
    """(categoria, moeda de base). Categorias: token, aave_deposito, aave_divida, pool."""
    s, n = sym or "", (name or "").lower()
    if s.lower().startswith("variabledebt") or s.lower().startswith("stabledebt") or "debt" in n and "aave" in n:
        base = s
        for p in ("variableDebt", "stableDebt"):
            if base.startswith(p):
                base = base[len(p):]
        for p in ("Eth", "Pol", "Polygon", "Ethereum"):
            if base.startswith(p) and len(base) > len(p):
                base = base[len(p):]
        return "aave_divida", norm(base)
    if "aave" in n and s.startswith("a"):
        base = s[1:]
        for p in ("Eth", "Pol"):
            if base.startswith(p) and len(base) > len(p):
                base = base[len(p):]
        return "aave_deposito", norm(base)
    if s.upper() in ("UNI-V2", "SLP", "SUSHI-LP") or "-lp" in s.lower() or " lp" in n or "liquidity" in n:
        return "pool", s
    return "token", norm(s)


async def _blockscout(client: httpx.AsyncClient, rede: str, address: str) -> list[dict]:
    base = BLOCKSCOUT[rede]
    r = await client.get(f"{base}/api/v2/addresses/{address}", timeout=15)
    r.raise_for_status()
    info = r.json()
    out = []
    coin = int(info.get("coin_balance") or 0)
    if coin:
        nativo = onchain.NETWORKS[rede]["nativo"]
        out.append({"symbol": nativo, "nome": nativo, "qtd": coin / 1e18, "categoria": "token", "base": nativo,
                    "preco_usd": _f(info.get("exchange_rate")), "contrato": None})
    r = await client.get(f"{base}/api/v2/addresses/{address}/token-balances", timeout=15)
    r.raise_for_status()
    for row in r.json():
        tok = row.get("token") or {}
        if tok.get("type") != "ERC-20":
            continue
        try:
            qtd = int(row.get("value") or 0) / 10 ** int(tok.get("decimals") or 18)
        except (TypeError, ValueError):
            continue
        if qtd <= 0:
            continue
        cat, base_sym = classify(tok.get("symbol") or "?", tok.get("name") or "")
        out.append({"symbol": (tok.get("symbol") or "?")[:20], "nome": (tok.get("name") or "")[:60], "qtd": qtd,
                    "categoria": cat, "base": base_sym, "preco_usd": _f(tok.get("exchange_rate")),
                    "contrato": tok.get("address") or tok.get("address_hash")})
    return out


def _f(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


async def _call(client, rede: str, calls: list[tuple[str, str]]) -> list[str | None]:
    """Várias chamadas eth_call de uma vez (to, data)."""
    out: list[str | None] = []
    for i in range(0, len(calls), BATCH):
        out += await onchain._rpc_batch(client, onchain.NETWORKS[rede]["rpc"], [
            {"method": "eth_call", "params": [{"to": to, "data": data}, "latest"]} for to, data in calls[i:i + BATCH]])
    return out


async def aave_account(client, rede: str, address: str) -> dict | None:
    (res,) = await _call(client, rede, [(AAVE_POOL[rede], SEL["account"] + _word(address))])
    w = _words(res)
    if len(w) < 6 or (w[0] == 0 and w[1] == 0):
        return None
    hf = w[5] / 1e18
    return {"colateral_usd": round(w[0] / 1e8, 2), "divida_usd": round(w[1] / 1e8, 2),
            "disponivel_usd": round(w[2] / 1e8, 2), "ltv_pct": w[4] / 100,
            "liquidacao_pct": w[3] / 100, "saude": None if w[1] == 0 or hf > 1e6 else round(hf, 3)}


async def aave_assets(client, rede: str, address: str) -> tuple[list[dict], list[dict]]:
    """(depósitos, dívidas) por moeda, lidos dos contratos da Aave, sem depender do Blockscout."""
    prov, lst = await _call(client, rede, [(AAVE_POOL[rede], SEL["provider"]), (AAVE_POOL[rede], SEL["reserves"])])
    assets = [_addr(w) for w in _words(lst)[2:]]
    if not assets or not _words(prov):
        return [], []
    data, oracle = [_addr((_words(x) or [0])[0]) for x in await _call(
        client, rede, [(_addr(_words(prov)[0]), SEL[k]) for k in ("dataProvider", "oracle")])]
    user = [_words(x) for x in await _call(client, rede, [(data, SEL["userReserve"] + _word(t) + _word(address)) for t in assets])]
    mine = [(t, w[0], w[1] + w[2]) for t, w in zip(assets, user) if len(w) >= 3 and (w[0] or w[1] or w[2])]
    meta = await _call(client, rede, [c for t, _, _ in mine for c in (
        (t, SEL["decimals"]), (t, SEL["symbol"]), (oracle, SEL["assetPrice"] + _word(t)))])
    deps, debts = [], []
    for i, (_, dep, debt) in enumerate(mine):
        dec, sym, price = meta[3 * i:3 * i + 3]
        if not _words(dec):  # sem as casas decimais a quantidade sairia errada
            continue
        unit, usd = 10 ** _words(dec)[0], (_words(price) or [0])[0] / 1e8 or None
        for raw, out in ((dep, deps), (debt, debts)):
            if raw and (usd is None or raw / unit * usd >= 0.01):  # ignora poeira
                out.append({"base": norm(_string(sym)), "qtd": raw / unit, "preco_usd": usd})
    return deps, debts


def v3_amounts(liq: int, sqrt_price_x96: int, tick_lower: int, tick_upper: int) -> tuple[float, float, bool]:
    """Quantidades (sem casas decimais) de token0 e token1 de uma posição Uniswap v3."""
    sp = sqrt_price_x96 / 2 ** 96
    sa, sb = math.sqrt(1.0001 ** tick_lower), math.sqrt(1.0001 ** tick_upper)
    if sp <= sa:
        return liq * (sb - sa) / (sa * sb), 0.0, False
    if sp >= sb:
        return 0.0, liq * (sb - sa), False
    return liq * (sb - sp) / (sp * sb), liq * (sp - sa), True


async def uniswap_positions(client, rede: str, address: str) -> list[dict]:
    (bal,) = await _call(client, rede, [(UNI_NPM, SEL["balanceOf"] + _word(address))])
    total = (_words(bal) or [0])[0]
    if not total:
        return []
    ids = [(_words(x) or [0])[0] for x in await _call(
        client, rede, [(UNI_NPM, SEL["byIndex"] + _word(address) + _word(i)) for i in range(max(0, total - MAX_POSITIONS), total)])]
    raw = await _call(client, rede, [(UNI_NPM, SEL["positions"] + _word(i)) for i in ids])
    pos = []
    for tid, res in zip(ids, raw):
        w = _words(res)
        if len(w) < 12 or w[7] == 0:  # liquidez zero: posição fechada
            continue
        pos.append({"id": tid, "t0": _addr(w[2]), "t1": _addr(w[3]), "fee": w[4], "tl": _signed(w[5]), "tu": _signed(w[6]),
                    "liq": w[7], "owed0": w[10], "owed1": w[11]})
    if not pos:
        return []
    tokens = sorted({p["t0"] for p in pos} | {p["t1"] for p in pos})
    meta = await _call(client, rede, [(t, SEL[k]) for t in tokens for k in ("decimals", "symbol")])
    info = {t: {"dec": (_words(meta[2 * i]) or [18])[0], "sym": _string(meta[2 * i + 1])} for i, t in enumerate(tokens)}
    pools = await _call(client, rede, [(UNI_FACTORY, SEL["getPool"] + _word(p["t0"]) + _word(p["t1"]) + _word(p["fee"])) for p in pos])
    slots = await _call(client, rede, [(_addr((_words(a) or [0])[0]), SEL["slot0"]) for a in pools])
    out = []
    for p, s in zip(pos, slots):
        w = _words(s)
        if not w:
            continue
        a0, a1, dentro = v3_amounts(p["liq"], w[0], p["tl"], p["tu"])
        i0, i1 = info[p["t0"]], info[p["t1"]]
        out.append({"id": p["id"], "rede": onchain.NETWORKS[rede]["nome"], "sym0": i0["sym"], "sym1": i1["sym"],
                    "qtd0": a0 / 10 ** i0["dec"], "qtd1": a1 / 10 ** i1["dec"], "dentro": dentro,
                    "taxa_pct": p["fee"] / 10000,
                    "taxas0": p["owed0"] / 10 ** i0["dec"], "taxas1": p["owed1"] / 10 ** i1["dec"]})
    return out


HYPERLIQUID = "https://api.hyperliquid.xyz/info"


async def hyperliquid(client: httpx.AsyncClient, address: str) -> dict | None:
    """Conta de trade na Hyperliquid (é onde a OneKey abre os Perps): valor da conta e posições abertas."""
    async def info(kind: str) -> Any:
        r = await client.post(HYPERLIQUID, json={"type": kind, "user": address.lower()}, timeout=12)
        r.raise_for_status()
        return r.json()

    perp = await info("clearinghouseState")
    if not isinstance(perp, dict):
        raise ValueError("resposta fora do formato")
    posicoes = []
    for ap in perp.get("assetPositions") or []:
        p = (ap or {}).get("position") or {}
        szi = _f(p.get("szi"))
        if not szi:
            continue
        lev = p.get("leverage") or {}
        posicoes.append({"coin": str(p.get("coin", "?")), "lado": "COMPRA" if szi > 0 else "VENDA", "tamanho": abs(szi),
                         "entrada": _f(p.get("entryPx")), "valor_usd": _f(p.get("positionValue")),
                         "pnl_usd": _f(p.get("unrealizedPnl")), "retorno_pct": round((_f(p.get("returnOnEquity")) or 0) * 100, 2),
                         "alavancagem": _f(lev.get("value")), "liquidacao": _f(p.get("liquidationPx")),
                         "margem_usd": _f(p.get("marginUsed"))})
    spot = await info("spotClearinghouseState")
    spot_usd = sum(_f(b.get("total")) or 0 for b in ((spot or {}).get("balances") or [])
                   if norm(str(b.get("coin", ""))) in STABLE)
    # sem saber o modo da conta, não soma: um palpite errado conta a margem duas vezes (o erro sobe e vira aviso)
    modo = await info("userAbstraction")
    perp_usd = _f((perp.get("marginSummary") or {}).get("accountValue")) or 0.0
    # conta unificada: o USDC do spot já é a margem e já inclui o lucro aberto; somar o perp seria contar duas vezes
    if modo in ("unifiedAccount", "portfolioMargin"):
        unificada = True
    elif modo in ("default", "disabled"):
        unificada = False
    else:
        raise ValueError(f"modo de conta desconhecido: {str(modo)[:40]}")
    total = spot_usd if unificada else perp_usd + spot_usd
    if not total and not posicoes:
        return None
    return {"conta_usd": round(total, 2), "unificada": unificada, "posicoes": posicoes,
            "pnl_usd": round(sum(p["pnl_usd"] or 0 for p in posicoes), 2)}


async def scan_evm(client: httpx.AsyncClient, address: str) -> dict[str, Any]:
    """Tokens, Aave e pools em Ethereum e Polygon. Cada parte que falhar vira um aviso, sem derrubar o resto."""
    tokens, aave, pools, erros = [], [], [], []
    for rede, net in onchain.NETWORKS.items():
        nome = net["nome"]
        try:
            rows = await _blockscout(client, rede, address)
        except (httpx.HTTPError, ValueError) as exc:
            erros.append(f"{nome}: lista completa indisponível ({exc.__class__.__name__}), mostrando só os tokens conhecidos")
            try:
                rows = [{**r, "nome": r["symbol"], "categoria": "token", "base": r["symbol"], "preco_usd": None, "contrato": None}
                        for r in await onchain.evm_balances_one(client, rede, address)]
            except onchain.ChainError as exc2:
                erros.append(f"{nome}: {exc2}")
                rows = []
        for r in rows:
            r["rede"] = nome
        tokens += [r for r in rows if r["categoria"] in ("token", "pool")]
        deps = [r for r in rows if r["categoria"] == "aave_deposito"]
        divs = [r for r in rows if r["categoria"] == "aave_divida"]
        try:
            conta = await aave_account(client, rede, address)
        except onchain.ChainError as exc:
            conta = None
            erros.append(f"Aave {nome}: {exc}")
        if conta and not deps and not divs:
            try:
                deps, divs = await aave_assets(client, rede, address)
            except onchain.ChainError as exc:
                erros.append(f"Aave {nome}: {exc}")
        if conta or deps or divs:
            aave.append({"rede": nome, **(conta or {}),
                         "depositos": [{"symbol": d["base"], "qtd": d["qtd"], "preco_usd": d["preco_usd"]} for d in deps],
                         "dividas": [{"symbol": d["base"], "qtd": d["qtd"], "preco_usd": d["preco_usd"]} for d in divs]})
        try:
            pools += await uniswap_positions(client, rede, address)
        except onchain.ChainError as exc:
            erros.append(f"Pools {nome}: {exc}")
    trades = []
    try:
        hl = await hyperliquid(client, address)
        if hl:
            trades.append({"plataforma": "Hyperliquid", **hl})
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
        erros.append(f"Trade (Hyperliquid) indisponível ({exc.__class__.__name__}): patrimônio sem a conta de trade")
    return {"tokens": tokens, "aave": aave, "pools": pools, "trades": trades, "erros": erros}
