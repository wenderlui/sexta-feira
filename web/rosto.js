// Rosto da Sexta-feira: peça central opcional do painel. Reage à voz (ouvindo, pensando, falando),
// ao tempo de Lowell (sol, chuva, neve, frio) e a avisos chamativos (preço, carro, câmera, encomenda…):
// quando chega algo importante ela arregala os olhos, muda de cor e mostra o ícone até você tocar.

const ALERT_SECONDS = 20;        // cara de surpresa
const BADGE_SECONDS = 15 * 60;   // depois fica só o ícone piscando devagar, até tocar no rosto

export const ALERTS = {
  cripto: { icon: "📈", rgb: "64, 224, 160", nome: "cripto" },
  aave: { icon: "🚨", rgb: "255, 82, 82", nome: "Aave" },
  carro: { icon: "🚗", rgb: "255, 184, 77", nome: "carro" },
  clima: { icon: "⛈️", rgb: "120, 170, 255", nome: "tempo" },
  camera: { icon: "📷", rgb: "190, 120, 255", nome: "câmera" },
  encomenda: { icon: "📦", rgb: "120, 220, 120", nome: "encomenda" },
  lembrete: { icon: "⏰", rgb: "255, 214, 90", nome: "lembrete" },
  casa: { icon: "🏠", rgb: "120, 200, 255", nome: "casa" },
  pergunta: { icon: "❓", rgb: "54, 214, 255", nome: "pergunta" },
  memoria: { icon: "🧠", rgb: "255, 140, 200", nome: "memória" },
};
// recados comuns (nota, foto, link) só fazem um aceno, sem arregalar os olhos
const QUIET = new Set(["nota", "foto", "link"]);

/** Expressão alvo do rosto. Puro, para testar: o desenho só interpola até ela. */
export function faceTarget({ state = "idle", level = 0, wx = null, hour = 12, alert = null, t = 0 } = {}) {
  const f = { eyeH: 24, eyeW: 18, gazeX: 0, gazeY: 0, smile: 0.35, open: 0, brow: 0, spin: 1, glow: 0.35, shiver: 0, rgb: null };
  const kind = wx?.kind || "";
  const temp = wx?.temp;
  if (alert && !alert.calmo) {
    return { ...f, eyeH: 32, eyeW: 21, smile: 0.1, open: 0.45, brow: 1, spin: 4, glow: 0.9, rgb: alert.rgb };
  }
  if (state === "speaking") {
    const talk = Math.abs(Math.sin(t * 13)) * 0.6 + Math.abs(Math.sin(t * 7.3)) * 0.4;
    return { ...f, smile: 0.35, open: 0.12 + talk * 0.38, glow: 0.55 + talk * 0.25, spin: 1.6 };
  }
  if (state === "listening") {
    return { ...f, eyeH: 27, smile: 0.25, glow: 0.45 + Math.min(1, level) * 0.5, spin: 1.3 + level * 3, gazeY: -1 };
  }
  if (state === "thinking") {
    return { ...f, eyeH: 20, gazeX: Math.sin(t * 2.2) * 5, gazeY: -4, smile: 0.05, spin: 3, glow: 0.5 };
  }
  // em espera: o tempo manda no humor
  if (/chuva|garoa/.test(kind)) Object.assign(f, { smile: 0.05, gazeY: 3, eyeH: 21 });
  else if (kind === "tempestade") Object.assign(f, { smile: -0.3, brow: -1, eyeH: 22 });
  else if (kind === "neve") Object.assign(f, { smile: 0.55, eyeH: 22 });
  else if (kind === "neblina") Object.assign(f, { eyeH: 13, smile: 0.15 });
  else if (/^sol/.test(kind)) Object.assign(f, { smile: kind === "sol" ? 0.7 : 0.5 });
  else if (/nublado|nuvem/.test(kind)) f.smile = 0.25;
  if (temp != null && temp <= -5) { f.shiver = Math.min(1, (-5 - temp) / 10 + 0.3); f.rgb = "150, 200, 255"; }
  else if (temp != null && temp >= 30) f.rgb = "255, 170, 90";
  if (hour >= 23 || hour < 6) Object.assign(f, { eyeH: 5, smile: 0.12, spin: 0.4, glow: 0.2, gazeY: 2 });
  if (alert?.calmo) { f.glow = 0.45 + 0.25 * Math.abs(Math.sin(t * 1.5)); f.rgb = alert.rgb; }
  return f;
}

/** Frase embaixo do rosto quando nada está acontecendo. */
export function idleLine(wx, hour, nome = "Wender") {
  const cumpr = hour < 5 ? "Boa madrugada" : hour < 12 ? "Bom dia" : hour < 18 ? "Boa tarde" : "Boa noite";
  if (!wx || wx.temp == null) return `${cumpr}, ${nome}.`;
  const desc = { sol: "céu limpo", lua: "céu limpo", "sol-nuvem": "algumas nuvens", "lua-nuvem": "algumas nuvens",
    nublado: "nublado", nuvem: "céu encoberto", garoa: "garoa", chuva: "chuva", neve: "neve", neblina: "neblina", tempestade: "tempestade" }[wx.kind] || "";
  const frio = wx.temp <= -5 ? " Agasalhe-se bem." : "";
  return `${cumpr}, ${nome}. ${Math.round(wx.temp)} °C${desc ? ` e ${desc}` : ""} lá fora.${frio}`;
}

const lerp = (a, b, k) => a + (b - a) * k;

function mount(box) {
  const NS = "http://www.w3.org/2000/svg";
  box.innerHTML = `<svg viewBox="-100 -100 200 200" aria-hidden="true">
    <defs>
      <radialGradient id="fc-core" cx="50%" cy="42%" r="60%">
        <stop offset="0%" class="fc-s0"/><stop offset="70%" class="fc-s1"/><stop offset="100%" class="fc-s2"/>
      </radialGradient>
      <filter id="fc-glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" result="b"/>
        <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    </defs>
    <g class="fc-wx"></g>
    <circle class="fc-ring fc-r1" r="93"/>
    <circle class="fc-ring fc-r2" r="85"/>
    <circle class="fc-halo" r="76"/>
    <g class="fc-head">
      <circle class="fc-core" r="70" fill="url(#fc-core)"/>
      <g filter="url(#fc-glow)" class="fc-feat">
        <path class="fc-brow fc-bl"/><path class="fc-brow fc-br"/>
        <rect class="fc-eye fc-el" rx="9"/><rect class="fc-eye fc-er" rx="9"/>
        <path class="fc-mouth"/>
      </g>
    </g>
    <text class="fc-badge" x="52" y="-50" text-anchor="middle"></text>
  </svg>`;
  const q = (s) => box.querySelector(s);
  return { NS, svg: q("svg"), wx: q(".fc-wx"), r1: q(".fc-r1"), r2: q(".fc-r2"), halo: q(".fc-halo"), head: q(".fc-head"),
    el: q(".fc-el"), er: q(".fc-er"), bl: q(".fc-bl"), br: q(".fc-br"), mouth: q(".fc-mouth"), badge: q(".fc-badge") };
}

function startHud(box, say, meta) {
  const ac = new AbortController();
  const sig = { signal: ac.signal };
  const parts = mount(box);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const cur = faceTarget();
  let alert = null, wx = window.sextaWeatherNow || null, particles = [], wxKind = "";
  let blinkAt = performance.now() + 3000, blinkEnd = 0, rot1 = 0, rot2 = 0, last = 0, frame = 0;

  function setParticles() {
    const k = wx?.kind || "";
    if (k === wxKind) return;
    wxKind = k;
    parts.wx.innerHTML = "";
    const n = /chuva|garoa|tempestade/.test(k) ? 14 : k === "neve" ? 16 : /^sol/.test(k) ? 12 : /lua/.test(k) ? 8 : 0;
    particles = Array.from({ length: n }, (_, i) => {
      const el = document.createElementNS(parts.NS, /^sol/.test(k) ? "line" : k === "neve" || /lua/.test(k) ? "circle" : "line");
      el.setAttribute("class", `fc-p fc-p-${/^sol/.test(k) ? "sol" : k === "neve" ? "neve" : /lua/.test(k) ? "estrela" : "chuva"}`);
      parts.wx.append(el);
      return { el, a: (i / n) * Math.PI * 2, x: (Math.random() * 2 - 1) * 95, y: Math.random() * 200 - 100, v: 0.6 + Math.random() * 0.8 };
    });
  }

  function drawParticles(dt, t) {
    const k = wxKind;
    for (const p of particles) {
      if (/^sol/.test(k)) {
        const a = p.a + t * 0.15, r1 = 88, r2 = 97 + Math.sin(t * 2 + p.a * 3) * 2;
        p.el.setAttribute("x1", (Math.cos(a) * r1).toFixed(1)); p.el.setAttribute("y1", (Math.sin(a) * r1).toFixed(1));
        p.el.setAttribute("x2", (Math.cos(a) * r2).toFixed(1)); p.el.setAttribute("y2", (Math.sin(a) * r2).toFixed(1));
      } else if (/lua/.test(k)) {
        p.el.setAttribute("cx", p.x.toFixed(1)); p.el.setAttribute("cy", (p.y * 0.95).toFixed(1));
        p.el.setAttribute("r", (0.8 + Math.abs(Math.sin(t * p.v * 2 + p.a)) * 1.2).toFixed(2));
      } else {
        const fall = k === "neve" ? 0.5 : 3.2;
        p.y += fall * p.v * dt;
        if (k === "neve") p.x += Math.sin(t + p.a) * 0.3 * dt;
        if (p.y > 100) { p.y = -100; p.x = (Math.random() * 2 - 1) * 95; }
        if (k === "neve") { p.el.setAttribute("cx", p.x.toFixed(1)); p.el.setAttribute("cy", p.y.toFixed(1)); p.el.setAttribute("r", (1 + p.v).toFixed(1)); }
        else { p.el.setAttribute("x1", p.x.toFixed(1)); p.el.setAttribute("y1", p.y.toFixed(1)); p.el.setAttribute("x2", (p.x - 1.5).toFixed(1)); p.el.setAttribute("y2", (p.y + 7).toFixed(1)); }
      }
    }
  }

  function draw(now) {
    const dt = Math.min(4, (now - (last || now - 33)) / 16.7);
    last = now;
    const t = now / 1000;
    if (alert && (Date.now() - alert.desde) / 1000 > ALERT_SECONDS) alert.calmo = true;
    if (alert && (Date.now() - alert.desde) / 1000 > BADGE_SECONDS) clearAlert();
    const target = faceTarget({ state: document.body.dataset.state || "idle", level: window.sexta?.level || 0, wx,
      hour: new Date().getHours(), alert, t });
    const k = calm ? 1 : Math.min(1, 0.18 * dt);
    for (const key of ["eyeH", "eyeW", "gazeX", "gazeY", "smile", "open", "brow", "spin", "glow", "shiver"]) cur[key] = lerp(cur[key], target[key], k);
    box.style.setProperty("--face-rgb", target.rgb || "var(--accent-rgb)");
    // piscar: a cada 3–6 s (não pisca de olhos fechados nem na surpresa)
    if (now > blinkAt) { blinkEnd = now + 130; blinkAt = now + 3000 + Math.random() * 3000; }
    const eyeH = now < blinkEnd && !(alert && !alert.calmo) ? 2 : cur.eyeH;
    const jx = cur.shiver > 0.05 ? Math.sin(t * 60) * cur.shiver * 1.2 : 0;
    parts.head.setAttribute("transform", `translate(${jx.toFixed(2)} ${(Math.sin(t * 1.2) * 1.5).toFixed(2)})`);
    const ex = 24, ey = -10 + cur.gazeY;
    for (const [el, sx] of [[parts.el, -1], [parts.er, 1]]) {
      el.setAttribute("x", (sx * ex - cur.eyeW / 2 + cur.gazeX).toFixed(1));
      el.setAttribute("y", (ey - eyeH / 2).toFixed(1));
      el.setAttribute("width", cur.eyeW.toFixed(1));
      el.setAttribute("height", Math.max(2, eyeH).toFixed(1));
      el.setAttribute("rx", Math.min(9, eyeH / 2).toFixed(1));
    }
    // sobrancelhas: só aparecem na surpresa (para cima) ou na tempestade (preocupada)
    const b = cur.brow, by = ey - cur.eyeH / 2 - 9 - Math.max(0, b) * 5;
    const tilt = b < 0 ? -b * 6 : 0; // preocupada: a ponta de dentro sobe
    for (const [el, sx] of [[parts.bl, -1], [parts.br, 1]]) {
      el.setAttribute("d", `M${sx * (ex + 11)} ${by.toFixed(1)} L${sx * (ex - 11)} ${(by - tilt).toFixed(1)}`);
      el.style.opacity = Math.min(1, Math.abs(b)).toFixed(2);
    }
    // boca: curva (sorriso/tristeza) que abre quando fala ou se espanta
    const mw = 22 - cur.open * 8, my = 26, c = cur.smile * 12, o = cur.open * 22;
    parts.mouth.setAttribute("d", `M${-mw} ${my} Q0 ${(my + c + o).toFixed(1)} ${mw} ${my} Q0 ${(my + c - o * 0.15).toFixed(1)} ${-mw} ${my}Z`);
    rot1 = (rot1 + 0.25 * cur.spin * dt) % 360; rot2 = (rot2 - 0.15 * cur.spin * dt) % 360;
    parts.r1.setAttribute("transform", `rotate(${rot1.toFixed(1)})`);
    parts.r2.setAttribute("transform", `rotate(${rot2.toFixed(1)})`);
    parts.halo.style.opacity = cur.glow.toFixed(2);
    parts.halo.setAttribute("r", (74 + cur.glow * 6 + (window.sexta?.level || 0) * 8).toFixed(1));
    drawParticles(dt, t);
  }

  const shown = () => document.visibilityState === "visible" && document.body.dataset.page === "widgets"
    && box.closest("[data-w]")?.offsetParent !== null;
  function loop(now) {
    frame = requestAnimationFrame(loop);
    if (now - last < 33 || !shown()) return; // ~30 quadros por segundo, e nada quando está escondido
    draw(now);
  }

  function line() {
    if (alert) { say.textContent = alert.texto; say.dataset.tipo = alert.tipo; return; }
    delete say.dataset.tipo;
    const st = document.body.dataset.state;
    say.textContent = st === "listening" ? "Estou ouvindo…" : st === "thinking" ? "Pensando…" : st === "speaking" ? "" : idleLine(wx, new Date().getHours());
  }
  function clearAlert() { alert = null; parts.badge.textContent = ""; meta.textContent = ""; line(); }

  window.addEventListener("sexta:recado", (e) => {
    const n = e.detail || {};
    const a = ALERTS[n.tipo];
    if (!a || QUIET.has(n.tipo)) { // recado comum: só um aceno de olhos
      blinkEnd = performance.now() + 130;
      return;
    }
    alert = { ...a, tipo: n.tipo, texto: String(n.texto || "").slice(0, 160), desde: Date.now(), calmo: false };
    parts.badge.textContent = a.icon;
    meta.textContent = `● ${a.nome.toUpperCase()}`;
    line();
  }, sig);
  box.addEventListener("click", () => { if (alert) clearAlert(); else { blinkEnd = performance.now() + 130; line(); } }, sig);
  window.addEventListener("sexta:wx", (e) => { wx = e.detail; setParticles(); line(); }, sig);
  const mo = new MutationObserver(line);
  mo.observe(document.body, { attributes: true, attributeFilter: ["data-state"] });
  const iv = setInterval(line, 60000);
  setParticles(); line();
  let calmIv = 0;
  if (calm) { draw(performance.now()); calmIv = setInterval(() => shown() && draw(performance.now()), 1000); }
  else frame = requestAnimationFrame(loop);
  document.addEventListener("visibilitychange", () => { last = 0; }, sig);
  return () => { ac.abort(); mo.disconnect(); clearInterval(iv); clearInterval(calmIv); cancelAnimationFrame(frame); box.innerHTML = ""; if (meta) meta.textContent = ""; };
}

/** Mascote (desenho, padrão) ou rosto futurista: escolhido nas opções do widget, por aparelho. */
function start() {
  const box = document.getElementById("w-face");
  if (!box) return;
  const say = document.getElementById("w-face-say");
  const meta = document.getElementById("w-face-meta");
  let stop = null, current = "";
  const style = () => (window.sextaLayout?.opt?.("sexta")?.estilo) || "mascote";
  async function mount() {
    const want = style();
    if (want === current) return;
    current = want;
    stop?.();
    if (want === "hud") { box.classList.remove("is-mascot"); stop = startHud(box, say, meta); return; }
    try {
      const m = await import("./mascote.js");
      if (current !== "mascote") return;
      stop = m.startMascot({ box, say, meta, ALERTS, idleLine });
    } catch (e) { console.warn("Mascote não carregou:", e); current = "hud"; stop = startHud(box, say, meta); }
  }
  window.addEventListener("sexta:layout", (e) => { if (e.detail === "sexta" || e.detail === "all") mount(); });
  mount();
}

if (typeof document !== "undefined") start();
