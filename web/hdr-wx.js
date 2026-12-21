// Tempo no topo, ao lado de "SEXTA-FEIRA, boa noite": um pedacinho de céu animado que simula o tempo
// de agora em Lowell (sol, lua na fase do dia, estrelas, nuvens andando com o vento, chuva, neve,
// neblina, relâmpago) e, do lado, temperatura, descrição, sensação, máxima/mínima e alerta de clima.
// O dólar fica do outro lado, junto do relógio.
import { weatherKind, moonPhase, moonLight, skyPhase, skyColors } from "./weather-anim.js";
import { weatherAlertLine } from "./painel-format.js";
import { formatMoney, formatChange } from "./format.js";

const $ = (id) => document.getElementById(id);
const deg = (v) => (v == null || Number.isNaN(Number(v)) ? "--" : `${Math.round(v)}°`);

/** Linha de dados do topo: "sensação -18° · máx -3° mín -12°". */
export function extraLine(w) {
  const d0 = w?.days?.[0];
  const parts = [];
  if (w?.feels_like != null && Math.round(w.feels_like) !== Math.round(w.temperature)) parts.push(`sensação ${deg(w.feels_like)}`);
  if (d0 && d0.max != null && d0.min != null) parts.push(`máx ${deg(d0.max)} mín ${deg(d0.min)}`);
  if (w?.wind_kmh >= 25) parts.push(`vento ${Math.round(w.wind_kmh)} km/h`);
  return parts.join(" · ");
}

function startSky(canvas) {
  const ctx = canvas.getContext("2d");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let W = 0, H = 0, wx = null, kind = "", isDay = true, wind = 0, t = 0, last = 0, flash = 0;
  let clouds = [], drops = [], stars = [];

  function size() {
    const r = canvas.getBoundingClientRect();
    const dpr = Math.min(2, devicePixelRatio || 1);
    W = r.width; H = r.height;
    canvas.width = Math.max(1, W * dpr); canvas.height = Math.max(1, H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    seed();
  }
  function seed() {
    const k = kind;
    const nC = /^(sol|lua)$/.test(k) ? 1 : /-nuvem$/.test(k) ? 2 : 4;
    clouds = Array.from({ length: nC }, (_, i) => ({ x: (i / nC) * W * 1.2 - 10, y: H * (0.22 + Math.random() * 0.35), s: 0.7 + Math.random() * 0.6, v: 0.5 + Math.random() * 0.5 }));
    const rain = /chuva|garoa|tempestade/.test(k), snow = k === "neve";
    drops = Array.from({ length: rain ? (k === "garoa" ? 18 : 34) : snow ? 28 : 0 }, () => ({ x: Math.random() * W, y: Math.random() * H, v: 0.7 + Math.random() * 0.6, p: Math.random() * 6.28 }));
    stars = Array.from({ length: 16 }, () => ({ x: Math.random() * W, y: Math.random() * H * 0.7, r: 0.4 + Math.random() * 0.8, p: Math.random() * 6.28 }));
  }
  function cloud(x, y, s, dark) {
    const g = ctx.createLinearGradient(0, y - 12 * s, 0, y + 10 * s);
    g.addColorStop(0, dark ? "rgba(150,160,180,.95)" : "rgba(255,255,255,.98)");
    g.addColorStop(1, dark ? "rgba(95,105,125,.95)" : "rgba(214,226,240,.95)");
    ctx.fillStyle = g;
    ctx.beginPath();
    for (const [dx, dy, r] of [[0, 2, 9], [10, -4, 11], [22, 0, 9], [12, 5, 9], [-8, 5, 6], [30, 5, 6]]) {
      ctx.moveTo(x + (dx + r) * s, y + dy * s); ctx.arc(x + dx * s, y + dy * s, r * s, 0, 6.2832);
    }
    ctx.fill();
  }
  function draw(dt) {
    if (!W) return;
    const now = new Date();
    const phase = skyPhase(now.getHours(), isDay);
    const [a, b] = skyColors(phase, kind);
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, a); g.addColorStop(1, b);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const clear = !kind || /^(sol|lua)/.test(kind);
    if (phase === "noite") {
      if (clear) for (const s of stars) { s.p += 0.03 * dt; ctx.fillStyle = `rgba(255,255,255,${0.35 + 0.5 * Math.abs(Math.sin(s.p))})`; ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 6.2832); ctx.fill(); }
      if (clear || kind === "nuvem") {
        const mx = W * 0.74, my = H * 0.36, mr = Math.min(10, H * 0.17);
        const glow = ctx.createRadialGradient(mx, my, mr * 0.5, mx, my, mr * 3.2);
        glow.addColorStop(0, "rgba(255,244,205,.35)"); glow.addColorStop(1, "rgba(255,244,205,0)");
        ctx.fillStyle = glow; ctx.fillRect(0, 0, W, H);
        const { lit, waxing } = moonLight(moonPhase(now));
        ctx.save(); ctx.globalAlpha = kind === "nuvem" ? 0.45 : 1;
        ctx.beginPath(); ctx.arc(mx, my, mr, 0, 6.2832); ctx.clip();
        ctx.fillStyle = "#fff3c4"; ctx.fillRect(mx - mr, my - mr, mr * 2, mr * 2);
        ctx.globalCompositeOperation = "destination-out";
        const d = (2 * lit + 0.05) * mr;
        ctx.beginPath(); ctx.arc(mx + (waxing ? -d : d), my - mr * 0.15, mr * 1.05, 0, 6.2832); ctx.fill();
        ctx.restore();
      }
    } else if (clear) {
      const sx = W * 0.74, sy = H * 0.38, sr = Math.min(9, H * 0.16);
      const glow = ctx.createRadialGradient(sx, sy, sr * 0.6, sx, sy, sr * 4);
      glow.addColorStop(0, "rgba(255,236,150,.75)"); glow.addColorStop(1, "rgba(255,210,80,0)");
      ctx.fillStyle = glow; ctx.fillRect(0, 0, W, H);
      ctx.save(); ctx.translate(sx, sy); ctx.rotate(t * 0.15); ctx.strokeStyle = "rgba(255,226,120,.8)"; ctx.lineWidth = 1.4;
      for (let i = 0; i < 8; i++) { ctx.rotate(Math.PI / 4); ctx.beginPath(); ctx.moveTo(sr + 3, 0); ctx.lineTo(sr + 7 + Math.sin(t * 2 + i) * 1.5, 0); ctx.stroke(); }
      ctx.restore();
      ctx.fillStyle = "#ffd54f"; ctx.beginPath(); ctx.arc(sx, sy, sr, 0, 6.2832); ctx.fill();
    }
    // horizonte: morros ao longe (a cor segue a hora; brancos com neve)
    const snow = kind === "neve";
    ctx.fillStyle = phase === "noite" ? (snow ? "#7d8aa8" : "#1d3346") : snow ? "#eef4fa" : "#5f9c63";
    ctx.beginPath(); ctx.moveTo(0, H);
    for (let x = 0; x <= W; x += 6) ctx.lineTo(x, H * 0.84 - Math.sin(x / 19) * 3 - Math.sin(x / 7) * 1.2);
    ctx.lineTo(W, H); ctx.fill();
    const dark = /chuva|tempestade/.test(kind) || phase === "noite";
    for (const c of clouds) {
      c.x += (0.12 + wind * 0.012) * c.v * dt;
      if (c.x > W + 20) c.x = -45 * c.s;
      cloud(c.x, c.y, c.s, dark);
    }
    if (kind === "neblina") { ctx.fillStyle = "rgba(230,236,242,.45)"; ctx.fillRect(0, H * 0.45, W, H * 0.55); }
    const slant = Math.min(1.3, wind / 25);
    if (/chuva|garoa|tempestade/.test(kind)) {
      ctx.strokeStyle = "rgba(200,225,255,.85)"; ctx.lineWidth = kind === "garoa" ? 0.8 : 1.1; ctx.beginPath();
      for (const d of drops) {
        d.y += 3 * d.v * dt; d.x += slant * 1.2 * dt;
        if (d.y > H) { d.y = -6; d.x = Math.random() * W; } if (d.x > W) d.x -= W;
        ctx.moveTo(d.x, d.y); ctx.lineTo(d.x - slant * 2.5, d.y - 6);
      }
      ctx.stroke();
    } else if (snow) {
      ctx.fillStyle = "#fff";
      for (const d of drops) {
        d.p += 0.04 * dt; d.y += 0.45 * d.v * dt; d.x += (Math.sin(d.p) * 0.3 + slant * 0.5) * dt;
        if (d.y > H) { d.y = -3; d.x = Math.random() * W; } if (d.x > W) d.x -= W;
        ctx.beginPath(); ctx.arc(d.x, d.y, 0.8 + d.v * 0.8, 0, 6.2832); ctx.fill();
      }
    }
    if (kind === "tempestade") {
      if (flash <= 0 && Math.random() < 0.004 * dt) flash = 1;
      if (flash > 0) { ctx.fillStyle = `rgba(255,255,255,${0.6 * flash})`; ctx.fillRect(0, 0, W, H); flash -= 0.07 * dt; }
    }
  }
  function loop(now) {
    requestAnimationFrame(loop);
    if (document.visibilityState !== "visible" || now - last < 40) return;
    const dt = Math.min(4, (now - (last || now - 40)) / 16.7);
    last = now; t += 0.016 * dt;
    draw(dt);
  }
  new ResizeObserver(size).observe(canvas);
  return {
    set(data) {
      wx = data;
      const k = weatherKind(data.code, data.is_day !== false);
      wind = Number(data.wind_kmh) || 0;
      if (k !== kind || (data.is_day !== false) !== isDay) { kind = k; isDay = data.is_day !== false; seed(); }
      if (calm) draw(1);
    },
    start() { size(); if (calm) setInterval(() => draw(1), 60000); else requestAnimationFrame(loop); },
  };
}

function start() {
  const box = $("hdr-wx");
  if (!box) return;
  const sky = startSky($("hdr-sky"));
  sky.start();
  let alerts = [];
  function renderAlert() {
    const now = new Date();
    const a = alerts.find((x) => !x.fim || new Date(x.fim) > now);
    const el = $("hdr-alert");
    el.hidden = !a;
    if (a) { const l = weatherAlertLine(a, now); el.textContent = `${l.icon} ${l.title} · ${l.when || l.period}`; el.title = a.texto || ""; }
  }
  async function loadWeather() {
    try {
      const r = await fetch("/api/weather", { cache: "no-store" });
      if (!r.ok) throw new Error();
      const w = await r.json();
      $("hdr-temp").textContent = deg(w.temperature);
      $("hdr-desc").textContent = w.description || "";
      $("hdr-extra").textContent = extraLine(w);
      box.setAttribute("aria-label", `Tempo em ${w.city || "Lowell"}: ${deg(w.temperature)}, ${w.description || ""}`);
      box.classList.remove("sem-dados");
      sky.set(w);
    } catch { box.classList.add("sem-dados"); }
  }
  async function loadAlerts() {
    try { alerts = (await (await fetch("/api/clima/alertas", { cache: "no-store" })).json()).alertas || []; } catch { alerts = []; }
    renderAlert();
  }
  async function loadFx() {
    try {
      const d = await (await fetch("/api/usdbrl", { cache: "no-store" })).json();
      if (d.price == null) throw new Error();
      $("hdr-usd").textContent = formatMoney(d.price);
      const ch = formatChange(d.change_24h);
      $("hdr-usd-chg").textContent = d.change_24h != null ? ch.text : "";
      $("hdr-usd-chg").className = ch.cls;
    } catch { $("hdr-usd").textContent = "--"; }
  }
  const visible = () => document.visibilityState === "visible";
  loadWeather(); loadAlerts(); loadFx();
  setInterval(() => visible() && loadWeather(), 15 * 60 * 1000);
  setInterval(() => visible() && loadAlerts(), 5 * 60 * 1000);
  setInterval(() => visible() && loadFx(), 30 * 60 * 1000);
  setInterval(renderAlert, 60000);
  window.addEventListener("sexta:clima", loadAlerts);
  document.addEventListener("visibilitychange", () => { if (visible()) { loadWeather(); loadFx(); } });
}

if (typeof document !== "undefined") start();
