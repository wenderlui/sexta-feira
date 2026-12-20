from sexta import vigias


def acc(hf, rede="polygon"):
    return {"rede": rede, "endereco": "0xABC", "saude": hf, "colateral_usd": 10000, "divida_usd": 6000}


def test_aave_avisa_uma_vez_por_nivel_com_histerese():
    st = {}
    assert vigias.aave_decide(st, [acc(1.8)]) == []
    a = vigias.aave_decide(st, [acc(1.45)])
    assert len(a) == 1 and a[0]["nivel"] == 1 and "1,45" in a[0]["texto"]
    # rondando 1,5: não repete
    for hf in (1.52, 1.48, 1.55, 1.49):
        assert vigias.aave_decide(st, [acc(hf)]) == []
    # piorou para perigo: avisa de novo
    b = vigias.aave_decide(st, [acc(1.15)])
    assert len(b) == 1 and b[0]["nivel"] == 2 and "🚨" in b[0]["texto"]
    # melhorou para 1,25 (sem folga de 0,1 acima de 1,2): continua no nível 2, não avisa ao cair de novo
    vigias.aave_decide(st, [acc(1.25)])
    assert vigias.aave_decide(st, [acc(1.18)]) == []
    # melhorou bem (>= 1,6): zera, e uma nova queda avisa
    vigias.aave_decide(st, [acc(1.7)])
    assert st["aave"]["polygon:0xabc"] == 0
    assert len(vigias.aave_decide(st, [acc(1.4)])) == 1


def test_aave_sem_divida_nao_avisa():
    assert vigias.aave_decide({}, [acc(None)]) == []


def test_combustivel_uma_vez_por_dia_e_zera_ao_abastecer():
    st = {}
    prev = {"quando": "amanhã", "texto": "Abasteça amanhã."}
    assert vigias.fuel_decide(st, prev, "2026-12-20", None) == "⛽ Abasteça amanhã."
    assert vigias.fuel_decide(st, prev, "2026-12-20", None) is None
    assert vigias.fuel_decide(st, {"quando": "hoje", "texto": "Abasteça hoje."}, "2026-12-21", None) == "⛽ Abasteça hoje."
    assert vigias.fuel_decide(st, {"quando": "em 9 dias", "texto": "x"}, "2026-12-22", "2026-12-21T18:00:00Z") is None
    assert vigias.fuel_decide(st, prev, "2026-12-22", "2026-12-21T18:00:00Z") == "⛽ Abasteça amanhã."


def test_notify_manda_recado_e_whatsapp(client, store, upstream, monkeypatch):
    app = client.app
    import asyncio
    sent = []

    class FakeBot:
        async def avisar(self, texto, para="donos"):
            sent.append((texto, para))
            return {"ok": True}

    store.set_connection("bot", {"token": "t"})
    from sexta import home
    monkeypatch.setattr(home.Home, "bot", lambda self: FakeBot())
    r = asyncio.run(app.state.notify("teste de aviso", "aave"))
    assert r["whatsapp"] is True and sent == [("teste de aviso", "donos")]
    itens = client.get("/api/inbox").json()
    assert any(i["texto"] == "teste de aviso" for i in itens["items"])
