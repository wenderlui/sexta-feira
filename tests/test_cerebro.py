import asyncio
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sexta import cerebro
from sexta.config import Settings
from sexta.memoria import Memory
from sexta.store import Store

TZ = ZoneInfo("America/New_York")


class Spy:
    def __init__(self):
        self.avisos, self.perguntas = [], []

    async def notify(self, texto, tipo="aviso", whatsapp=True, de="Sexta-feira", para="donos"):
        self.avisos.append({"texto": texto, "tipo": tipo, "whatsapp": whatsapp, "para": para})
        return {}

    async def ask(self, pid, texto, fazer, validade_min=60, para="donos"):
        self.perguntas.append({"id": pid, "texto": texto, "fazer": fazer, "validade": validade_min})
        return True


@pytest.fixture
def brain(tmp_path):
    spy = Spy()
    calls = []

    async def car_cmd(acao, c=22):
        calls.append(("carro", acao, c))
        return {"ok": True}

    async def arm(on):
        calls.append(("armar", on))
        return {"ok": True}

    async def car_status():
        return {"travado": False}

    async def cameras():
        return {"sistemas": [{"id": "1", "nome": "Casa", "armado": False}]}

    async def weather():
        return {"temperature": -9.0, "days": [{"date": "2026-12-21", "min": -12.0}]}

    b = cerebro.Brain(Settings(), Store(tmp_path / "ajustes.json"), None, tmp_path, spy.notify, spy.ask,
                      hooks={"car_cmd": car_cmd, "arm": arm, "car_status": car_status, "cameras": cameras,
                             "weather": weather},
                      memory=Memory(tmp_path / "m.db"), learn_delay=0)
    b.spy, b.calls = spy, calls
    return b


def run(coro):
    return asyncio.run(coro)


def test_parse_phones():
    out = cerebro.parse_phones("Wender=aa-bb-cc-dd-ee-ff, Rafaela = 10.0.0.23; lixo, X=zz")
    assert out == [{"nome": "Wender", "mac": "aa:bb:cc:dd:ee:ff"}, {"nome": "Rafaela", "ip": "10.0.0.23"}]


def test_person_names(brain):
    assert brain.person("rafaela") == "Rafaela"
    assert brain.person("Wender Luiz") == "Wender"
    assert brain.person("") == "Wender"


def test_ferramentas_de_memoria_lembrete_e_lista(brain):
    assert run(brain.run_tool("lembrar", {"texto": "O Wender é alérgico a camarão", "tipo": "fato"}, "Wender")) == "Guardado."
    assert "camarão" in run(brain.run_tool("o_que_voce_sabe", {}, "Wender"))
    assert "não guardo" in run(brain.run_tool("lembrar", {"texto": "minha senha do banco é 1234"}, "Wender"))
    r = run(brain.run_tool("lembrete", {"acao": "criar", "texto": "tirar o lixo", "quando": "toda segunda às 8"}, "Wender"))
    assert "Lembrete criado" in r and "repetindo" in r
    r = run(brain.run_tool("lembrete", {"acao": "criar", "texto": "comprar pão", "quando": "daqui 10 minutos",
                                        "para": "rafaela"}, "Wender"))
    assert "para Rafaela" in r
    assert "comprar pão" in run(brain.run_tool("lembrete", {"acao": "ver"}, "Rafaela"))
    assert "Cancelei" in run(brain.run_tool("lembrete", {"acao": "cancelar", "texto": "lixo"}, "Wender"))
    r = run(brain.run_tool("lista_compras", {"acao": "adicionar", "itens": "leite, pão e ovos"}, "Rafaela"))
    assert "leite, pão, ovos" in r
    assert "pão" in run(brain.run_tool("lista_compras", {"acao": "ver"}, "Wender"))
    assert "Tirei: pão" in run(brain.run_tool("lista_compras", {"acao": "remover", "itens": "pão"}, "Wender"))
    assert "Esqueci" in run(brain.run_tool("esquecer", {"assunto": "alérgico camarão"}, "Wender"))
    assert "Ainda não sei" in run(brain.run_tool("o_que_voce_sabe", {"assunto": "camarão"}, "Wender"))


def test_ferramentas_aparecem_so_quando_conectadas(brain):
    names = {t["function"]["name"] for t in brain.tools()}
    assert "agenda" not in names and "encomendas" not in names and "quem_esta_em_casa" not in names
    brain.store.set_connection("agenda", {"nome1": "Wender", "ical1": "https://calendar.google.com/x/basic.ics"})
    brain.store.set_connection("presenca", {"celulares": "Wender=10.0.0.5"})
    names = {t["function"]["name"] for t in brain.tools()}
    assert {"agenda", "quem_esta_em_casa"} <= names


def test_lembrete_na_hora_vai_para_quem_pediu(brain):
    brain.reminders.add("ligar pro médico", "daqui 5 minutos", "Wender", "Rafaela")
    run(brain._reminders_due(datetime.now(TZ) + timedelta(minutes=6)))
    assert brain.spy.avisos == [{"texto": "⏰ Lembrete (de Wender): ligar pro médico", "tipo": "lembrete",
                                 "whatsapp": True, "para": "Rafaela"}]


def test_todos_sairam_pergunta_e_faz(brain):
    run(brain.presence_event({"tipo": "todos_sairam"}))
    p = brain.spy.perguntas[-1]
    assert "DESTRANCADO" in p["texto"] and "desarmadas" in p["texto"] and "tranque o carro e arme as câmeras" in p["texto"]
    txt = run(p["fazer"](True, "Wender"))
    assert brain.calls == [("carro", "travar", 22), ("armar", True)] and "carro trancado" in txt
    assert run(p["fazer"](False, "Wender")) == "👌 Deixei como está."


def test_novidades_enquanto_fora_e_resumo_na_chegada(brain):
    brain.presence.home = {"Wender": False}
    run(brain._package_news({"loja": "Amazon", "item": "Fone", "status": "entregue", "id": "x"}))
    assert brain.spy.avisos[-1]["whatsapp"] is True and "📦 Amazon: Fone" in brain.spy.avisos[-1]["texto"]
    run(brain.presence_event({"tipo": "alguem_chegou", "pessoa": "Wender"}))
    last = brain.spy.avisos[-1]
    assert last["whatsapp"] is False and "Enquanto vocês estavam fora" in last["texto"] and "Fone" in last["texto"]
    # em casa: entrega só na tela
    brain.presence.home = {"Wender": True}
    run(brain._package_news({"loja": "UPS", "item": "Caixa", "status": "saiu", "id": "y"}))
    assert brain.spy.avisos[-1]["whatsapp"] is False


def test_carro_no_frio_pergunta_as_7_e_agenda_aquecimento(brain, monkeypatch):
    brain.store.set_connection("agenda", {"ical1": "https://x/basic.ics"})
    brain.agenda_cache = {"eventos": [{"titulo": "Dentista", "inicio": "2026-12-21T09:00-05:00",
                                       "fim": "2026-12-21T10:00-05:00", "dia_todo": False, "local": "", "agenda": "Wender"}]}
    now = datetime(2026, 12, 21, 7, 0, tzinfo=TZ)
    run(brain._cold_car(now))
    p = brain.spy.perguntas[-1]
    assert "-12 °C" in p["texto"] and "08:20" in p["texto"] and "08:30" in p["texto"]
    assert "08:20" in run(p["fazer"](True, "Wender"))
    run(brain._cold_car(now))  # uma vez por dia
    assert len(brain.spy.perguntas) == 1
    run(brain._run_scheduled(datetime(2026, 12, 21, 8, 19, tzinfo=TZ)))
    assert brain.calls == []
    run(brain._run_scheduled(datetime(2026, 12, 21, 8, 20, tzinfo=TZ)))
    assert brain.calls == [("carro", "ligar", 26)] and "aquecimento" in brain.spy.avisos[-1]["texto"]
    assert brain.st["agendado"] == []


def test_carro_nao_pergunta_sem_frio(brain):
    async def warm():
        return {"temperature": 2.0, "days": [{"date": "2026-12-21", "min": -1.0}]}
    brain.hooks["weather"] = warm
    brain.store.set_connection("agenda", {"ical1": "https://x/basic.ics"})
    brain.agenda_cache = {"eventos": [{"titulo": "X", "inicio": "2026-12-21T09:00-05:00", "fim": "",
                                       "dia_todo": False, "local": "", "agenda": ""}]}
    run(brain._cold_car(datetime(2026, 12, 21, 7, 5, tzinfo=TZ)))
    assert brain.spy.perguntas == []


def test_revisao_da_noite_e_resposta(brain):
    async def go():
        a = await brain.memory.remember("A Rafaela gosta de chá de hibisco", "Rafaela", "preferencia")
        b = await brain.memory.remember("A Rafaela trabalha às terças", "Rafaela", "rotina")
        await brain._review(datetime(2026, 12, 20, 21, 31, tzinfo=TZ))
        return a["id"], b["id"]
    a, b = run(go())
    msg = brain.spy.avisos[-1]
    assert msg["para"] == "Rafaela" and "1. A Rafaela gosta" in msg["texto"] and "2. A Rafaela trabalha" in msg["texto"]
    assert brain.review_reply("Wender", "ok") is None
    assert brain.review_reply("Rafaela", "qual a previsão?") is None
    assert "Esqueci 1" in brain.review_reply("Rafaela", "esquece 2")
    assert brain.memory.get(b)["ativo"] == 0 and brain.memory.get(a)["confirmado"] == 1
    assert brain.review_reply("Rafaela", "ok") is None  # já respondida


def test_context_tem_pessoa_agenda_e_lista(brain):
    run(brain.memory.remember("O Wender torce para o Palmeiras", "Wender", "preferencia"))
    brain.reminders.shop_add(["leite"], "Wender")
    ctx = run(brain.context("qual meu time?", "Wender"))
    assert "Palmeiras" in ctx and "Quem está falando agora: Wender" in ctx and "Lista de compras tem 1" in ctx


# ---------------------------------------------------------------- pela API
def _token(client):
    return client.get("/api/inbox/token").json()["token"]


def test_conversa_do_whatsapp_usa_a_memoria(client, upstream):
    upstream.ollama_replies = [
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "lista_compras", "arguments": {"acao": "adicionar", "itens": "café"}}}]},
        {"role": "assistant", "content": "Coloquei café na lista."},
    ]
    h = {"X-Sexta-Token": _token(client)}
    assert client.post("/api/conversa", json={"texto": "oi"}).status_code == 401
    r = client.post("/api/conversa", json={"texto": "põe café na lista", "pessoa": "Rafaela"}, headers=h).json()
    assert r == {"texto": "Coloquei café na lista.", "pessoa": "Rafaela", "fontes": []}
    assert [x["item"] for x in client.get("/api/lembretes").json()["compras"]] == ["café"]
    # a conversa fica guardada para o próximo turno no WhatsApp
    upstream.ollama_replies = [{"role": "assistant", "content": "De nada!"}]
    client.post("/api/conversa", json={"texto": "valeu", "pessoa": "Rafaela"}, headers=h)
    sent = upstream.ollama_bodies[-1]["messages"]
    assert [m["content"] for m in sent if m["role"] in ("user", "assistant")][-3:] == [
        "põe café na lista", "Coloquei café na lista.", "valeu"]
    assert "Quem está falando agora: Rafaela" in sent[0]["content"]


def test_memoria_crud(client):
    r = client.post("/api/memoria", json={"texto": "O Wender prefere café sem açúcar", "tipo": "preferencia"})
    assert r.status_code == 200 and r.json()["acao"] == "nova"
    mid = r.json()["id"]
    assert client.post("/api/memoria", json={"texto": "meu cartão 4111 1111 1111 1111"}).status_code == 422
    lst = client.get("/api/memoria").json()
    assert lst["memorias"][0]["texto"] == "O Wender prefere café sem açúcar" and "casa" in lst["pessoas"]
    assert client.patch(f"/api/memoria/{mid}", json={"ativo": False}).json()["ativo"] == 0
    assert client.get("/api/memoria").json()["memorias"] == []
    assert len(client.get("/api/memoria?desligadas=true").json()["memorias"]) == 1
    assert client.delete(f"/api/memoria/{mid}").json() == {"ok": True}
    assert client.delete(f"/api/memoria/{mid}").status_code == 404


def test_lembretes_e_compras_api(client):
    r = client.post("/api/lembretes", json={"texto": "pagar a luz", "quando": "amanhã às 10"})
    assert r.status_code == 200 and r.json()["lembretes"][0]["texto"] == "pagar a luz"
    assert client.post("/api/lembretes", json={"texto": "x", "quando": "qualquer hora"}).status_code == 422
    rid = r.json()["lembrete"]["id"]
    assert client.delete(f"/api/lembretes/{rid}").json()["lembretes"] == []
    assert len(client.post("/api/compras", json={"itens": "arroz, feijão"}).json()["compras"]) == 2
    assert [x["item"] for x in client.delete("/api/compras/arroz").json()["compras"]] == ["feijão"]
    assert client.delete("/api/compras/banana").status_code == 404


def test_presenca_pelo_atalho(client):
    h = {"X-Sexta-Token": _token(client)}
    st = client.post("/api/presenca", json={"pessoa": "wender", "estado": "chegou"}, headers=h).json()
    assert any(p["nome"] == "Wender" and p["em_casa"] for p in st["pessoas"])
    assert client.get("/api/presenca").json()["configurado"] is False


def test_conexoes_novas_aparecem(client):
    conns = {c["id"]: c for c in client.get("/api/connections").json()["connections"]}
    assert conns["gmail"]["kind"] == "native" and conns["agenda"]["status"] == "off"
    r = client.put("/api/connections/presenca", json={"values": {"celulares": "lixo"}}).json()
    assert r["ok"] is False and "Nome=endereço" in r["detail"]
    r = client.put("/api/connections/agenda", json={"values": {"nome1": "Wender", "ical1": "segredo-123456"}}).json()
    assert r["saved"]["ical1"].startswith("••••")
