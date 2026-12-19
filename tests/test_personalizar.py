"""Painel personalizável: várias cidades no clima e notícias com foto."""

from sexta import news

BING = ('<rss xmlns:News="https://www.bing.com/news/search?q=x&amp;format=rss"><channel>'
        '<item><title>Notícia nova de Lowell</title>'
        '<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fd.com%2f9&amp;c=1</link>'
        '<pubDate>Thu, 17 Dec 2026 10:00:00 GMT</pubDate><News:Source>Jornal D</News:Source>'
        '<News:Image>http://www.bing.com/th?id=OVFT.abc&amp;pid=News</News:Image></item>'
        '<item><title>Notícia nova de Bebedouro - Jornal B</title><link>https://b.com/2</link>'
        '<pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate></item>'
        '<item><title>Foto falsa</title><link>https://e.com/1</link>'
        '<News:Image>javascript:alert(1)</News:Image></item>'
        '</channel></rss>')


def test_clima_padrao_sem_cidades(client):
    r = client.get("/api/weather/cidades").json()
    assert len(r["cidades"]) == 1 and r["cidades"][0]["city"] == "Lowell, MA"
    assert r["lista"][0]["padrao"]


def test_buscar_e_salvar_varias_cidades(client):
    res = client.get("/api/weather/buscar", params={"q": "Bebedouro"}).json()["resultados"]
    assert res == [{"nome": "Bebedouro, São Paulo", "pais": "Brasil", "lat": -20.949, "lon": -48.479, "tz": "America/Sao_Paulo"}]
    lowell = {"nome": "Lowell, MA", "lat": 42.6334, "lon": -71.3162, "tz": "America/New_York"}
    r = client.put("/api/weather/cidades", json={"cidades": [res[0], lowell, res[0]]})  # repetida sai
    assert [c["nome"] for c in r.json()["lista"]] == ["Bebedouro, São Paulo", "Lowell, MA"]
    todas = client.get("/api/weather/cidades").json()["cidades"]
    assert [c["city"] for c in todas] == ["Bebedouro, São Paulo", "Lowell, MA"]
    assert client.get("/api/weather").json()["city"] == "Bebedouro, São Paulo"  # a primeira é a principal


def test_cidades_entradas_ruins(client, upstream):
    assert client.get("/api/weather/buscar", params={"q": "a"}).status_code == 400
    assert client.put("/api/weather/cidades", json={"cidades": [{"nome": "x", "lat": 200, "lon": 0}]}).status_code == 422
    upstream.fail.add("geocoding-api.open-meteo.com")
    r = client.get("/api/weather/buscar", params={"q": "Lowell"})
    assert r.status_code == 502 and r.json()["detail"]


def test_uma_cidade_fora_do_ar_nao_derruba_as_outras(client, upstream):
    client.put("/api/weather/cidades", json={"cidades": [{"nome": "A", "lat": 1, "lon": 1}, {"nome": "B", "lat": 2, "lon": 2}]})
    upstream.fail.add("api.open-meteo.com")
    cs = client.get("/api/weather/cidades").json()["cidades"]
    assert len(cs) == 2 and all(c.get("erro") for c in cs)


def test_noticias_com_foto_do_bing(client, upstream):
    news._translated.clear()
    upstream.bing_rss = BING
    regs = client.get("/api/news").json()["regioes"]
    low = regs[0]["itens"]
    assert low[0]["link"] == "https://d.com/9" and low[0]["imagem"].startswith("https://www.bing.com/th?id=OVFT.abc")
    assert low[0]["site"] == "d.com"
    assert all(i["imagem"] is None or i["imagem"].startswith("https://") for r in regs for i in r["itens"])
    # mesma manchete nas duas fontes aparece uma vez só
    beb = [i["titulo"] for i in regs[1]["itens"]]
    assert len(beb) == len(set(beb))


def test_noticias_sem_bing_continuam(client, upstream):
    news._translated.clear()
    upstream.bing_rss = None
    regs = client.get("/api/news").json()["regioes"]
    assert regs[0]["itens"] and not any(r.get("erro") for r in regs)
    assert all(i["imagem"] is None for i in regs[0]["itens"])


def test_bing_so_entra_se_citar_a_cidade():
    assert news.about({"titulo": "Câmara de Bebedouro aprova orçamento"}, "Bebedouro, SP")
    assert news.about({"titulo": "Festival", "resumo": "em BEBEDOURO neste sábado"}, "Bebedouro, SP")
    assert not news.about({"titulo": "Palmeiras vence clássico"}, "Bebedouro, SP")
    assert news.about({"titulo": "Ribeirao Preto tem chuva"}, "Ribeirão Preto, SP")  # sem acento também
