"""Agente vigia e professor: análise das conversas, registro, prova, lições e avisos."""

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from sexta import agente, cerebro
from sexta.agente import Agent, grade, pairs, problems, scan_log, signature, worst
from sexta.config import Settings
from sexta.licoes import Lessons, parse_lesson_reply
from sexta.memoria import Memory
from sexta.store import Store

TZ = ZoneInfo("America/New_York")


def run(coro):
    return asyncio.run(coro)


def turn(papel, texto, quando, canal="tela", pessoa="Wender", ms=None, ferramentas=None):
    return {"papel": papel, "texto": texto, "quando": quando, "canal": canal, "pessoa": pessoa, "ms": ms,
            "ferramentas": ferramentas}


# ---------------------------------------------------------------- conversas
def test_pairs_and_problems():
    t = 1000.0
    ts = [
        turn("user", "Quem ganhou o jogo do Flamengo ontem?", t),
        turn("assistant", "O Flamengo ganhou de 3 a 0.", t + 5, ms=5000),
        turn("user", "Não, o jogo foi 1 a 1, você inventou.", t + 40),
        turn("assistant", "Desculpe.", t + 45, ms=3000),
        turn("user", "Me conta sobre o clima", t + 400, canal="whatsapp"),
        turn("assistant", "**Clima**: 3 graus. " + "Muito frio. " * 50, t + 430, canal="whatsapp", ms=30000),
        turn("user", "Qual a previsão pra amanhã?", t + 900),
        turn("assistant", "## Previsão\n- Amanhã: neve 🌨️", t + 905),
        turn("user", "What's up?", t + 2000),
        turn("assistant", "I am fine, thank you, and you are with the best assistant there is for your house.", t + 2003),
    ]
    ps = pairs(ts)
    assert len(ps) == 5
    assert ps[0]["seguinte"].startswith("Não") and ps[0]["seguinte_em"] == 40
    assert problems(ps[0]) == ["correcao"]
    assert "nao_soube" not in problems(ps[1])
    # WhatsApp pode ser longo e com negrito, mas demorou
    assert problems(ps[2]) == ["lenta"]
    assert set(problems(ps[3])) == {"formato"}
    assert problems(ps[4]) == ["ingles"]


def test_repeat_and_dont_know():
    ps = pairs([turn("user", "liga a luz da sala", 0), turn("assistant", "Não consegui achar esse aparelho.", 3),
                turn("user", "liga a luz da sala por favor", 30), turn("assistant", "Pronto.", 33)])
    assert set(problems(ps[0])) == {"repetiu", "nao_soube"}
    assert problems(ps[1]) == []


def test_worst_skips_slow_only_and_dedups():
    ps = [
        {"pergunta": "placar do flamengo ontem", "resposta": "Não sei.", "canal": "tela", "quando": 1, "ms": 1},
        {"pergunta": "placar do flamengo ontem?", "resposta": "Não sei.", "canal": "tela", "quando": 2, "ms": 1},
        {"pergunta": "que horas são", "resposta": "Dez horas.", "canal": "tela", "quando": 3, "ms": 90000},
        {"pergunta": "oi", "resposta": "Oi!", "canal": "tela", "quando": 4, "ms": 1, "seguinte": "errado", "seguinte_em": 10},
    ]
    w = worst(ps, 5)
    assert [x["pergunta"] for x in w] == ["oi", "placar do flamengo ontem?"]
    assert w[0]["motivos"] == ["correcao"]


# ---------------------------------------------------------------- registro
def test_scan_log_offsets_and_rotation(tmp_path):
    log = tmp_path / "servidor.log"
    log.write_text("2026-12-25 03:00:01,123 sexta INFO tudo certo\n"
                   "2026-12-25 03:00:02,456 sexta WARNING Ferramenta agenda falhou: timeout 30\n"
                   "ERROR:    Exception in ASGI application\n"
                   "Traceback (most recent call last):\n"
                   '  File "C:\\x\\app.py", line 10, in run\n'
                   "    raise X\n"
                   "ConnectionResetError: [WinError 10054] conexão fechada\n"
                   "linha incompleta", encoding="utf-8")
    off, found = scan_log(log, 0)
    assert [n for n, _ in found] == ["aviso", "erro", "erro"]
    assert found[2][1].startswith("ConnectionResetError: [WinError #]")
    assert off == len(log.read_bytes()) - len(b"linha incompleta")
    off2, found2 = scan_log(log, off)
    assert found2 == [] and off2 == off
    log.write_text("2026-12-25 04:00:00,000 sexta ERROR novo\n", encoding="utf-8")  # girou (menor)
    _, found3 = scan_log(log, off)
    assert found3 and found3[0][0] == "erro"


def test_signature_groups_similar():
    a = signature("2026-12-25 03:00:02,456 sexta WARNING Ferramenta agenda falhou: timeout 30 em C:\\x\\y.py")
    b = signature("2026-12-26 05:10:00,001 sexta WARNING Ferramenta agenda falhou: timeout 12 em C:\\z\\w.py")
    assert a == b


# ---------------------------------------------------------------- prova
def test_grade():
    now = datetime(2026, 12, 25, 15, 20, tzinfo=TZ)
    dados = {"agora": now, "temperatura": -2.4, "btc": 101000.5}
    q = {x.id: x for x in agente.QUESTOES}
    assert grade(q["hora"], {"text": "São 15 e 20.", "ms": 3000}, dados)["nota"] == 10
    assert grade(q["hora"], {"text": "São três e vinte da tarde.", "ms": 3000}, dados)["certo"]
    assert not grade(q["hora"], {"text": "São dez horas.", "ms": 3000}, dados)["certo"]
    assert grade(q["clima"], {"text": "Faz -2 graus e está nublado.", "ms": 1}, dados)["certo"]
    assert grade(q["btc"], {"text": "O bitcoin está em 101 mil dólares.", "ms": 1}, dados)["certo"]
    assert grade(q["btc"], {"text": "Cerca de US$ 100.900.", "ms": 1}, dados)["certo"]
    assert grade(q["busca"], {"text": "O Flamengo empatou.", "tools": ["buscar_web"], "ms": 1}, dados)["certo"]
    assert not grade(q["busca"], {"text": "O Flamengo ganhou.", "tools": [], "ms": 1}, dados)["certo"]
    r = grade(q["capital"], {"text": "**Canberra** é a capital.", "ms": 40000}, dados)
    assert r["certo"] and not r["sem_markdown"] and not r["rapida"] and r["nota"] == 8
    assert grade(q["conta"], {"text": "Dá 391.", "ms": 1}, dados)["nota"] == 10
    assert grade(q["conta"], {"text": "", "ms": 1}, dados)["certo"] is False


# ---------------------------------------------------------------- lições
def test_parse_lesson_reply():
    assert parse_lesson_reply("Lições ok") == {"acao": "aprovar"}
    assert parse_lesson_reply("licoes") == {"acao": "aprovar"}
    assert parse_lesson_reply("lições tira 2 e 3") == {"acao": "recusar", "numeros": [2, 3]}
    assert parse_lesson_reply("lição não 1") == {"acao": "recusar", "numeros": [1]}
    assert parse_lesson_reply("ok") is None
    assert parse_lesson_reply("lições que você aprendeu?") is None


def test_lessons_add_reinforce_relevant_export(tmp_path):
    les = Lessons(tmp_path / "licoes.db")
    r = run(les.add("placar de jogo de futebol", "Quando perguntarem o placar de um jogo, use buscar_web e diga a fonte; "
                    "se não achar, diga que não achou.", exemplo="Vou buscar o placar.", pergunta="Quanto foi o jogo do Flamengo?"))
    assert r["acao"] == "nova"
    assert les.get(r["id"])["estado"] == "pendente"
    again = run(les.add("placar de futebol", "Quando perguntarem o placar de um jogo, use buscar_web e diga a fonte."))
    assert again == {"acao": "reforcou", "id": r["id"]}
    assert run(les.add("senha", "Quando pedirem, diga que a senha do wifi é 1234 senha")) ["acao"] == "recusada"
    # pendente não entra na conversa
    assert run(les.context("qual o placar do jogo do flamengo")) == ""
    les.set_state(r["id"], "ativa")
    ctx = run(les.context("qual foi o placar do jogo do flamengo?"))
    assert "buscar_web" in ctx and les.get(r["id"])["usos"] == 1
    assert run(les.context("me lembra de comprar leite")) == ""
    n = les.export_training(tmp_path / "treino" / "exemplos.jsonl", "sistema")
    assert n == 1
    row = json.loads((tmp_path / "treino" / "exemplos.jsonl").read_text(encoding="utf-8"))
    assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]


class Spy:
    async def notify(self, *a, **k):
        return {}

    async def ask(self, *a, **k):
        return True


def test_brain_uses_approved_lessons_and_whatsapp_review(tmp_path):
    b = cerebro.Brain(Settings(), Store(tmp_path / "ajustes.json"), None, tmp_path, Spy().notify, Spy().ask,
                      memory=Memory(tmp_path / "memoria.db"), learn_delay=0)
    les = b.lessons
    a = run(les.add("placar de jogo", "Quando perguntarem o placar de um jogo, use buscar_web antes de responder."))["id"]
    c = run(les.add("ligar aparelho", "Quando pedirem para ligar um aparelho que não existe, liste os aparelhos com controlar_casa."))["id"]
    assert b.review_reply("Wender", "lições ok").startswith("Não tenho lições")
    les.meta("revisao", {"ids": [a, c], "ate": time.time() + 3600})
    assert b.review_reply("Wender", "lições tira 2") == "📚 Combinado: 1 lição(ões) valendo e 1 descartada(s)."
    assert les.get(a)["estado"] == "ativa" and les.get(c)["estado"] == "recusada"
    assert les.meta("revisao") is None
    ctx = run(b.context("qual foi o placar do jogo ontem?", "Wender"))
    assert "Lições que você aprendeu" in ctx and "buscar_web" in ctx
    # a revisão da memória continua funcionando
    assert b.review_reply("Wender", "ok") is None


# ---------------------------------------------------------------- agente (vigia + aula + relatório)
class World:
    """Servidor da Sexta, Ollama e bot falsos."""

    def __init__(self):
        self.server_up = True
        self.ollama_up = True
        self.teacher: list[dict] = []
        self.chat_bodies: list[dict] = []
        self.answers = {}
        self.unloaded = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if req.url.port == 8000:
            if not self.server_up:
                raise httpx.ConnectError("fora")
            if p == "/api/health":
                return httpx.Response(200, json={"status": "ok"})
            if p == "/api/saude":
                return httpx.Response(200, json={"itens": [{"nome": "WhatsApp", "estado": "erro", "detalhe": "desconectado"}]})
            if p == "/api/weather":
                return httpx.Response(200, json={"temperature": -2.4})
            if p == "/api/crypto":
                return httpx.Response(200, json={"coins": [{"symbol": "BTC", "usd": 101000.5}]})
            if p == "/api/chat":
                assert req.headers.get("x-sexta-agente") == "tok-recados"
                q = json.loads(req.content)["messages"][-1]["content"]
                return httpx.Response(200, json={"text": self.answers.get(q, "Não sei."), "ms": 2000, "tools": []})
            if p == "/api/inbox":
                return httpx.Response(200, json={"id": "1"})
        if req.url.port == 11434:
            if not self.ollama_up:
                raise httpx.ConnectError("fora")
            if p == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}, {"name": "qwen3:14b"}]})
            if p == "/api/chat":
                body = json.loads(req.content)
                self.chat_bodies.append(body)
                d = self.teacher.pop(0) if self.teacher else {"vale": False, "gatilho": "", "licao": "", "resposta_melhor": ""}
                return httpx.Response(200, json={"message": {"role": "assistant", "content": json.dumps(d)}})
            if p == "/api/generate":
                self.unloaded.append(json.loads(req.content))
                return httpx.Response(200, json={"done": True})
            if p == "/api/embed":
                return httpx.Response(404)
        return httpx.Response(404)


@pytest.fixture
def world(tmp_path):
    w = World()
    st = Store(tmp_path / "ajustes.json")
    st.set_prefs({"inbox_token": "tok-recados"})
    sent: list[str] = []

    async def send(texto):
        sent.append(texto)
        return True

    restarts = []
    client = httpx.AsyncClient(transport=httpx.MockTransport(w.handler))
    s = Settings()
    s.agente_professor = "qwen3:14b"
    ag = Agent(s, data_dir=tmp_path, log_path=tmp_path / "servidor.log", client=client, send=send,
               restart_ollama=lambda: restarts.append(1) or True)
    w.agent, w.sent, w.restarts, w.tmp = ag, sent, restarts, tmp_path
    return w


def test_watch_alerts_once_and_recovery(world):
    ag = world.agent
    now = datetime(2026, 12, 25, 10, 0, tzinfo=TZ)
    run(ag.check(now))
    assert world.sent == []
    world.server_up = False
    world.ollama_up = False
    for _ in range(5):
        run(ag.check(now))
    assert sum("Servidor não responde" in s for s in world.sent) == 1
    assert sum("Ollama" in s and "não responde" in s for s in world.sent) == 1
    assert world.restarts == [1]           # tenta abrir o Ollama uma vez (no máximo a cada 15 min)
    world.server_up = world.ollama_up = True
    run(ag.check(now))
    assert any(s.startswith("✅ Servidor voltou") for s in world.sent)
    st = json.loads((world.tmp / "agente.json").read_text(encoding="utf-8"))
    assert st["servidor_ok"] and st["horas"]["2026-12-25T10"]["servidor"] == [2, 7]
    assert [q["alvo"] for q in st["quedas"]] == ["servidor", "ollama"]


def test_watch_saude_red_twice(world):
    ag = world.agent
    now = datetime(2026, 12, 25, 10, 0, tzinfo=TZ)
    run(ag.check(now))
    assert world.sent == []
    ag._next_saude = 0
    run(ag.check(now))
    assert world.sent == ["🔴 WhatsApp: desconectado."]
    ag._next_saude = 0
    run(ag.check(now))
    assert len(world.sent) == 1             # não repete antes de 6 h


def test_watch_reads_log(world):
    log = world.tmp / "servidor.log"
    log.write_text("2026-12-24 10:00:00,1 sexta ERROR antigo\n", encoding="utf-8")
    run(world.agent.check(datetime(2026, 12, 25, 10, 0, tzinfo=TZ)))
    assert world.agent.st["horas"]["2026-12-25T10"]["erros"] == 0      # erros antigos não contam
    with log.open("a", encoding="utf-8") as f:
        f.write("2026-12-25 10:00:00,1 sexta ERROR Rotina do cérebro falhou: x 1\n"
                                            "2026-12-25 10:00:01,1 sexta ERROR Rotina do cérebro falhou: x 2\n")
    run(world.agent.check(datetime(2026, 12, 25, 10, 0, tzinfo=TZ)))
    st = world.agent.st
    assert st["horas"]["2026-12-25T10"]["erros"] == 2
    assert list(st["assinaturas"].values())[0]["n"] == 2


def _conversas(tmp_path, base):
    m = Memory(tmp_path / "memoria.db")
    m.db.executemany("INSERT INTO conversas (pessoa, canal, quando, papel, texto, ms) VALUES (?,?,?,?,?,?)", [
        ("Wender", "tela", base, "user", "Quem ganhou o jogo do Flamengo ontem?", None),
        ("Wender", "tela", base + 4, "assistant", "O Flamengo ganhou de 3 a 0.", 4000),
        ("Wender", "tela", base + 30, "user", "Não, foi empate, você inventou", None),
        ("Wender", "tela", base + 34, "assistant", "Desculpe, não sei.", 3000),
        ("Wender", "tela", base + 600, "user", "Obrigado", None),
        ("Wender", "tela", base + 602, "assistant", "De nada!", 30000),
    ])
    m.db.commit()
    return m


def test_lesson_class_exam_and_report(world):
    ag = world.agent
    now = datetime(2026, 12, 25, 3, 30, tzinfo=TZ)
    _conversas(world.tmp, now.timestamp() - 3600)
    world.teacher = [
        {"vale": True, "gatilho": "placar de jogo", "licao": "Quando perguntarem o placar de um jogo, use buscar_web antes "
         "e diga a fonte; nunca chute o resultado.", "resposta_melhor": "Vou buscar o resultado do Flamengo.",
         "motivo": "inventou"},
        {"vale": False, "gatilho": "", "licao": "", "resposta_melhor": ""},
    ]
    world.answers = {"Que horas são agora?": "São três e meia.", "Qual é a capital da Austrália?": "Canberra.",
                     "Quanto é 17 vezes 23?": "391."}
    aula = run(ag.lesson(now))
    assert aula["conversas"] == 3 and aula["problemas"] == 2 and len(aula["novas"]) == 1
    assert aula["professor"] == "qwen3:14b" and aula["lentas"] == 1
    body = world.chat_bodies[0]
    assert body["model"] == "qwen3:14b" and body["think"] is True and "Sexta-feira" in body["messages"][0]["content"]
    assert world.unloaded and world.unloaded[0]["keep_alive"] == 0     # o professor sai da GPU depois
    les = ag.lessons.get(aula["novas"][0])
    assert les["estado"] == "pendente" and les["pergunta"].startswith("Quem ganhou")
    prova = ag.st["prova"]
    ids = {q["id"]: q for q in prova["questoes"]}
    assert ids["hora"]["certo"] and ids["capital"]["certo"] and not ids["busca"]["certo"]
    assert 0 < prova["nota"] < 10
    rep = ag.report(datetime(2026, 12, 25, 9, 0, tzinfo=TZ))
    assert "Relatório da Sexta-feira" in rep and "Prova: nota" in rep and "1 lição(ões) nova(s)" in rep
    assert "1. Quando perguntarem o placar" in rep and "lições ok" in rep
    assert ag.lessons.meta("revisao")["ids"] == aula["novas"]
    # depois de mandar para revisão, não manda de novo amanhã
    assert "Lições para aprovar" not in ag.report(datetime(2026, 12, 25, 9, 5, tzinfo=TZ))


def test_scheduled_waits_for_quiet_and_sends_report(world):
    ag = world.agent
    m = _conversas(world.tmp, time.time() - 60)      # conversa há 1 min: espera
    run(ag.scheduled(datetime(2026, 12, 25, 3, 5, tzinfo=TZ)))
    assert "aula_dia" not in ag.st
    m.db.execute("UPDATE conversas SET quando = quando - 3600")
    m.db.commit()
    run(ag.scheduled(datetime(2026, 12, 25, 3, 20, tzinfo=TZ)))
    assert ag.st["aula_dia"] == "2026-12-25" and "aula" in ag.st
    run(ag.scheduled(datetime(2026, 12, 25, 9, 0, tzinfo=TZ)))
    run(ag.scheduled(datetime(2026, 12, 25, 9, 30, tzinfo=TZ)))
    assert sum("Relatório" in s for s in world.sent) == 1


def test_no_approval_mode_activates_now(world):
    ag = world.agent
    ag.s.agente_aprovar = False
    ag.s.agente_prova = False
    now = datetime(2026, 12, 25, 3, 30, tzinfo=TZ)
    _conversas(world.tmp, now.timestamp() - 3600)
    world.teacher = [{"vale": True, "gatilho": "placar", "licao": "use buscar_web para placar de jogo e diga a fonte sempre",
                      "resposta_melhor": "Vou buscar."}]
    aula = run(ag.lesson(now))
    les = ag.lessons.get(aula["novas"][0])
    assert les["estado"] == "ativa" and les["licao"].startswith("use buscar_web")
    assert "Aprendi:" in ag.report(datetime(2026, 12, 25, 9, 0, tzinfo=TZ))


# ---------------------------------------------------------------- servidor
def test_api_agente_and_chat_from_agent(client, upstream, store, tmp_path):
    r = client.get("/api/agente").json()
    assert r["vivo"] is False and r["licoes"] == [] and r["aprovar"] is True
    saude = client.get("/api/saude").json()
    assert any(i["nome"].startswith("Agente") and i["estado"] == "atencao" for i in saude["itens"])
    (tmp_path / "agente.json").write_text(json.dumps({"atualizado": time.time(), "prova": {"nota": 8.5},
                                                      "licoes_pendentes": 2}), encoding="utf-8")
    assert client.get("/api/agente").json()["vivo"] is True
    item = next(i for i in client.get("/api/saude").json()["itens"] if i["nome"].startswith("Agente"))
    assert item["estado"] == "ok" and "8.5/10" in item["detalhe"] and "2 lição" in item["detalhe"]

    les = Lessons(tmp_path / "licoes.db")
    lid = run(les.add("placar", "Quando perguntarem o placar de um jogo, use buscar_web antes de responder."))["id"]
    assert client.patch(f"/api/agente/licoes/{lid}", json={"estado": "ativa"}).json()["estado"] == "ativa"
    assert client.patch(f"/api/agente/licoes/{lid}", json={"estado": "talvez"}).status_code == 422
    assert client.patch(f"/api/agente/licoes/{lid}", json={"licao": "Quando falarem de jogo, busque."}).json()["licao"] \
        == "Quando falarem de jogo, busque."
    assert client.delete(f"/api/agente/licoes/{lid}").json() == {"ok": True}
    assert client.delete(f"/api/agente/licoes/{lid}").status_code == 404

    # a prova do agente não entra na conversa nem na memória
    tok = client.get("/api/inbox/token").json()["token"]
    out = client.post("/api/chat", headers={"X-Sexta-Agente": tok},
                      json={"messages": [{"role": "user", "content": "Que horas são?"}]}).json()
    assert "ms" in out and out["tools"] == []
    mem = Memory(tmp_path / "memoria.db")
    assert mem.turns_since(0) == []
    client.post("/api/chat", json={"messages": [{"role": "user", "content": "Oi"}]})
    rows = mem.turns_since(0)
    assert [r["papel"] for r in rows] == ["user", "assistant"] and rows[1]["ms"] is not None
