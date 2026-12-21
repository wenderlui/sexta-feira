// Widgets "Meu dia" (agenda de hoje, lembretes e lista de compras) e "Encomendas" (lidas do Gmail).
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
async function api(path, opts = {}) {
  const r = await fetch(path, { cache: "no-store", headers: { "Content-Type": "application/json" }, ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `erro ${r.status}`);
  return data;
}
const visible = () => document.visibilityState === "visible" && document.body.dataset.page === "widgets";
const hhmm = (iso) => String(iso || "").slice(11, 16);
const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function dayLabel(iso, now = new Date()) {
  const k = String(iso || "").slice(0, 10);
  const today = dayKey(now);
  const t = new Date(now); t.setDate(t.getDate() + 1);
  if (k === today) return "hoje";
  if (k === dayKey(t)) return "amanhã";
  const d = new Date(`${k}T12:00:00`);
  return isNaN(d) ? k : `${["dom", "seg", "ter", "qua", "qui", "sex", "sáb"][d.getDay()]} ${k.slice(8, 10)}/${k.slice(5, 7)}`;
}

/** Compromissos de hoje (os que já acabaram ficam apagadinhos) e, se sobrar espaço, os de amanhã. */
export function agendaRows(eventos, now = new Date()) {
  const today = dayKey(now);
  const t = new Date(now); t.setDate(t.getDate() + 1);
  const tomorrow = dayKey(t);
  const rows = [];
  for (const e of eventos || []) {
    const k = String(e.inicio).slice(0, 10);
    const allDayToday = e.dia_todo && k <= today && today < String(e.fim).slice(0, 10);
    if (k !== today && k !== tomorrow && !allDayToday) continue;
    const past = !e.dia_todo && k === today && new Date(e.fim) < now;
    rows.push({ dia: allDayToday ? "hoje" : dayLabel(e.inicio, now), hora: e.dia_todo ? "dia todo" : hhmm(e.inicio),
      titulo: e.titulo, quem: e.agenda || "", past, hoje: k === today || allDayToday });
  }
  return rows;
}

let agenda = null, lembretes = null;
function renderDia() {
  const box = $("w-dia");
  if (!box) return;
  const parts = [];
  if (agenda?.configurado) {
    const rows = agendaRows(agenda.eventos);
    const hoje = rows.filter((r) => r.hoje);
    const shown = hoje.length >= 4 ? hoje : rows.slice(0, 5);
    parts.push(`<section class="dia-sec"><h3>📅 AGENDA</h3>${shown.length ? `<ul class="dia-ev">${shown.map((r) =>
      `<li class="${r.past ? "past" : ""}"><b>${esc(r.dia === "hoje" ? r.hora : `${r.dia} ${r.hora}`)}</b><span>${esc(r.titulo)}</span>${r.quem ? `<em>${esc(r.quem)}</em>` : ""}</li>`).join("")}</ul>`
      : `<p class="muted">Nada marcado para hoje.</p>`}</section>`);
  } else if (agenda) {
    parts.push(`<section class="dia-sec"><h3>📅 AGENDA</h3><p class="muted">Conecte a agenda em Ajustes › CONEXÕES.</p></section>`);
  }
  const rem = (lembretes?.lembretes || []).slice(0, 4);
  parts.push(`<section class="dia-sec"><h3>⏰ LEMBRETES</h3>${rem.length ? `<ul class="dia-rem">${rem.map((r) =>
    `<li><b>${esc(dayLabel(r.quando))} ${esc(hhmm(r.quando))}</b><span>${esc(r.texto)}</span>${r.para && r.para !== r.pessoa ? `<em>→ ${esc(r.para)}</em>` : ""}${r.repetir ? `<i title="repete">↻</i>` : ""}</li>`).join("")}</ul>`
    : `<p class="muted">Peça: "Sexta-feira, me lembra amanhã às 9 de…"</p>`}</section>`);
  const shop = lembretes?.compras || [];
  parts.push(`<section class="dia-sec"><h3>🛒 COMPRAS <small>${shop.length || ""}</small></h3>${shop.length ? `<div class="dia-shop">${shop.map((x) =>
    `<button type="button" class="chip-item" data-item="${esc(x.item)}" title="Tocar para tirar da lista (pôs: ${esc(x.por)})">${esc(x.item)}</button>`).join("")}</div>`
    : `<p class="muted">Lista vazia.</p>`}</section>`);
  box.innerHTML = parts.join("");
  const n = (lembretes?.lembretes || []).length;
  $("w-dia-meta").textContent = n ? `${n} lembrete${n > 1 ? "s" : ""}` : "";
}

async function loadDia() {
  const [a, l] = await Promise.allSettled([api("/api/agenda"), api("/api/lembretes")]);
  agenda = a.status === "fulfilled" ? a.value : { configurado: true, eventos: [], erro: a.reason?.message };
  if (l.status === "fulfilled") lembretes = l.value;
  renderDia();
}

const ENC_ICON = { pedido: "🧾", enviado: "📦", saiu: "🚚", entregue: "✅", problema: "⚠️" };
async function loadEnc() {
  const box = $("w-enc");
  if (!box) return;
  let d;
  try { d = await api("/api/encomendas"); } catch (e) { box.innerHTML = `<p class="muted">Sem leitura do Gmail agora (${esc(e.message)}).</p>`; return; }
  if (!d.configurado) { box.innerHTML = `<p class="muted">Conecte o Gmail (senha de app, só leitura) em Ajustes › CONEXÕES para ver o que está a caminho.</p>`; $("w-enc-meta").textContent = ""; return; }
  const list = d.encomendas || [];
  const vem = list.filter((e) => e.status !== "entregue").length;
  $("w-enc-meta").textContent = vem ? `${vem} 🚚` : "";
  box.innerHTML = list.length ? `<ul class="enc-list">${list.slice(0, 8).map((e) => `<li class="st-${esc(e.status)}">
      <span class="enc-ic" aria-hidden="true">${ENC_ICON[e.status] || "📦"}</span>
      <div><b>${esc(e.item || "Pedido")}</b><small>${esc(e.loja || "")} · ${esc(e.rotulo || e.status)}${e.previsao ? ` · previsão ${esc(dayLabel(e.previsao))}` : ""}</small></div></li>`).join("")}</ul>`
    : `<p class="muted">Nada a caminho nas últimas 3 semanas.</p>`;
}

if (typeof document !== "undefined" && $("w-dia")) {
  $("w-dia").addEventListener("click", async (ev) => {
    const b = ev.target.closest(".chip-item");
    if (!b) return;
    if (!b.classList.contains("armed")) { b.classList.add("armed"); setTimeout(() => b.classList.remove("armed"), 3000); return; }
    try { lembretes = await api(`/api/compras/${encodeURIComponent(b.dataset.item)}`, { method: "DELETE" }); renderDia(); } catch { loadDia(); }
  });
  $("w-shop-add").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const q = $("w-shop-q").value.trim();
    if (!q) return;
    try { lembretes = await api("/api/compras", { method: "POST", body: JSON.stringify({ itens: q }) }); $("w-shop-q").value = ""; renderDia(); }
    catch (e) { $("w-shop-q").placeholder = e.message; }
  });
  const both = () => { loadDia(); loadEnc(); };
  both();
  setInterval(() => { if (visible()) loadDia(); }, 120000);
  setInterval(() => { if (visible()) loadEnc(); }, 900000);
  setInterval(renderDia, 60000); // compromisso que acabou fica apagadinho
  window.addEventListener("sexta:page", (e) => { if (e.detail === "widgets") both(); });
  document.addEventListener("visibilitychange", () => { if (visible()) both(); });
  // lembrete/encomenda nova chegou ao vivo: atualiza na hora
  window.addEventListener("sexta:recado", (e) => {
    const t = e.detail?.tipo;
    if (t === "lembrete") loadDia();
    if (t === "encomenda") loadEnc();
  });
}
