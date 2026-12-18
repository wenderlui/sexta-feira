// Tela PAINEL em widgets (esboço do Wender): em cima Tempo+Dólar, Carro (gasto de ontem) e
// Notícias (Lowell e Bebedouro); embaixo Cripto 7 dias + carteira e as câmeras Sala e Quarto.
import { formatMoney, formatChange, formatTime, weekdayShort } from "./format.js";
import { timeAgo, carSummary, chartModel, nearestAt, brl } from "./painel-format.js";

const $ = (id) => document.getElementById(id);
const sexta = window.sexta;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
async function api(path, opts = {}) {
  const r = await fetch(path, { cache: "no-store", headers: { "Content-Type": "application/json" }, ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `erro ${r.status}`);
  return data;
}
const isNight = () => new Date().getHours() < 6;
const visible = () => document.visibilityState === "visible" && document.body.dataset.page === "widgets";
function every(fn, sec, nightFactor = 1) {
  const tick = () => { if (visible()) fn(); setTimeout(tick, sec * 1000 * (isNight() ? nightFactor : 1)); };
  setTimeout(tick, sec * 1000 * (isNight() ? nightFactor : 1));
}

// ---------------- Tempo + Dólar/Real ----------------
async function loadWeather() {
  try {
    const w = await api("/api/weather");
    $("w-city").textContent = w.city;
    $("w-icon").textContent = w.icon;
    $("w-temp").textContent = Math.round(w.temperature);
    $("w-desc").textContent = w.description;
    $("w-extra").textContent = `Sensação ${Math.round(w.feels_like)}° · Umidade ${w.humidity}% · Vento ${Math.round(w.wind_kmh)} km/h`;
    $("w-days").innerHTML = (w.days || []).map((d) => `<li><b>${esc(weekdayShort(d.date).replace(".", ""))}</b><span>${d.icon}</span>
      <span>${Math.round(d.max)}°/${Math.round(d.min)}°</span><small>${d.rain_chance ?? 0}%</small></li>`).join("");
  } catch (e) { $("w-desc").textContent = "Sem dados do tempo"; }
}
async function loadFx() {
  try {
    const d = await api("/api/usdbrl");
    $("w-usd").textContent = formatMoney(d.price);
    const ch = formatChange(d.change_24h);
    $("w-usd-chg").textContent = d.change_24h != null ? `${ch.text} hoje` : d.source;
    $("w-usd-chg").className = ch.cls;
  } catch { $("w-usd").textContent = "--"; }
  try {
    const u = await api("/api/usdtbrl");
    $("w-usdt").textContent = formatMoney(u.price);
    const ch = formatChange(u.change_24h);
    $("w-usdt-chg").textContent = u.change_24h != null ? `${ch.text} 24h` : u.source;
    $("w-usdt-chg").className = ch.cls;
  } catch { $("w-usdt").textContent = "--"; }
}

// ---------------- Carro: gasto de ontem ----------------
async function loadCar() {
  const box = $("w-car");
  try {
    const c = await api("/api/car");
    if (!c.configured) { box.innerHTML = `<p class="muted">${esc(c.detail || "Carro não ligado ao bot.")}</p>`; return; }
    const o = c.consumo?.ontem || {}, h = c.consumo?.hoje || {};
    const s = carSummary(c);
    $("w-car-meta").textContent = `${c.nome || ""} · ${timeAgo(c.atualizado) || ""}`;
    const semDados = !o.tem_base && !o.leituras;
    box.innerHTML = `
      <div class="w-car-label">GASTO DE ONTEM</div>
      ${semDados ? `<p class="muted">Ainda juntando dados: o painel começa a medir a partir de hoje (lê o carro a cada 15 min).</p>` : `
      <div class="w-car-big"><b class="num">${String(o.litros ?? 0).replace(".", ",")}</b><span>litros</span></div>
      <div class="w-car-row"><span>${String(o.galoes ?? 0).replace(".", ",")} gal</span><span><b>US$ ${formatMoney(o.custo_usd ?? 0)}</b></span>
        <span>${o.km ?? 0} km</span></div>
      ${o.km_por_litro ? `<div class="w-car-row muted"><span>${String(o.km_por_litro).replace(".", ",")} km/l</span><span>${o.mpg ?? "--"} mpg</span></div>` : ""}`}
      <div class="w-car-row muted"><span>Hoje: ${String(h.litros ?? 0).replace(".", ",")} L · ${h.km ?? 0} km</span>
        <span>${c.travado ? "🔒" : "🔓"} ${c.autonomia_km != null ? `${c.autonomia_km} km` : ""}</span></div>
      ${s.alerts.length ? `<p class="car-alert">⚠️ ${esc(s.alerts.join(" · "))}</p>` : ""}
      ${c.combustivel != null ? `<div class="w-car-fuel"><span>⛽ ${c.combustivel}%</span><div class="track"><div style="width:${c.combustivel}%" class="${c.combustivel < 25 ? "hot" : ""}"></div></div></div>` : ""}`;
  } catch (e) { box.innerHTML = `<p class="muted">Sem dados do carro: ${esc(e.message)}</p>`; }
}

// ---------------- Notícias ----------------
async function loadNews() {
  const box = $("w-news");
  try {
    const n = await api("/api/news");
    box.innerHTML = n.regioes.map((r) => `<div class="w-news-col"><h3>${esc(r.nome.toUpperCase())}</h3>
      <ol>${(r.itens || []).slice(0, 4).map((i) => `<li><a href="${esc(i.link)}" target="_blank" rel="noopener noreferrer">${esc(i.titulo)}</a>
        <small>${esc(i.fonte)}${i.data ? ` · ${esc(timeAgo(i.data))}` : ""}</small></li>`).join("") || '<li class="muted">Sem notícias agora.</li>'}</ol></div>`).join("");
    $("w-news-meta").textContent = n.fonte;
  } catch (e) { box.innerHTML = `<p class="muted">Sem notícias agora: ${esc(e.message)}</p>`; }
}

// ---------------- Cripto 7 dias ----------------
const COLORS = { BTC: "#338ced", ETH: "#e76624", POL: "#00a888", USDT: "#d28e05" }; // validados no fundo escuro
const LABEL = { USDT: "USDT/BRL" };
let chartData = null;
function drawChart() {
  const svg = $("w-chart");
  const w = svg.clientWidth || 400, h = svg.clientHeight || 160;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  const m = chartData && chartModel(chartData.series, w, h);
  if (!m) { svg.innerHTML = `<text x="8" y="20" class="muted">Gráfico indisponível agora</text>`; return; }
  const pct = (v) => `${v > 0 ? "+" : ""}${v.toFixed(1).replace(".", ",")}%`;
  svg.innerHTML = `
    <line class="zero" x1="${m.pad.l}" x2="${w - m.pad.r}" y1="${m.zeroY}" y2="${m.zeroY}"/>
    <text class="axis" x="${m.pad.l}" y="${h - 3}">7 dias atrás</text><text class="axis" x="${w - m.pad.r}" y="${h - 3}" text-anchor="end">agora</text>
    ${m.lines.map((l) => `<path d="${l.d}" stroke="${COLORS[l.symbol]}" class="ln"/>
      <circle cx="${l.end.x}" cy="${l.end.y}" r="4" fill="${COLORS[l.symbol]}" class="endpt"/>
      <text class="endlbl" x="${l.end.x + 7}" y="${l.labelY + 4}">${pct(l.end.v)}</text>`).join("")}
    <line class="cross" id="w-cross" y1="${m.pad.t}" y2="${h - m.pad.b}" x1="-10" x2="-10"/>`;
  $("w-legend").innerHTML = m.lines.map((l) => `<span><i style="background:${COLORS[l.symbol]}"></i>${LABEL[l.symbol] || l.symbol}
    <b>${l.vs === "brl" ? "R$ " : "US$ "}${formatMoney(l.last)}</b></span>`).join("");
  // Dica ao tocar/arrastar: valor de cada moeda naquele momento
  const tip = $("w-tip");
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = Math.max(m.pad.l, Math.min(w - m.pad.r, ev.clientX - r.left));
    const t = m.t0 + ((px - m.pad.l) / (w - m.pad.l - m.pad.r)) * (m.t1 - m.t0);
    $("w-cross").setAttribute("x1", px); $("w-cross").setAttribute("x2", px);
    const when = new Date(t).toLocaleString("pt-BR", { weekday: "short", hour: "2-digit", minute: "2-digit" });
    tip.innerHTML = `<b>${esc(when)}</b>` + m.lines.map((l) => {
      const p = nearestAt(l.points, t), q = nearestAt(l.pct, t);
      return `<span><i style="background:${COLORS[l.symbol]}"></i>${LABEL[l.symbol] || l.symbol} ${l.vs === "brl" ? "R$" : "US$"} ${formatMoney(p?.[1])} <em>${pct(q?.[1] ?? 0)}</em></span>`;
    }).join("");
    tip.hidden = false;
    tip.style.left = `${Math.min(px + 12, w - tip.offsetWidth - 4)}px`;
  };
  svg.onpointermove = move; svg.onpointerdown = move;
  svg.onpointerleave = () => { tip.hidden = true; $("w-cross")?.setAttribute("x1", -10); $("w-cross")?.setAttribute("x2", -10); };
}
async function loadChart() {
  try { chartData = await api("/api/chart"); $("w-chart-meta").textContent = `${chartData.source} · ${formatTime(chartData.updated_at)}`; }
  catch (e) { chartData = null; $("w-chart-meta").textContent = "sem dados"; }
  drawChart();
}
window.addEventListener("resize", () => { if (document.body.dataset.page === "widgets") drawChart(); });

// ---------------- Carteira e trade ----------------
async function loadWallet() {
  const body = $("w-wallet");
  try {
    const p = await api("/api/portfolio");
    if (!p.configured) {
      body.innerHTML = `<tr><td class="muted">Cadastre suas moedas em ⚙ AJUSTES › CARTEIRA.</td></tr>`;
      $("w-wallet-total").textContent = ""; return;
    }
    const order = [...p.itens].sort((a, b) => (a.tipo === b.tipo ? (b.valor_usd || 0) - (a.valor_usd || 0) : a.tipo === "carteira" ? -1 : 1));
    body.innerHTML = order.map((i) => {
      const ch = formatChange(i.lucro_pct);
      return `<tr><td><span class="tag ${i.tipo}">${i.tipo === "trade" ? "TRADE" : "HOLD"}</span> ${esc(i.symbol)}</td>
        <td class="num">${esc(String(i.qtd).replace(".", ","))}</td><td class="num">US$ ${formatMoney(i.valor_usd)}</td>
        <td class="${ch.cls}">${i.lucro_pct != null ? ch.text : ""}</td></tr>`;
    }).join("");
    const l = formatChange(p.total_usd && p.lucro_usd != null ? (p.lucro_usd / (p.total_usd - p.lucro_usd)) * 100 : null);
    $("w-wallet-total").innerHTML = `US$ ${formatMoney(p.total_usd)}${p.total_brl ? ` · ${brl(p.total_brl)}` : ""} <span class="${l.cls}">${p.lucro_usd ? l.text : ""}</span>`;
  } catch (e) { body.innerHTML = `<tr><td class="muted">${esc(e.message)}</td></tr>`; }
}

// ---------------- Câmeras Sala e Quarto ----------------
let camList = [], chosen = [];
const PREFER = [/sala|living|family|lounge/i, /quarto|bedroom|bed/i];
function pickCams() {
  const byId = (id) => camList.find((c) => c.id === id);
  let picked = chosen.map(byId).filter(Boolean);
  if (picked.length < 2) {
    for (const re of PREFER) { const c = camList.find((x) => re.test(x.name) && !picked.includes(x)); if (c && picked.length < 2) picked.push(c); }
    for (const c of camList) if (picked.length < 2 && !picked.includes(c)) picked.push(c);
  }
  return picked.slice(0, 2);
}
const camSrc = (c) => (c.live ? `/api/cameras/${encodeURIComponent(c.id)}/live` : `/api/cameras/${encodeURIComponent(c.id)}/image?t=${Date.now()}`);
const PT = { "living room": "Sala", bedroom: "Quarto", garage: "Garagem", "front door": "Entrada", kitchen: "Cozinha", backyard: "Quintal" };
const nomePt = (n) => PT[String(n).toLowerCase()] || n;
function renderCams(meta) {
  const grid = $("w-cams");
  const two = pickCams();
  if (!two.length) { grid.innerHTML = `<p class="muted">${esc(meta?.detail || "Sem câmeras. Conecte o bot em ⚙ AJUSTES › CONEXÕES.")}</p>`; return; }
  grid.innerHTML = two.map((c) => `<figure class="cam w-cam${c.online === false ? " off" : ""}" data-id="${esc(c.id)}">
    <img alt="Câmera ${esc(nomePt(c.name))}" src="${camSrc(c)}">
    <figcaption><i class="dot"></i>${esc(nomePt(c.name).toUpperCase())}</figcaption>
    <div class="badges">${c.live ? '<span class="badge live">AO VIVO</span>' : `<span class="badge">${esc(timeAgo(c.foto_em) || "foto")}</span>`}
      ${c.bateria && c.bateria !== "ok" ? '<span class="badge warn">🔋 fraca</span>' : ""}</div>
    ${c.live ? "" : '<button class="snap" type="button" aria-label="Foto nova">⟳</button>'}</figure>`).join("");
  for (const fig of grid.querySelectorAll("figure")) {
    const c = camList.find((x) => x.id === fig.dataset.id);
    fig.querySelector("img").addEventListener("error", (ev) => ev.target.replaceWith(Object.assign(document.createElement("div"), { className: "noimg", textContent: "sem imagem" })), { once: true });
    fig.addEventListener("click", async (ev) => {
      if (!ev.target.closest(".snap")) return;
      fig.classList.add("busy");
      try { await api(`/api/cameras/${encodeURIComponent(c.id)}/refresh`, { method: "POST" }); c.foto_em = new Date().toISOString(); renderCams(); }
      catch (e) { sexta.setStatus?.(`${c.name}: ${e.message}`); }
      finally { fig.classList.remove("busy"); }
    });
  }
  const armed = (meta?.sistemas || []).some((s) => s.armado);
  if (meta) { $("w-cams-meta").textContent = meta.sistemas?.length ? (armed ? "● ARMADAS" : "○ desarmadas") : ""; $("w-cams-meta").classList.toggle("armed", armed); }
}
async function loadCams() {
  let meta = null;
  try {
    const [d, wcfg] = await Promise.all([api("/api/cameras"), api("/api/widgets").catch(() => ({ cameras: [] }))]);
    meta = d; camList = d.cameras || []; chosen = wcfg.cameras || [];
  } catch (e) { meta = { detail: e.message }; camList = []; }
  renderCams(meta);
  fillCamSelects();
}
function refreshCamImages() {
  for (const fig of document.querySelectorAll("#w-cams figure")) {
    const c = camList.find((x) => x.id === fig.dataset.id);
    const img = fig.querySelector("img");
    if (c && img && !c.live) img.src = camSrc(c);
  }
}

// Ajustes › CARTEIRA: câmeras do painel e moedas
function fillCamSelects() {
  const two = pickCams();
  for (const [i, id] of [[0, "wcam-1"], [1, "wcam-2"]]) {
    const sel = $(id);
    if (!sel) continue;
    sel.innerHTML = camList.map((c) => `<option value="${esc(c.id)}">${esc(nomePt(c.name))}</option>`).join("");
    if (two[i]) sel.value = two[i].id;
  }
}
$("wcam-save")?.addEventListener("click", async () => {
  chosen = [$("wcam-1").value, $("wcam-2").value].filter(Boolean);
  try { await api("/api/widgets", { method: "PUT", body: JSON.stringify({ cameras: chosen }) }); $("wallet-saved").textContent = "Câmeras salvas."; renderCams(); }
  catch (e) { $("wallet-saved").textContent = e.message; }
});
function walletRow(i = {}) {
  const tr = document.createElement("tr");
  tr.innerHTML = `<td><input name="symbol" value="${esc(i.symbol || "")}" placeholder="BTC" maxlength="10" aria-label="Moeda"></td>
    <td><input name="qtd" type="number" step="any" min="0" value="${esc(i.qtd ?? "")}" aria-label="Quantidade"></td>
    <td><input name="preco_medio" type="number" step="any" min="0" value="${esc(i.preco_medio ?? "")}" aria-label="Preço médio em dólar"></td>
    <td><select name="tipo" aria-label="Tipo"><option value="carteira">Carteira</option><option value="trade">Trade</option></select></td>
    <td><input name="nota" value="${esc(i.nota || "")}" maxlength="60" aria-label="Nota"></td>
    <td><button type="button" class="btn" aria-label="Apagar linha">✕</button></td>`;
  tr.querySelector("select").value = i.tipo || "carteira";
  tr.querySelector("button").addEventListener("click", () => tr.remove());
  return tr;
}
async function loadWalletEditor() {
  try {
    const p = await api("/api/portfolio");
    $("wallet-rows").replaceChildren(...(p.itens.length ? p.itens : [{}]).map(walletRow));
  } catch (e) { $("wallet-saved").textContent = e.message; }
  if (!camList.length) loadCams();
}
$("wallet-add")?.addEventListener("click", () => $("wallet-rows").append(walletRow()));
$("wallet-save")?.addEventListener("click", async () => {
  const itens = [...$("wallet-rows").querySelectorAll("tr")].map((tr) => Object.fromEntries(
    [...tr.querySelectorAll("input, select")].map((x) => [x.name, x.value.trim()]))).filter((x) => x.symbol && x.qtd)
    .map((x) => ({ ...x, qtd: Number(x.qtd), preco_medio: x.preco_medio === "" ? null : Number(x.preco_medio) }));
  try { await api("/api/portfolio", { method: "PUT", body: JSON.stringify({ itens }) }); $("wallet-saved").textContent = "Salvo no PC."; loadWallet(); }
  catch (e) { $("wallet-saved").textContent = e.message; }
});
document.querySelector('[data-tab="tab-carteira"]')?.addEventListener("click", loadWalletEditor);

// ---------------- A Sexta-feira respondendo na tela de widgets ----------------
function syncAssist() {
  const st = document.body.dataset.state;
  const pop = $("assist-pop");
  const active = document.body.dataset.page !== "sexta" && st && st !== "idle";
  pop.hidden = !active;
  if (!active) return;
  $("assist-label").textContent = document.getElementById("core-label")?.textContent || st.toUpperCase();
  const last = [...document.querySelectorAll("#chat-log li")].at(-1);
  $("assist-text").textContent = last ? last.textContent.slice(0, 220) : "";
}
new MutationObserver(syncAssist).observe(document.body, { attributes: true, attributeFilter: ["data-state", "data-page"] });
new MutationObserver(syncAssist).observe($("chat-log"), { childList: true, subtree: true, characterData: true });

// ---------------- Inicialização ----------------
function loadAll() { loadWeather(); loadFx(); loadCar(); loadNews(); loadChart(); loadWallet(); loadCams(); }
window.addEventListener("sexta:page", (e) => { if (e.detail === "widgets") { loadAll(); } });
loadAll();
every(loadWeather, 1800, 2);
every(loadFx, 1800, 2);
every(loadCar, 300, 3);
every(loadNews, 1800, 4);
every(() => { loadChart(); loadWallet(); }, 1800, 2);
every(loadCams, 120, 5);
every(refreshCamImages, 60, 5);
document.addEventListener("visibilitychange", () => { if (visible()) loadAll(); });
