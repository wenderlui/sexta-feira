"""Contingência: cada serviço falha de cada jeito e o painel continua respondendo, sem erro 500."""

import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import FakeEars, FakeMouth, FakeUpstream
from sexta.app import create_app
from sexta.config import Settings
from sexta.fuel import FuelLog
from sexta.store import Store

ROTAS = ["weather", "crypto", "usdtbrl", "usdbrl", "cameras", "cameras/blink:42/image", "car", "car/fuel", "news",
         "chart", "portfolio", "tcg", "inbox", "alerts", "connections", "home/devices", "assistant/status", "config"]


def _erro(exc):
    def f(request):
        raise exc("falha simulada", request=request)
    return f


MODOS = {
    "503": lambda r: httpx.Response(503), "429": lambda r: httpx.Response(429, json={"error": "limite"}),
    "demora": _erro(httpx.ReadTimeout), "sem conexão": _erro(httpx.ConnectError),
    "html": lambda r: httpx.Response(200, text="<html>login</html>"), "{}": lambda r: httpx.Response(200, json={}),
    "[]": lambda r: httpx.Response(200, json=[]), "null": lambda r: httpx.Response(200, json=None),
    "vazio": lambda r: httpx.Response(200, content=b""),
}
SERVICOS = ["open-meteo", "coingecko", "binance", "awesomeapi", "news.google", "translate", "publicnode", "bot", "tudo"]


def _bot(request):
    return request.url.host == "127.0.0.1" and request.url.port == 8787


@pytest.fixture
def painel(store, alerts, inbox, fuel_log):
    """Painel ligado ao bot, com um interruptor de falha: painel.falha = função ou None."""
    store.set_connection("bot", {"url": "http://127.0.0.1:8787", "token": "ponte-secreta-123"})
    store.set_prefs({"carteira_enderecos": [{"endereco": "0x" + "a" * 40, "tipo": "evm"}]})
    up, box = FakeUpstream(), {"falha": None}

    def handler(request):
        r = box["falha"](request) if box["falha"] else None
        return r if r is not None else up.handler(request)

    app = create_app(_sem_cache(Settings()), client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), store=store,
                     transcriber=FakeEars(), speaker=FakeMouth(), alerts=alerts, inbox=inbox, fuel_log=fuel_log)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.box = box
        yield c


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("servico", SERVICOS)
def test_nenhuma_falha_vira_erro_500(painel, servico, modo):
    def falha(request):
        alvo = servico == "tudo" or (servico == "bot" and _bot(request)) or servico in request.url.host
        return MODOS[modo](request) if alvo else None
    painel.box["falha"] = falha
    for rota in ROTAS:
        r = painel.get(f"/api/{rota}")
        assert r.status_code != 500, rota
        assert r.status_code == 200 or r.json()["detail"], rota
    if servico in ("bot", "tudo"):
        r = painel.post("/api/car/travar")
        assert r.status_code == 502 and r.json()["detail"]  # nunca diz que o carro trancou sem confirmação


def test_resposta_vazia_nao_vira_dado(painel):
    painel.box["falha"] = lambda r: None if _bot(r) else httpx.Response(200, json={})
    for rota in ("weather", "crypto", "usdbrl", "chart"):
        assert painel.get(f"/api/{rota}").status_code == 502, rota


def test_dolar_sem_preco_usa_a_reserva(painel):
    painel.box["falha"] = lambda r: httpx.Response(200, json={"USDBRL": {"bid": None}}) if "awesomeapi" in r.url.host else None
    assert painel.get("/api/usdbrl").json()["price"] == 5.41


def _sem_cache(settings):
    settings.news_ttl = settings.chart_ttl = 0  # cada pedido busca de novo
    return settings


def test_noticias_boas_ficam_quando_a_regiao_falha(painel):
    antes = painel.get("/api/news").json()["regioes"][0]["itens"]
    assert antes
    painel.box["falha"] = lambda r: httpx.Response(503) if r.url.host == "news.google.com" and "Lowell" in r.url.params["q"] else None
    assert painel.get("/api/news").json()["regioes"][0]["itens"] == antes


@pytest.mark.parametrize("idade_h, pontos", [(1, 2), (48, 0)])
def test_grafico_guarda_a_linha_que_falhou_por_ate_um_dia(painel, idade_h, pontos):
    t = int((time.time() - idade_h * 3600) * 1000)
    painel.box["falha"] = lambda r: httpx.Response(200, json={"prices": [[t - 1, 1.0], [t, 2.0]]}) if "market_chart" in r.url.path else None
    assert len(painel.get("/api/chart").json()["series"][0]["points"]) == 2
    painel.box["falha"] = lambda r: httpx.Response(429) if "/bitcoin/market_chart" in r.url.path else None
    assert len(painel.get("/api/chart").json()["series"][0]["points"]) == pontos


def test_historico_do_carro_estragado(tmp_path):
    p = tmp_path / "carro.jsonl"
    bom = {"t": "2026-12-17T21:45:29Z", "fuel": 35.0, "km": None}
    p.write_text("\n".join(["5", "{}", '{"t": "ontem", "fuel": 1}', '{"t": null, "fuel": 1}', '{"t": "2026', json.dumps(bom)]), encoding="utf-8")
    log = FuelLog(p)
    assert log.rows == [bom]
    assert log.record({"atualizado": "agora", "combustivel": 10}) is False
    assert log.record({"atualizado": "2026-12-18T10:00:00Z", "combustivel": "cheio"}) is False


def test_carro_aparece_mesmo_sem_conseguir_gravar(tmp_path):
    (tmp_path / "carro.jsonl").mkdir()  # abrir para escrita falha, como num disco cheio
    assert FuelLog(tmp_path / "carro.jsonl").record({"atualizado": "2026-12-18T10:00:00Z", "combustivel": 30}) is True


@pytest.mark.parametrize("texto", ["[]", "null", '{"prefs": null, "connections": []}', "{cortado"])
def test_ajustes_estragados_nao_impedem_de_ligar(tmp_path, texto):
    p = tmp_path / "ajustes.json"
    p.write_text(texto, encoding="utf-8")
    s = Store(p)
    assert s.prefs == {} and s.connection("bot") == {}
    s.set_prefs({"a": 1})
    assert Store(p).prefs == {"a": 1}


def test_ajustes_presos_por_um_instante(tmp_path, monkeypatch):
    """No Windows, o OneDrive ou o antivírus abre o arquivo por um instante e a troca é recusada."""
    s = Store(tmp_path / "ajustes.json")
    original, vezes = Path.replace, []

    def preso(self, alvo):
        vezes.append(1)
        if len(vezes) < 3:
            raise PermissionError("arquivo em uso")
        return original(self, alvo)
    monkeypatch.setattr(Path, "replace", preso)
    s.set_prefs({"a": 1})
    assert Store(s.path).prefs == {"a": 1}
