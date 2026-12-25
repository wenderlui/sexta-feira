import asyncio
import base64
import io
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from sexta import fuel, recibo

TZ = ZoneInfo("America/New_York")
TANK = 71.2


def _row(t, f):
    return {"t": f"2026-12-23T{t}:00-05:00", "fuel": f, "km": None}


def _rec(t, gal, preco=3.5):
    return {"t": f"2026-12-23T{t}:00-05:00", "gal": gal, "total": round(gal * preco, 2), "preco": preco, "estimado": False}


def _dia(rows, recs=()):
    return fuel.day_usage(rows, datetime(2026, 12, 23, 12, tzinfo=TZ), TZ, TANK, 3.4, recs)


def test_recibo_usa_valor_real_e_acha_gasto_escondido():
    rows = [_row("06:00", 50), _row("09:00", 44), _row("14:00", 80), _row("18:00", 75)]
    assert _dia(rows)["pct"] == 11 and _dia(rows)["custo_usd"] == round(_dia(rows)["pct"] / 100 * TANK / 3.78541 * 3.4, 2)
    # 9 galões = 47,8% do tanque: 44 + 47,8 - 80 = 11,8% gastos entre as leituras, sem o carro avisar
    d = _dia(rows, [_rec("13:30", 9)])
    assert abs(d["pct"] - 22.8) < 0.15 and d["abasteceu_galoes"] == 9 and d["abasteceu_usd"] == 31.5
    assert d["preco_galao_usd"] == 3.5
    # foto mandada só à noite: é o mesmo abastecimento, não outro
    assert _dia(rows, [_rec("21:00", 9)])["pct"] == d["pct"]
    # tanque cheio: o ponteiro para no máximo, então não inventa gasto
    assert _dia([_row("09:00", 60), _row("14:00", 100)], [_rec("13:00", 9)])["pct"] == 0


def test_abastecimento_pequeno_so_com_recibo():
    rows = [_row("08:00", 50), _row("12:00", 50), _row("16:00", 52)]
    assert _dia(rows)["pct"] == 0
    d = _dia(rows, [_rec("13:00", 1.2)])  # +6,4%: 56,4 -> 52
    assert abs(d["pct"] - 4.4) < 0.1 and d["abasteceu_galoes"] == 1.2


def test_resumo_da_semana():
    rows = [{"t": f"2026-12-{d}T{h}:00:00-05:00", "fuel": f, "km": None}
            for d, a, b in ((17, 90, 85), (18, 85, 80), (19, 80, 70), (20, 70, 65)) for h, f in (("08", a), ("20", b))]
    s = fuel.week_summary(rows, "America/New_York", TANK, 3.4, now=datetime(2026, 12, 21, 6, tzinfo=TZ))
    assert s["de"] == "2026-12-14" and s["ate"] == "2026-12-20" and s["dias_com_leitura"] == 4
    assert s["maior"]["dia"] == "2026-12-19" and s["anterior_usd"] is None
    assert abs(s["custo_usd"] - 0.25 * TANK / 3.78541 * 3.4) < 0.03


@pytest.mark.parametrize("txt,gal,total,preco", [
    ("abasteci 10 galões, paguei $34", 10, 34, None), ("Eu abasteci de manhã, coloquei 21 dólares", None, 21, None),
    ("abasteci 10,5 galões a 3,39", 10.5, None, 3.39), ("abasteci 10 galões por $34.00", 10, 34, None),
    ("abasteci $40 a $3.29 o galão", None, 40, 3.29), ("coloquei 8 galões de gasolina e paguei 27,20", 8, 27.2, None)])
def test_ler_texto(txt, gal, total, preco):
    assert recibo.ler_texto(txt) == {"galoes": gal, "total": total, "preco_galao": preco}


def test_fechar():
    f = lambda *a, **k: recibo.fechar(*a, 3.4, 20, **k)
    assert f(10.012, 34.03, 3.399)["total"] == 34.03
    assert f(10, 34, None)["preco"] == 3.4 and f(None, 34, None) == {"gal": 10.0, "total": 34, "preco": 3.4, "estimado": True}
    for ruim in ((10, 54.03, 3.399), (100, 340, None), (10, 340, None), (None, None, None), (None, 34, 0.1)):
        with pytest.raises(ValueError):
            f(*ruim)
    with pytest.raises(ValueError):
        f(None, 34, None, foto=True)  # foto com um número só: não completa por conta própria


def _foto():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(b, "JPEG")
    return base64.b64encode(b.getvalue()).decode()


def test_api_abastecimento(client, upstream):
    h = {"X-Sexta-Token": client.get("/api/inbox/token").json()["token"]}
    assert client.post("/api/abastecimento", json={"texto": "abasteci 10 galões, paguei $34"}).status_code == 401
    ler = lambda **d: upstream.ollama_replies.append({"role": "assistant", "content": json.dumps(
        {"tipo": "recibo", "galoes": None, "preco_galao": None, "total": None, "data": None, "hora": None, **d})})
    ler(galoes=10.012, preco_galao=3.399, total=34.03)
    r = client.post("/api/abastecimento", json={"imagem": _foto()}, headers=h).json()
    assert r["ok"] and "10.01 gal × $3.399 = *$34.03*" in r["texto"]
    assert client.get("/api/car/fuel").json()["preco_galao_usd"] == 3.399
    r = client.post("/api/abastecimento", json={"texto": "abasteci 11 galões, paguei $38.50"}, headers=h).json()
    assert "corrigido" in r["texto"] and len(client.app.state.refuel_log.rows) == 1
    ler(galoes=10.012, preco_galao=3.399, total=84.03)  # leitura errada: não grava
    r = client.post("/api/abastecimento", json={"imagem": _foto()}, headers=h).json()
    assert not r["ok"] and "não fecham" in r["texto"] and client.app.state.refuel_log.rows[0]["gal"] == 11
    ler(tipo="outro")
    assert client.post("/api/abastecimento", json={"imagem": _foto()}, headers=h).json()["tipo"] == "outro"
    assert client.post("/api/abastecimento", json={"imagem": "xx"}, headers=h).json()["ok"] is False
    assert client.request("DELETE", "/api/abastecimento", headers=h).json()["ok"] is True
    assert client.app.state.refuel_log.rows == [] and client.get("/api/car/fuel/semana").status_code == 200


def test_leitura_na_hora(client, fuel_log):
    h = {"X-Sexta-Token": client.get("/api/inbox/token").json()["token"]}
    agora = datetime.now(TZ).isoformat()
    assert client.post("/api/leitura-carro", json={"atualizado": agora, "combustivel": 50}).status_code == 401
    assert client.post("/api/leitura-carro", json={"atualizado": agora, "combustivel": 50}, headers=h).json()["ok"]
    assert not client.post("/api/leitura-carro", json={"atualizado": "2026-01-01T00:00:00Z", "combustivel": 9}, headers=h).json()["ok"]
    assert [r["fuel"] for r in fuel_log.rows] == [50]


def test_leitura_de_hora_em_hora(client, upstream, monkeypatch):
    from test_painel_novo import connect_bot
    connect_bot(client)
    pedidos = []
    real = upstream.bot
    resp = {"code": 200, "bat": 86, "travado": True, "motor": False}

    def bot(req):
        if req.url.path == "/carro/atualizar":
            pedidos.append(1)
            return httpx.Response(resp["code"], json={"erro": "limite"} if resp["code"] != 200 else
                                  {"configurado": True, "atualizado": "2026-12-16T12:00:00Z", "combustivel": 27})
        r = real(req)
        return httpx.Response(200, json={**r.json(), "combustivel": 27, "bateria_12v": resp["bat"], "travado": resp["travado"], "motor": resp["motor"]}) if req.url.path == "/carro" else r
    monkeypatch.setattr(upstream, "bot", bot)
    vai = lambda dia, h, m=0: client.portal.call(client.app.state.car_fresh, datetime(2026, 12, dia, h, m, tzinfo=TZ))
    assert vai(16, 3) is False and not pedidos          # madrugada
    assert vai(16, 9) is True and len(pedidos) == 1
    assert vai(16, 9, 30) is False                      # ainda não fez 1 hora
    assert vai(16, 10) is True
    resp["bat"] = 50
    client.app.state.forget("car")
    assert vai(16, 11) is False and len(pedidos) == 2   # bateria fraca
    resp.update(bat=86, code=502)
    client.app.state.forget("car")
    for h in (12, 13, 14):
        with pytest.raises(Exception):
            vai(16, h)
    assert vai(16, 15) is False and len(pedidos) == 5   # 3 falhas: só amanhã
    resp["code"] = 200
    assert vai(17, 9) is True
    # destrancado: lê a cada 15 min, até de madrugada e com a bateria baixa
    resp.update(travado=False, bat=50)
    client.app.state.forget("car")
    n = len(pedidos)
    assert vai(18, 2) is True and vai(18, 2, 5) is False and vai(18, 2, 15) is True
    # esquecido destrancado, sem ligar nem gastar: volta ao ritmo normal
    vai(18, 2, 30), vai(18, 2, 45), vai(18, 3), vai(18, 3, 15)
    assert len(pedidos) - n <= 5
    # motor ligado: volta a ler
    resp["motor"] = True
    client.app.state.forget("car")
    assert vai(18, 4) is True and vai(18, 4, 15) is True
    # teto do dia
    for k in range(5, 24):
        for m in (0, 15, 30, 45):
            vai(18, k, m)
    assert len(pedidos) - n == 30
