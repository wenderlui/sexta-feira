// Tela PAINEL em widgets (esboço do Wender): em cima Tempo+Dólar, Carro (gasto de ontem) e
// Notícias (Lowell e Bebedouro); embaixo Cripto 7 dias + carteira e as câmeras Sala e Quarto.
import { formatMoney, formatChange, formatTime, weekdayShort } from "./format.js";
import { timeAgo, carSummary, chartModel, nearestAt, brl, weatherAlertLine } from "./painel-format.js";
import { weatherSvg, weatherKind } from "./weather-anim.js";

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
const L = () => window.sextaLayout || { opt: () => ({}) };
let weatherList = [];
function renderWeather() {
  const ok = weatherList.filter((w) => !w.erro);
  if (!ok.length) { $("w-desc").textContent = weatherList[0]?.erro ? "Sem dados do tempo" : "Carregando…"; $("w-cities").innerHTML = ""; return; }
  const foco = Math.min(Math.max(0, Number(L().opt("tempo").foco) || 0), weatherList.length - 1);
  const w = weatherList[foco]?.erro ? ok[0] : weatherList[foco];
  $("w-city").textContent = w.city;
  if (w.code == null) $("w-icon").textContent = w.icon || "❔"; // servidor antigo: fica o emoji
  else $("w-icon").innerHTML = weatherSvg(w.code, w.is_day !== false);
  // fundo do bloco acompanha o tempo: chuva, neve, sol ou estrelas caindo devagar
  const kind = weatherKind(w.code, w.is_day !== false);
  $("w-tempo").dataset.sky = kind;
  const n = /chuva|garoa|tempestade/.test(kind) ? 26 : kind === "neve" ? 22 : /lua/.test(kind) ? 14 : 0;
  $("w-sky").innerHTML = Array.from({ length: n }, () =>
    `<i style="left:${(Math.random() * 100).toFixed(1)}%;animation-delay:${(-Math.random() * 4).toFixed(2)}s;animation-duration:${(kind === "neve" ? 5 + Math.random() * 4 : /lua/.test(kind) ? 2 + Math.random() * 3 : 0.7 + Math.random() * 0.5).toFixed(2)}s;top:${/lua/.test(kind) ? (Math.random() * 90).toFixed(1) + "%" : "-10px"}"></i>`).join("");
  $("w-temp").textContent = Math.round(w.temperature);
  $("w-desc").textContent = w.description;
  $("w-extra").textContent = `Sensação ${Math.round(w.feels_like)}° · Umidade ${w.humidity}% · Vento ${Math.round(w.wind_kmh)} km/h`;
  $("w-days").innerHTML = (w.days || []).map((d) => `<li><b>${esc(weekdayShort(d.date).replace(".", ""))}</b><span>${d.icon}</span>
    <span>${Math.round(d.max)}°/${Math.round(d.min)}°</span><small>${d.rain_chance ?? 0}%</small></li>`).join("");
  // outras cidades: toque para trocar a do destaque
  $("w-cities").innerHTML = weatherList.length < 2 ? "" : weatherList.map((c, i) => i === weatherList.indexOf(w) ? "" :
    `<button type="button" class="w-city-chip" data-i="${i}" ${c.erro ? "disabled" : ""} title="Ver ${esc(c.city)}">
      <span>${c.erro ? "❔" : esc(c.icon)}</span><b>${c.erro ? "--" : Math.round(c.temperature) + "°"}</b><small>${esc(String(c.city).split(",")[0])}</small></button>`).join("");
}
$("w-cities")?.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-i]");
  if (b) window.sextaLayout?.focusCity(Number(b.dataset.i));
});
async function loadWeather() {
  try {
    weatherList = (await api("/api/weather/cidades")).cidades;
  } catch {
    try { weatherList = [await api("/api/weather")]; } catch (e) { weatherList = [{ erro: e.message }]; } // servidor antigo
  }
  renderWeather();
}
// Alertas de clima do bot (chuva, neve, vento forte…): faixa no bloco do tempo até o evento passar
let weatherAlerts = [];
function renderWeatherAlerts() {
  const box = $("w-alertas");
  if (!box) return;
  const now = new Date();
  const ativos = weatherAlerts.filter((a) => !a.fim || new Date(a.fim) > now).slice(0, 3);
  box.hidden = !ativos.length;
  box.innerHTML = ativos.map((a) => {
    const l = weatherAlertLine(a, now);
    return `<li class="${l.now ? "now" : ""}${l.official ? " official" : ""}" title="${esc(a.texto || "")}"><span aria-hidden="true">${esc(l.icon)}</span>
      <b>${esc(l.title)}</b><span class="w-al-per">${esc(l.period)}</span><em>${esc(l.when)}</em></li>`;
  }).join("");
}
async function loadWeatherAlerts() {
  try { weatherAlerts = (await api("/api/clima/alertas")).alertas || []; } catch { weatherAlerts = []; }
  renderWeatherAlerts();
}
window.addEventListener("sexta:clima", () => loadWeatherAlerts());

async function loadFx() {
  try {
    const d = await api("/api/usdbrl");
    $("w-usd").textContent = formatMoney(d.price);
    const ch = formatChange(d.change_24h);
    $("w-usd-chg").textContent = d.change_24h != null ? `${ch.text} hoje` : d.source;
    $("w-usd-chg").className = ch.cls;
  } catch { $("w-usd").textContent = "--"; }
}

// ---------------- Carro: gasto de ontem ----------------
// Comandos do carro: abrir e ligar pedem um segundo toque (em 4 s) para confirmar
$("w-car").addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-cmd]");
  if (!b || b.disabled) return;
  if (b.dataset.confirm && !b.classList.contains("armed")) {
    for (const x of $("w-car").querySelectorAll(".armed")) x.classList.remove("armed");
    const lab = b.querySelector("span");
    b.classList.add("armed"); b.dataset.label = lab.textContent; lab.textContent = "CONFIRMA?";
    setTimeout(() => { if (b.classList.contains("armed")) { b.classList.remove("armed"); lab.textContent = b.dataset.label; } }, 4000);
    return;
  }
  if (b.dataset.label) b.querySelector("span").textContent = b.dataset.label;
  b.classList.remove("armed");
  for (const x of $("w-car").querySelectorAll("[data-cmd]")) x.disabled = true;
  $("w-car-meta").textContent = "enviando ao carro…";
  try {
    const r = await api(`/api/car/${b.dataset.cmd}${b.dataset.c ? `?c=${b.dataset.c}` : ""}`, { method: "POST" });
    sexta.setStatus?.(r.mensagem || "Comando enviado ao carro.");
  } catch (e) { sexta.setStatus?.(`Carro: ${e.message}`); }
  finally { loadCar(); }
});
async function loadCar() {
  const box = $("w-car");
  try {
    const c = await api("/api/car");
    if (!c.configured) { box.innerHTML = `<p class="muted">${esc(c.detail || "Carro não ligado ao bot.")}</p>`; return; }
    const o = c.consumo?.ontem || {}, h = c.consumo?.hoje || {};
    const w7 = c.consumo?.media_7d || {}, prev = c.consumo?.previsao;
    const s = carSummary(c);
    $("w-car-meta").textContent = timeAgo(c.atualizado) || "";
    const semDados = !o.tem_base && !o.leituras;
    const n = (v, d = 1) => Number(v ?? 0).toLocaleString("pt-BR", { maximumFractionDigits: d });
    const usd2 = (v) => Number(v ?? 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    box.innerHTML = `
      ${semDados ? "" : `<div class="w-car-mini muted">Ontem: <b>${n(o.galoes, 2)} gal</b> · <b>US$ ${usd2(o.custo_usd)}</b>${o.km ? ` · ${o.km} km` : ""}</div>`}
      <div class="w-car-label">GASTO DE ONTEM${o.dia ? ` · ${esc(new Date(o.dia + "T12:00").toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }))}` : ""}</div>
      ${semDados ? `<p class="muted">Ainda juntando dados: o primeiro dia completo aparece amanhã.</p>` : `
      <div class="w-car-duo">
        <div><b class="num">${n(o.galoes, 2)}</b><span>galões</span></div>
        <div><b class="num"><small>US$</small> ${usd2(o.custo_usd)}</b><span>a US$ ${usd2(c.consumo?.preco_galao_usd)}/gal</span></div>
      </div>
      <div class="w-car-row muted"><span>Hoje: ${n(h.galoes, 2)} gal · US$ ${usd2(h.custo_usd)}</span>${o.km ? `<span>${o.km} km</span>` : ""}
        ${o.mpg ? `<span>${n(o.mpg)} mpg</span>` : ""}</div>`}
      ${w7.dias ? `<div class="w-car-avg muted" title="Média dos últimos ${w7.dias} dias com leitura">Média ${w7.dias} dias: US$ ${usd2(w7.custo_dia_usd)}/dia · US$ ${usd2(w7.custo_semana_usd)}/semana</div>` : ""}
      ${prev?.texto ? `<p class="car-fuel-tip ${prev.quando === "hoje" || prev.quando === "amanhã" ? "warn" : ""}">⛽ ${esc(prev.texto)}</p>` : ""}
      <div class="w-car-state"><span class="lock ${c.travado ? "on" : "off"}">${c.travado ? "🔒 TRANCADO" : "🔓 DESTRANCADO"}</span>
        ${c.motor || c.ar?.ligado ? '<span class="eng">● LIGADO</span>' : ""}
        <span class="muted">${c.combustivel != null ? `⛽ ${c.combustivel}%` : ""}${c.autonomia_km != null ? ` · ${c.autonomia_km} km` : ""}</span></div>
      <div class="w-car-cmds" role="group" aria-label="Comandos do carro">
        <button type="button" data-cmd="travar"><i>🔒</i><span>TRANCAR</span></button>
        <button type="button" data-cmd="destravar" data-confirm="1"><i>🔓</i><span>ABRIR</span></button>
        <button type="button" data-cmd="ligar" data-c="26" data-confirm="1" title="Liga o carro com o ar em 26 °C"><i>🔥</i><span>AQUECER</span></button>
        <button type="button" data-cmd="ligar" data-c="18" data-confirm="1" title="Liga o carro com o ar em 18 °C"><i>❄️</i><span>ESFRIAR</span></button>
        <button type="button" data-cmd="desligar"><i>⏻</i><span>DESLIGAR</span></button>
      </div>
      ${s.alerts.length ? `<p class="car-alert">⚠️ ${esc(s.alerts.join(" · "))}</p>` : ""}`;
  } catch (e) { box.innerHTML = `<p class="muted">Sem dados do carro: ${esc(e.message)}</p>`; }
}

// ---------------- Notícias ----------------
let lastNews = null;
function renderNews() {
  const box = $("w-news"), n = lastNews;
  if (!n) return;
  const o = L().opt("news"), fotos = o.fotos !== false, qtd = Number(o.qtd) || 4, ocultas = o.ocultas || [];
  window.sextaNewsRegions = n.regioes.map((r) => r.nome);
  const regs = n.regioes.filter((r) => !ocultas.includes(r.nome));
  box.style.setProperty("--news-cols", Math.max(1, regs.length));
  const thumb = (i) => {
    if (!fotos) return "";
    if (i.imagem) return `<img class="nw-img" src="${esc(i.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer">`;
    return i.site ? `<span class="nw-img nw-logo"><img src="https://www.google.com/s2/favicons?domain=${encodeURIComponent(i.site)}&sz=64" alt="" loading="lazy" referrerpolicy="no-referrer"></span>` : "";
  };
  box.innerHTML = regs.map((r) => `<div class="w-news-col"><h3>${esc(r.nome.toUpperCase())}</h3>
    <ol>${(r.itens || []).slice(0, qtd).map((i) => `<li class="${fotos ? "com-foto" : ""}">${thumb(i)}<div><a href="${esc(i.link)}" target="_blank" rel="noopener noreferrer" data-tap="${esc(i.original || i.titulo)}" data-fonte="${esc(i.fonte)}">${esc(i.titulo)}</a>
      <small>${esc(i.fonte)}${i.tambem?.length ? ` <span class="nw-also" title="Também em: ${esc(i.tambem.join(", "))}">+${i.tambem.length}</span>` : ""}${i.data ? ` · ${esc(timeAgo(i.data))}` : ""}${i.traduzido ? ` · <span class="tr" title="${esc(i.original)}">traduzido do inglês</span>` : ""}</small></div></li>`).join("") || '<li class="muted">Sem notícias agora.</li>'}</ol></div>`).join("")
    || '<p class="muted">Todas as regiões estão escondidas. Toque em ⋯ para escolher.</p>';
  for (const img of box.querySelectorAll("img")) img.addEventListener("error", () => img.closest(".nw-img")?.remove(), { once: true });
  $("w-news-meta").textContent = n.fonte;
}
// cada notícia tocada ensina o gosto (palavras e veículo): as próximas vêm nessa ordem
document.addEventListener("click", (e) => {
  const a = e.target.closest?.("#w-news a[data-tap]");
  if (!a) return;
  const body = JSON.stringify({ titulo: a.dataset.tap, fonte: a.dataset.fonte || "" });
  try { if (!navigator.sendBeacon?.("/api/news/toque", new Blob([body], { type: "application/json" }))) throw 0; }
  catch { fetch("/api/news/toque", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {}); }
}, true);
async function loadNews() {
  try { lastNews = await api("/api/news"); renderNews(); }
  catch (e) { if (!lastNews) $("w-news").innerHTML = `<p class="muted">Sem notícias agora: ${esc(e.message)}</p>`; }
}

// ---------------- Cripto 7 dias ----------------
const COLORS = { BTC: "#338ced", ETH: "#e76624", POL: "#00a888", USDT: "#d28e05" }; // validados no fundo escuro
const LABEL = { USDT: "USDT/BRL" };
let chartData = null;
let tvKey = "";
function drawTradingView() {
  const o = L().opt("cripto"), box = $("w-tv");
  const theme = document.documentElement.dataset.theme === "claro" ? "light" : "dark";
  const key = `${o.tv_symbol}|${o.tv_interval}|${theme}`;
  $("w-chart-meta").textContent = `TradingView · ${o.tv_symbol}`;
  if (key === tvKey && box.childElementCount) return;
  tvKey = key;
  // widget oficial e grátis do TradingView: ele mesmo cria o quadro com o gráfico
  box.innerHTML = '<div class="tradingview-widget-container__widget" style="height:100%;width:100%"></div>';
  const sc = document.createElement("script");
  sc.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
  sc.async = true;
  sc.textContent = JSON.stringify({ autosize: true, symbol: o.tv_symbol, interval: o.tv_interval, timezone: "America/New_York",
    theme, style: "1", locale: "br", allow_symbol_change: true, hide_side_toolbar: true, save_image: false,
    backgroundColor: theme === "light" ? "rgba(255,255,255,0)" : "rgba(0,0,0,0)", support_host: "https://www.tradingview.com" });
  sc.onerror = () => { box.innerHTML = '<p class="muted">TradingView não carregou agora. Volte ao gráfico da Sexta em ⋯.</p>'; tvKey = ""; };
  box.append(sc);
}
function drawChart() {
  const tv = L().opt("cripto").fonte === "tradingview";
  $("w-tv").hidden = !tv; $("w-chart").style.display = tv ? "none" : ""; $("w-legend").hidden = tv;
  if (tv) { drawTradingView(); return; }
  $("w-tv").innerHTML = ""; tvKey = "";
  if (chartData) $("w-chart-meta").textContent = `${chartData.source} · ${formatTime(chartData.updated_at)}`;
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
  try { chartData = await api("/api/chart"); }
  catch (e) { chartData = null; $("w-chart-meta").textContent = "sem dados"; }
  drawChart();
}
window.addEventListener("resize", () => { if (document.body.dataset.page === "widgets") drawChart(); });

// ---------------- Carteira e trade ----------------
let lastPortfolio = null;
const prevVal = new Map(); // para piscar verde/vermelho quando um valor muda
const pctTxt = (v) => (v == null ? "" : `${v > 0 ? "+" : ""}${v.toFixed(1).replace(".", ",")}%`);
const usdTxt = (v) => (v == null ? "--" : `US$ ${formatMoney(v)}`);
const qtdTxt = (q) => Number(q).toLocaleString("pt-BR", { maximumFractionDigits: q < 1 ? 6 : q < 100 ? 4 : 2 });
// cor fixa por moeda (a mesma do gráfico), para não trocar de cor quando a ordem muda
const EXTRA = ["#9b7bea", "#e0559b", "#5fb3b3", "#b0884f", "#8a96a8"];
const colorFor = (sym) => ({ BTC: "#338ced", ETH: "#e76624", POL: "#00a888", USDT: "#d28e05" })[sym]
  || EXTRA[[...sym].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % EXTRA.length];
function flash(key, val) {
  const old = prevVal.get(key); prevVal.set(key, val);
  return old == null || val == null || old === val ? "" : val > old ? " flash-up" : " flash-down";
}
function countUp(el, to) {
  const from = Number(el.dataset.v || to);
  el.dataset.v = to;
  const t0 = performance.now(), dur = 900;
  const step = (t) => {
    const k = Math.min(1, (t - t0) / dur), e = 1 - (1 - k) ** 3;
    el.textContent = usdTxt(from + (to - from) * e);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function healthClass(h) { return h == null ? "ok" : h < 1.2 ? "bad" : h < 2 ? "warn" : "ok"; }
async function loadWallet() {
  const box = $("w-wallet");
  try {
    const p = lastPortfolio = await api("/api/portfolio");
    if (!p.configured) {
      box.innerHTML = `<p class="muted">Coloque o endereço da carteira em ⚙ AJUSTES › CARTEIRA.</p>`;
      $("w-wallet-total").textContent = "--"; $("w-wallet-day").textContent = ""; $("w-alloc").innerHTML = ""; return;
    }
    const itens = p.itens.filter((i) => !i.oculto).sort((a, b) => (b.valor_usd || 0) - (a.valor_usd || 0));
    const aave = (p.aave || []).filter((a) => !a.oculto), pools = (p.pools || []).filter((x) => !x.oculto);
    const trades = (p.trades || []).filter((t) => !t.oculto);
    if (p.incompleto) { $("w-wallet-total").textContent = "--"; delete $("w-wallet-total").dataset.v; }
    else countUp($("w-wallet-total"), p.patrimonio_usd ?? p.total_usd ?? 0);
    $("w-wallet-brl").textContent = p.patrimonio_brl ? brl(p.patrimonio_brl) : "";
    const day = formatChange(p.var_24h_pct);
    const parts = [];
    if (p.var_24h_usd != null) parts.push(`<span class="pill ${day.cls}">24h ${p.var_24h_usd >= 0 ? "+" : "−"}US$ ${formatMoney(Math.abs(p.var_24h_usd))} · ${pctTxt(p.var_24h_pct)}</span>`);
    if (p.maior_alta) parts.push(`<span class="up">▲ ${esc(p.maior_alta.symbol)} ${pctTxt(p.maior_alta.pct)}</span>`);
    if (p.maior_queda) parts.push(`<span class="down">▼ ${esc(p.maior_queda.symbol)} ${pctTxt(p.maior_queda.pct)}</span>`);
    $("w-wallet-day").innerHTML = parts.join(" ");
    // barra de alocação: quanto cada moeda pesa no total
    const total = itens.reduce((s, i) => s + (i.valor_usd || 0), 0) || 1;
    const colorOf = new Map(itens.map((i) => [i.symbol + i.tipo, colorFor(i.symbol)]));
    $("w-alloc").innerHTML = itens.filter((i) => i.valor_usd > 0).map((i) =>
      `<i style="flex:${i.valor_usd / total};background:${colorOf.get(i.symbol + i.tipo)}" title="${esc(i.symbol)} ${Math.round((i.valor_usd / total) * 100)}%"></i>`).join("");

    const tokens = itens.map((i) => {
      const d = formatChange(i.var_24h_pct), l = formatChange(i.lucro_pct);
      const share = Math.round(((i.valor_usd || 0) / total) * 100);
      return `<div class="tk${flash("t" + i.chave, i.valor_usd)}">
        <div class="tk-top"><i style="background:${colorOf.get(i.symbol + i.tipo)}"></i><b>${esc(i.symbol)}</b>
<em class="${d.cls}">${pctTxt(i.var_24h_pct)}</em></div>
        <div class="tk-val">${usdTxt(i.valor_usd)}</div>
        <div class="tk-sub">${i.tipo === "trade" ? '<span class="tag trade">TRADE</span>' : ""}<span>${esc(qtdTxt(i.qtd))}</span><span>${share}%</span>${i.lucro_pct != null ? `<span class="${l.cls}">${l.text}</span>` : ""}</div>
      </div>`;
    }).join("");
    const aaveHtml = aave.map((a) => {
      const h = a.saude, hc = healthClass(h);
      const pct = h == null ? 100 : Math.max(4, Math.min(100, ((h - 1) / 2) * 100));
      const lst = (arr, cls) => arr.map((x) => `<span class="${cls}">${esc(x.symbol)} ${esc(qtdTxt(x.qtd))}${x.usd != null ? ` · ${usdTxt(x.usd)}` : ""}</span>`).join("");
      return `<div class="df aave${flash("a" + a.chave, a.saude)}">
        <div class="df-head"><b>AAVE</b><small>${esc(a.rede)}</small><em class="hf ${hc}">${h == null ? "sem dívida" : `saúde ${String(h).replace(".", ",")}`}</em></div>
        <div class="hf-bar ${hc}"><div style="width:${pct}%"></div></div>
        <div class="df-row"><span>Depositado <b>${usdTxt(a.colateral_usd)}</b></span><span>Dívida <b>${usdTxt(a.divida_usd)}</b></span><span>Livre <b>${usdTxt(a.disponivel_usd)}</b></span></div>
        <div class="df-list">${lst(a.depositos || [], "dep")}${lst(a.dividas || [], "div")}</div></div>`;
    }).join("");
    const poolHtml = pools.map((x) => `<div class="df pool${flash("p" + x.chave, x.usd)}">
        <div class="df-head"><b>${esc(x.sym0)}/${esc(x.sym1)}</b><small>Uniswap v3 · ${esc(x.rede)} · ${String(x.taxa_pct).replace(".", ",")}%</small>
          <em class="range ${x.dentro ? "in" : "out"}">${x.dentro ? "● NA FAIXA" : "○ FORA DA FAIXA"}</em></div>
        <div class="df-row"><span>Vale <b>${usdTxt(x.usd)}</b></span><span>${esc(qtdTxt(x.qtd0))} ${esc(x.sym0)} + ${esc(qtdTxt(x.qtd1))} ${esc(x.sym1)}</span>
          ${x.taxas_usd ? `<span>Taxas <b class="up">${usdTxt(x.taxas_usd)}</b></span>` : ""}</div></div>`).join("");
    const num = (v, d = 2) => v == null ? "--" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: d });
    const tradeHtml = trades.map((t) => {
      const pnl = formatChange(t.pnl_usd);
      const pos = (t.posicoes || []).map((x) => {
        const c = formatChange(x.pnl_usd);
        return `<div class="df-row"><span><b class="${x.lado === "COMPRA" ? "up" : "down"}">${x.lado === "COMPRA" ? "▲ COMPRADO" : "▼ VENDIDO"}</b> ${esc(num(x.tamanho, 4))} ${esc(x.coin)}${x.alavancagem ? ` · ${esc(num(x.alavancagem, 0))}x` : ""}</span>
          <span>Entrada <b>US$ ${esc(num(x.entrada, 6))}</b></span>
          <span>Lucro <b class="${c.cls}">${x.pnl_usd >= 0 ? "+" : "−"}${usdTxt(Math.abs(x.pnl_usd || 0))}</b>${x.retorno_pct != null ? ` <small class="${c.cls}">${pctTxt(x.retorno_pct)}</small>` : ""}</span>
          <span>Liquidação <b class="down">${x.liquidacao != null ? `US$ ${esc(num(x.liquidacao, 6))}` : "--"}</b></span></div>`;
      }).join("") || `<div class="df-row"><span class="muted">Sem posição aberta</span></div>`;
      return `<div class="df trade${flash("x" + t.chave, t.usd)}">
        <div class="df-head"><b>TRADE</b><small>${esc(t.plataforma)}${t.endereco ? ` · ${esc(t.endereco)}` : ""}</small><em class="${pnl.cls}">conta ${usdTxt(t.usd)}</em></div>${pos}</div>`;
    }).join("");
    box.innerHTML = `${tokens ? `<div class="tk-grid" data-sec="moedas">${tokens}</div>` : ""}${aaveHtml || poolHtml ? `<div data-sec="defi">${aaveHtml}${poolHtml}</div>` : ""}${tradeHtml ? `<div data-sec="trade">${tradeHtml}</div>` : ""}
      ${p.erros?.length ? `<p class="muted warn-line" title="${esc(p.erros.join(" · "))}">⚠ ${esc(p.erros[0])}${p.erros.length > 1 ? ` (+${p.erros.length - 1})` : ""}</p>` : ""}`
      || `<p class="muted">Nenhum saldo encontrado nos endereços.</p>`;
  } catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
}
// A Sexta-feira lê a carteira (os dados vão junto no contexto) e comenta em voz alta
$("w-wallet-ai")?.addEventListener("click", () => {
  sexta.ask?.("Analise minha carteira de cripto agora: o que subiu e o que caiu nas últimas 24 horas e nos 7 dias, "
    + "como está o lucro sobre o preço médio, a concentração entre as moedas e os riscos. Dê 3 dicas curtas e objetivas.");
});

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
    const [p, a] = await Promise.all([api("/api/portfolio"), api("/api/wallet/addresses")]);
    const manual = p.itens.filter((i) => i.fonte !== "endereço");
    $("wallet-rows").replaceChildren(...(manual.length ? manual : [{}]).map(walletRow));
    $("addr-rows").replaceChildren(...(a.enderecos.length ? a.enderecos : [{}]).map(addrRow));
    renderViewList(p);
    const chain = p.itens.filter((i) => i.fonte === "endereço" && i.categoria !== "pool");
    $("avg-box").hidden = !chain.length;
    $("avg-rows").replaceChildren(...chain.map((i) => {
      const lab = document.createElement("label");
      lab.innerHTML = `<span>${esc(i.symbol)}</span><input type="number" step="any" min="0" name="${esc(i.symbol)}" placeholder="US$" value="${esc(p.precos_medios?.[i.symbol] ?? "")}" aria-label="Preço médio de ${esc(i.symbol)} em dólar">`;
      return lab;
    }));
  } catch (e) { $("wallet-saved").textContent = e.message; }
  if (!camList.length) loadCams();
}
function addrRow(a = {}) {
  const tr = document.createElement("tr");
  tr.innerHTML = `<td><input name="nome" value="${esc(a.nome || "")}" placeholder="MetaMask" maxlength="30" aria-label="Nome"></td>
    <td><input name="endereco" value="${esc(a.endereco || "")}" placeholder="0x… ou bc1…" spellcheck="false" autocomplete="off" aria-label="Endereço público"></td>
    <td><button type="button" class="btn" aria-label="Apagar endereço">✕</button></td>`;
  tr.querySelector("button").addEventListener("click", () => tr.remove());
  return tr;
}
function renderViewList(p) {
  const rows = [
    ...p.itens.filter((i) => i.fonte === "endereço").map((i) => ({ k: i.chave, t: `${i.symbol}`, d: `${usdTxt(i.valor_usd)} · ${(i.redes || []).join(", ")}`, on: !(p.visao?.ocultos || []).includes(i.chave), small: i.oculto && !(p.visao?.ocultos || []).includes(i.chave) })),
    ...(p.aave || []).map((a) => ({ k: a.chave, t: `Aave · ${a.rede}`, d: `saúde ${a.saude ?? "sem dívida"}`, on: !a.oculto })),
    ...(p.pools || []).map((x) => ({ k: x.chave, t: `Pool ${x.sym0}/${x.sym1}`, d: `${x.rede} · ${usdTxt(x.usd)}`, on: !x.oculto })),
    ...(p.trades || []).map((x) => ({ k: x.chave, t: `Trade · ${x.plataforma}`, d: `conta ${usdTxt(x.usd)}`, on: !x.oculto })),
  ];
  $("view-min").value = p.visao?.min_usd ?? 1;
  $("view-list").innerHTML = rows.map((r) => `<label class="view-item"><input type="checkbox" data-k="${esc(r.k)}" ${r.on ? "checked" : ""}>
    <b>${esc(r.t)}</b><small>${esc(r.d)}${r.small ? " · abaixo do mínimo" : ""}</small></label>`).join("") || '<p class="muted">Nada lido dos endereços ainda.</p>';
}
$("view-save")?.addEventListener("click", async () => {
  const ocultos = [...$("view-list").querySelectorAll("input[data-k]")].filter((x) => !x.checked).map((x) => x.dataset.k);
  try {
    await api("/api/wallet/view", { method: "PUT", body: JSON.stringify({ ocultos, min_usd: Number($("view-min").value || 0) }) });
    $("addr-saved").textContent = "Salvo: o painel já mostra só o que você escolheu."; await loadWallet(); renderViewList(lastPortfolio);
  } catch (e) { $("addr-saved").textContent = e.message; }
});
$("addr-add")?.addEventListener("click", () => $("addr-rows").append(addrRow()));
$("addr-save")?.addEventListener("click", async () => {
  const enderecos = [...$("addr-rows").querySelectorAll("tr")].map((tr) => Object.fromEntries(
    [...tr.querySelectorAll("input")].map((x) => [x.name, x.value.trim()]))).filter((x) => x.endereco);
  $("addr-saved").textContent = "Lendo os saldos…";
  try {
    await api("/api/wallet/addresses", { method: "PUT", body: JSON.stringify({ enderecos }) });
    $("addr-saved").textContent = "Salvo no PC."; await loadWallet(); loadWalletEditor();
  } catch (e) { $("addr-saved").textContent = e.message; }
});
$("avg-save")?.addEventListener("click", async () => {
  const precos = Object.fromEntries([...$("avg-rows").querySelectorAll("input")].filter((x) => x.value).map((x) => [x.name, Number(x.value)]));
  const itens = (lastPortfolio?.itens || []).filter((i) => i.fonte === "manual")
    .map(({ symbol, qtd, preco_medio, tipo, nota }) => ({ symbol, qtd, preco_medio, tipo, nota }));
  try { await api("/api/portfolio", { method: "PUT", body: JSON.stringify({ itens, precos }) }); $("addr-saved").textContent = "Preços médios salvos."; loadWallet(); }
  catch (e) { $("addr-saved").textContent = e.message; }
});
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

// ---------------- Opções mudaram (painel personalizável) ----------------
window.addEventListener("sexta:layout", (e) => {
  const what = e.detail;
  if (what === "cidades") loadWeather();
  if (what === "tempo" || what === "all") renderWeather();
  if (what === "news" || what === "all") renderNews();
  if (what === "cripto" || what === "all" || what === "layout") requestAnimationFrame(drawChart);
});
window.addEventListener("sexta:theme", () => { if (L().opt("cripto").fonte === "tradingview") drawChart(); });

// ---------------- Inicialização ----------------
function loadAll() { loadWeather(); loadWeatherAlerts(); loadFx(); loadCar(); loadNews(); loadChart(); loadWallet(); loadCams(); }
window.addEventListener("sexta:page", (e) => { if (e.detail === "widgets") { loadAll(); } });
loadAll();
every(loadWeather, 1800, 2);
every(loadFx, 1800, 2);
every(loadWeatherAlerts, 300);
setInterval(renderWeatherAlerts, 60000); // "em 25 min" anda sozinho
every(loadCar, 600, 3); // trava e autonomia; o gasto de ontem só muda uma vez por dia
(function carDaily() {
  const next = new Date(); next.setHours(24, 5, 0, 0); // 00:05 do dia seguinte
  setTimeout(() => { loadCar(); carDaily(); }, next - Date.now());
})();
every(loadNews, 1800, 4);
every(loadChart, 1800, 2);
// Carteira (preços): 30 s com a tela ligada, 30 min das 22h às 6h. Saldos, Aave e pools o PC guarda por 10 min.
(function walletLoop() {
  const delay = () => { const h = new Date().getHours(); return (h >= 22 || h < 6 ? 1800 : 30) * 1000; };
  const tick = async () => {
    if (visible() && !document.body.classList.contains("editando")) {
      // guarda a rolagem do quadro: atualizar a cada 30 s não pode pular a lista para o topo
      const card = $("w-wallet").closest("[data-w]") || $("w-wallet");
      const pos = [card, ...card.querySelectorAll("*")].map((e, i) => [i, e.scrollTop]).filter(([, t]) => t > 0);
      await loadWallet();
      const all = [card, ...card.querySelectorAll("*")];
      for (const [i, t] of pos) if (all[i]) all[i].scrollTop = t;
    }
    setTimeout(tick, delay());
  };
  setTimeout(tick, delay());
})();
every(loadCams, 120, 5);
every(refreshCamImages, 60, 5);
document.addEventListener("visibilitychange", () => { if (visible()) loadAll(); });
