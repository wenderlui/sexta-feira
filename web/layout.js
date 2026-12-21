// Painel personalizável, como os widgets do celular: mover, aumentar/diminuir, esconder e
// opções de cada widget. Fica salvo neste aparelho (o iPad e o celular podem ter telas diferentes).
const KEY = "sexta.layout.v1";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export const NAMES = { tempo: "Tempo · Dólar", carro: "Carro", news: "Notícias", cripto: "Carteira cripto", cams: "Câmeras",
  sexta: "Sexta-feira", dia: "Meu dia", encomendas: "Encomendas" };
// tamanhos numa grade de 12 colunas e linhas de meia tela: − e + mudam a largura, ↕ a altura
export const WIDTHS = [3, 4, 5, 6, 8, 12];
export const SIZES = [1, 2].flatMap((h) => WIDTHS.map((w) => [w, h]));
export const VERSION = 2;
export const DEFAULT = {
  v: VERSION,
  list: [
    // o tempo agora fica no topo da tela; o widget continua disponível para quem quiser (olho no modo organizar)
    { id: "tempo", w: 4, h: 1, oculto: true }, { id: "sexta", w: 5, h: 1 }, { id: "carro", w: 3, h: 1 }, { id: "news", w: 4, h: 1 },
    { id: "cripto", w: 6, h: 1 }, { id: "cams", w: 6, h: 1 },
    { id: "dia", w: 7, h: 1 }, { id: "encomendas", w: 5, h: 1 },
  ],
  opts: {
    cripto: { patrimonio: "normal", alocacao: "normal", grafico: "pequeno", moedas: "normal", defi: "normal", trade: "normal",
      fonte: "sexta", tv_symbol: "BINANCE:POLUSDT", tv_interval: "60" },
    news: { fotos: true, qtd: 4, ocultas: [] },
    tempo: { dolar: true, foco: 0 },
    sexta: { estilo: "mascote" },
  },
};
export const TV_SYMBOLS = [
  ["BINANCE:POLUSDT", "POL"], ["BINANCE:ETHUSDT", "ETH"], ["BINANCE:BTCUSDT", "BTC"], ["BINANCE:UNIUSDT", "UNI"],
  ["BINANCE:DOTUSDT", "DOT"], ["BINANCE:LINKUSDT", "LINK"], ["FX_IDC:USDBRL", "Dólar/Real"],
];
const LEVELS = [["grande", "Grande"], ["normal", "Normal"], ["pequeno", "Pequeno"], ["oculto", "Esconder"]];
const SECTIONS = [["patrimonio", "Patrimônio"], ["alocacao", "Barra de divisão"], ["grafico", "Gráfico"],
  ["moedas", "Moedas"], ["defi", "Aave e pools"], ["trade", "Trade"]];

function clone(x) { return JSON.parse(JSON.stringify(x)); }

/** Junta o que foi salvo com o padrão: widget novo aparece, desconhecido some, tamanho inválido volta ao padrão. */
export function normalize(saved) {
  const out = clone(DEFAULT);
  if (!saved || typeof saved !== "object") return out;
  const valid = new Set(SIZES.map(([w, h]) => `${w}x${h}`));
  const seen = new Set(), list = [];
  for (const it of Array.isArray(saved.list) ? saved.list : []) {
    const def = DEFAULT.list.find((d) => d.id === it?.id);
    if (!def || seen.has(it.id)) continue;
    seen.add(it.id);
    const ok = valid.has(`${it.w}x${it.h}`);
    list.push({ id: it.id, w: ok ? it.w : def.w, h: ok ? it.h : def.h, oculto: !!it.oculto });
  }
  for (const d of DEFAULT.list) if (!seen.has(d.id)) list.push({ ...d });
  // v1 → v2: o tempo foi para o topo. Esconde o widget e põe a Sexta-feira no lugar dele.
  if (!(saved.v >= 2)) {
    const t = list.findIndex((x) => x.id === "tempo"), sx = list.findIndex((x) => x.id === "sexta");
    if (t >= 0) {
      const wasVisible = !list[t].oculto;
      list[t].oculto = true;
      if (wasVisible && sx > t) { const [it] = list.splice(sx, 1); it.oculto = false; it.w = Math.max(it.w, list[t].w); list.splice(t + 1, 0, it); }
    }
  }
  out.list = list;
  for (const k of Object.keys(out.opts)) {
    const o = saved.opts?.[k];
    if (o && typeof o === "object") out.opts[k] = { ...out.opts[k], ...o };
  }
  return out;
}

/** Mais largo (dir = +1) ou mais estreito (-1), na mesma altura. */
export function stepSize(w, h, dir) {
  const i = WIDTHS.indexOf(w);
  return [WIDTHS[Math.max(0, Math.min(WIDTHS.length - 1, (i < 0 ? 1 : i) + dir))], h === 2 ? 2 : 1];
}

/** Move o widget `id` para antes (ou depois) de `target`. */
export function moveTo(list, id, target, after = false) {
  if (id === target) return list;
  const item = list.find((x) => x.id === id);
  const rest = list.filter((x) => x.id !== id);
  const i = rest.findIndex((x) => x.id === target);
  if (!item || i < 0) return list;
  rest.splice(after ? i + 1 : i, 0, item);
  return rest;
}

/**
 * Encaixa os widgets numa grade de `cols` colunas, na ordem, como peças: cada um vai para o próximo
 * lugar livre onde cabe (sem voltar para trás) e depois estica para a direita enquanto houver espaço vazio ao lado — assim
 * nenhuma linha fica com buraco, seja qual for o monitor. Devolve a posição de cada um e o total de linhas.
 */
export function pack(items, cols = 12) {
  const grid = []; // grid[linha][coluna] = true se ocupado
  const busy = (r, c) => !!grid[r]?.[c];
  const take = (r, c) => { (grid[r] ||= [])[c] = true; };
  const out = [];
  let cr = 0, cc = 0; // cursor: segue em frente, nunca volta para trás (a ordem escolhida é mantida)
  for (const it of items) {
    const w = Math.max(1, Math.min(cols, it.w)), h = Math.max(1, it.h || 1);
    let r = cr, c = 0;
    for (;; r++) {
      c = -1;
      for (let x = r === cr ? cc : 0; x + w <= cols; x++) {
        let ok = true;
        for (let y = r; y < r + h && ok; y++) for (let k = x; k < x + w; k++) if (busy(y, k)) { ok = false; break; }
        if (ok) { c = x; break; }
      }
      if (c >= 0) break;
    }
    for (let y = r; y < r + h; y++) for (let k = c; k < c + w; k++) take(y, k);
    cr = r; cc = c + w;
    out.push({ id: it.id, row: r, col: c, w, h });
  }
  // estica para a direita onde ficou vazio (o último da linha ocupa o resto)
  for (const p of [...out].sort((a, b) => b.col - a.col)) {
    for (;;) {
      const k = p.col + p.w;
      if (k >= cols) break;
      let free = true;
      for (let y = p.row; y < p.row + p.h; y++) if (busy(y, k)) { free = false; break; }
      if (!free) break;
      for (let y = p.row; y < p.row + p.h; y++) take(y, k);
      p.w++;
    }
  }
  const rows = out.reduce((m, p) => Math.max(m, p.row + p.h), 0);
  return { items: out, rows };
}

/** Altura de cada linha para tudo caber na tela sem rolar; abaixo de `min` passa a rolar. */
export function fitRowHeight(avail, rows, gap, min = 220) {
  if (!rows) return min;
  return Math.max(min, Math.floor((avail - gap * (rows - 1)) / rows));
}

// quanto cada widget precisa de altura (px) para mostrar tudo: a linha pega o maior da linha
export const NEED = { carro: 330, cripto: 340, news: 290, cams: 260, sexta: 240, tempo: 220, dia: 240, encomendas: 200 };
/**
 * Altura de cada linha, proporcional ao que os widgets dela precisam: Meu dia e Encomendas
 * (pouco conteúdo) ficam mais baixos e Carro/Carteira mais altos. Tudo cabe em `avail`;
 * nenhuma linha fica abaixo de `min` (aí a página rola).
 */
export function rowHeights(items, rows, avail, gap, min = 170) {
  const need = Array.from({ length: rows }, () => 0);
  for (const p of items) {
    const n = (NEED[p.id] || 260) / p.h;
    for (let r = p.row; r < p.row + p.h; r++) need[r] = Math.max(need[r], n);
  }
  const free = avail - gap * (rows - 1), total = need.reduce((a, b) => a + b, 0) || 1;
  let hs = need.map((n) => (n * free) / total);
  // quem ficou abaixo do mínimo sobe para o mínimo e o resto divide o que sobrou
  const low = hs.map((h) => h < min);
  if (low.some(Boolean) && !low.every(Boolean)) {
    const rest = free - min * low.filter(Boolean).length, tot2 = need.reduce((a, n, i) => a + (low[i] ? 0 : n), 0);
    hs = need.map((n, i) => (low[i] ? min : Math.max(min, (n * rest) / tot2)));
  }
  return hs.map((h) => Math.floor(Math.max(min, h)));
}

let state = normalize((() => { try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; } })());
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* modo privado */ } };
save(); // grava já a versão nova (migração de v1 roda uma vez só)
const changed = (what) => { save(); flip(apply); window.dispatchEvent(new CustomEvent("sexta:layout", { detail: what })); };
const calm = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
/** Anima a troca de lugar/tamanho como no celular: cada widget desliza da posição antiga para a nova. */
function flip(fn, skip) {
  const els = [...document.querySelectorAll("#page-widgets > [data-w]")];
  const before = new Map(els.map((el) => [el, el.getBoundingClientRect()]));
  fn();
  if (calm()) return;
  for (const el of els) {
    if (el === skip) continue;
    const a = before.get(el), b = el.getBoundingClientRect();
    const dx = a.left - b.left, dy = a.top - b.top;
    if (Math.abs(dx) < 1 && Math.abs(dy) < 1 && Math.abs(a.width - b.width) < 1 && Math.abs(a.height - b.height) < 1) continue;
    el.animate([{ transformOrigin: "top left", transform: `translate(${dx}px, ${dy}px) scale(${a.width / (b.width || 1)}, ${a.height / (b.height || 1)})` },
      { transformOrigin: "top left", transform: "none" }], { duration: 280, easing: "cubic-bezier(.2,.9,.25,1.1)" });
  }
}
export const opt = (id) => state.opts[id] || {};

// ---------------- Aplicar na tela ----------------
function cols() { return innerWidth < 700 ? 1 : innerWidth < 1000 ? 2 : 12; }
function apply() {
  const grid = $("page-widgets");
  if (!grid) return;
  const c = cols();
  grid.classList.add("custom");
  grid.style.setProperty("--cols", c);
  grid.dataset.cols = c;
  const editing = document.body.classList.contains("editando");
  // no modo organizar os escondidos aparecem apagados, então entram na conta
  const shown = state.list.filter((it) => editing || !it.oculto);
  const span = (it) => (c === 12 ? it.w : c === 2 ? (it.w >= 6 ? 2 : 1) : 1);
  const { items, rows } = pack(shown.map((it) => ({ id: it.id, w: span(it), h: c === 1 ? 1 : it.h })), c);
  const where = new Map(items.map((p) => [p.id, p]));
  // PC/iPad deitado: as linhas dividem a altura que sobra na tela, então tudo aparece sem rolar
  // (monitor alto = widgets mais altos; tela baixa = mais baixos, até um mínimo e aí rola).
  // Celular e telas estreitas: cada widget cresce com o que tem dentro.
  if (c === 12) {
    const top = grid.getBoundingClientRect().top;
    const gap = parseFloat(getComputedStyle(grid).rowGap) || 14;
    const avail = innerHeight - top - 14;
    const hs = rowHeights(items, rows, avail, gap, innerHeight < 800 ? 170 : 190);
    grid.style.gridTemplateRows = hs.map((h) => `${h}px`).join(" ");
    grid.style.setProperty("--row-h", `${hs[hs.length - 1] || 240}px`);
  } else { grid.style.gridTemplateRows = ""; grid.style.setProperty("--row-h", "minmax(240px, auto)"); }
  // numeração 01, 02… na ordem em que aparecem na tela (linha, depois coluna)
  [...items].sort((a, b) => a.row - b.row || a.col - b.col).forEach((p, i) => {
    const sp = grid.querySelector(`[data-w="${p.id}"] h2 > span`);
    if (sp) sp.dataset.n = `${String(i + 1).padStart(2, "0")} // `;
  });
  state.list.forEach((it, i) => {
    const el = grid.querySelector(`[data-w="${it.id}"]`);
    if (!el) return;
    const p = where.get(it.id);
    el.style.order = i;
    el.style.gridColumn = p ? `${p.col + 1} / span ${p.w}` : `span ${span(it)}`;
    el.style.gridRow = p ? `${p.row + 1} / span ${p.h}` : `span ${it.h}`;
    el.classList.toggle("w-oculto", !!it.oculto);
    el.dataset.size = `${it.w}x${it.h}`;
    el.dataset.fit = p ? `${p.w}` : "";
    const lab = el.querySelector(".we-size b");
    if (lab) lab.textContent = `${it.w}×${it.h}`;
    const eye = el.querySelector("[data-we=olho]");
    if (eye) { eye.setAttribute("aria-pressed", String(!it.oculto)); eye.textContent = it.oculto ? "🚫" : "👁"; }
  });
  const cr = grid.querySelector('[data-w="cripto"]');
  if (cr) for (const [k] of SECTIONS) cr.dataset[`s${k[0].toUpperCase()}${k.slice(1)}`] = state.opts.cripto[k] || "normal";
  grid.querySelector('[data-w="news"]')?.classList.toggle("so-texto", !state.opts.news.fotos);
  grid.querySelector('[data-w="tempo"]')?.classList.toggle("sem-dolar", !state.opts.tempo.dolar);
}
let resizeT;
const BROWSER = typeof window !== "undefined" && typeof document !== "undefined";
if (BROWSER) {
  window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(apply, 120); });
  window.addEventListener("sexta:page", () => setTimeout(apply, 30));
  // o topo muda de altura (alerta de clima, troca de linha no tablet): recalcula a altura das linhas
  const tb = document.querySelector(".topbar");
  if (tb && typeof ResizeObserver !== "undefined") new ResizeObserver(() => { clearTimeout(resizeT); resizeT = setTimeout(apply, 120); }).observe(tb);
}

// ---------------- Modo de edição ----------------
const vibrate = (ms) => { try { navigator.vibrate?.(ms); } catch { /* iPad não vibra */ } };

// ---------------- Abrir um widget em tela cheia ----------------
let fullEl = null;
export function expand(el) {
  const back = $("w-full-back");
  if (fullEl) {
    const was = fullEl; fullEl = null;
    const a = was.getBoundingClientRect();
    was.classList.remove("w-full");
    back.hidden = true; $("page-widgets").classList.remove("tem-full");
    const b = was.getBoundingClientRect();
    if (!calm()) was.animate([{ transformOrigin: "top left", transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width}, ${a.height / b.height})` },
      { transformOrigin: "top left", transform: "none" }], { duration: 260, easing: "cubic-bezier(.2,.9,.25,1)" });
    window.dispatchEvent(new Event("resize"));
    if (!el || el === was) return;
  }
  if (!el) return;
  const a = el.getBoundingClientRect();
  el.classList.add("w-full"); back.hidden = false; fullEl = el; $("page-widgets").classList.add("tem-full");
  const b = el.getBoundingClientRect();
  if (!calm()) el.animate([{ transformOrigin: "top left", transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width}, ${a.height / b.height})` },
    { transformOrigin: "top left", transform: "none" }], { duration: 320, easing: "cubic-bezier(.2,.9,.25,1)" });
  window.dispatchEvent(new Event("resize"));
}
function setupExpand(grid) {
  if (!$("w-full-back")) {
    const back = Object.assign(document.createElement("div"), { id: "w-full-back", className: "w-full-back", hidden: true });
    back.addEventListener("click", () => expand(null));
    grid.append(back); // dentro da grade: fica atrás do widget aberto, na mesma camada
  }
  for (const el of grid.querySelectorAll("[data-w]")) {
    const h2 = el.querySelector("h2");
    if (!h2 || h2.querySelector(".w-expbtn")) continue;
    const b = Object.assign(document.createElement("button"), { type: "button", className: "w-expbtn", textContent: "⤢", title: "Abrir em tela cheia" });
    b.setAttribute("aria-label", `Abrir ${NAMES[el.dataset.w]} em tela cheia`);
    b.addEventListener("click", (ev) => { ev.stopPropagation(); expand(fullEl === el ? null : el); });
    if (!h2.querySelector(".w-optbtn")) b.style.marginLeft = "auto";
    h2.append(b);
    // tocar duas vezes no título também abre/fecha
    let last = 0;
    h2.addEventListener("click", (ev) => {
      if (ev.target.closest("button") || document.body.classList.contains("editando")) return;
      if (Date.now() - last < 350) { expand(fullEl === el ? null : el); last = 0; } else last = Date.now();
    });
    // na tela cheia, puxar para baixo fecha
    let y0 = null;
    h2.addEventListener("pointerdown", (ev) => { if (fullEl === el) y0 = ev.clientY; });
    h2.addEventListener("pointerup", (ev) => { if (y0 != null && ev.clientY - y0 > 80) expand(null); y0 = null; });
  }
}

// ---------------- Deslizar o dedo para trocar de tela (Painel › Sexta › Casa) ----------------
const PAGES = ["widgets", "sexta", "casa"];
function goPage(dir) {
  const i = PAGES.indexOf(document.body.dataset.page || "widgets");
  const next = PAGES[Math.max(0, Math.min(PAGES.length - 1, i + dir))];
  if (next === PAGES[i]) return;
  document.querySelector(`.pager [data-page="${next}"]`)?.click();
  const main = document.querySelector(next === "widgets" ? "#page-widgets" : next === "casa" ? ".casa-page" : ".hud");
  if (main && !calm()) main.animate([{ transform: `translateX(${dir * 60}px)`, opacity: 0.2 }, { transform: "none", opacity: 1 }], { duration: 260, easing: "ease-out" });
}
function dots() {
  let d = $("page-dots");
  if (!d) {
    d = Object.assign(document.createElement("div"), { id: "page-dots", className: "page-dots" });
    d.setAttribute("aria-hidden", "true");
    d.innerHTML = PAGES.map((p) => `<i data-p="${p}"></i>`).join("");
    document.body.append(d);
  }
  for (const i of d.children) i.classList.toggle("on", i.dataset.p === (document.body.dataset.page || "widgets"));
}
function setupSwipe() {
  let s0 = null;
  document.addEventListener("pointerdown", (ev) => {
    if (ev.pointerType === "mouse" || document.body.classList.contains("editando") || fullEl) return;
    if (ev.target.closest("svg, iframe, .w-tv, input, select, textarea, .modal, dialog, .w-cities, .tk-grid, .w-edit, .chat-log, .inbox-list, .tcg-body, .w-news-cols")) return;
    s0 = { x: ev.clientX, y: ev.clientY, t: Date.now() };
  }, { passive: true });
  document.addEventListener("pointerup", (ev) => {
    if (!s0) return;
    const dx = ev.clientX - s0.x, dy = ev.clientY - s0.y, dt = Date.now() - s0.t;
    s0 = null;
    if (dt < 600 && Math.abs(dx) > 90 && Math.abs(dx) > Math.abs(dy) * 2) goPage(dx < 0 ? 1 : -1);
  }, { passive: true });
  window.addEventListener("sexta:page", dots);
  dots();
}

function toolbar(id) {
  const bar = document.createElement("div");
  bar.className = "w-edit";
  bar.innerHTML = `<button type="button" class="we-drag" data-we="arrastar" aria-label="Arrastar ${esc(NAMES[id])}" title="Arraste para mudar de lugar">⠿</button>
    <button type="button" data-we="antes" aria-label="Mover para trás">◀</button>
    <button type="button" data-we="depois" aria-label="Mover para frente">▶</button>
    <span class="we-size"><button type="button" data-we="menor" aria-label="Mais estreito">−</button><b></b><button type="button" data-we="maior" aria-label="Mais largo">+</button></span>
    <button type="button" data-we="alto" aria-label="Mais alto ou mais baixo" title="Altura: meia tela ou tela inteira">↕</button>
    <button type="button" data-we="olho" aria-label="Mostrar ou esconder">👁</button>
    ${["cripto", "news", "tempo"].includes(id) ? '<button type="button" data-we="opcoes" aria-label="Opções do widget">⚙</button>' : ""}`;
  return bar;
}
function setup() {
  const grid = $("page-widgets");
  for (const el of grid.querySelectorAll("[data-w]")) {
    if (!el.querySelector(".w-edit")) el.prepend(toolbar(el.dataset.w));
    // atalho: o ⚙ de opções também fica no canto do widget, fora do modo de edição
    const h2 = el.querySelector("h2");
    if (h2 && ["cripto", "news", "tempo", "sexta"].includes(el.dataset.w) && !h2.querySelector(".w-optbtn")) {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "w-optbtn", textContent: "⋯", title: "Opções" });
      b.setAttribute("aria-label", `Opções de ${NAMES[el.dataset.w]}`);
      b.addEventListener("click", (ev) => { ev.stopPropagation(); openOptions(el.dataset.w); });
      h2.append(b);
    }
  }
  grid.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-we]");
    if (!b) return;
    const id = b.closest("[data-w]").dataset.w;
    const it = state.list.find((x) => x.id === id);
    const i = state.list.indexOf(it);
    const act = b.dataset.we;
    if (act === "antes" && i > 0) state.list = moveTo(state.list, id, state.list[i - 1].id);
    else if (act === "depois" && i < state.list.length - 1) state.list = moveTo(state.list, id, state.list[i + 1].id, true);
    else if (act === "menor" || act === "maior") [it.w, it.h] = stepSize(it.w, it.h, act === "maior" ? 1 : -1);
    else if (act === "alto") it.h = it.h === 2 ? 1 : 2;
    else if (act === "olho") it.oculto = !it.oculto;
    else if (act === "opcoes") return openOptions(id);
    else return;
    changed("layout");
  });
  // arrastar: segura o ⠿ (ou o widget inteiro, no modo organizar) e solta em cima de outro
  grid.addEventListener("pointerdown", (ev) => {
    if (!document.body.classList.contains("editando")) return;
    const el = ev.target.closest("[data-w]");
    if (!el || (ev.target.closest(".w-edit button") && !ev.target.closest(".we-drag"))) return;
    ev.preventDefault();
    const h = ev.target.closest(".we-drag") || el;
    h.setPointerCapture?.(ev.pointerId);
    const r0 = el.getBoundingClientRect();
    const grab = { x: ev.clientX - r0.left, y: ev.clientY - r0.top };
    let moved = false;
    const follow = (e) => {
      el.style.transform = "none";
      const base = el.getBoundingClientRect();
      el.style.transform = `translate(${e.clientX - grab.x - base.left}px, ${e.clientY - grab.y - base.top}px) scale(1.04)`;
    };
    // perto da borda de cima ou de baixo, a grade rola sozinha (no toque não há outro jeito de chegar lá)
    let last = null;
    const roll = setInterval(() => {
      if (!moved || !last) return;
      const g = grid.getBoundingClientRect(), edge = 50;
      const dy = last.clientY > g.bottom - edge ? 12 : last.clientY < g.top + edge ? -12 : 0;
      const y = grid.scrollTop;
      if (dy) grid.scrollTop += dy;
      if (grid.scrollTop !== y) move(last);
    }, 16);
    const move = (e) => {
      last = e;
      if (!moved && Math.hypot(e.clientX - ev.clientX, e.clientY - ev.clientY) < 6) return;
      if (!moved) { moved = true; el.classList.add("arrastando"); vibrate(8); }
      el.style.pointerEvents = "none";
      const over = document.elementFromPoint(e.clientX, e.clientY)?.closest("#page-widgets > [data-w]");
      el.style.pointerEvents = "";
      for (const x of grid.querySelectorAll(".alvo")) x.classList.remove("alvo");
      if (over && over !== el) {
        over.classList.add("alvo");
        const r = over.getBoundingClientRect();
        const after = e.clientX > r.left + r.width / 2;
        const next = moveTo(state.list, el.dataset.w, over.dataset.w, after);
        if (next.map((x) => x.id).join() !== state.list.map((x) => x.id).join()) { state.list = next; flip(apply, el); }
      }
      follow(e);
    };
    const up = () => {
      clearInterval(roll);
      h.removeEventListener("pointermove", move); h.removeEventListener("pointerup", up); h.removeEventListener("pointercancel", up);
      for (const x of grid.querySelectorAll(".alvo")) x.classList.remove("alvo");
      if (!moved) return;
      // solta: volta suave para o lugar novo
      const from = el.style.transform;
      el.style.transform = ""; el.classList.remove("arrastando");
      if (!calm()) el.animate([{ transform: from }, { transform: "none" }], { duration: 220, easing: "cubic-bezier(.2,.9,.25,1.1)" });
      changed("layout");
    };
    h.addEventListener("pointermove", move); h.addEventListener("pointerup", up); h.addEventListener("pointercancel", up);
  });
  // segurar meio segundo em qualquer widget entra no modo organizar (como na tela do celular)
  let press = null;
  grid.addEventListener("pointerdown", (ev) => {
    if (document.body.classList.contains("editando") || fullEl || ev.button > 0) return;
    if (ev.target.closest("button, a, input, select, svg, iframe, .w-tv, .w-cam")) return;
    const el = ev.target.closest("[data-w]");
    if (!el) return;
    const x0 = ev.clientX, y0 = ev.clientY;
    el.classList.add("apertando");
    press = { el, x0, y0, t: setTimeout(() => { el.classList.remove("apertando"); vibrate(15); editMode(true); press = null; }, 550) };
  });
  const cancelPress = (ev) => {
    if (!press) return;
    if (ev.type === "pointermove" && Math.hypot(ev.clientX - press.x0, ev.clientY - press.y0) < 8) return;
    clearTimeout(press.t); press.el.classList.remove("apertando"); press = null;
  };
  for (const t of ["pointerup", "pointercancel", "pointermove", "scroll"]) grid.addEventListener(t, cancelPress, { passive: true });
  // no modo organizar, tocar num espaço vazio termina (como no iPhone)
  grid.addEventListener("click", (ev) => { if (document.body.classList.contains("editando") && ev.target === grid) editMode(false); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { if (document.querySelector(".w-full")) expand(null); else if (document.body.classList.contains("editando")) editMode(false); } });
  setupExpand(grid);
  setupSwipe(grid);
  $("btn-edit")?.addEventListener("click", () => editMode(!document.body.classList.contains("editando")));
  $("btn-organizar")?.addEventListener("click", () => { $("settings-close")?.click(); editMode(true); });
  $("edit-done")?.addEventListener("click", () => editMode(false));
  $("edit-reset")?.addEventListener("click", () => {
    if (!confirmReset()) return;
    state = normalize(null); changed("all");
  });
  apply();
}
let resetArmed = 0;
function confirmReset() {
  const b = $("edit-reset");
  if (Date.now() - resetArmed < 4000) { resetArmed = 0; b.textContent = "RESTAURAR PADRÃO"; return true; }
  resetArmed = Date.now(); b.textContent = "TOQUE DE NOVO";
  setTimeout(() => { if (resetArmed) { resetArmed = 0; b.textContent = "RESTAURAR PADRÃO"; } }, 4000);
  return false;
}
export function editMode(on) {
  if (on && fullEl) expand(null); // em tela cheia, a barra de organizar esconderia o botão de fechar
  if (on && document.body.dataset.page !== "widgets") document.querySelector('.pager [data-page="widgets"]')?.click();
  document.body.classList.toggle("editando", on);
  $("edit-bar").hidden = !on;
  $("btn-edit")?.setAttribute("aria-pressed", String(on));
  apply();
}

// ---------------- Opções de cada widget ----------------
function seg(name, value, choices) {
  return `<div class="seg" role="radiogroup">${choices.map(([v, t]) =>
    `<label><input type="radio" name="${esc(name)}" value="${esc(v)}" ${String(value) === String(v) ? "checked" : ""}><span>${esc(t)}</span></label>`).join("")}</div>`;
}
function optionsHtml(id) {
  const o = state.opts[id];
  if (id === "cripto") {
    return `<p class="muted">Dê foco ao que importa: Grande aumenta, Pequeno diminui, Esconder tira do widget.</p>
      <div class="opt-grid">${SECTIONS.map(([k, t]) => `<b>${esc(t)}</b>${seg(k, o[k], LEVELS)}`).join("")}</div>
      <h4>GRÁFICO</h4>
      ${seg("fonte", o.fonte, [["sexta", "Sexta (7 dias)"], ["tradingview", "TradingView"]])}
      <div class="opt-tv" ${o.fonte === "tradingview" ? "" : "hidden"}>
        <label>Ativo <select name="tv_symbol">${TV_SYMBOLS.map(([v, t]) => `<option value="${v}" ${o.tv_symbol === v ? "selected" : ""}>${esc(t)}</option>`).join("")}
          ${TV_SYMBOLS.some(([v]) => v === o.tv_symbol) ? "" : `<option value="${esc(o.tv_symbol)}" selected>${esc(o.tv_symbol)}</option>`}</select></label>
        <label>Outro <input name="tv_custom" placeholder="ex.: COINBASE:ETHUSD" maxlength="40" spellcheck="false" autocapitalize="characters"></label>
        <label>Tempo de cada vela ${seg("tv_interval", o.tv_interval, [["15", "15 min"], ["60", "1 h"], ["240", "4 h"], ["D", "1 dia"]])}</label>
      </div>`;
  }
  if (id === "news") {
    const regs = window.sextaNewsRegions || [];
    return `${seg("fotos", o.fotos ? "1" : "0", [["1", "Com fotos"], ["0", "Só texto"]])}
      <label>Notícias por região ${seg("qtd", o.qtd, [["3", "3"], ["4", "4"], ["6", "6"]])}</label>
      ${regs.length ? `<h4>REGIÕES</h4>${regs.map((r) => `<label class="chk"><input type="checkbox" name="reg" value="${esc(r)}" ${o.ocultas.includes(r) ? "" : "checked"}> ${esc(r)}</label>`).join("")}` : ""}`;
  }
  if (id === "tempo") {
    return `<label class="chk"><input type="checkbox" name="dolar" ${o.dolar ? "checked" : ""}> Mostrar o dólar</label>
      <h4>CIDADES <small class="muted">(a primeira é a principal; vale para todos os aparelhos)</small></h4>
      <ol class="city-list" id="city-list"><li class="muted">Carregando…</li></ol>
      <div class="city-add"><input id="city-q" placeholder="Adicionar cidade: ex.: Bebedouro" maxlength="60" autocomplete="off">
        <button type="button" class="btn" id="city-find">BUSCAR</button></div>
      <ul class="city-res" id="city-res"></ul><p class="muted" id="city-msg"></p>`;
  }
  if (id === "sexta") {
    return `<p class="muted">Como a Sexta aparece neste aparelho.</p>
      ${seg("estilo", o.estilo, [["mascote", "Mascote (desenho)"], ["hud", "Rosto futurista"]])}
      <p class="muted">Toque no mascote para fazer carinho e na janela para ver o tempo.</p>`;
  }
  return "";
}
async function api(path, opts = {}) {
  const r = await fetch(path, { cache: "no-store", headers: { "Content-Type": "application/json" }, ...opts });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `erro ${r.status}`);
  return d;
}
let cities = [];
function renderCities() {
  const ol = $("city-list");
  if (!ol) return;
  ol.innerHTML = cities.map((c, i) => `<li><b>${esc(c.nome)}</b>${i === 0 ? ' <small class="tag">PRINCIPAL</small>' : ""}
    <span><button type="button" class="btn" data-c="up" data-i="${i}" ${i === 0 ? "disabled" : ""} aria-label="Subir">↑</button>
    <button type="button" class="btn" data-c="del" data-i="${i}" ${cities.length < 2 ? "disabled" : ""} aria-label="Tirar ${esc(c.nome)}">✕</button></span></li>`).join("");
}
async function saveCities(msg) {
  try {
    const r = await api("/api/weather/cidades", { method: "PUT", body: JSON.stringify({ cidades: cities.map(({ nome, lat, lon, tz }) => ({ nome, lat, lon, tz })) }) });
    cities = r.lista; renderCities(); $("city-msg").textContent = msg;
    window.dispatchEvent(new CustomEvent("sexta:layout", { detail: "cidades" }));
  } catch (e) { $("city-msg").textContent = e.message; }
}
async function wireTempo(box) {
  try { cities = (await api("/api/weather/cidades")).lista; } catch (e) { cities = []; $("city-msg").textContent = e.message; }
  renderCities();
  $("city-list").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-c]");
    if (!b) return;
    const i = Number(b.dataset.i);
    if (b.dataset.c === "up") [cities[i - 1], cities[i]] = [cities[i], cities[i - 1]];
    else cities.splice(i, 1);
    state.opts.tempo.foco = 0; save();
    saveCities("Salvo.");
  });
  const find = async () => {
    const q = $("city-q").value.trim();
    $("city-res").innerHTML = ""; $("city-msg").textContent = "Procurando…";
    try {
      const res = (await api(`/api/weather/buscar?q=${encodeURIComponent(q)}`)).resultados;
      $("city-msg").textContent = res.length ? "Toque na cidade certa:" : "Nenhuma cidade com esse nome.";
      $("city-res").innerHTML = res.map((c, i) => `<li><button type="button" class="btn" data-r="${i}">${esc(c.nome)} <small>${esc(c.pais)}</small></button></li>`).join("");
      $("city-res").onclick = (ev) => {
        const b = ev.target.closest("[data-r]");
        if (!b) return;
        const c = res[Number(b.dataset.r)];
        cities = cities.filter((x) => !x.padrao);
        if (!cities.some((x) => Math.abs(x.lat - c.lat) < 0.01 && Math.abs(x.lon - c.lon) < 0.01)) cities.push(c);
        if (!cities.some((x) => /lowell/i.test(x.nome)) && cities.length === 1) cities.unshift({ nome: "Lowell, MA", lat: 42.6334, lon: -71.3162, tz: "America/New_York" });
        $("city-res").innerHTML = ""; $("city-q").value = "";
        saveCities(`${c.nome} adicionada.`);
      };
    } catch (e) { $("city-msg").textContent = e.message; }
  };
  $("city-find").addEventListener("click", find);
  $("city-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); find(); } });
}
export function openOptions(id) {
  const dlg = $("w-opts");
  $("w-opts-title").textContent = NAMES[id].toUpperCase();
  const box = $("w-opts-body");
  box.innerHTML = optionsHtml(id);
  box.onchange = (ev) => {
    const t = ev.target, o = state.opts[id];
    if (id === "cripto") {
      if (t.name === "tv_custom") { const v = t.value.trim().toUpperCase(); if (/^[A-Z0-9_]+:[A-Z0-9._!]+$/.test(v)) o.tv_symbol = v; }
      else if (t.name in o) o[t.name] = t.value;
      box.querySelector(".opt-tv").hidden = o.fonte !== "tradingview";
    } else if (id === "news") {
      if (t.name === "fotos") o.fotos = t.value === "1";
      else if (t.name === "qtd") o.qtd = Number(t.value);
      else if (t.name === "reg") o.ocultas = [...box.querySelectorAll("input[name=reg]")].filter((x) => !x.checked).map((x) => x.value);
    } else if (id === "tempo" && t.name === "dolar") o.dolar = t.checked;
    else if (id === "sexta" && t.name === "estilo") o.estilo = t.value;
    else return;
    changed(id);
  };
  if (id === "tempo") wireTempo(box);
  if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
}
if (BROWSER) $("w-opts-close")?.addEventListener("click", () => $("w-opts").close());

/** Mostra outra cidade em destaque no widget do tempo (só neste aparelho). */
export function focusCity(i) { state.opts.tempo.foco = i; changed("tempo"); }

if (BROWSER) {
  window.sextaLayout = { opt, editMode, openOptions, focusCity, apply };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup); else setup();
}
