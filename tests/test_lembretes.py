from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from sexta import lembretes as lb

TZ = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 20, 18, 5, tzinfo=TZ)  # domingo 18:05


@pytest.mark.parametrize("frase,esperado,rep", [
    ("me lembra amanhã às 9 de pagar o seguro", "2026-12-21T09:00", None),
    ("amanhã às 9h30", "2026-12-21T09:30", None),
    ("daqui 20 minutos tirar o bolo", "2026-12-20T18:25", None),
    ("daqui a duas horas", "2026-12-20T20:05", None),
    ("em meia hora", "2026-12-20T18:35", None),
    ("hoje às 8 da noite", "2026-12-20T20:00", None),
    ("hoje às 8", "2026-12-20T20:00", None),
    ("às 7", "2026-12-21T07:00", None),
    ("às 21h", "2026-12-20T21:00", None),
    ("toda segunda às 8 levar o lixo", "2026-12-21T08:00", "semanal"),
    ("todo dia às 22h tomar remédio", "2026-12-20T22:00", "diario"),
    ("todo dia 5 pagar aluguel", "2027-01-05T09:00", "mensal"),
    ("dia 25 às 10h consulta", "2026-12-25T10:00", None),
    ("25/01 às 14:00", "2027-01-25T14:00", None),
    ("sexta às 18h", "2026-12-25T18:00", None),
    ("depois de amanhã ao meio-dia", "2026-12-22T12:00", None),
])
def test_entende_quando(frase, esperado, rep):
    r = lb.parse_when(frase, NOW)
    assert r["quando"].isoformat(timespec="minutes").startswith(esperado) and r["repetir"] == rep


def test_o_que_lembrar():
    assert lb.what_of("me lembra amanhã às 9 de pagar o seguro") == "pagar o seguro"
    assert lb.what_of("Sexta-feira, me lembra daqui 20 minutos de tirar o bolo do forno") == "tirar o bolo do forno"
    assert lb.what_of("toda segunda às 8 levar o lixo") == "levar o lixo"


def test_lembretes_vencem_e_repetem(tmp_path):
    r = lb.Reminders(tmp_path / "l.json")
    a = r.add("", "me lembra daqui 10 minutos de ligar pra mãe", "Wender", now=NOW)
    b = r.add("tomar remédio", "todo dia às 22h", "Rafaela", now=NOW)
    assert a["texto"] == "ligar pra mãe"
    assert r.due(datetime(2026, 12, 20, 18, 10, tzinfo=TZ)) == []
    d = r.due(datetime(2026, 12, 20, 18, 16, tzinfo=TZ))
    assert [x["id"] for x in d] == [a["id"]]
    d = r.due(datetime(2026, 12, 20, 22, 0, tzinfo=TZ))
    assert [x["id"] for x in d] == [b["id"]]
    assert r.pending("Rafaela")[0]["quando"].startswith("2026-12-21T22:00")
    # o PC ficou 3 dias desligado: avisa uma vez e pula para a próxima
    d = r.due(datetime(2026, 12, 24, 23, 0, tzinfo=TZ))
    assert len(d) == 1 and r.pending("Rafaela")[0]["quando"].startswith("2026-12-25T22:00")
    assert r.cancel("remédio")["id"] == b["id"] and r.pending() == []
    with pytest.raises(ValueError):
        r.add("x", "qualquer hora", "Wender", now=NOW)


def test_lista_de_compras(tmp_path):
    r = lb.Reminders(tmp_path / "l.json")
    assert r.shop_add(lb.split_items("leite, pão e 2 dúzias de ovos"), "Wender") == ["leite", "pão", "2 dúzias de ovos"]
    assert r.shop_add(["Leite"], "Rafaela") == []
    assert r.shop_remove(["pao"]) == ["pão"]
    again = lb.Reminders(tmp_path / "l.json")
    assert [x["item"] for x in again.lista] == ["leite", "2 dúzias de ovos"]
    assert again.shop_remove(["tudo"]) == ["leite", "2 dúzias de ovos"]
