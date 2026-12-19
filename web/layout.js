// Painel personalizável, como os widgets do celular: mover, aumentar/diminuir, esconder e
// opções de cada widget. Fica salvo neste aparelho (o iPad e o celular podem ter telas diferentes).
const KEY = "sexta.layout.v1";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export const NAMES = { tempo: "Tempo · Dólar", carro: "Carro", news: "Notícias", cripto: "Carteira cripto", cams: "Câmeras" };
// tamanhos numa grade de 12 colunas e linhas de meia tela: − e + mudam a largura, ↕ a altura
export const WIDTHS = [3, 4, 5, 6, 8, 12];
export const SIZES = [1, 2].flatMap((h) => WIDTHS.map((w) => [w, h]));
export const DEFAULT = {
  list: [
    { id: "tempo", w: 4, h: 1 }, { id: "carro", w: 3, h: 1 }, { id: "news", w: 5, h: 1 },
    { id: "cripto", w: 6, h: 1 }, { id: "cams", w: 6, h: 1 },
  ],
  opts: {
    cripto: { patrimonio: "normal", alocacao: "normal", grafico: "pequeno", moedas: "normal", defi: "normal", trade: "normal",
      fonte: "sexta", tv_symbol: "BINANCE:POLUSDT", tv_interval: "60" },
    news: { fotos: true, qtd: 4, ocultas: [] },
    tempo: { dolar: true, foco: 0 },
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

let state = normalize((() => { try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; } })());
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* modo privado */ } };
const changed = (what) => { save(); apply(); window.dispatchEvent(new CustomEvent("sexta:layout", { detail: what })); };
export const opt = (id) => state.opts[id] || {};

// ---------------- Aplicar na tela ----------------
function cols() { return innerWidth < 700 ? 1 : innerWidth < 1000 ? 2 : 12; }
function apply() {
  const grid = $("page-widgets");
  if (!grid) return;
  const c = cols();
  grid.classList.add("custom");
  grid.style.setProperty("--cols", c);
  // altura da linha: meia tela no iPad deitado; no celular, um tamanho fixo
  const top = grid.getBoundingClientRect().top + scrollY;
  // iPad/PC: linhas de meia tela; celular: cada widget cresce com o que tem dentro
  const rowH = c === 12 ? `${Math.max(200, Math.floor((innerHeight - top - 14 - 14) / 2))}px` : "minmax(240px, auto)";
  grid.style.setProperty("--row-h", rowH);
  grid.dataset.cols = c;
  state.list.forEach((it, i) => {
    const el = grid.querySelector(`[data-w="${it.id}"]`);
    if (!el) return;
    const span = c === 12 ? it.w : c === 2 ? (it.w >= 6 ? 2 : 1) : 1;
    el.style.order = i;
    el.style.gridColumn = `span ${span}`;
    el.style.gridRow = `span ${it.h}`;
    el.classList.toggle("w-oculto", !!it.oculto);
    el.dataset.size = `${it.w}x${it.h}`;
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
}

// ---------------- Modo de edição ----------------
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
    if (h2 && ["cripto", "news", "tempo"].includes(el.dataset.w) && !h2.querySelector(".w-optbtn")) {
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
  // arrastar: segura o ⠿ e solta em cima de outro widget
  grid.addEventListener("pointerdown", (ev) => {
    const h = ev.target.closest(".we-drag");
    if (!h) return;
    ev.preventDefault();
    const el = h.closest("[data-w]");
    el.classList.add("arrastando");
    h.setPointerCapture(ev.pointerId);
    const move = (e) => {
      el.style.pointerEvents = "none";
      const over = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-w]");
      el.style.pointerEvents = "";
      for (const x of grid.querySelectorAll(".alvo")) x.classList.remove("alvo");
      if (over && over !== el) {
        over.classList.add("alvo");
        const r = over.getBoundingClientRect();
        const after = e.clientX > r.left + r.width / 2;
        const next = moveTo(state.list, el.dataset.w, over.dataset.w, after);
        if (next.map((x) => x.id).join() !== state.list.map((x) => x.id).join()) { state.list = next; apply(); }
      }
    };
    const up = () => {
      el.classList.remove("arrastando");
      for (const x of grid.querySelectorAll(".alvo")) x.classList.remove("alvo");
      h.removeEventListener("pointermove", move); h.removeEventListener("pointerup", up); h.removeEventListener("pointercancel", up);
      changed("layout");
    };
    h.addEventListener("pointermove", move); h.addEventListener("pointerup", up); h.addEventListener("pointercancel", up);
  });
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
