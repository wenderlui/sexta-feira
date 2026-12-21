"""Encomendas a caminho, lidas dos e-mails (Gmail) das lojas e transportadoras.

Conexão: Gmail com "senha de app" (Conta Google › Segurança › Senhas de app; precisa da verificação
em duas etapas). Fica só no PC. O painel só LÊ os e-mails (IMAP em modo leitura), não apaga nem marca.

Entende Amazon, USPS, UPS, FedEx, DHL, OnTrac, Shein, Temu, AliExpress, eBay, Walmart, Target,
Best Buy e Correios. Junta os e-mails da mesma entrega (número de rastreio ou do pedido) e fica com
o estado mais novo: pedido → enviado → saiu para entrega → entregue.
"""

from __future__ import annotations

import asyncio
import email
import email.header
import email.utils
import html
import imaplib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

ORDEM = {"pedido": 0, "enviado": 1, "saiu": 2, "entregue": 3, "problema": 2}
ROTULO = {"pedido": "pedido feito", "enviado": "a caminho", "saiu": "saiu para entrega", "entregue": "entregue",
          "problema": "problema na entrega"}

LOJAS = [
    ("amazon", "Amazon"), ("usps", "USPS"), ("ups.com", "UPS"), ("fedex", "FedEx"), ("dhl", "DHL"),
    ("ontrac", "OnTrac"), ("shein", "Shein"), ("temu", "Temu"), ("aliexpress", "AliExpress"), ("ebay", "eBay"),
    ("walmart", "Walmart"), ("target", "Target"), ("bestbuy", "Best Buy"), ("correios", "Correios"),
    ("mercadolivre", "Mercado Livre"), ("shopee", "Shopee"), ("tcgplayer", "TCGplayer"), ("etsy", "Etsy"),
]

STATUS = [  # ordem importa: o mais forte primeiro
    ("problema", r"delivery (?:attempt|exception)|unable to deliver|tentativa de entrega|n[aã]o foi poss[ií]vel entregar|delayed|atrasad"),
    ("entregue", r"\bdelivered\b|has been delivered|was delivered|\bentregue\b|foi entregue|entrega realizada"),
    ("saiu", r"out for delivery|arriving today|saiu para (?:a )?entrega|chega hoje|ser[aá] entregue hoje"),
    ("enviado", r"\bshipped\b|has shipped|on (?:its|the) way|in transit|arriving|enviad[oa]|a caminho|em tr[aâ]nsito|despachad"),
    ("pedido", r"order (?:confirmation|confirmed|received|placed)|thanks for your order|pedido (?:confirmado|recebido|realizado)|compra confirmada"),
]

RASTREIO = [
    ("UPS", r"\b1Z[0-9A-Z]{16}\b"),
    ("USPS", r"\b(?:94|93|92|95)\d{20}\b|\b(?:420\d{5})?9[1-5]\d{20}\b"),
    ("Correios", r"\b[A-Z]{2}\d{9}BR\b"),
    ("Amazon", r"\bTBA\d{12}\b"),
    ("FedEx", r"(?:fedex[^0-9]{0,40}tracking (?:number|#|no\.)?[: ]*)(\d{12,15})\b"),
]
PEDIDO = r"\b(\d{3}-\d{7}-\d{7})\b|(?:order|pedido)\s*(?:#|n[ºo°.]*)\s*([A-Z0-9-]{6,24})"

DIAS_EN = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
MESES = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
MESES.update({m: i for i, m in enumerate(["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
                                           "agosto", "setembro", "outubro", "novembro", "dezembro"], 1)})


def _dec(v: str | None) -> str:
    if not v:
        return ""
    out = []
    for part, enc in email.header.decode_header(v):
        out.append(part.decode(enc or "utf-8", "replace") if isinstance(part, bytes) else part)
    return "".join(out)


def _body(msg: email.message.Message, limit: int = 20000) -> str:
    texts = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ct = part.get_content_type()
        if ct not in ("text/plain", "text/html") or part.get_filename():
            continue
        try:
            raw = part.get_payload(decode=True) or b""
            t = raw.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if ct == "text/html":
            t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
            t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        texts.append(t)
        if ct == "text/plain":
            break
    return re.sub(r"\s+", " ", " ".join(texts))[:limit]


def eta_of(text: str, sent: datetime) -> str | None:
    """'Arriving Tuesday', 'Arriving today', 'Estimated delivery: December 23', 'previsão de entrega 23/12'."""
    t = text.lower()
    if re.search(r"arriving today|chega hoje|entrega hoje|out for delivery|saiu para entrega", t):
        return sent.date().isoformat()
    if re.search(r"arriving tomorrow|chega amanh", t):
        return (sent + timedelta(days=1)).date().isoformat()
    m = re.search(r"(?:arriving|arrives|delivery|deliver(?:ed)? by|expected)\s*(?:on|by|:)?\s*(?:\w+day,?\s+)?(" + "|".join(k for k in MESES if k.isascii() and len(k) > 4 or k in ("may", "june", "july")) + r")\s+(\d{1,2})", t)
    if m and m.group(1) in MESES:
        mo, d = MESES[m.group(1)], int(m.group(2))
        y = sent.year + (1 if mo < sent.month - 6 else 0)
        try:
            return datetime(y, mo, d).date().isoformat()
        except ValueError:
            pass
    m = re.search(r"(?:arriving|arrives|chega(?:r[aá])?)\s+(?:on\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", t)
    if m:
        days = (DIAS_EN[m.group(1)] - sent.weekday()) % 7 or 7
        return (sent + timedelta(days=days)).date().isoformat()
    m = re.search(r"previs[aã]o de entrega[^\d]{0,20}(\d{1,2})/(\d{1,2})", t)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        try:
            return datetime(sent.year + (1 if mo < sent.month - 6 else 0), mo, d).date().isoformat()
        except ValueError:
            pass
    return None


def item_of(subject: str) -> str:
    s = subject
    m = re.search(r'["“](.+?)["”]', s)
    if m:
        return m.group(1)[:90]
    s = re.sub(r"(?i)^(?:re|fwd?):\s*", "", s)
    s = re.sub(r"(?i)\b(your|seu|sua)\b.*?\b(order|pedido|package|pacote|encomenda)\b\s*(of|de)?\s*", "", s)
    s = re.sub(r"(?i)\b(has shipped|shipped|is out for delivery|was delivered|delivered|foi enviad[oa]|saiu para entrega|foi entregue)\b.*$", "", s)
    s = re.sub(r"(?i)^(shipped|delivered|out for delivery|arriving \w+)[:\-–]\s*", "", s)
    return s.strip(" :-–")[:90]


def parse_message(sender: str, subject: str, body: str, sent: datetime) -> dict[str, Any] | None:
    """Um e-mail → {loja, status, rastreio, pedido, item, previsao, quando} ou None se não for de entrega."""
    low_from = sender.lower()
    loja = next((nome for chave, nome in LOJAS if chave in low_from), None)
    txt = f"{subject} {body[:6000]}"
    status = next((s for s, pat in STATUS if re.search(pat, subject, re.I)), None) or \
        next((s for s, pat in STATUS if re.search(pat, body[:3000], re.I)), None)
    if not status or (not loja and not re.search(r"track|rastre|shipment|encomenda|package|pacote", txt, re.I)):
        return None
    rastreio = transportadora = None
    for nome, pat in RASTREIO:
        m = re.search(pat, txt, re.I)
        if m:
            rastreio, transportadora = (m.group(m.lastindex) if m.lastindex else m.group(0)).strip().upper(), nome
            break
    m = re.search(PEDIDO, txt, re.I)
    pedido = (m.group(1) or m.group(2)) if m else None
    return {"loja": loja or (email.utils.parseaddr(sender)[0] or "Loja")[:40], "status": status,
            "rastreio": rastreio, "transportadora": transportadora, "pedido": pedido, "item": item_of(subject),
            "previsao": eta_of(txt, sent), "quando": sent.isoformat(timespec="minutes")}


def group(entries: list[dict], now: datetime, keep_delivered_days: int = 2) -> list[dict]:
    """Junta e-mails da mesma entrega e fica com o estado mais novo."""
    groups: list[dict] = []

    def same(g: dict, e: dict) -> bool:
        if e.get("rastreio") and e["rastreio"] == g.get("rastreio"):
            return True
        if g["loja"] != e["loja"]:
            return False
        if e.get("pedido") and e["pedido"] in g["_pedidos"]:
            return True
        a, b = (e.get("item") or "").lower().rstrip(". …"), (g.get("item") or "").lower().rstrip(". …")
        return len(a) >= 12 and len(b) >= 12 and (a[:24] == b[:24] or a.startswith(b) or b.startswith(a))

    for e in sorted(entries, key=lambda x: x["quando"]):
        g = next((g for g in groups if same(g, e)), None)
        if not g:
            key = e.get("rastreio") or e.get("pedido") or f"{e['loja']}{e['item'][:30]}{e['quando']}"
            groups.append({**e, "id": re.sub(r"[^A-Za-z0-9]", "", key)[-24:] or key, "_pedidos": {e["pedido"]} - {None}})
            continue
        if ORDEM[e["status"]] >= ORDEM[g["status"]] or e["quando"] > g["quando"]:
            for k in ("status", "quando"):
                g[k] = e[k]
        for k in ("rastreio", "transportadora", "previsao", "pedido"):
            if e.get(k):
                g[k] = e[k]
        if e.get("pedido"):
            g["_pedidos"].add(e["pedido"])
        if len(e.get("item") or "") > len(g.get("item") or ""):
            g["item"] = e["item"]
    out = []
    for g in groups:
        g.pop("_pedidos", None)
        g["rotulo"] = ROTULO[g["status"]]
        if g["status"] == "entregue":
            if datetime.fromisoformat(g["quando"]) < now - timedelta(days=keep_delivered_days):
                continue
        out.append(g)
    order = {"saiu": 0, "problema": 1, "enviado": 2, "pedido": 3, "entregue": 4}
    out.sort(key=lambda g: (order[g["status"]], g.get("previsao") or "9999", g["quando"]))
    return out


QUERY = ('newer_than:21d (from:amazon OR from:usps OR from:ups OR from:fedex OR from:dhl OR from:ontrac OR '
         'from:shein OR from:temu OR from:aliexpress OR from:ebay OR from:walmart OR from:target OR from:bestbuy OR '
         'from:correios OR from:mercadolivre OR from:shopee OR from:tcgplayer OR from:etsy OR '
         'subject:(shipped OR "out for delivery" OR delivered OR arriving OR enviado OR "saiu para entrega" OR entregue OR rastreio))')


def _fetch_imap(user: str, app_password: str, max_msgs: int = 80) -> list[tuple[str, str, str, datetime]]:
    box = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
    try:
        box.login(user, app_password.replace(" ", ""))
        box.select("INBOX", readonly=True)  # só leitura: não marca nada como lido
        typ, data = box.uid("SEARCH", "X-GM-RAW", f'"{QUERY.replace(chr(34), chr(92) + chr(34))}"')
        if typ != "OK":
            return []
        uids = (data[0] or b"").split()[-max_msgs:]
        out = []
        for uid in reversed(uids):
            typ, msg_data = box.uid("FETCH", uid, "(BODY.PEEK[])")
            if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            try:
                sent = email.utils.parsedate_to_datetime(msg.get("Date"))
            except (TypeError, ValueError):
                sent = datetime.now(timezone.utc)
            if sent.tzinfo is None:
                sent = sent.replace(tzinfo=timezone.utc)
            out.append((_dec(msg.get("From")), _dec(msg.get("Subject")), _body(msg), sent))
        return out
    finally:
        try:
            box.logout()
        except Exception:
            pass


async def fetch_packages(user: str, app_password: str, tz, now: datetime | None = None) -> dict[str, Any]:
    msgs = await asyncio.to_thread(_fetch_imap, user, app_password)
    entries = []
    for sender, subject, body, sent in msgs:
        e = parse_message(sender, subject, body, sent.astimezone(tz))
        if e:
            entries.append(e)
    now = now or datetime.now(tz)
    return {"encomendas": group(entries, now), "emails_lidos": len(msgs),
            "atualizado": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def changes(old: list[dict] | None, new: list[dict]) -> list[dict]:
    """Entregas que passaram para 'saiu para entrega', 'entregue' ou 'problema' desde a última leitura.
    Na primeira leitura (old None) não avisa nada: só aprende o que já existe."""
    if old is None:
        return []
    before = {g["id"]: g["status"] for g in old}
    return [g for g in new if g["status"] in ("saiu", "entregue", "problema") and before.get(g["id"]) != g["status"]]
