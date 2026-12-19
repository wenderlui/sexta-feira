"""Painel novo: dólar, câmeras e carro pelo bot do WhatsApp, coleções de cartas e recados do celular."""
import base64

BOT = {"url": "http://127.0.0.1:8787", "token": "ponte-secreta-123"}


def connect_bot(client, token=BOT["token"]):
    return client.put("/api/connections/bot", json={"values": {**BOT, "token": token}}).json()


def inbox_token(client):
    return client.get("/api/inbox/token").json()["token"]


# ---------------- dólar ----------------
def test_usdbrl_from_awesomeapi(client):
    d = client.get("/api/usdbrl").json()
    assert d["price"] == 5.4321 and d["sell"] == 5.44 and d["change_24h"] == -0.35
    assert d["source"] == "AwesomeAPI"


def test_usdbrl_falls_back_to_frankfurter(client, upstream):
    upstream.fail.add("economia.awesomeapi.com.br")
    d = client.get("/api/usdbrl").json()
    assert d["price"] == 5.41 and "Frankfurter" in d["source"]


# ---------------- bot ----------------
def test_bot_connection_checks_and_hides_token(client):
    r = connect_bot(client)
    assert r["ok"] and "carro" in r["detail"] and "câmeras" in r["detail"]
    assert r["saved"]["token"].startswith("••••") and "secreta" not in str(r)
    bad = connect_bot(client, token="errada")
    assert bad["ok"] is False and "senha" in bad["detail"]


def test_without_bot_panel_says_how_to_connect(client):
    assert client.get("/api/car").json()["configured"] is False
    assert client.get("/api/tcg").json()["configured"] is False
    cams = client.get("/api/cameras").json()
    assert cams["configured"] is False and cams["cameras"] == []


def test_car_from_bot_is_cached(client, upstream):
    connect_bot(client)
    c = client.get("/api/car").json()
    assert c["configured"] and c["nome"] == "Santa Fe" and c["combustivel"] == 28 and c["travado"] is False
    client.get("/api/car")
    assert upstream.bot_calls.count(("GET", "/carro")) == 1


def test_bot_down_gives_clear_error(client, upstream):
    connect_bot(client)
    upstream.fail.add("bot")
    r = client.get("/api/car")
    assert r.status_code == 502 and "Bot" in r.json()["detail"]


def test_cameras_from_bot(client, upstream):
    connect_bot(client)
    d = client.get("/api/cameras").json()
    cam = d["cameras"][0]
    assert cam["id"] == "blink:42" and cam["name"] == "Garage" and cam["temperatura"] == 20 and cam["live"] is False
    assert d["sistemas"][0]["armado"] is True
    img = client.get("/api/cameras/blink:42/image")
    assert img.headers["content-type"] == "image/jpeg" and img.content.endswith(b"GUARDADA")
    # foto nova: pede ao bot e a próxima imagem já é a nova, sem nova chamada
    assert client.post("/api/cameras/blink:42/refresh").json()["ok"]
    assert client.get("/api/cameras/blink:42/image").content.endswith(b"NOVA")
    assert upstream.bot_calls.count(("GET", "/cameras/42/foto")) == 1
    assert client.post("/api/cameras/arm/off").json()["texto"] == "/cameras/desarmar"


def test_camera_ids_are_validated(client):
    connect_bot(client)
    assert client.get("/api/cameras/..%2Fetc/image").status_code == 404
    assert client.get("/api/cameras/blink:abc/image").status_code == 404


def test_tcg_collections_from_bot(client):
    connect_bot(client)
    t = client.get("/api/tcg").json()
    assert t["configured"] and t["jogos"]["pokemon"]["total_usd"] == 201.11


def test_ai_context_has_new_panel_data(client, upstream):
    connect_bot(client)
    client.post("/api/inbox", json={"texto": "Comprar leite"}, headers={"X-Sexta-Token": inbox_token(client)})
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "como está o carro?"}]})
    system = upstream.ollama_bodies[-1]["messages"][0]["content"]
    assert "Dólar comercial USD/BRL: R$ 5.4321" in system
    assert "Carro (Santa Fe" in system and "DESTRAVADO" in system and "combustível 28%" in system
    assert "Coleção Pokémon: 4 cartas, vale US$ 201.11" in system
    assert "Comprar leite" in system


# ---------------- recados ----------------
def test_inbox_requires_token(client):
    assert client.post("/api/inbox", json={"texto": "oi"}).status_code == 401
    assert client.post("/api/inbox", json={"texto": "oi"}, headers={"X-Sexta-Token": "chute"}).status_code == 401


def test_inbox_text_link_and_photo(client, inbox):
    tk = inbox_token(client)
    r = client.post("/api/inbox", json={"texto": "Dentista quinta 15h", "de": "Wender"}, headers={"X-Sexta-Token": tk})
    assert r.status_code == 200 and r.json()["tipo"] == "nota"
    r = client.post("/api/inbox", json={"link": "https://exemplo.com/x"}, headers={"Authorization": f"Bearer {tk}"})
    assert r.json()["tipo"] == "link"
    foto = base64.b64encode(b"\xff\xd8FOTO").decode()
    item = client.post("/api/inbox", json={"imagem": f"data:image/jpeg;base64,{foto}"}, headers={"X-Sexta-Token": tk}).json()
    assert item["tipo"] == "foto" and item["foto"]
    assert client.get(f"/api/inbox/{item['id']}.jpg").content == b"\xff\xd8FOTO"
    items = client.get("/api/inbox").json()["items"]
    assert [i["tipo"] for i in items] == ["foto", "link", "nota"]
    # guardado no disco: sobrevive a reiniciar o servidor
    from sexta.inbox import Inbox
    assert len(Inbox(inbox.dir).items) == 3


def test_inbox_validation(client):
    tk = {"X-Sexta-Token": inbox_token(client)}
    assert client.post("/api/inbox", json={"texto": "  "}, headers=tk).status_code == 422
    assert client.post("/api/inbox", json={"link": "javascript:alert(1)"}, headers=tk).status_code == 422
    assert client.post("/api/inbox", json={"imagem": "@@@"}, headers=tk).status_code == 422


def test_inbox_mark_pin_and_delete(client):
    tk = {"X-Sexta-Token": inbox_token(client)}
    item = client.post("/api/inbox", json={"texto": "a"}, headers=tk).json()
    assert client.patch(f"/api/inbox/{item['id']}", json={"visto": True, "fixado": True}).json()["fixado"]
    assert client.delete(f"/api/inbox/{item['id']}").json()["ok"]
    assert client.get("/api/inbox").json()["items"] == []
    assert client.delete(f"/api/inbox/{item['id']}").status_code == 404


def test_new_items_are_pushed_to_listeners(client, inbox):
    q = inbox.subscribe()
    client.post("/api/inbox", json={"texto": "ao vivo"}, headers={"X-Sexta-Token": inbox_token(client)})
    ev = q.get_nowait()
    assert ev["type"] == "recado" and ev["data"]["texto"] == "ao vivo"
    inbox.unsubscribe(q)
