import json

import pytest
from datetime import datetime
from zoneinfo import ZoneInfo

from sexta import esperto as e

ROWS = [{"t": "2026-12-21T22:00:00-05:00", "fuel": 54, "km": None},
        {"t": "2026-12-22T09:00:00-05:00", "fuel": 50, "km": None},
        {"t": "2026-12-22T10:00:00-05:00", "fuel": 87, "km": None},
        {"t": "2026-12-22T20:00:00-05:00", "fuel": 57, "km": None},
        {"t": "2026-12-23T12:00:00-05:00", "fuel": 45, "km": None}]
NOW = datetime(2026, 12, 23, 18, tzinfo=ZoneInfo("America/New_York"))


@pytest.mark.parametrize("conta,fim", [("4.89 * 3.40", "16.626"), ("4,89 x 3,40", "16.626"), ("15% de 80", "12"),
                                       ("1.234,56 + 1", "1235.56"), ("(10-4)/3", "2"), ("100", "100")])
def test_calculadora(conta, fim):
    assert e.calcular(conta).endswith(f"= {fim}")


@pytest.mark.parametrize("ruim", ["__import__('os')", "9**9**9", "1/0", "", "a+1", "(" * 90, None])
def test_calculadora_recusa(ruim):
    assert "=" not in e.calcular(ruim)


def _h(*falas):
    return [{"role": "user", "content": f} for f in falas]


def test_assuntos_e_continuacao():
    assert e.assuntos(_h("Quanto gastei de gasolina hoje?")) == {"carro"}
    assert "carro" in e.assuntos(_h("Quanto gastei de gasolina hoje?", "Em dólares"))
    assert e.assuntos(_h("Quanto gastei de gasolina hoje?", "e ontem?")) == {"carro"}
    assert {"carro", "tempo"} <= e.assuntos(_h("quanto gastei de gasolina e como está o tempo?"))
    assert e.assuntos(_h("me conta uma piada")) is None
    assert e.assuntos(_h("quanto gastei de gasolina?", "e em reais?")) == {"carro", "cambio"}
    nomes = lambda t: {x["function"]["name"] for x in e.filtrar_ferramentas(
        [{"function": {"name": n}} for n in ("buscar_web", "consulta_carro", "calculadora", "lembrar", "agenda")], t)}
    assert nomes({"carro"}) == {"consulta_carro", "calculadora", "lembrar"}
    assert len(nomes(None)) == 5


def test_consulta_carro_por_dia():
    q = lambda t: e.consulta_carro(ROWS, "America/New_York", 71.2, 3.4, t, NOW)
    assert "terça 22/12" in q("terça") and "abasteceu 6.96 galões" in q("ontem") and "34% do tanque" in q("22/12")
    assert "quarta 23/12" in q("hoje") and "12% do tanque" in q("hoje")
    assert "Não há leitura" in q("10/12")
    assert "Total de 21/12 até hoje: " in q("semana") and "Últimos abastecimentos" in q("semana")
    assert "Ainda não há" in e.consulta_carro([], "America/New_York", 71.2, 3.4, "hoje", NOW)


def test_confere_numeros():
    dados = ["gastou 4.89 galões, US$ 16.63 (26% do tanque), US$ 3.40 o galão. Bitcoin 101000.5"]
    ok = lambda t, **k: e.numeros_sem_base(t, dados, **k)
    assert ok("Hoje você gastou R$ 194,82 com combustível.") == ["194,82"]
    assert ok("Foram 24,9 litros × R$ 8,26") == ["24,9", "8,26"]
    assert ok("Gastou US$ 16,63: 4,89 galões × US$ 3,40.") == []
    assert ok("Cerca de US$ 17, ou 26% do tanque. Restam 74%.") == []
    assert ok("O Bitcoin está em US$ 101.000,50.") == []
    assert ok("Às 9:30 de 23/12 você tem 2 compromissos.") == []
    assert ok("São 299.792 km por segundo.", so_dinheiro=True) == []


def _token(client):
    return {"X-Sexta-Token": client.get("/api/inbox/token").json()["token"]}


def test_whatsapp_barra_numero_inventado(client, upstream, fuel_log):
    fuel_log.rows = list(ROWS)
    h = _token(client)
    upstream.ollama_replies = [{"role": "assistant", "content": "Você gastou R$ 194,82."},
                               {"role": "assistant", "content": "Não tenho esse valor."}]
    r = client.post("/api/conversa", json={"texto": "quanto gastei de gasolina?"}, headers=h).json()
    assert r["texto"] == "Não tenho esse valor."
    a, b = upstream.ollama_bodies[-2:]
    assert a["think"] is True and "194,82" in b["messages"][-1]["content"]
    assert "dia a dia" in a["messages"][0]["content"] and "Bitcoin" not in a["messages"][0]["content"]
    assert "consulta_carro" in json.dumps(a["tools"]) and "buscar_web" not in json.dumps(a["tools"])
    upstream.ollama_replies = [{"role": "assistant", "content": "R$ 194,82."}, {"role": "assistant", "content": "R$ 195,99."}]
    r = client.post("/api/conversa", json={"texto": "quanto gastei de gasolina?"}, headers=h).json()
    assert "prefiro não chutar" in r["texto"]


def test_whatsapp_calculadora_e_historico_de_comandos(client, upstream):
    h = _token(client)
    assert client.post("/api/conversa/registro", json={"resposta": "x"}).status_code == 401
    assert client.post("/api/conversa/registro", json={"pergunta": "!carro gasto", "resposta": "Hoje: 4.89 gal · $16.63"}, headers=h).json()["ok"]
    upstream.ollama_replies = [
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "calculadora", "arguments": {"conta": "16.63 * 7"}}}]},
        {"role": "assistant", "content": "Numa semana daria US$ 116.41."}]
    r = client.post("/api/conversa", json={"texto": "e se fosse assim 7 dias?"}, headers=h).json()
    assert r["texto"] == "Numa semana daria US$ 116.41."
    msgs = upstream.ollama_bodies[-1]["messages"]
    assert msgs[1]["content"] == "!carro gasto" and msgs[2]["content"] == "Hoje: 4.89 gal · $16.63"
    assert msgs[-1]["role"] == "tool" and msgs[-1]["content"].endswith("= 116.41")


def test_whatsapp_aprende_regra(client, upstream):
    h = _token(client)
    upstream.ollama_replies = [
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "aprender_regra",
            "arguments": {"regra": "Mostrar gasolina em galões e dólares"}}}]},
        {"role": "assistant", "content": "Entendi, vou usar galões."}]
    client.post("/api/conversa", json={"texto": "está errado, quero em galões"}, headers=h)
    assert "corrigindo você" in upstream.ollama_bodies[-2]["messages"][0]["content"]
    client.post("/api/conversa", json={"texto": "oi"}, headers=h)
    corpo = upstream.ollama_bodies[-1]
    assert corpo["think"] is False
    assert "siga sempre" in corpo["messages"][0]["content"] and "galões e dólares" in corpo["messages"][0]["content"]
