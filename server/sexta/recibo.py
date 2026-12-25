"""Abastecimento informado pela pessoa: foto do recibo ou da bomba (IA de visão local) ou mensagem
("abasteci 10 galões, paguei $34"). Só vale o que faz sentido: galões x preço tem que dar o total."""

from __future__ import annotations

import base64
import io
import re
from datetime import datetime, timedelta

from .esperto import _valores, plain

PROMPT = ("A foto pode ser um recibo de posto de gasolina dos Estados Unidos ou o visor da bomba de combustível. "
          "tipo: 'recibo' (papel ou tela de recibo de combustível), 'bomba' (visor da bomba) ou 'outro' (qualquer outra coisa). "
          "Copie os números exatamente como aparecem, com todas as casas decimais, sem calcular nem adivinhar: "
          "galoes = quantidade (GALLONS, GAL, VOLUME); preco_galao = preço por galão (PRICE/GAL, PPG), normalmente com 3 casas; "
          "total = valor do combustível em dólares (FUEL TOTAL, SALE, THIS SALE), sem outros produtos. "
          "data (AAAA-MM-DD; no recibo americano vem mês/dia/ano) e hora (HH:MM, 24 horas) se estiverem impressas. "
          "Use null no que não der para ler. Responda só JSON.")
_N = {"type": ["number", "null"]}
_T = {"type": ["string", "null"]}
SCHEMA = {"type": "object", "properties": {
    "tipo": {"type": "string", "enum": ["recibo", "bomba", "outro"]}, "galoes": _N, "preco_galao": _N, "total": _N,
    "data": _T, "hora": _T}, "required": ["tipo", "galoes", "preco_galao", "total", "data", "hora"]}


def preparar_foto(b64: str, lado: int = 1400) -> str:
    """Endireita e diminui a foto (o modelo lê melhor e mais rápido). Levanta ValueError se não for imagem."""
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(base64.b64decode(b64, validate=True)))).convert("RGB")
    except Exception as exc:
        raise ValueError("Não consegui abrir essa foto.") from exc
    im.thumbnail((lado, lado))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def _entre(v, a: float, b: float) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and a <= v <= b else None


def fechar(gal, total, preco, preco_ref: float, max_gal: float, foto: bool = False) -> dict:
    """Completa e confere os três valores. Levanta ValueError com a explicação quando não fecha."""
    lidos = [x for x in (gal, total, preco) if x is not None]
    g, t, p = _entre(gal, 0.2, max_gal), _entre(total, 0.5, 250), _entre(preco, 1.0, 10)
    if len([x for x in (g, t, p) if x is not None]) < len(lidos):
        raise ValueError("Esses números não parecem de um abastecimento deste carro.")
    if g and t and p:
        if abs(g * p - t) > max(0.05, 0.015 * t):
            raise ValueError(f"Os números não fecham: {g:g} galões × ${p:g} não dá ${t:.2f}.")
        return {"gal": round(g, 3), "total": round(t, 2), "preco": round(p, 3), "estimado": False}
    if g and t:
        p = t / g
        if not 1.0 <= p <= 10:
            raise ValueError(f"Os números não fecham: ${t:.2f} por {g:g} galões daria ${p:.2f} o galão.")
    elif g and p:
        t = g * p
    elif t and p:
        g = t / p
    elif foto or not (g or t):
        raise ValueError("Não consegui ler os galões e o total.")
    else:  # só um valor na mensagem: completa com o preço conhecido
        g, t = (g, g * preco_ref) if g else (t / preco_ref, t)
        return {"gal": round(g, 3), "total": round(t, 2), "preco": round(preco_ref, 3), "estimado": True}
    if g > max_gal:
        raise ValueError(f"{g:.1f} galões não cabem no tanque.")
    return {"gal": round(g, 3), "total": round(t, 2), "preco": round(p, 3), "estimado": False}


_NUM = r"(\d+(?:[.,]\d+)*)"
_num = lambda s: _valores(s)[0] if _valores(s) else None


def ler_texto(texto: str) -> dict:
    """'abasteci 10 galões a 3,39, paguei $33.90' → {galoes, total, preco_galao}"""
    t = plain(texto)
    out: dict = {"galoes": None, "total": None, "preco_galao": None}
    por_gal = r"\s*(?:dolar\w*|usd)?\s*(?:o|por|/|cada|no)\s*gal\w*"
    m = re.search(r"(?:us)?\$?\s*" + _NUM + por_gal, t) or re.search(r"gal\w*\s*(?:a|por)\s*(?:us)?\$?\s*" + _NUM, t)
    if m and (_num(m[1]) or 99) <= 10:
        out["preco_galao"] = _num(m[1])
        t = t[:m.start(1)] + " " + t[m.end(1):]
    m = re.search(_NUM + r"\s*gal", t)
    if m:
        out["galoes"] = _num(m[1])
        t = t[:m.start()] + " " + t[m.end():]
    m = re.search(r"\$\s*" + _NUM, t) or re.search(_NUM + r"\s*(?:dolar\w*|usd|\$)", t) or re.search(r"(?:pag\w+|deu|total(?: de)?)\s+" + _NUM, t)
    if m:
        out["total"] = _num(m[1])
    return out


def quando(d: dict, texto: str, now: datetime) -> datetime:
    """Hora do abastecimento: a do recibo (se for dos últimos 3 dias), 'ontem' na mensagem, ou agora."""
    try:
        t = datetime.fromisoformat(f"{d.get('data')}T{d.get('hora') or '12:00'}").replace(tzinfo=now.tzinfo)
        if now - timedelta(days=3) <= t <= now:
            return t
    except ValueError:
        pass
    if re.search(r"\bontem\b", plain(texto)):
        return (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    return now
