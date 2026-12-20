import test from "node:test";
import assert from "node:assert/strict";
import { normalize, stepSize, moveTo, DEFAULT, SIZES } from "../layout.js";

test("layout salvo estragado volta ao padrão", () => {
  for (const bad of [null, "x", 5, { list: "x" }, { list: [{ id: "nada" }] }]) {
    assert.deepEqual(normalize(bad).list.map((x) => x.id), DEFAULT.list.map((x) => x.id));
  }
});

test("layout salvo: ordem fica, tamanho inválido volta, widget novo entra no fim", () => {
  const l = normalize({ list: [{ id: "cams", w: 12, h: 2 }, { id: "news", w: 7, h: 3 }, { id: "cams", w: 3, h: 1 }],
    opts: { news: { fotos: false } } });
  assert.deepEqual(l.list.map((x) => x.id), ["cams", "news", "tempo", "carro", "cripto", "sexta", "dia", "encomendas"]);
  assert.deepEqual([l.list[0].w, l.list[0].h], [12, 2]);
  assert.deepEqual([l.list[1].w, l.list[1].h], [5, 1]); // padrão das notícias
  assert.equal(l.opts.news.fotos, false);
  assert.equal(l.opts.news.qtd, 4); // opção nova vem do padrão
});

test("mais largo e mais estreito mantêm a altura e param nas pontas", () => {
  assert.deepEqual(stepSize(3, 1, -1), SIZES[0]);
  assert.deepEqual(stepSize(12, 2, 1), [12, 2]);
  assert.deepEqual(stepSize(4, 1, 1), [5, 1]);
  assert.deepEqual(stepSize(6, 1, 1), [8, 1]); // nunca fica mais estreito ao tocar +
  assert.deepEqual(stepSize(6, 2, -1), [5, 2]);
});

test("mover antes e depois de outro widget", () => {
  const ids = (l) => l.map((x) => x.id).join();
  const l = DEFAULT.list;
  assert.equal(ids(moveTo(l, "cams", "tempo")), "cams,tempo,carro,news,cripto,sexta,dia,encomendas");
  assert.equal(ids(moveTo(l, "tempo", "news", true)), "carro,news,tempo,cripto,cams,sexta,dia,encomendas");
  assert.equal(ids(moveTo(l, "tempo", "tempo")), ids(l));
  assert.equal(ids(moveTo(l, "tempo", "nada")), ids(l));
});
