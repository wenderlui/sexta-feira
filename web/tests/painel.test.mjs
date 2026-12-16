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
