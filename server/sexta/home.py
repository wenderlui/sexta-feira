"""Casa conectada: Home Assistant (hub para quase tudo) e Govee direto.

O Home Assistant roda no PC e já tem integração pronta para TVs Samsung (SmartThings),
TCL (Google TV / Android TV), câmeras Blink, ar-condicionado, Wake-on-LAN do PC etc.
A Sexta-feira só conversa com ele pela API REST, com um token de acesso de longa duração.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Any

import httpx

from .bot import DEFAULT_URL as BOT_URL, Bot, BotError
from .store import Store

# ---------------------------------------------------------------- catálogo
CATALOG: list[dict[str, Any]] = [
    {"id": "homeassistant", "name": "Home Assistant", "icon": "🏠", "kind": "native",
     "desc": "Central da casa. Por ele entram TVs, câmeras, ar-condicionado, luzes e o PC.",
     "fields": [
         {"key": "url", "label": "Endereço", "type": "url", "placeholder": "http://127.0.0.1:8123"},
         {"key": "token", "label": "Token de acesso", "type": "password",
          "help": "No Home Assistant: seu perfil > Segurança > Tokens de acesso de longa duração."},
     ]},
    {"id": "bot", "name": "Bot do WhatsApp", "icon": "🤖", "kind": "native",
     "desc": "O bot do Fichário (no mesmo PC) traz o carro, as câmeras Blink e as coleções de cartas.",
     "fields": [
         {"key": "url", "label": "Endereço", "type": "url", "placeholder": "http://127.0.0.1:8787"},
         {"key": "token", "label": "Senha da ponte", "type": "password",
          "help": "A mesma de PAINEL_TOKEN no .env do bot (pasta fichario-tcg\\bot)."},
     ]},
    {"id": "govee", "name": "Govee (LEDs)", "icon": "💡", "kind": "native",
     "desc": "Fitas e lâmpadas Govee direto pela nuvem da Govee.",
     "fields": [
         {"key": "api_key", "label": "Chave da API", "type": "password",
          "help": "No app Govee Home: Perfil > Configurações > Solicitar chave da API (chega por e-mail)."},
     ]},
    {"id": "samsung_tv", "name": "TV Samsung", "icon": "📺", "kind": "via_ha",
     "desc": "Ligar, desligar, volume e apps, pela integração SmartThings ou Samsung Smart TV."},
    {"id": "tcl_tv", "name": "TV TCL", "icon": "📺", "kind": "via_ha",
     "desc": "Google TV/Android TV (integração Android TV Remote) ou Roku TV (integração Roku)."},
    {"id": "blink", "name": "Câmeras Blink", "icon": "📷", "kind": "via_ha",
     "desc": "Ver as câmeras e armar/desarmar, pela integração Blink."},
    {"id": "ar", "name": "Ar-condicionado", "icon": "❄️", "kind": "via_ha",
     "desc": "Pela integração da marca do aparelho, ou um controle IR (Broadlink, SwitchBot)."},
    {"id": "pc", "name": "Computador", "icon": "🖥️", "kind": "via_ha",
     "desc": "Ligar pela rede (Wake-on-LAN) e desligar/bloquear com o HASS.Agent."},
    {"id": "iptv", "name": "IPTV", "icon": "📡", "kind": "soon",
     "desc": "Abrir canais na TV por um player (Kodi/VLC) controlado pelo Home Assistant."},
    {"id": "gmail", "name": "Gmail (encomendas)", "icon": "✉️", "kind": "native",
     "desc": "Lê só os e-mails de lojas e transportadoras (Amazon, UPS, USPS, FedEx, Correios) para mostrar o que "
             "está a caminho. Só leitura: ela nunca apaga, move nem responde e-mail.",
     "fields": [
         {"key": "email", "label": "E-mail", "type": "text", "placeholder": "voce@gmail.com"},
         {"key": "password", "label": "Senha de app", "type": "password",
          "help": "Não é a senha normal. Em myaccount.google.com > Segurança > Senhas de app (precisa da "
                  "verificação em 2 etapas ligada). Gere uma com o nome Sexta-feira."},
     ]},
    {"id": "agenda", "name": "Agenda (Google)", "icon": "📅", "kind": "native",
     "desc": "Compromissos de hoje e da semana, pelo endereço secreto iCal de cada agenda (só leitura).",
     "fields": [
         {"key": "nome1", "label": "Nome", "type": "text", "placeholder": "Wender"},
         {"key": "ical1", "label": "Endereço iCal secreto", "type": "password",
          "help": "Google Agenda no computador: ⚙ Configurações > sua agenda > Integrar agenda > "
                  "Endereço secreto no formato iCal (termina em basic.ics)."},
         {"key": "nome2", "label": "Nome (2ª agenda)", "type": "text", "placeholder": "Rafaela"},
         {"key": "ical2", "label": "Endereço iCal secreto (2ª)", "type": "password"},
     ]},
    {"id": "presenca", "name": "Presença (celulares)", "icon": "📱", "kind": "native",
     "desc": "Sabe quem está em casa vendo os celulares no Wi-Fi. Quando todos saem, avisa no WhatsApp "
             "e oferece armar as câmeras; enquanto estão fora, conta o que chegou.",
     "fields": [
         {"key": "celulares", "label": "Celulares", "type": "text",
          "placeholder": "Wender=AA:BB:CC:DD:EE:FF, Rafaela=10.0.0.23",
          "help": "Nome=endereço Wi-Fi (MAC) ou IP fixo. No iPhone: Ajustes > Wi-Fi > (i) da rede > "
                  "Endereço privado do Wi-Fi: Fixo, e copie o endereço que aparece."},
     ]},
    {"id": "social", "name": "Redes sociais", "icon": "💬", "kind": "soon",
     "desc": "Resumo de notificações e mensagens (só leitura)."},
    {"id": "banco", "name": "Banco", "icon": "🏦", "kind": "soon",
     "desc": "Saldo e gastos via Open Finance, só leitura. Ela nunca paga nada sozinha."},
]
CATALOG_BY_ID = {c["id"]: c for c in CATALOG}

HA_DOMAINS = {
    "light": "luz", "switch": "tomada", "input_boolean": "interruptor", "fan": "ventilador",
    "media_player": "tv", "remote": "controle", "climate": "ar", "camera": "câmera",
}
ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
GOVEE_URL = "https://openapi.api.govee.com/router/api/v1"


class HomeError(Exception):
    pass


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def best_match(devices: list[dict], query: str) -> dict | None:
    """Acha o aparelho pelo nome falado ("luz da sala", "tv do quarto")."""
    words = {w for w in re.findall(r"[a-z0-9]+", normalize(query)) if len(w) > 1
             and w not in {"da", "do", "de", "na", "no", "a", "o", "as", "os"}}
    if not words:
        return None
    synonyms = {"luz": {"lampada", "led", "luz", "light"}, "tv": {"tv", "televisao", "televisor"},
                "ar": {"ar", "condicionado", "climate"}}
    best, best_score = None, 0.0
    for d in devices:
        hay = set(re.findall(r"[a-z0-9]+", normalize(f"{d['name']} {d['id']} {d['kind']}")))
        score = 0.0
        for w in words:
            if w in hay:
                score += 1
            elif any(w in syn and hay & syn for syn in synonyms.values()):
                score += 0.6
        if score > best_score:
            best, best_score = d, score
    return best


class HomeAssistant:
    def __init__(self, client: httpx.AsyncClient, url: str, token: str):
        self.client, self.url, self.token = client, url.rstrip("/"), token

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    async def check(self) -> str:
        r = await self.client.get(f"{self.url}/api/", headers=self._h(), timeout=6)
        if r.status_code == 401:
            raise HomeError("token recusado pelo Home Assistant")
        r.raise_for_status()
        return r.json().get("message", "ok")

    async def devices(self) -> list[dict]:
        r = await self.client.get(f"{self.url}/api/states", headers=self._h(), timeout=8)
        r.raise_for_status()
        out = []
        for s in r.json():
            eid = s.get("entity_id", "")
            domain = eid.split(".", 1)[0]
            if domain not in HA_DOMAINS or s.get("state") == "unavailable":
                continue
            attrs = s.get("attributes") or {}
            out.append({
                "id": f"ha:{eid}", "name": attrs.get("friendly_name") or eid, "kind": HA_DOMAINS[domain],
                "on": s.get("state") not in ("off", "idle", "standby", "unavailable", "unknown"),
                "state": s.get("state"), "source": "Home Assistant",
            })
        return out

    async def act(self, entity_id: str, action: str, value: float | None = None) -> None:
        if not ENTITY_RE.match(entity_id):
            raise HomeError("aparelho inválido")
        domain = entity_id.split(".", 1)[0]
        if domain not in HA_DOMAINS or domain == "camera":
            raise HomeError("esse aparelho não aceita comando")
        body: dict[str, Any] = {"entity_id": entity_id}
        if action == "temperatura":
            if domain != "climate" or value is None:
                raise HomeError("temperatura só para ar-condicionado")
            svc_domain, service = "climate", "set_temperature"
            body["temperature"] = max(16, min(30, float(value)))
        elif action == "brilho":
            if domain != "light" or value is None:
                raise HomeError("brilho só para luz")
            svc_domain, service = "light", "turn_on"
            body["brightness_pct"] = int(max(1, min(100, value)))
        else:
            service = {"ligar": "turn_on", "desligar": "turn_off", "alternar": "toggle"}.get(action)
            if not service:
                raise HomeError("ação desconhecida")
            svc_domain = "homeassistant" if domain in ("input_boolean",) else domain
        r = await self.client.post(f"{self.url}/api/services/{svc_domain}/{service}",
                                   headers=self._h(), json=body, timeout=8)
        r.raise_for_status()


class Govee:
    def __init__(self, client: httpx.AsyncClient, api_key: str):
        self.client, self.key = client, api_key

    def _h(self) -> dict:
        return {"Govee-API-Key": self.key, "Content-Type": "application/json"}

    async def devices(self) -> list[dict]:
        r = await self.client.get(f"{GOVEE_URL}/user/devices", headers=self._h(), timeout=8)
        if r.status_code in (401, 403):
            raise HomeError("chave da Govee recusada")
        r.raise_for_status()
        return [{
            "id": f"govee:{d['sku']}:{d['device']}", "name": d.get("deviceName") or d["sku"],
            "kind": "luz", "on": None, "state": None, "source": "Govee",
        } for d in r.json().get("data", [])]

    async def check(self) -> str:
        return f"{len(await self.devices())} aparelho(s)"

    async def act(self, sku: str, device: str, action: str, value: float | None = None) -> None:
        if action == "brilho" and value is not None:
            cap = {"type": "devices.capabilities.range", "instance": "brightness",
                   "value": int(max(1, min(100, value)))}
        elif action in ("ligar", "desligar"):
            cap = {"type": "devices.capabilities.on_off", "instance": "powerSwitch",
                   "value": 1 if action == "ligar" else 0}
        else:
            raise HomeError("a Govee aceita ligar, desligar e brilho")
        r = await self.client.post(f"{GOVEE_URL}/device/control", headers=self._h(), timeout=8, json={
            "requestId": str(uuid.uuid4()), "payload": {"sku": sku, "device": device, "capability": cap}})
        r.raise_for_status()


class Home:
    """Junta tudo o que está conectado e responde ao painel e à IA."""

    def __init__(self, client: httpx.AsyncClient, store: Store):
        self.client, self.store = client, store

    def _ha(self) -> HomeAssistant | None:
        c = self.store.connection("homeassistant")
        return HomeAssistant(self.client, c["url"], c["token"]) if c.get("url") and c.get("token") else None

    def _govee(self) -> Govee | None:
        c = self.store.connection("govee")
        return Govee(self.client, c["api_key"]) if c.get("api_key") else None

    def bot(self) -> Bot | None:
        c = self.store.connection("bot")
        return Bot(self.client, c.get("url") or BOT_URL, c["token"]) if c.get("token") else None

    @property
    def configured(self) -> bool:
        return bool(self._ha() or self._govee())

    async def check(self, cid: str) -> str:
        target = {"homeassistant": self._ha, "govee": self._govee, "bot": self.bot}.get(cid, lambda: None)()
        if not target:
            raise HomeError("falta preencher os dados")
        try:
            return await target.check()
        except BotError as exc:
            raise HomeError(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HomeError(f"não consegui conectar: {exc.__class__.__name__}") from exc

    async def devices(self) -> tuple[list[dict], list[str]]:
        out, errors = [], []
        for name, target in (("Home Assistant", self._ha()), ("Govee", self._govee())):
            if not target:
                continue
            try:
                out.extend(await target.devices())
            except (httpx.HTTPError, HomeError, ValueError, KeyError) as exc:
                errors.append(f"{name}: {exc}")
        return out, errors

    async def act(self, device_id: str, action: str, value: float | None = None) -> None:
        kind, _, rest = device_id.partition(":")
        try:
            if kind == "ha" and (ha := self._ha()):
                return await ha.act(rest, action, value)
            if kind == "govee" and (gv := self._govee()):
                sku, _, dev = rest.partition(":")
                return await gv.act(sku, dev, action, value)
        except httpx.HTTPError as exc:
            raise HomeError(f"o aparelho não respondeu ({exc.__class__.__name__})") from exc
        raise HomeError("aparelho não encontrado")

    async def snapshot(self, camera: str) -> bytes | None:
        """Foto atual de uma câmera do Home Assistant (ex.: camera.blink_garagem)."""
        ha = self._ha()
        entity = camera if camera.startswith("camera.") else f"camera.{camera}"
        if not ha or not ENTITY_RE.match(entity):
            return None
        try:
            r = await self.client.get(f"{ha.url}/api/camera_proxy/{entity}", headers=ha._h(), timeout=15)
            r.raise_for_status()
        except httpx.HTTPError:
            return None
        return r.content or None

    # ---------------- câmeras ao vivo e carro (painel) ----------------
    async def states(self) -> list[dict]:
        ha = self._ha()
        if not ha:
            raise HomeError("Home Assistant não conectado")
        r = await self.client.get(f"{ha.url}/api/states", headers=ha._h(), timeout=10)
        r.raise_for_status()
        return r.json()

    async def cameras(self) -> list[dict]:
        """Câmeras do Home Assistant, com bateria/temperatura/movimento quando existirem (Blink)."""
        states = await self.states()
        by_id = {s.get("entity_id"): s for s in states}
        armed = [s for s in states if s.get("entity_id", "").startswith("alarm_control_panel.")]
        out = []
        for s in states:
            eid = s.get("entity_id", "")
            if not eid.startswith("camera."):
                continue
            attrs = s.get("attributes") or {}
            obj = eid.split(".", 1)[1]
            extra: dict[str, Any] = {}
            for other_id, other in by_id.items():
                o_dom, _, o_obj = other_id.partition(".")
                if not o_obj.startswith(obj + "_"):
                    continue
                suffix = o_obj[len(obj) + 1:]
                val = other.get("state")
                if o_dom == "binary_sensor" and "motion" in suffix:
                    extra["movimento"] = val == "on"
                elif "battery" in suffix or "bateria" in suffix:
                    extra["bateria"] = "baixa" if val == "on" else ("ok" if val == "off" else val)
                elif "temperature" in suffix or "temperatura" in suffix:
                    extra["temperatura"] = val
                elif "wifi" in suffix or "wi_fi" in suffix:
                    extra["wifi"] = val
            out.append({
                "id": eid, "name": attrs.get("friendly_name") or obj,
                "state": s.get("state"), "online": s.get("state") not in ("unavailable", "unknown"),
                "live": bool(int(attrs.get("supported_features") or 0) & 2) and "blink" not in eid,
                "brand": attrs.get("brand"), "atualizada": s.get("last_updated"), **extra,
            })
        return out + ([{"id": a["entity_id"], "name": (a.get("attributes") or {}).get("friendly_name") or a["entity_id"],
                         "sistema": True, "state": a.get("state")} for a in armed])

    async def camera_image(self, entity: str) -> bytes | None:
        return await self.snapshot(entity)

    async def camera_refresh(self, entity: str) -> str:
        """Pede foto nova. Blink: blink.trigger_camera (gasta um pouco de bateria)."""
        ha = self._ha()
        if not ha or not ENTITY_RE.match(entity) or not entity.startswith("camera."):
            raise HomeError("câmera inválida")
        calls = ([("blink", "trigger_camera")] if "blink" in entity else []) + [("homeassistant", "update_entity")]
        for dom, svc in calls:
            try:
                r = await self.client.post(f"{ha.url}/api/services/{dom}/{svc}", headers=ha._h(),
                                           json={"entity_id": entity}, timeout=15)
                if r.status_code < 400:
                    return f"{dom}.{svc}"
            except httpx.HTTPError:
                continue
        raise HomeError("a câmera não respondeu")

    def camera_stream_request(self, entity: str) -> tuple[str, dict] | None:
        ha = self._ha()
        if not ha or not ENTITY_RE.match(entity) or not entity.startswith("camera."):
            return None
        return f"{ha.url}/api/camera_proxy_stream/{entity}", ha._h()

    async def command(self, dispositivo: str, acao: str, valor: float | None = None) -> str:
        """Usado pela IA: acha o aparelho pelo nome e executa."""
        devices, errors = await self.devices()
        if not devices:
            return "Nenhum aparelho conectado." + (f" Erros: {'; '.join(errors)}" if errors else "")
        if acao == "listar":
            return "Aparelhos: " + "; ".join(f"{d['name']} ({d['kind']})" for d in devices[:30])
        d = best_match(devices, dispositivo)
        if not d:
            return f"Não achei '{dispositivo}'. Tenho: " + ", ".join(x["name"] for x in devices[:15])
        try:
            await self.act(d["id"], acao, valor)
        except HomeError as exc:
            return f"Não consegui com {d['name']}: {exc}"
        return f"Feito: {acao} {d['name']}" + (f" ({valor})" if valor is not None else "") + "."
