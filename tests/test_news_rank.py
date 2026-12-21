from sexta import news_rank as nr


def it(t, fonte="A", data="2026-12-20T10:00:00+00:00", img=None):
    return {"titulo": t, "fonte": fonte, "data": data, "imagem": img, "link": "https://x"}


def test_junta_a_mesma_noticia_de_veiculos_diferentes():
    itens = [
        it("Incêndio atinge fábrica de suco em Bebedouro nesta sexta", "G1"),
        it("Fábrica de suco pega fogo em Bebedouro; incêndio é controlado", "EPTV", img="https://i"),
        it("Prefeitura de Bebedouro abre inscrições para curso", "Jornal"),
    ]
    out = nr.dedupe(itens)
    assert len(out) == 2
    fogo = next(i for i in out if "fogo" in i["titulo"] or "Incêndio" in i["titulo"])
    assert fogo["imagem"] == "https://i" and fogo["tambem"] == ["G1"]


def test_aprende_com_toques_e_reordena(tmp_path):
    ints = nr.Interests(tmp_path / "i.json")
    now = 1_800_000_000
    a = it("Lowell police arrest suspect downtown", "Sun", "2026-12-20T10:00:00+00:00")
    b = it("Lowell schools announce snow day schedule", "WCVB", "2026-12-20T10:00:00+00:00")
    first = nr.rank([a, b], ints, now=now)
    assert [x["titulo"] for x in first] == [a["titulo"], b["titulo"]]  # empate: ordem original
    for _ in range(3):
        ints.click("Snow emergency parking ban in Lowell", "WCVB", now=now)
    ranked = nr.rank([a, b], ints, now=now)
    assert ranked[0]["titulo"] == b["titulo"]
    again = nr.Interests(tmp_path / "i.json")  # guardado no disco
    assert again.clicks == 3 and again.score(b, now) > again.score(a, now)


def test_noticia_nova_ganha_de_velha():
    ints = nr.Interests.__new__(nr.Interests)
    ints.words, ints.sources, ints.clicks = {}, {}, 0
    from datetime import datetime, timezone
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp()
    velha = it("Antiga manchete sobre ponte", data="2026-12-17T12:00:00+00:00")
    nova = it("Nova manchete sobre escola", data="2026-12-20T11:00:00+00:00")
    assert nr.rank([velha, nova], ints, now=now)[0] is not velha


def test_rota_de_toque(client):
    r = client.post("/api/news/toque", json={"titulo": "Lowell snow ban", "fonte": "WCVB"})
    assert r.json()["ok"] is True
