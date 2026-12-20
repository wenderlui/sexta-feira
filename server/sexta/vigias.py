"""Vigias que rodam sozinhos no servidor e avisam no painel e no WhatsApp (pelo bot).

Cada vigia tem uma parte pura (decide o que avisar a partir do estado guardado) para ser testada,
e o laço em app.py só lê os dados e entrega os avisos.

- Aave: fator de saúde abaixo de 1,5 (atenção) ou 1,2 (perigo). Com histerese: depois de avisar,
  só avisa de novo se piorar de nível, ou se melhorar 0,1 acima do limite e cair outra vez.
- Combustível: "abasteça hoje/amanhã" uma vez por dia, e para de avisar depois que abastecer.
"""

from __future__ import annotations

from typing import Any

AAVE_NIVEIS = (("perigo", 1.2), ("atencao", 1.5))
AAVE_HISTERESE = 0.1


def aave_level(hf: float | None, warn: float = 1.5, danger: float = 1.2) -> int:
    """0 = tranquilo, 1 = atenção, 2 = perigo."""
    if hf is None:
        return 0
    if hf < danger:
        return 2
    if hf < warn:
        return 1
    return 0


def aave_decide(state: dict, accounts: list[dict], warn: float = 1.5, danger: float = 1.2,
                hyst: float = AAVE_HISTERESE) -> list[dict[str, Any]]:
    """accounts: [{rede, endereco, saude, colateral_usd, divida_usd}] → avisos novos.

    state["aave"][chave] = nível já avisado. Só avisa quando o nível sobe (piora). O nível avisado
    só baixa quando o fator de saúde passa o limite com folga (hyst), para não repetir rondando 1,5.
    """
    mem = state.setdefault("aave", {})
    out = []
    for a in accounts:
        hf = a.get("saude")
        key = f"{a.get('rede')}:{(a.get('endereco') or '').lower()}"
        lvl = aave_level(hf, warn, danger)
        prev = int(mem.get(key, 0))
        if lvl > prev:
            mem[key] = lvl
            perigo = lvl == 2
            div, col = a.get("divida_usd"), a.get("colateral_usd")
            extra = f" Dívida US$ {div:,.0f} para US$ {col:,.0f} de garantia.".replace(",", ".") if div and col else ""
            out.append({
                "chave": key, "nivel": lvl, "saude": hf,
                "texto": (f"{'🚨' if perigo else '⚠️'} Aave na {str(a.get('rede') or '').title()}: fator de saúde "
                          f"{hf:.2f}".replace(".", ",", 1) + (" (perigo de liquidação abaixo de 1,0)." if perigo else
                                                             " (abaixo de 1,5).") + extra +
                          (" Considere pagar parte da dívida ou pôr mais garantia." if perigo else "")),
            })
        elif lvl < prev:
            # melhorou: só baixa o nível avisado com folga acima do limite
            limit = danger if prev == 2 else warn
            if hf is None or hf >= limit + hyst:
                mem[key] = lvl
    return out


def fuel_decide(state: dict, forecast: dict | None, today: str, last_refuel: str | None) -> str | None:
    """Uma vez por dia, quando a previsão diz hoje ou amanhã. Depois de abastecer, zera."""
    mem = state.setdefault("combustivel", {})
    if last_refuel and mem.get("refuel") != last_refuel:
        mem["refuel"] = last_refuel
        mem.pop("dia", None)
    if not forecast or forecast.get("quando") not in ("hoje", "amanhã"):
        return None
    if mem.get("dia") == today:
        return None
    mem["dia"] = today
    return f"⛽ {forecast['texto']}"


class VigiaState:
    """Estado dos vigias guardado em data/vigias.json (o que já foi avisado), para não repetir ao reiniciar."""

    def __init__(self, path=None):
        import json
        import threading
        from .store import DATA_DIR
        self._json = json
        self.path = path or DATA_DIR / "vigias.json"
        self._lock = threading.Lock()
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def save(self) -> None:
        from .store import replace_file
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(self._json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
                replace_file(tmp, self.path)
            except OSError:
                pass
