"""Alertas automáticos do bot do WhatsApp (clima e cripto) aparecendo na tela."""

from datetime import datetime, timedelta, timezone


def _token(client):
    return client.get("/api/inbox/token").json()["token"]


def _iso(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _clima(fase, inicio, fim, eid="chuva-1"):
    return {"id": eid, "fase": fase, "rotulo": "Chuva", "icone": "🌧️", "inicio": inicio, "fim": fim}


def test_weather_alert_shows_until_event_ends(client):
    h = {"X-Sexta-Token": _token(client)}
    r = client.post("/api/inbox", headers=h, json={"texto": "🌧️ Chuva em Lowell começa por volta das 16:00 (em 30 min).",
                                                    "de": "Clima", "tipo": "clima", "clima": _clima("inicio", _iso(30), _iso(150))})
    assert r.status_code == 200
    assert r.json()["tipo"] == "clima" and r.json()["clima"]["fase"] == "inicio"
    alertas = client.get("/api/clima/alertas").json()["alertas"]
    assert [a["rotulo"] for a in alertas] == ["Chuva"]
    assert alertas[0]["texto"].startswith("🌧️ Chuva")

    # aviso de fim do mesmo evento: o de começo sai da tela, a faixa continua até acabar
    client.post("/api/inbox", headers=h, json={"texto": "Chuva deve terminar", "tipo": "clima",
                                               "clima": _clima("fim", _iso(-60), _iso(30))})
    items = client.get("/api/inbox").json()["items"]
    assert [i["visto"] for i in items] == [False, True]
    alertas = client.get("/api/clima/alertas").json()["alertas"]
    assert len(alertas) == 1 and alertas[0]["fase"] == "fim"


def test_cancelled_and_past_alerts_disappear(client):
    h = {"X-Sexta-Token": _token(client)}
    client.post("/api/inbox", headers=h, json={"texto": "a", "tipo": "clima", "clima": _clima("inicio", _iso(30), _iso(90), "a")})
    client.post("/api/inbox", headers=h, json={"texto": "a mudou", "tipo": "clima", "clima": _clima("cancelado", _iso(30), _iso(90), "a")})
    client.post("/api/inbox", headers=h, json={"texto": "b", "tipo": "clima", "clima": _clima("fim", _iso(-120), _iso(-5), "b")})
    client.post("/api/inbox", headers=h, json={"texto": "c", "tipo": "clima", "clima": _clima("inicio", _iso(300), None, "c")})
    assert [a["id"] for a in client.get("/api/clima/alertas").json()["alertas"]] == ["c"]


def test_weather_alert_is_validated(client):
    h = {"X-Sexta-Token": _token(client)}
    bad = client.post("/api/inbox", headers=h, json={"texto": "x", "tipo": "clima", "clima": {"id": "x", "fase": "talvez"}})
    assert bad.status_code == 422
    assert client.post("/api/inbox", json={"texto": "x", "tipo": "clima"}).status_code == 401


def test_crypto_alert_is_a_note(client):
    h = {"X-Sexta-Token": _token(client)}
    r = client.post("/api/inbox", headers=h, json={"texto": "📈 BTC subiu +12,3% em 24 h.", "de": "Cripto", "tipo": "cripto"})
    assert r.status_code == 200 and r.json()["tipo"] == "cripto"
    assert client.get("/api/clima/alertas").json()["alertas"] == []
