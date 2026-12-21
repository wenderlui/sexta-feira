import zipfile
from datetime import datetime

from sexta import saude


def test_backup_guarda_data_e_bot_e_mantem_14(tmp_path):
    data = tmp_path / "data"; (data / "recados").mkdir(parents=True)
    (data / "ajustes.json").write_text("{}"); (data / "recados" / "a.jpg").write_bytes(b"x")
    bot = tmp_path / "bot"; bot.mkdir(); (bot / "casa.json").write_text("{}"); (bot / "index.js").write_text("")
    dest = data / "backups"
    for d in range(1, 17):
        saude.make_backup(data, [bot], dest, now=datetime(2026, 12, d, 3))
    files = sorted(dest.glob("*.zip"))
    assert len(files) == 14 and files[-1].name == "sexta-2026-12-16.zip"
    names = zipfile.ZipFile(files[-1]).namelist()
    assert "data/ajustes.json" in names and "data/recados/a.jpg" in names and "bot/casa.json" in names
    assert not any("backups" in n for n in names) and "bot/index.js" not in names


def test_resumo_e_idade():
    assert saude.summarize([saude.item("a", "ok"), saude.item("b", "atencao")]) == "atencao"
    assert saude.age("Carro", None, 1, 2, "leitura")["estado"] == "atencao"
    assert saude.age("Carro", "2020-01-01T00:00:00Z", 1, 2, "leitura")["estado"] == "erro"


def test_rota_saude(client):
    r = client.get("/api/saude").json()
    assert r["geral"] in ("ok", "atencao", "erro") and any(i["nome"] == "Servidor" for i in r["itens"])
