// Painel novo: dólar, câmeras, carro, cartas (Pokémon e Lorcana) e recados do celular.
// Os dados vêm do PC: o carro, as câmeras Blink e as coleções chegam pelo bot do WhatsApp.
import { formatMoney, formatChange, formatTime } from "./format.js";
import { timeAgo, carSummary, brl } from "./painel-format.js";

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
function every(fn, sec, nightFactor = 1) {
  const tick = () => { if (document.visibilityState === "visible") fn(); setTimeout(tick, sec * 1000 * (isNight() ? nightFactor : 1)); };
  setTimeout(tick, sec * 1000 * (isNight() ? nightFactor : 1));
}

// ---------------- Dólar comercial ----------------
async function loadUsd() {
  try {
    const d = await api("/api/usdbrl");
    sexta.panel.usdbrl = d;
    $("usd-price").textContent = formatMoney(d.price);
    const ch = formatChange(d.change_24h);
    $("usd-change").textContent = d.change_24h != null ? ch.text : "";
    $("usd-change").className = ch.cls;
    $("usd-row").title = `${d.source} · ${formatTime(d.updated_at)}`;
  } catch (e) { console.warn(e); }
}

// ---------------- Telas: PAINEL (widgets) / SEXTA (assistente) / CASA ----------------
const PAGE_KEY = "sexta.page";
const PAGES = ["widgets", "sexta", "casa"];
function showPage(page) {
  if (!PAGES.includes(page)) page = "widgets";
  document.body.dataset.page = page;
  for (const id of PAGES) $(`page-${id}`).hidden = id !== page;
  for (const b of document.querySelectorAll(".pager [data-page]")) b.setAttribute("aria-pressed", String(b.dataset.page === page));
  try { localStorage.setItem(PAGE_KEY, page); } catch { /* ok */ }
  if (page === "casa") { loadCameras(); loadCar(); loadTcg(); loadInbox(); }
  window.dispatchEvent(new CustomEvent("sexta:page", { detail: page }));
}
sexta.showPage = showPage;
for (const b of document.querySelectorAll(".pager [data-page]")) b.addEventListener("click", () => showPage(b.dataset.page));
// Deslizar para o lado também troca de página
let touchX = null, touchY = null;
document.addEventListener("touchstart", (e) => {
  if (e.target.closest("input, textarea, .modal, .chat-log, .inbox-list, .tcg-body, .w-chart-wrap, .w-news-cols")) { touchX = null; return; }
  touchX = e.touches[0].clientX; touchY = e.touches[0].clientY;
}, { passive: true });
document.addEventListener("touchend", (e) => {
  if (touchX == null) return;
  const dx = e.changedTouches[0].clientX - touchX, dy = e.changedTouches[0].clientY - touchY;
  if (Math.abs(dx) > 120 && Math.abs(dy) < 60) {
    const i = PAGES.indexOf(document.body.dataset.page);
    showPage(PAGES[Math.max(0, Math.min(PAGES.length - 1, i + (dx < 0 ? 1 : -1)))]);
  }
  touchX = null;
}, { passive: true });

// ---------------- Câmeras ----------------
let cams = { cameras: [], sistemas: [] };
let camRefresh = 60;
const camSrc = (c) => (c.live ? `/api/cameras/${encodeURIComponent(c.id)}/live` : `/api/cameras/${encodeURIComponent(c.id)}/image?t=${Date.now()}`);

function camTile(c, big) {
  const fig = document.createElement("figure");
  fig.className = `cam${c.online === false ? " off" : ""}`;
  fig.dataset.id = c.id;
  const badges = [
    c.live ? '<span class="badge live">AO VIVO</span>' : `<span class="badge">${esc(timeAgo(c.foto_em || c.atualizada) || "foto")}</span>`,
    c.bateria && c.bateria !== "ok" ? '<span class="badge warn">🔋 fraca</span>' : "",
    big && c.temperatura != null ? `<span class="badge">${esc(c.temperatura)}°C</span>` : "",
  ].join("");
  fig.innerHTML = `<img alt="Câmera ${esc(c.name)}" loading="lazy" src="${camSrc(c)}">
    <figcaption><i class="dot"></i>${esc(c.name)}</figcaption><div class="badges">${badges}</div>
    ${big && !c.live ? '<button class="snap" type="button" aria-label="Foto nova">⟳</button>' : ""}`;
  fig.querySelector("img").addEventListener("error", (ev) => { ev.target.replaceWith(Object.assign(document.createElement("div"), { className: "noimg", textContent: "sem imagem" })); }, { once: true });
  fig.addEventListener("click", (ev) => {
    if (ev.target.closest(".snap")) { ev.stopPropagation(); return snap(c, fig); }
    openCam(c);
  });
  return fig;
}

async function snap(c, fig) {
  fig?.classList.add("busy");
  try {
    await api(`/api/cameras/${encodeURIComponent(c.id)}/refresh`, { method: "POST" });
    c.foto_em = new Date().toISOString();
    for (const img of document.querySelectorAll(`figure.cam[data-id="${CSS.escape(c.id)}"] img`)) img.src = camSrc(c);
    if (!$("cam-view").hidden && $("cam-view").dataset.id === c.id) $("cam-view-img").src = camSrc(c);
    renderCams();
  } catch (e) { sexta.setStatus?.(`${c.name}: ${e.message}`); }
  finally { fig?.classList.remove("busy"); }
}

function renderCams() {
  const list = cams.cameras || [];
  const armed = (cams.sistemas || []).some((s) => s.armado);
  const meta = !cams.configured ? "" : `${list.length} câmera(s)${cams.sistemas?.length ? ` · ${armed ? "● ARMADAS" : "○ desarmadas"}` : ""}`;
  $("cams-meta").textContent = meta; $("cams-meta").classList.toggle("armed", armed);
  $("cams-meta-big").textContent = meta; $("cams-meta-big").classList.toggle("armed", armed);
  const arm = $("cams-arm");
  arm.hidden = !(cams.sistemas || []).length;
  arm.textContent = armed ? "DESARMAR" : "ARMAR";
  arm.dataset.on = armed ? "off" : "on";
  const empty = `<p class="muted">${esc(cams.detail || "Sem câmeras. Conecte o bot do WhatsApp em Ajustes > CONEXÕES.")}</p>`;
  const mini = $("cam-grid-mini"), big = $("cam-grid-big");
  if (!list.length) { mini.innerHTML = empty; big.innerHTML = empty; return; }
  mini.replaceChildren(...list.slice(0, 4).map((c) => camTile(c, false)));
  big.replaceChildren(...list.map((c) => camTile(c, true)));
}
async function loadCameras() {
  try { cams = await api("/api/cameras"); } catch (e) { cams = { cameras: [], configured: false, detail: e.message }; }
  renderCams();
}
$("cams-arm").addEventListener("click", async () => {
  const on = $("cams-arm").dataset.on;
  $("cams-arm").disabled = true;
  try { await api(`/api/cameras/arm/${on}`, { method: "POST" }); await loadCameras(); }
  catch (e) { sexta.setStatus?.(e.message); }
  finally { $("cams-arm").disabled = false; }
});

function openCam(c) {
  const v = $("cam-view");
  v.dataset.id = c.id;
  $("cam-view-title").textContent = c.name.toUpperCase();
  $("cam-view-img").src = camSrc(c);
  $("cam-view-img").alt = `Câmera ${c.name}`;
  $("cam-view-meta").textContent = c.live ? "Ao vivo" :
    `Foto ${timeAgo(c.foto_em) || ""}. As Blink não transmitem vídeo contínuo para fora do app; toque em FOTO NOVA para ver agora.`;
  $("cam-view-new").hidden = !!c.live;
  v.hidden = false;
}
$("cam-view-close").addEventListener("click", () => { $("cam-view").hidden = true; $("cam-view-img").src = ""; });
$("cam-view").addEventListener("click", (e) => { if (e.target === $("cam-view")) $("cam-view-close").click(); });
$("cam-view-new").addEventListener("click", async () => {
  const c = (cams.cameras || []).find((x) => x.id === $("cam-view").dataset.id);
  if (!c) return;
  $("cam-view-new").disabled = true; $("cam-view-new").textContent = "PEDINDO…";
  await snap(c, null);
  $("cam-view-new").disabled = false; $("cam-view-new").textContent = "FOTO NOVA";
});
function refreshCamImages() {
  for (const fig of document.querySelectorAll("figure.cam")) {
    const c = (cams.cameras || []).find((x) => x.id === fig.dataset.id);
    const img = fig.querySelector("img");
    if (c && img && !c.live && fig.offsetParent) img.src = camSrc(c);
  }
}

// ---------------- Carro ----------------
async function loadCar() {
  const box = $("car-body");
  try {
    const c = await api("/api/car");
    sexta.panel.car = c;
    if (!c.configured) { box.innerHTML = `<p class="muted">${esc(c.detail || "O carro ainda não está ligado ao bot (BLUELINK_* no .env do bot).")}</p>`; $("car-meta").textContent = ""; return; }
    const s = carSummary(c);
    $("car-meta").textContent = `${c.nome || "Carro"} · ${timeAgo(c.atualizado) || ""}`;
    const fuel = Number.isFinite(c.combustivel) ? c.combustivel : null;
    box.innerHTML = `
      <div class="car-top">
        <div class="car-lock ${c.travado ? "ok" : "warn"}">${c.travado ? "🔒" : "🔓"}<b>${c.travado ? "TRAVADO" : "DESTRAVADO"}</b></div>
        <div class="car-engine ${c.motor ? "on" : ""}"><b>${c.motor ? "LIGADO" : "DESLIGADO"}</b><small>motor${c.ar?.ligado ? ` · ar ${c.ar.temp_c ?? ""}°C` : ""}</small></div>
      </div>
      <div class="fuel"><label>⛽ ${fuel != null ? fuel + "%" : "--"}${c.reserva ? " · RESERVA" : ""}</label>
        <div class="track"><div style="width:${fuel ?? 0}%" class="${fuel != null && fuel < 25 ? "hot" : ""}"></div></div>
        <span>${c.autonomia_km != null ? `${c.autonomia_km} km` : ""}</span></div>
      <ul class="car-facts">
        ${c.hodometro_km != null ? `<li><span>Hodômetro</span><b>${c.hodometro_km.toLocaleString("pt-BR")} km</b></li>` : ""}
        ${c.bateria_12v != null ? `<li><span>Bateria 12 V</span><b>${c.bateria_12v}%</b></li>` : ""}
        ${c.pneus_psi?.length ? `<li><span>Pneus (psi)</span><b class="${c.alerta_pneu ? "warn" : ""}">${c.pneus_psi.join(" / ")}</b></li>` : ""}
      </ul>
      ${s.alerts.length ? `<p class="car-alert">⚠️ ${esc(s.alerts.join(" · "))}</p>` : ""}
      ${c.local ? `<a class="btn small" target="_blank" rel="noopener noreferrer" href="https://maps.google.com/?q=${c.local.lat},${c.local.lon}">📍 ONDE ESTÁ</a>` : ""}`;
  } catch (e) { box.innerHTML = `<p class="muted">Sem dados do carro: ${esc(e.message)}</p>`; }
}

// ---------------- Cartas (Pokémon e Lorcana) ----------------
const GAMES = { pokemon: "POKÉMON", lorcana: "LORCANA" };
async function loadTcg() {
  const box = $("tcg-body");
  try {
    const t = await api("/api/tcg");
    if (!t.configured) { box.innerHTML = `<p class="muted">${esc(t.motivo || t.detail || "Conecte o bot do WhatsApp em Ajustes > CONEXÕES.")}</p>`; return; }
    const rate = sexta.panel.usdbrl?.price;
    let total = 0;
    const cols = Object.entries(GAMES).map(([id, name]) => {
      const g = (t.jogos || {})[id];
      if (!g) return `<div class="tcg-game"><h3>${name}</h3><p class="muted">${id === "lorcana" ? "Ponha LORCANA_SUPABASE_* no .env do bot." : "Sem dados."}</p></div>`;
      if (g.erro) return `<div class="tcg-game"><h3>${name}</h3><p class="muted">Erro: ${esc(g.erro)}</p></div>`;
      if (g.vazio) return `<div class="tcg-game"><h3>${name}</h3><p class="muted">Fichário vazio.</p></div>`;
      total += g.total_usd || 0;
      const top = (g.top || []).slice(0, 3).map((c) => `<li>${c.imagem ? `<img src="${esc(c.imagem)}" alt="" loading="lazy">` : '<i class="ph">🃏</i>'}
        <span><b>${esc(c.nome)}</b><small>${esc(c.colecao || "")} ${esc(c.numero || "")}</small></span><em>US$ ${formatMoney(c.usd)}</em></li>`).join("");
      return `<div class="tcg-game"><h3>${name}</h3>
        <div class="tcg-total">US$ <b class="num">${formatMoney(g.total_usd)}</b>${rate ? `<small>${brl(g.total_usd * rate)}</small>` : ""}</div>
        <p class="muted">${g.copias} cartas · ${g.unicas} diferentes${g.desejos ? ` · ${g.desejos} desejadas` : ""}</p>
        <ol class="tcg-top">${top}</ol></div>`;
    });
    box.innerHTML = `<div class="tcg-cols">${cols.join("")}</div>`;
    $("tcg-meta").textContent = total ? `total US$ ${formatMoney(total)}${rate ? ` · ${brl(total * rate)}` : ""}` : "";
  } catch (e) { box.innerHTML = `<p class="muted">Sem dados das cartas: ${esc(e.message)}</p>`; }
}

// ---------------- Recados do celular ----------------
let notes = [];
let shownNote = null;
function noteRow(n) {
  const li = document.createElement("li");
  li.className = `note${n.visto ? " seen" : ""}${n.fixado ? " pinned" : ""}`;
  li.innerHTML = `${n.foto ? `<img src="/api/inbox/${n.id}.jpg" alt="Foto do recado" loading="lazy">` : ""}
    <div><p>${esc(n.texto)}</p>${n.link ? `<a href="${esc(n.link)}" target="_blank" rel="noopener noreferrer">${esc(n.link.replace(/^https?:\/\//, "").slice(0, 60))}</a>` : ""}
    <small>${esc(n.de || "celular")} · ${esc(timeAgo(n.quando))}</small></div>
    <div class="note-actions"><button type="button" data-a="pin" aria-label="Fixar">${n.fixado ? "📌" : "📍"}</button>
    <button type="button" data-a="seen" aria-label="Marcar como visto">✓</button><button type="button" data-a="del" aria-label="Apagar">🗑</button></div>`;
  li.addEventListener("click", async (e) => {
    const a = e.target.closest("button")?.dataset.a;
    if (!a) return;
    try {
      if (a === "del") await api(`/api/inbox/${n.id}`, { method: "DELETE" });
      else await api(`/api/inbox/${n.id}`, { method: "PATCH", body: JSON.stringify(a === "pin" ? { fixado: !n.fixado } : { visto: true }) });
      loadInbox();
    } catch (err) { sexta.setStatus?.(err.message); }
  });
  return li;
}
function renderInbox() {
  const sorted = [...notes].sort((a, b) => (b.fixado - a.fixado) || (b.ts - a.ts));
  $("inbox-list").replaceChildren(...(sorted.length ? sorted.map(noteRow)
    : [Object.assign(document.createElement("li"), { className: "muted", textContent: "Nenhum recado. Mande do WhatsApp: !painel comprar leite" })]));
  const unseen = notes.filter((n) => !n.visto).length;
  $("inbox-meta").textContent = unseen ? `${unseen} novo(s)` : `${notes.length}`;
  $("btn-page").classList.toggle("has-news", unseen > 0);
  $("btn-settings").classList.toggle("has-news", unseen > 0);
  const fresh = sorted.find((n) => !n.visto);
  if (fresh) showNote(fresh); else hideNote();
}
function showNote(n) {
  shownNote = n.id;
  $("note-title").textContent = `RECADO${n.de ? ` DE ${n.de.toUpperCase()}` : ""} · ${timeAgo(n.quando)}`;
  $("note-text").textContent = n.texto || "";
  $("note-link").hidden = !n.link; $("note-link").href = n.link || "#"; $("note-link").textContent = n.link ? "abrir link" : "";
  $("note-photo").hidden = !n.foto;
  if (n.foto) $("note-photo").src = `/api/inbox/${n.id}.jpg`;
  $("note-banner").classList.toggle("no-photo", !n.foto);
  $("note-banner").hidden = false;
}
function hideNote() { shownNote = null; $("note-banner").hidden = true; }
$("note-ok").addEventListener("click", async () => {
  if (!shownNote) return;
  await api(`/api/inbox/${shownNote}`, { method: "PATCH", body: JSON.stringify({ visto: true }) }).catch(() => {});
  loadInbox();
});
async function loadInbox() {
  try { notes = (await api("/api/inbox?limit=50")).items; renderInbox(); } catch (e) { console.warn(e); }
}

// Eventos ao vivo: recado novo chega na hora (com reserva de consulta a cada 30 s)
function listen() {
  if (!("EventSource" in window)) return;
  const es = new EventSource("/api/events");
  es.addEventListener("recado", (ev) => {
    const n = JSON.parse(ev.data);
    notes = [n, ...notes.filter((x) => x.id !== n.id)];
    renderInbox();
    sexta.speak?.(n.foto && !n.texto ? "Chegou uma foto no painel." : `Recado${n.de ? ` de ${n.de}` : ""}: ${n.texto || "um link"}`);
  });
  for (const t of ["recado_mudou", "recado_apagado"]) es.addEventListener(t, () => loadInbox());
  es.addEventListener("alerta", () => loadCameras());
}

// ---------------- Inicialização ----------------
async function start() {
  try { camRefresh = (await api("/api/config")).refresh_seconds?.cameras || 60; } catch { /* padrão */ }
  loadUsd(); loadCameras(); loadInbox(); loadCar(); loadTcg();
  every(loadUsd, 1800, 2);
  every(loadCameras, 120, 5);
  every(refreshCamImages, camRefresh, 5);
  every(loadCar, 300, 3);
  every(loadTcg, 1800, 2);
  every(loadInbox, 30, 4);
  listen();
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") { loadInbox(); loadCameras(); } });
  let page = "widgets";
  try { page = localStorage.getItem(PAGE_KEY) || "widgets"; } catch { /* ok */ }
  if (page === "main") page = "widgets";
  showPage(page);
}
start();
