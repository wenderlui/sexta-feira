import test from "node:test";
import assert from "node:assert/strict";
import { isChristmas, skyPhase, skyColors, mascotMood, sceneLayout } from "../mascote.js";
import { moonPhase, moonLight } from "../weather-anim.js";

test("mascote: Natal, fases do céu e cores", () => {
  assert.ok(isChristmas(new Date(2026, 11, 1)) && isChristmas(new Date(2027, 0, 6)));
  assert.ok(!isChristmas(new Date(2027, 0, 7)) && !isChristmas(new Date(2026, 10, 30)));
  assert.equal(skyPhase(7, true), "manha");
  assert.equal(skyPhase(12, true), "dia");
  assert.equal(skyPhase(16, true), "tarde");
  assert.equal(skyPhase(17, false), "noite");
  assert.notDeepEqual(skyColors("dia", "sol"), skyColors("dia", "chuva"));
  assert.deepEqual(skyColors("dia", "sol-nuvem"), skyColors("dia", "sol"));
});

test("mascote: dorme de madrugada, acorda no toque, pula no aviso, orelhas em pé ouvindo", () => {
  assert.equal(mascotMood({ hour: 2, now: 10 }).pose, "sleep");
  assert.equal(mascotMood({ hour: 2, now: 10, wakeUntil: 20 }).pose, "sit");
  const a = mascotMood({ hour: 2, alert: { icon: "🚗", calmo: false }, t: 0.25 });
  assert.equal(a.eyes, "wide"); assert.equal(a.bubble, "🚗!"); assert.ok(a.bounce > 0);
  assert.ok(mascotMood({ state: "listening" }).ear < 0);
  assert.equal(mascotMood({ petUntil: 5, now: 1 }).eyes, "happy");
  assert.ok(mascotMood({ wx: { kind: "tempestade", temp: 10 } }).smile < 0);
  assert.ok(mascotMood({ wx: { kind: "neve", temp: -12 } }).shiver > 0.5);
  assert.equal(mascotMood({ wx: { kind: "sol", wind: 40 } }).earWiggle, 1);
});

test("lua: fase de verdade", () => {
  // lua cheia em 24/12/2026 por volta de 01:28 UTC; lua nova em 9/12/2026
  assert.ok(moonLight(moonPhase(new Date(Date.UTC(2026, 11, 24, 1)))).lit > 0.97);
  assert.ok(moonLight(moonPhase(new Date(Date.UTC(2026, 11, 9, 0)))).lit < 0.05);
  assert.equal(moonLight(0.25).waxing, true);
});

test("cena se adapta ao formato do quadro", () => {
  const wide = sceneLayout(760, 220), normal = sceneLayout(600, 280), tall = sceneLayout(370, 300);
  for (const L of [wide, normal, tall]) {
    assert.ok(L.win.x1 < L.fox.x - 20 && L.fox.x < L.tree.x, "janela, raposa e árvore em ordem");
    assert.ok(L.fox.y <= L.H - L.oy, "raposa inteira à vista");
    assert.ok(L.win.y0 >= -L.oy, "topo da janela à vista");
  }
  assert.ok(wide.oy < 0 && tall.oy > 0);
});
