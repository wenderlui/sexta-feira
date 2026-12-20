"""Ponte com o bot do WhatsApp (fichario-tcg/bot), que roda no mesmo PC.

O bot já fala com o carro (Hyundai Bluelink), com as câmeras Blink e com o banco das coleções
de cartas (Pokémon e Lorcana). Ele abre uma API só em 127.0.0.1 (PAINEL_TOKEN no .env do bot) e o
painel lê tudo por ela, sem guardar senha da Blink nem da Hyundai aqui.
"""

from __future__ import annotations

from typing import Any

import httpx

DEFAULT_URL = "http://127.0.0.1:8787"


class BotError(Exception):
    pass


class Bot:
    def __init__(self, client: httpx.AsyncClient, url: str, token: str):
        self.client, self.url, self.token = client, (url or DEFAULT_URL).rstrip("/"), token

    def _h(self) -> dict:
        return {"X-Painel-Token": self.token}

    async def _req(self, method: str, path: str, timeout: float = 20, body: dict | None = None) -> httpx.Response:
        try:
            r = await self.client.request(method, f"{self.url}{path}", headers=self._h(), timeout=timeout, json=body)
        except httpx.HTTPError as exc:
            raise BotError(f"o bot não respondeu ({exc.__class__.__name__}). Ele está ligado?") from exc
        if r.status_code == 401:
            raise BotError("o bot recusou a senha (PAINEL_TOKEN)")
        if r.status_code >= 400:
            try:
                detail = r.json().get("erro")
            except ValueError:
                detail = None
            raise BotError(detail or f"o bot respondeu {r.status_code}")
        return r

    async def json(self, path: str, method: str = "GET", timeout: float = 20, body: dict | None = None) -> dict[str, Any]:
        r = await self._req(method, path, timeout, body)
        try:
            data = r.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):  # outro programa na porta, resposta cortada etc.
            raise BotError("o bot mandou uma resposta que não entendi")
        return data

    async def image(self, path: str, method: str = "GET", timeout: float = 20) -> bytes:
        data = (await self._req(method, path, timeout)).content
        if not data.startswith(b"\xff\xd8"):  # começo de todo JPEG
            raise BotError("o bot não mandou uma foto")
        return data

    async def avisar(self, texto: str, para: str = "donos") -> dict:
        """Manda uma mensagem no WhatsApp dos donos (CASA_NUMEROS) ou de uma pessoa pelo nome."""
        return await self.json("/avisar", "POST", 20, {"texto": texto, "para": para})

    async def perguntar(self, texto: str, pergunta_id: str, para: str = "donos", validade_min: int = 60) -> dict:
        """Pergunta sim/não no WhatsApp. A resposta volta para POST /api/resposta da Sexta."""
        return await self.json("/perguntar", "POST", 20, {"texto": texto, "id": pergunta_id, "para": para,
                                                           "validade_min": validade_min})

    async def check(self) -> str:
        s = await self.json("/saude")
        parts = [name for name, on in (("carro", s.get("carro")), ("câmeras", s.get("blink")),
                                       ("coleções", s.get("colecoes"))) if on]
        return "conectado: " + (", ".join(parts) if parts else "nada configurado no bot ainda")
