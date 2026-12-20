import test from "node:test";
import assert from "node:assert/strict";
import { faceTarget, idleLine, ALERTS } from "../rosto.js";
import { agendaRows, dayLabel } from "../dia.js";

test("rosto: surpresa com aviso, fala mexe a boca, noite dá sono, frio treme", () => {
  const a = faceTarget({ alert: { ...ALERTS.carro, calmo: false } });
  assert.ok(a.eyeH > 30 && a.open > 0.4 && a.rgb === ALERTS.carro.rgb);
  const f1 = faceTarget({ state: "speaking", t: 0.1 }), f2 = faceTarget({ state: "speaking", t: 0.2 });
  assert.notEqual(f1.open, f2.open);
  assert.ok(faceTarget({ hour: 2 }).eyeH < 8);
  assert.ok(faceTarget({ wx: { kind: "sol", temp: 20 } }).smile > faceTarget({ wx: { kind: "chuva", temp: 20 } }).smile);
  assert.ok(faceTarget({ wx: { kind: "tempestade", temp: 10 } }).brow < 0);
  assert.ok(faceTarget({ wx: { kind: "neve", temp: -12 } }).shiver > 0.5);
  assert.match(idleLine({ kind: "neve", temp: -8.4 }, 8), /^Bom dia, Wender\. -8 °C e neve lá fora\. Agasalhe-se bem\.$/);
});

test("meu dia: hoje e amanhã, o que já passou fica marcado", () => {
  const now = new Date(2026, 11, 21, 12, 0);
  const ev = [
    { titulo: "Café", inicio: "2026-12-21T08:00-05:00", fim: "2026-12-21T08:30-05:00", dia_todo: false, agenda: "Wender" },
    { titulo: "Feriado", inicio: "2026-12-21", fim: "2026-12-22", dia_todo: true, agenda: "" },
    { titulo: "Dentista", inicio: "2026-12-22T09:00-05:00", fim: "2026-12-22T10:00-05:00", dia_todo: false, agenda: "Rafaela" },
    { titulo: "Longe", inicio: "2026-12-25T09:00-05:00", fim: "2026-12-25T10:00-05:00", dia_todo: false, agenda: "" },
  ];
  const rows = agendaRows(ev, now);
  assert.deepEqual(rows.map((r) => r.titulo), ["Café", "Feriado", "Dentista"]);
  assert.equal(rows[0].hora, "08:00");
  assert.equal(rows[1].hora, "dia todo");
  assert.equal(rows[2].dia, "amanhã");
  assert.equal(dayLabel("2026-12-25T09:00", now), "sex 25/12");
});
