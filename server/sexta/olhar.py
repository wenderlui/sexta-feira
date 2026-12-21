"""Olhar as câmeras: compara cada foto nova (a cada 15 min) com a anterior da mesma câmera.

1) Comparação rápida no PC, sem IA: as duas fotos em tons de cinza, pequenas, e com o brilho
   igualado (luz acendendo ou o sol mudando não contam). Se pouca coisa mudou, para aqui.
2) Mudou de verdade: a IA de visão local (qwen2.5vl) olha as duas fotos e diz o que mudou e se
   tem pessoa, animal, pacote ou carro.

As novidades aparecem no quadro das câmeras. No WhatsApp, só quando ninguém está em casa (ou de
madrugada) e só se for pessoa ou pacote, para não virar spam. Os avisos de sempre do bot continuam.
"""

from __future__ import annotations

import base64
import io
import json
import time
from typing import Any, Awaitable, Callable

SIZE = (96, 72)
CHANGED = 0.045  # fração da imagem que precisa mudar para chamar a IA

VisionMany = Callable[[list[str], str, dict], Awaitable[str]]


def _gray(jpeg: bytes):
    from PIL import Image, ImageFilter
    im = Image.open(io.BytesIO(jpeg)).convert("L").resize(SIZE).filter(ImageFilter.GaussianBlur(1.2))
    px = list(im.tobytes())  # modo L: um byte por pixel
    n = len(px)
    mean = sum(px) / n
    std = (sum((p - mean) ** 2 for p in px) / n) ** 0.5 or 1.0
    return [(p - mean) / std for p in px]


def change_ratio(prev: bytes, new: bytes) -> float:
    """0 = igual, 1 = tudo diferente. Robusto a mudança de luz geral."""
    try:
        a, b = _gray(prev), _gray(new)
    except Exception:
        return 1.0  # não deu para comparar: deixa a IA olhar
    diff = [abs(x - y) for x, y in zip(a, b)]
    return sum(1 for d in diff if d > 0.9) / len(diff)


PROMPT = ("Você vê duas fotos da mesma câmera de segurança da casa: a primeira é de 15 minutos atrás e a "
          "segunda é de agora. Diga o que mudou de importante. Ignore mudança de luz, sombra, sol, lâmpada "
          "acendendo, chuva, neve caindo, imagem tremida e ruído. Conte pessoas e animais que aparecem AGORA "
          "(segunda foto). Pacote = caixa ou envelope na porta. Responda só JSON, em português.")
SCHEMA = {"type": "object", "properties": {
    "mudou": {"type": "boolean"}, "pessoas": {"type": "integer"}, "animal": {"type": "boolean"},
    "pacote": {"type": "boolean"}, "carro": {"type": "boolean"},
    "descricao": {"type": "string", "description": "uma frase curta do que mudou"}},
    "required": ["mudou", "pessoas", "pacote", "descricao"]}


class CameraEyes:
    def __init__(self, vision: VisionMany | None, keep: int = 60):
        self.vision = vision
        self.last: dict[str, bytes] = {}      # câmera → última foto
        self.events: list[dict[str, Any]] = []
        self.keep = keep

    async def look(self, cam_id: str, nome: str, jpeg: bytes, now: float | None = None) -> dict | None:
        """Compara com a foto anterior. Devolve a novidade (ou None se nada mudou)."""
        prev = self.last.get(cam_id)
        self.last[cam_id] = jpeg
        if prev is None:
            return None
        ratio = change_ratio(prev, jpeg)
        if ratio < CHANGED:
            return None
        ev: dict[str, Any] = {"camera": cam_id, "nome": nome, "quando": now or time.time(), "mudanca": round(ratio, 3),
                              "mudou": True, "pessoas": 0, "pacote": False, "animal": False, "carro": False,
                              "descricao": "Mudança na imagem"}
        if self.vision:
            try:
                raw = await self.vision([base64.b64encode(prev).decode(), base64.b64encode(jpeg).decode()], PROMPT, SCHEMA)
                d = json.loads(raw)
                ev.update({k: d.get(k, ev[k]) for k in ("mudou", "pessoas", "pacote", "animal", "carro", "descricao")})
                ev["pessoas"] = int(ev["pessoas"] or 0)
            except Exception as exc:  # IA ocupada ou fora: fica a comparação simples
                ev["descricao"] = f"Mudança na imagem (a IA não olhou: {exc.__class__.__name__})"
        if not ev["mudou"]:
            return None
        self.events.append(ev)
        self.events = self.events[-self.keep:]
        return ev

    @staticmethod
    def important(ev: dict) -> bool:
        return bool(ev.get("pessoas")) or bool(ev.get("pacote"))

    @staticmethod
    def text(ev: dict) -> str:
        bits = []
        if ev.get("pessoas"):
            bits.append(f"{ev['pessoas']} pessoa{'s' if ev['pessoas'] > 1 else ''}")
        if ev.get("pacote"):
            bits.append("pacote")
        if ev.get("animal"):
            bits.append("animal")
        if ev.get("carro"):
            bits.append("carro")
        return f"📷 {ev['nome']}: {ev.get('descricao') or 'mudou algo'}" + (f" ({', '.join(bits)})" if bits else "")
