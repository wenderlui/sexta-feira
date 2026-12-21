// Fundo que segue o tempo real da cidade de casa (Lowell): chuva, neve com vento, nuvens passando,
// neblina, relâmpago na tempestade, estrelas na noite limpa e um brilho de sol de dia.
// Funciona em todos os temas, por cima do fundo do tema e por baixo dos quadros.
// 30 quadros por segundo no máximo, pausa com a tela apagada, e fica parado com "reduzir movimento".
// Liga/desliga: localStorage "sexta.wxbg" = "0" desliga.
import { weatherKind, moonPhase, moonLight } from "./weather-anim.js";

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function intensity(code) {
  const c = Number(code);
  if ([51, 61, 71, 80, 85].includes(c)) return 0.45;
  if ([53, 63, 73, 81, 56, 66, 77].includes(c)) return 0.75;
  if ([55, 65, 75, 82, 86, 57, 67, 95, 96, 99].includes(c)) return 1;
  return 0.6;
}

export function startWeatherBg() {
  if (document.getElementById("wx-bg")) return;
  const canvas = document.createElement("canvas");
  canvas.id = "wx-bg";
  canvas.setAttribute("aria-hidden", "true");
  document.body.prepend(canvas);
  const ctx = canvas.getContext("2d");
  let w = 0, h = 0, dpr = 1, kind = null, power = 0.6, wind = 0, parts = [], clouds = [], stars = [];
  let flash = 0, frame = 0, last = 0, t = 0, isDay = true;
  const on = () => { try { return localStorage.getItem("sexta.wxbg") !== "0"; } catch { return true; } };
  const ink = () => (document.documentElement.dataset.theme === "claro" ? "40, 70, 110" : "220, 235, 255");

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = window.innerWidth; h = window.innerHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    seed();
  }

  function seed() {
    parts = []; clouds = []; stars = [];
    if (!kind) return;
    const area = (w * h) / (1024 * 768);
    if (/chuva|garoa|tempestade/.test(kind)) {
      const n = Math.round((kind === "garoa" ? 70 : 160) * power * area);
      for (let i = 0; i < n; i++) parts.push({ x: Math.random() * w, y: Math.random() * h, v: 9 + Math.random() * 7, l: 10 + Math.random() * 14 });
    } else if (kind === "neve") {
      const n = Math.round(130 * power * area);
      for (let i = 0; i < n; i++) parts.push({ x: Math.random() * w, y: Math.random() * h, v: 0.6 + Math.random() * 1.2, r: 1 + Math.random() * 2.4, p: Math.random() * 6.28 });
    }
    if (/nuvem|chuva|garoa|tempestade|neve|neblina/.test(kind)) {
      const n = kind === "sol-nuvem" || kind === "lua-nuvem" ? 3 : 6;
      for (let i = 0; i < n; i++) clouds.push({ x: Math.random() * w, y: h * (0.04 + Math.random() * 0.3), s: 120 + Math.random() * 200, v: 0.08 + Math.random() * 0.15 });
    }
    if (/lua/.test(kind) || (!isDay && kind === "nuvem")) for (let i = 0; i < Math.round(80 * area); i++) stars.push({ x: Math.random() * w, y: Math.random() * h * 0.7, r: Math.random() * 1.3 + 0.3, p: Math.random() * 6.28 });
  }

  // Lua no vão vazio entre o nome e o relógio; se a tela for estreita e não couber, fica sem lua.
  function moonSpot() {
    const name = document.querySelector(".brand-name");
    if (!name) return null;
    const range = document.createRange(); // largura do texto, não da coluna inteira
    range.selectNodeContents(name);
    const brand = range.getBoundingClientRect();
    const clock = document.getElementById("clock-time")?.getBoundingClientRect();
    if (!brand || !clock || !clock.width) return null;
    const gap = clock.left - brand.right; // muda com a largura dos números do relógio
    const r = Math.min(22, (gap - 16) / 2);
    if (r < 11) return null; // telas de 1024: com 00:00 o vão fica ~42 px (r = 13)
    return { x: brand.right + gap / 2, y: Math.max(r + 6, clock.top + clock.height * 0.45), r };
  }

  // Noite: céu escurecendo de cima para baixo e a lua na fase do dia (escondida atrás de nuvem fechada).
  function drawNight() {
    const light = document.documentElement.dataset.theme === "claro";
    if (!light) {
      const g = ctx.createLinearGradient(0, 0, 0, h * 0.75);
      g.addColorStop(0, "rgba(6, 12, 38, 0.55)"); g.addColorStop(1, "rgba(6, 12, 38, 0)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, w, h * 0.75);
    }
    if (!/lua|nuvem|neblina/.test(kind)) return; // chuva, neve e tempestade: sem lua
    const veil = kind === "nuvem" || kind === "neblina" ? 0.3 : 1;
    const spot = moonSpot();
    if (!spot) return;
    const { x, y, r } = spot;
    const glow = ctx.createRadialGradient(x, y, r * 0.6, x, y, r * 4);
    glow.addColorStop(0, `rgba(255, 244, 205, ${(light ? 0.18 : 0.22) * veil})`); glow.addColorStop(1, "rgba(255, 244, 205, 0)");
    ctx.fillStyle = glow; ctx.fillRect(x - r * 4, y - r * 4, r * 8, r * 8);
    const { lit, waxing } = moonLight(moonPhase());
    ctx.save();
    ctx.globalAlpha = (light ? 0.5 : 0.85) * veil;
    ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.clip();
    ctx.fillStyle = light ? "#c9b77a" : "#fff3c4"; ctx.fillRect(x - r, y - r, r * 2, r * 2);
    // sombra da fase: um círculo que desliza para o lado conforme a lua cresce
    ctx.globalCompositeOperation = "destination-out";
    const d = (2 * lit + 0.05) * r;
    ctx.beginPath(); ctx.arc(x + (waxing ? -d : d), y - r * 0.15, r * 1.05, 0, 6.2832); ctx.fill();
    ctx.restore();
  }

  function draw(dt) {
    ctx.clearRect(0, 0, w, h);
    if (!kind || !on()) return;
    const c = ink();
    if (!isDay) drawNight();
    if (kind === "sol" || kind === "sol-nuvem") {  // brilho do sol no canto
      const g = ctx.createRadialGradient(w * 0.88, h * 0.05, 0, w * 0.88, h * 0.05, Math.max(w, h) * 0.55);
      g.addColorStop(0, `rgba(255, 214, 120, ${0.16 + 0.03 * Math.sin(t / 2)})`); g.addColorStop(1, "rgba(255, 214, 120, 0)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    }
    for (const s of stars) { s.p += 0.02 * dt; ctx.fillStyle = `rgba(${c}, ${0.25 + 0.35 * (0.5 + 0.5 * Math.sin(s.p))})`; ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 6.28); ctx.fill(); }
    for (const cl of clouds) {  // nuvens: manchas suaves passando devagar com o vento
      cl.x += (cl.v + wind * 0.02) * dt; if (cl.x - cl.s > w) cl.x = -cl.s; if (cl.x + cl.s < 0) cl.x = w + cl.s;
      const g = ctx.createRadialGradient(cl.x, cl.y, 0, cl.x, cl.y, cl.s);
      const a = kind === "tempestade" ? 0.16 : 0.09;
      g.addColorStop(0, `rgba(${c}, ${a})`); g.addColorStop(1, `rgba(${c}, 0)`);
      ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(cl.x, cl.y, cl.s, cl.s * 0.45, 0, 0, 6.28); ctx.fill();
    }
    if (kind === "neblina") {
      for (let i = 0; i < 4; i++) {
        const y = h * (0.35 + i * 0.17) + Math.sin(t / 3 + i) * 12;
        const g = ctx.createLinearGradient(0, y - 60, 0, y + 60);
        g.addColorStop(0, `rgba(${c}, 0)`); g.addColorStop(0.5, `rgba(${c}, 0.08)`); g.addColorStop(1, `rgba(${c}, 0)`);
        ctx.fillStyle = g; ctx.fillRect(0, y - 60, w, 120);
      }
    }
    if (/chuva|garoa|tempestade/.test(kind)) {
      ctx.strokeStyle = `rgba(${c}, ${kind === "garoa" ? 0.22 : 0.3})`; ctx.lineWidth = kind === "garoa" ? 0.8 : 1.1;
      ctx.beginPath();
      const slant = wind * 0.06;
      for (const p of parts) {
        p.y += p.v * dt; p.x += slant * p.v * 0.15 * dt;
        if (p.y > h) { p.y = -p.l; p.x = Math.random() * w; }
        if (p.x > w) p.x -= w; if (p.x < 0) p.x += w;
        ctx.moveTo(p.x, p.y); ctx.lineTo(p.x + slant * 2, p.y + p.l);
      }
      ctx.stroke();
    } else if (kind === "neve") {
      ctx.fillStyle = `rgba(${c}, 0.75)`;
      for (const p of parts) {
        p.p += 0.02 * dt; p.y += p.v * dt; p.x += (Math.sin(p.p) * 0.5 + wind * 0.03) * dt;
        if (p.y > h + 4) { p.y = -4; p.x = Math.random() * w; }
        if (p.x > w + 4) p.x = -4; if (p.x < -4) p.x = w + 4;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.28); ctx.fill();
      }
    }
    if (kind === "tempestade") {  // relâmpago: um clarão a cada 8–20 s
      if (flash <= 0 && Math.random() < 0.0025 * dt) flash = 1;
      if (flash > 0) { ctx.fillStyle = `rgba(255, 255, 255, ${0.18 * flash})`; ctx.fillRect(0, 0, w, h); flash -= 0.08 * dt; }
    }
  }

  function step(now = performance.now()) {
    frame = requestAnimationFrame(step);
    if (now - last < 33) return;
    const dt = Math.min(4, (now - (last || now - 33)) / 16.7);
    last = now; t += 0.016 * dt;
    draw(dt);
  }

  function apply(data) {
    if (!data || data.code == null) return;
    const k = weatherKind(data.code, data.is_day !== false);
    wind = Number(data.wind_kmh) || 0;
    const dayNow = data.is_day !== false;
    if (dayNow !== isDay) { isDay = dayNow; kind = null; } // troca dia/noite: refaz estrelas
    const p = intensity(data.code);
    document.documentElement.dataset.wx = k;
    window.sextaWeatherNow = { kind: k, temp: data.temperature, code: data.code, wind, isDay: data.is_day !== false };
    window.dispatchEvent(new CustomEvent("sexta:wx", { detail: window.sextaWeatherNow }));
    if (k !== kind || p !== power) { kind = k; power = p; seed(); }
    if (reduceMotion) draw(1);
  }

  async function load() {
    try {
      const r = await fetch("/api/weather", { cache: "no-store" });
      if (r.ok) apply(await r.json());
    } catch { /* sem rede: fica o último */ }
  }

  const box = document.getElementById("wxbg-toggle");
  if (box) {
    box.checked = on();
    box.addEventListener("change", () => { try { localStorage.setItem("sexta.wxbg", box.checked ? "1" : "0"); } catch { /* modo privado */ } draw(1); });
  }
  resize();
  window.addEventListener("resize", resize);
  window.addEventListener("storage", (e) => { if (e.key === "sexta.wxbg") draw(1); });
  load();
  setInterval(() => { if (document.visibilityState === "visible") load(); }, 15 * 60 * 1000);
  if (reduceMotion) return;
  step();
  document.addEventListener("visibilitychange", () => {
    cancelAnimationFrame(frame);
    if (document.visibilityState === "visible") { last = 0; load(); step(); }
  });
}

startWeatherBg();
