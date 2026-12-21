import test from "node:test";
import assert from "node:assert/strict";
import { normalize, stepSize, moveTo, pack, fitRowHeight, rowHeights, DEFAULT, SIZES } from "../layout.js";

test("layout salvo estragado volta ao padrão", () => {
  for (const bad of [null, "x", 5, { list: "x" }, { list: [{ id: "nada" }] }]) {
    assert.deepEqual(normalize(bad).list.map((x) => x.id), DEFAULT.list.map((x) => x.id));
  }
});

test("layout salvo: ordem fica, tamanho inválido volta, widget novo entra no fim", () => {
  const l = normalize({ list: [{ id: "cams", w: 12, h: 2 }, { id: "news", w: 7, h: 3 }, { id: "cams", w: 3, h: 1 }],
    opts: { news: { fotos: false } } });
  assert.deepEqual(l.list.map((x) => x.id), ["cams", "news", "tempo", "sexta", "carro", "cripto", "dia", "encomendas"]);
  assert.deepEqual([l.list[0].w, l.list[0].h], [12, 2]);
  assert.deepEqual([l.list[1].w, l.list[1].h], [4, 1]); // padrão das notícias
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
  assert.equal(ids(moveTo(l, "cams", "tempo")), "cams,tempo,sexta,carro,news,cripto,dia,encomendas");
  assert.equal(ids(moveTo(l, "tempo", "news", true)), "sexta,carro,news,tempo,cripto,cams,dia,encomendas");
  assert.equal(ids(moveTo(l, "tempo", "tempo")), ids(l));
  assert.equal(ids(moveTo(l, "tempo", "nada")), ids(l));
});

test("layout antigo (v1): o tempo vai para o topo e a Sexta-feira entra no lugar do widget", () => {
  const v1 = { list: [{ id: "tempo", w: 4, h: 1 }, { id: "carro", w: 3, h: 1 }, { id: "news", w: 5, h: 1 }, { id: "cripto", w: 6, h: 1 },
    { id: "cams", w: 6, h: 1 }, { id: "sexta", w: 4, h: 1 }, { id: "dia", w: 5, h: 1 }, { id: "encomendas", w: 3, h: 1 }] };
  const l = normalize(v1);
  assert.equal(l.v, 2);
  assert.equal(l.list.map((x) => x.id + (x.oculto ? "-" : "")).join(), "tempo-,sexta,carro,news,cripto,cams,dia,encomendas");
  // já migrado: se a pessoa mostrar o tempo de novo, ele fica visível
  const again = normalize({ ...l, list: l.list.map((x) => (x.id === "tempo" ? { ...x, oculto: false } : x)) });
  assert.equal(again.list.find((x) => x.id === "tempo").oculto, false);
});

test("encaixe: cada linha fecha 12 colunas, sobra vira largura do último", () => {
  const { items, rows } = pack([{ id: "a", w: 3, h: 1 }, { id: "b", w: 5, h: 1 }, { id: "c", w: 6, h: 1 }, { id: "d", w: 4, h: 1 }], 12);
  assert.equal(rows, 2);
  const by = Object.fromEntries(items.map((p) => [p.id, p]));
  assert.deepEqual([by.a.col, by.a.w, by.b.col, by.b.w], [0, 3, 3, 9]); // c não cabia: b estica
  assert.deepEqual([by.c.row, by.c.col, by.c.w, by.d.col, by.d.w], [1, 0, 6, 6, 6]);
});

test("encaixe com widget alto (2 linhas) e com 2 colunas", () => {
  const { items, rows } = pack([{ id: "a", w: 4, h: 2 }, { id: "b", w: 8, h: 1 }, { id: "c", w: 3, h: 1 }], 12);
  assert.equal(rows, 2);
  assert.deepEqual(items.map((p) => [p.row, p.col, p.w]), [[0, 0, 4], [0, 4, 8], [1, 4, 8]]);
  const two = pack([{ id: "a", w: 1, h: 1 }, { id: "b", w: 2, h: 1 }], 2);
  assert.deepEqual(two.items.map((p) => p.w), [2, 2]);
});

test("altura das linhas divide a tela e respeita o mínimo", () => {
  assert.equal(fitRowHeight(900, 3, 14, 230), 290);
  assert.equal(fitRowHeight(600, 3, 14, 230), 230);
  assert.equal(fitRowHeight(900, 0, 14, 230), 230);
});

test("linhas com pouco conteúdo ficam mais baixas e tudo cabe", () => {
  const { items, rows } = pack([{ id: "sexta", w: 5, h: 1 }, { id: "carro", w: 3, h: 1 }, { id: "news", w: 4, h: 1 },
    { id: "cripto", w: 6, h: 1 }, { id: "cams", w: 6, h: 1 }, { id: "dia", w: 7, h: 1 }, { id: "encomendas", w: 5, h: 1 }], 12);
  const big = rowHeights(items, rows, 900, 14, 190);
  assert.ok(big[2] < big[0] && big[2] < big[1], "Meu dia/Encomendas mais baixos");
  assert.ok(big.reduce((a, b) => a + b, 0) + 28 <= 900);
  const small = rowHeights(items, rows, 578, 14, 170);
  assert.ok(small.every((h) => h >= 170));
});
