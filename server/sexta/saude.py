"""Saúde de tudo num lugar só (Ajustes › SAÚDE): verde, amarelo ou vermelho, com o motivo.

Também faz a cópia de segurança da noite: um .zip da pasta data/ (ajustes, recados, carro,
interesses, memória) e dos arquivos .json do bot, guardado em data/backups/ (que fica dentro do
OneDrive, então também vai para a nuvem). Mantém os últimos 14.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

OK, ATENCAO, ERRO = "ok", "atencao", "erro"


def item(nome: str, estado: str, detalhe: str = "") -> dict[str, str]:
    return {"nome": nome, "estado": estado, "detalhe": detalhe}


async def ollama(client: httpx.AsyncClient, url: str, models: list[str]) -> dict:
    try:
        r = await client.get(f"{url}/api/tags", timeout=4)
        r.raise_for_status()
        have = {m.get("name", "") for m in r.json().get("models", [])}
        miss = [m for m in models if m and not any(h == m or h.startswith(m + ":") or h.split(":")[0] == m for h in have)]
        if miss:
            return item("IA local (Ollama)", ATENCAO, "falta baixar: " + ", ".join(miss))
        return item("IA local (Ollama)", OK, f"{len(have)} modelos")
    except (httpx.HTTPError, ValueError) as exc:
        return item("IA local (Ollama)", ERRO, f"não respondeu ({exc.__class__.__name__}). Ele está aberto?")


def tailscale() -> dict:
    exe = shutil.which("tailscale") or next((p for p in (r"C:\Program Files\Tailscale\tailscale.exe",) if Path(p).exists()), None)
    if not exe:
        return item("Tailscale (acesso do iPad)", ATENCAO, "não achei o programa neste PC")
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=6)
        d = json.loads(out.stdout or "{}")
        state = d.get("BackendState")
        online = (d.get("Self") or {}).get("Online")
        if state == "Running" and online is not False:
            return item("Tailscale (acesso do iPad)", OK, "conectado")
        return item("Tailscale (acesso do iPad)", ERRO,
                    f"{state or 'desligado'}: o iPad não vai achar o PC. Se a VPN da Kaspersky estiver ligada, desligue ou deixe o Tailscale fora dela.")
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        return item("Tailscale (acesso do iPad)", ATENCAO, f"não consegui ler ({exc.__class__.__name__})")


def disk(path: Path) -> dict:
    try:
        u = shutil.disk_usage(path)
        free_gb = u.free / 1024**3
        est = OK if free_gb > 20 else ATENCAO if free_gb > 5 else ERRO
        return item("Disco", est, f"{free_gb:.0f} GB livres")
    except OSError:
        return item("Disco", ATENCAO, "não consegui ler")


def age(nome: str, iso: str | None, warn_h: float, err_h: float, what: str) -> dict:
    if not iso:
        return item(nome, ATENCAO, f"sem {what} ainda")
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return item(nome, ATENCAO, f"{what} com data estranha")
    h = (time.time() - t) / 3600
    when = f"{h * 60:.0f} min" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} dias"
    return item(nome, OK if h < warn_h else ATENCAO if h < err_h else ERRO, f"última {what} há {when}")


def agent(st: dict) -> dict:
    """Agente vigia (data/agente.json, escrito a cada minuto pelo python -m sexta.agente)."""
    nome = "Agente vigia e professor"
    if not st:
        return item(nome, ATENCAO, "não está rodando (o iniciar.ps1 liga junto com o servidor)")
    idade = time.time() - float(st.get("atualizado") or 0)
    if idade > 300:
        return item(nome, ERRO, f"parou há {idade / 60:.0f} min")
    bits = []
    if st.get("prova"):
        bits.append(f"nota da última prova {st['prova'].get('nota')}/10")
    if st.get("licoes_pendentes"):
        bits.append(f"{st['licoes_pendentes']} lição(ões) para aprovar")
    return item(nome, OK, "vigiando" + (": " + ", ".join(bits) if bits else ""))


def summarize(items: list[dict]) -> str:
    if any(i["estado"] == ERRO for i in items):
        return ERRO
    return ATENCAO if any(i["estado"] == ATENCAO for i in items) else OK


# ---------------------------------------------------------------- cópia de segurança
def make_backup(data_dir: Path, extra: list[Path], dest: Path, keep: int = 14, now: datetime | None = None) -> Path:
    now = now or datetime.now()
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"sexta-{now:%Y-%m-%d}.zip"
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in data_dir.rglob("*"):
            if f.is_file() and dest not in f.parents and f.suffix != ".tmp":
                try:
                    z.write(f, Path("data") / f.relative_to(data_dir))
                except OSError:
                    pass  # arquivo preso no momento: vai na próxima
        for d in extra:
            if d.is_dir():
                for f in d.glob("*.json"):
                    try:
                        z.write(f, Path("bot") / f.name)
                    except OSError:
                        pass
    tmp.replace(out)
    for old in sorted(dest.glob("sexta-*.zip"))[:-keep]:
        old.unlink(missing_ok=True)
    return out


def last_backup(dest: Path) -> str | None:
    files = sorted(dest.glob("sexta-*.zip"))
    if not files:
        return None
    return datetime.fromtimestamp(files[-1].stat().st_mtime).astimezone().isoformat()


async def backup_async(*args, **kw) -> Path:
    return await asyncio.to_thread(make_backup, *args, **kw)


def report(items: list[dict]) -> dict[str, Any]:
    return {"geral": summarize(items), "itens": items, "quando": datetime.now().astimezone().isoformat(timespec="seconds")}
