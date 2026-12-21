"""Quem está em casa, pelos celulares no Wi-Fi (e, se quiser, por um Atalho do iPhone).

Wi-Fi: o PC procura os iPhones na rede de casa a cada minuto (ping + tabela ARP, pelo endereço
MAC ou IP de cada um). iPhone dorme o Wi-Fi com a tela apagada, então só conta como "saiu" depois
de 15 min sem aparecer. No iPhone: Ajustes › Wi-Fi › (i) da rede de casa › Endereço privado: "Fixo"
(o padrão), e anote o endereço Wi-Fi que aparece ali.

Atalho (opcional, mais rápido e certeiro): automação "Ao sair de Casa" / "Ao chegar em Casa" que
abre https://desktop-...ts.net/api/presenca?pessoa=Wender&estado=saiu&token=... (precisa do
Tailscale ligado no iPhone).

Eventos: todos saíram → aviso no WhatsApp com o que ficou ligado/aberto; enquanto estão fora, as
novidades (encomenda, câmera) vão para o WhatsApp; alguém chegou → resumo do que aconteceu.
"""

from __future__ import annotations

import asyncio
import platform
import re
import subprocess
import time
from typing import Any

AWAY_AFTER = 15 * 60  # segundos sem ver o celular para dizer que saiu


def norm_mac(mac: str) -> str:
    h = re.sub(r"[^0-9a-f]", "", (mac or "").lower())
    return ":".join(h[i:i + 2] for i in range(0, 12, 2)) if len(h) == 12 else ""


def parse_arp(text: str) -> dict[str, str]:
    """Saída do `arp -a` (Windows ou Linux/Mac) → {mac: ip}."""
    out = {}
    for line in text.splitlines():
        ip = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
        mac = re.search(r"([0-9a-f]{1,2}(?:[-:][0-9a-f]{1,2}){5})", line, re.I)
        if ip and mac:
            m = norm_mac("".join(p.zfill(2) for p in re.split(r"[-:]", mac.group(1))))
            if m and m != "ff:ff:ff:ff:ff:ff":
                out[m] = ip.group(1)
    return out


def _run(cmd: list[str], timeout: float = 5) -> str:
    try:
        flags = 0x08000000 if platform.system() == "Windows" else 0  # sem janela piscando
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def _ping(ip: str) -> bool:
    win = platform.system() == "Windows"
    out = _run(["ping", "-n" if win else "-c", "1", "-w" if win else "-W", "800" if win else "1", ip], timeout=3)
    return "TTL=" in out.upper()


def scan(phones: list[dict]) -> set[str]:
    """Quais celulares estão no Wi-Fi agora. phones: [{nome, mac?, ip?}]."""
    seen = set()
    by_ip = {p["ip"]: p["nome"] for p in phones if p.get("ip")}
    for ip, nome in by_ip.items():
        if _ping(ip):
            seen.add(nome)
    arp = parse_arp(_run(["arp", "-a"]))
    for p in phones:
        mac = norm_mac(p.get("mac", ""))
        if mac and mac in arp:
            # o ARP guarda por alguns minutos: confirma com um ping no IP que ele mostrou
            if p["nome"] in seen or _ping(arp[mac]):
                seen.add(p["nome"])
    return seen


class Presence:
    def __init__(self, away_after: float = AWAY_AFTER):
        self.away_after = away_after
        self.last_seen: dict[str, float] = {}
        self.manual: dict[str, tuple[str, float]] = {}  # pelo Atalho: nome → (estado, quando)
        self.home: dict[str, bool] = {}
        self.left_at: float | None = None

    def update(self, names: list[str], seen: set[str], now: float | None = None) -> list[dict[str, Any]]:
        """Atualiza e devolve eventos: [{tipo: 'saiu'|'chegou'|'todos_sairam'|'alguem_chegou', pessoa}]."""
        now = time.time() if now is None else now
        for n in seen:
            self.last_seen[n] = now
        before_any = any(self.home.values()) if self.home else None
        events = []
        for n in names:
            manual = self.manual.get(n)
            if manual and now - manual[1] < 20 * 60:  # o Atalho manda nos primeiros 20 min
                at_home = manual[0] == "chegou" or n in seen
            else:
                at_home = n in seen or (now - self.last_seen.get(n, -1e12)) < self.away_after
            if n in self.home and self.home[n] != at_home:
                events.append({"tipo": "chegou" if at_home else "saiu", "pessoa": n})
            self.home[n] = at_home
        now_any = any(self.home.values())
        if before_any is True and not now_any:
            self.left_at = now
            events.append({"tipo": "todos_sairam"})
        elif before_any is False and now_any:
            events.append({"tipo": "alguem_chegou", "fora_desde": self.left_at,
                           "pessoa": next((e["pessoa"] for e in events if e["tipo"] == "chegou"), None)})
            self.left_at = None
        return events

    def set_manual(self, nome: str, estado: str, now: float | None = None) -> None:
        self.manual[nome] = (estado, time.time() if now is None else now)
        if estado == "chegou":
            self.last_seen[nome] = time.time() if now is None else now
        else:
            self.last_seen[nome] = -1e12

    @property
    def everyone_away(self) -> bool:
        return bool(self.home) and not any(self.home.values())

    def status(self) -> dict:
        return {"pessoas": [{"nome": n, "em_casa": h, "visto": self.last_seen.get(n)} for n, h in self.home.items()],
                "todos_fora": self.everyone_away, "fora_desde": self.left_at}


async def scan_async(phones: list[dict]) -> set[str]:
    return await asyncio.to_thread(scan, phones)
