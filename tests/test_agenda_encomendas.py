from datetime import datetime
from zoneinfo import ZoneInfo

from sexta import agenda, encomendas as enc

TZ = ZoneInfo("America/New_York")
ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1
DTSTART;TZID=America/New_York:20261221T090000
DTEND;TZID=America/New_York:20261221T100000
SUMMARY:Dentista
LOCATION:Lowell
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART:20261214T230000Z
DTEND:20261215T000000Z
RRULE:FREQ=WEEKLY
SUMMARY:Futebol
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART;VALUE=DATE:20261225
DTEND;VALUE=DATE:20261226
SUMMARY:Natal
END:VEVENT
END:VCALENDAR
"""


def test_agenda_le_ics_com_repeticao():
    start = datetime(2026, 12, 20, tzinfo=TZ)
    ev = agenda.parse_ics(ICS, TZ, start, datetime(2026, 12, 27, tzinfo=TZ), "Wender")
    tit = [(e["titulo"], e["inicio"][:16]) for e in ev]
    assert ("Dentista", "2026-12-21T09:00") in tit and ("Futebol", "2026-12-21T18:00") in tit
    assert any(e["titulo"] == "Natal" and e["dia_todo"] for e in ev)
    now = datetime(2026, 12, 21, 6, 30, tzinfo=TZ)
    assert agenda.first_timed_today(ev, "America/New_York", now)["titulo"] == "Dentista"
    assert [e["titulo"] for e in agenda.today(ev, "America/New_York", datetime(2026, 12, 25, 8, tzinfo=TZ))] == ["Natal"]


def test_encomendas_entende_emails_e_junta():
    sent = datetime(2026, 12, 18, 10, tzinfo=TZ)
    a = enc.parse_message("Amazon.com <shipment-tracking@amazon.com>", 'Shipped: "Pokémon TCG Prismatic Evolutions Booster Bundle"',
                          "Your package is on the way. Arriving Tuesday. Order # 113-1234567-1234567 Tracking ID TBA123456789012", sent)
    assert a["loja"] == "Amazon" and a["status"] == "enviado" and a["pedido"] == "113-1234567-1234567"
    assert a["previsao"] == "2026-12-22" and a["item"].startswith("Pokémon TCG")
    b = enc.parse_message("Amazon.com <shipment-tracking@amazon.com>", "Out for delivery: Pokémon TCG Prismatic...",
                          "Arriving today. Order # 113-1234567-1234567", datetime(2026, 12, 22, 8, tzinfo=TZ))
    c = enc.parse_message("USPS <auto-reply@usps.com>", "USPS Expected Delivery on Wednesday, December 23",
                          "Your item is in transit. Tracking Number: 9400111899223344556677 Expected delivery December 23", sent)
    assert c["loja"] == "USPS" and c["rastreio"] == "9400111899223344556677" and c["previsao"] == "2026-12-23"
    assert enc.parse_message("Netflix <info@netflix.com>", "Novidades da semana", "assista agora", sent) is None
    g = enc.group([a, b, c], datetime(2026, 12, 22, 9, tzinfo=TZ))
    assert [x["status"] for x in g] == ["saiu", "enviado"]
    assert enc.changes(None, g) == []
    assert [x["status"] for x in enc.changes([{**g[0], "status": "enviado"}, g[1]], g)] == ["saiu"]


def test_correios_e_entregue_antigo_some():
    sent = datetime(2026, 12, 10, 10, tzinfo=TZ)
    e = enc.parse_message("Correios <naoresponda@correios.com.br>", "Seu objeto foi entregue", "Objeto QB123456789BR entregue ao destinatário", sent)
    assert e["status"] == "entregue" and e["rastreio"] == "QB123456789BR"
    assert enc.group([e], datetime(2026, 12, 20, tzinfo=TZ)) == []
