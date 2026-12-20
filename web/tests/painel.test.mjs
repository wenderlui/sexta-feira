import test from "node:test";
import assert from "node:assert/strict";
import { timeAgo, carSummary, brl } from "../painel-format.js";

test("timeAgo em português", () => {
  const now = new Date("2026-12-16T15:00:00");
  assert.equal(timeAgo("2026-12-16T14:59:30", now), "agora");
  assert.equal(timeAgo("2026-12-16T14:48:00", now), "há 12 min");
  assert.equal(timeAgo("2026-12-16T12:10:00", now), "há 2 h");
  assert.match(timeAgo("2026-12-16T06:05:00", now), /^hoje 06:05$/);
  assert.match(timeAgo("2026-12-15T22:30:00", now), /^ontem 22:30$/);
  assert.match(timeAgo("2026-12-01T10:00:00", now), /^01\/12 10:00$/);
  assert.equal(timeAgo(null, now), "");
  assert.equal(timeAgo("lixo", now), "");
});

test("avisos do carro", () => {
  assert.deepEqual(carSummary({ travado: true, combustivel: 60 }).alerts, []);
  const s = carSummary({ travado: false, portas_abertas: ["motorista"], porta_malas: true, combustivel: 10, alerta_pneu: true });
  assert.deepEqual(s.alerts, ["destravado", "porta aberta: motorista", "porta-malas aberto", "combustível na reserva", "pressão dos pneus"]);
});

test("reais sem centavos", () => {
  assert.match(brl(1234.56), /R\$\s?1\.235/);
  assert.equal(brl(NaN), "");
});

import { chartModel, nearestAt } from "../painel-format.js";

test("gráfico: variação em % desde o começo, num eixo só", () => {
  const series = [
    { symbol: "BTC", points: [[0, 100], [1, 110], [2, 105]] },
    { symbol: "ETH", points: [[0, 50], [1, 45], [2, 40]] },
    { symbol: "POL", points: [] },
  ];
  const m = chartModel(series, 300, 100);
  assert.equal(m.lines.length, 2);
  assert.equal(Math.round(m.lines[0].end.v), 5);
  assert.equal(Math.round(m.lines[1].end.v), -20);
  assert.ok(m.lines[0].d.startsWith("M8.0 "));
  assert.ok(m.zeroY > m.pad.t && m.zeroY < 100 - m.pad.b);
  assert.equal(chartModel([], 300, 100), null);
});

test("gráfico: rótulos do fim não se encostam", () => {
  const s = [{ symbol: "A", points: [[0, 1], [1, 1.001]] }, { symbol: "B", points: [[0, 1], [1, 1.0011]] }];
  const [a, b] = chartModel(s, 300, 100).lines;
  assert.ok(Math.abs(a.labelY - b.labelY) >= 13);
});

test("ponto mais próximo", () => {
  assert.deepEqual(nearestAt([[0, 1], [10, 2], [20, 3]], 12), [10, 2]);
  assert.equal(nearestAt([], 1), null);
});

import { weatherAlertLine, noteTitle } from "../painel-format.js";

test("linha do alerta de clima", () => {
  const now = new Date("2026-12-20T15:00:00");
  const a = weatherAlertLine({ rotulo: "Chuva", icone: "🌧️", inicio: "2026-12-20T15:30:00", fim: "2026-12-20T18:00:00" }, now);
  assert.deepEqual(a, { icon: "🌧️", title: "Chuva", period: "15:30–18:00", when: "em 30 min", now: false, official: false });
  const b = weatherAlertLine({ rotulo: "Neve", inicio: "2026-12-20T14:00:00", fim: "2026-12-20T16:20:00" }, now);
  assert.equal(b.period, "até 16:20");
  assert.equal(b.when, "para em 1 h 20 min");
  assert.equal(b.now, true);
  const c = weatherAlertLine({ rotulo: "Alerta de tempestade de neve", oficial: true, inicio: "2026-12-21T09:00:00", fim: null }, now);
  assert.equal(c.icon, "⚠️");
  assert.equal(c.period, "amanhã 09:00");
  assert.equal(c.when, "em 18 h");
});

test("título do aviso na tela", () => {
  assert.equal(noteTitle({ tipo: "clima" }), "ALERTA DE CLIMA");
  assert.equal(noteTitle({ tipo: "cripto", de: "Cripto" }), "ALERTA DE CRIPTO");
  assert.equal(noteTitle({ tipo: "nota", de: "Rafaela" }), "RECADO DE RAFAELA");
});
