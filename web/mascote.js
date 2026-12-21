// Mascote da Sexta-feira: uma raposa (personagem original, não é de nenhum desenho) que mora numa sala
// aconchegante com uma janela grande. A cena é pintada em camadas, no estilo de cenário de anime:
// lá fora o céu segue o tempo real de Lowell (sol com raios, nuvens com volume andando com o vento,
// chuva com gotas escorrendo no vidro, neve acumulando no peitoril, neblina, tempestade com raio),
// a hora (manhã rosada, dia, fim de tarde alaranjado, noite com lua na fase certa, estrelas e Via Láctea)
// e a época (Natal). Ao fundo: montanhas, floresta, rio e as fábricas de tijolo de Lowell com janelas
// acesas e fumaça nas chaminés. Dentro: luz da janela no chão com poeirinha, luminária à noite,
// relógio de parede com a hora de verdade, caneca soltando vapor, árvore de Natal piscando.
// A raposa reage à voz (orelhas em pé ouvindo, olha para cima pensando, boca mexendo ao falar),
// aos avisos (pula com o ícone do aviso), ao toque (carinho) e ao frio (cachecol, tremidinha).
// De madrugada cochila sentadinha.

import { moonPhase, moonLight, isChristmas, skyPhase, skyColors } from "./weather-anim.js";
export { isChristmas, skyPhase, skyColors };

const ALERT_SECONDS = 20;
const BADGE_SECONDS = 15 * 60;

// ------------------------------------------------------------------ partes puras (testadas)
/** O que o mascote está fazendo agora. */
export function mascotMood({ state = "idle", hour = 12, alert = null, petUntil = 0, wakeUntil = 0, now = 0, t = 0, wx = null } = {}) {
  const m = { pose: "sit", eyes: "open", ear: 0, earWiggle: 0, tilt: 0, headY: 0, tail: 0.45, tailSpeed: 1.6, mouth: 0,
    bounce: 0, shiver: 0, bubble: "", zz: false, gaze: 0, smile: 0.5 };
  const kind = wx?.kind || "";
  if ((wx?.wind || 0) >= 25) m.earWiggle = 1;
  if (wx?.temp != null && wx.temp <= -5) m.shiver = Math.min(1, 0.3 + (-5 - wx.temp) / 12);
  if (alert && !alert.calmo) {
    return { ...m, eyes: "wide", ear: -10, bounce: Math.abs(Math.sin(t * 6)) * 7, tail: 1, tailSpeed: 7, bubble: `${alert.icon}!`, smile: 0.2 };
  }
  if (petUntil > now) {
    return { ...m, eyes: "happy", bounce: Math.abs(Math.sin(t * 8)) * 4, tail: 1.1, tailSpeed: 9, tilt: Math.sin(t * 3) * 6, ear: 6, smile: 1 };
  }
  if (state === "speaking") {
    const talk = Math.abs(Math.sin(t * 13)) * 0.6 + Math.abs(Math.sin(t * 7.3)) * 0.4;
    return { ...m, mouth: 0.25 + talk * 0.75, tail: 0.6, tailSpeed: 2.5, tilt: Math.sin(t * 1.7) * 3 };
  }
  if (state === "listening") return { ...m, ear: -12, tilt: 9, eyes: "wide", tail: 0.7, tailSpeed: 3, earWiggle: 0 };
  if (state === "thinking") return { ...m, gaze: -1, tilt: -7, tail: 0.25, tailSpeed: 1, bubble: "…", smile: 0.2 };
  if ((hour >= 23 || hour < 6) && now >= wakeUntil) {
    return { ...m, pose: "sleep", eyes: "closed", headY: 7, tilt: -12, ear: 22, tail: 0.12, tailSpeed: 0.6, zz: true, earWiggle: 0, smile: 0.3 };
  }
  if (/chuva|garoa|tempestade/.test(kind)) Object.assign(m, { ear: kind === "tempestade" ? 16 : 7, gaze: 1, smile: kind === "tempestade" ? -0.4 : 0.1, tail: 0.25 });
  else if (kind === "neve") Object.assign(m, { gaze: 1, smile: 0.9, tail: 0.7, tailSpeed: 2.4 });
  else if (/^sol/.test(kind)) Object.assign(m, { smile: 0.9, tail: 0.6 });
  else if (kind === "neblina") Object.assign(m, { eyes: "squint", smile: 0.3 });
  return m;
}

/** Onde fica cada coisa na sala, em unidades da cena (altura 200; a largura acompanha o formato do quadro). */
export function sceneLayout(cw, ch) {
  const ratio = cw / Math.max(1, ch);
  let W = 200 * ratio, H = 200;
  if (W < 270) { W = 270; H = 270 / ratio; } // quadro alto (iPad em pé, celular): sobra parede e chão
  if (W > 560) { W = 560; H = 560 / ratio; } // quadro bem largo: aproxima e corta o teto
  // H > 200: espaço extra vai mais para o teto; H < 200: o chão fica (a raposa inteira) e o teto sai
  const oy = H >= 200 ? (H - 200) * 0.55 : H - 194;
  const x0 = Math.round(W * 0.055), x1 = Math.round(x0 + Math.max(140, Math.min(W * 0.5, 210)));
  const fox = { x: Math.round(x1 + (W - x1) * 0.38), y: 181, s: 0.9 };
  return { W, H, oy, win: { x0, x1, y0: Math.round(Math.max(22, -oy + 16)), y1: 116 }, fox, tree: { x: W - 30, y: 186 }, clock: { x: W - 32, y: 38 },
    lamp: { x: fox.x - 6, y: 38 }, scale: cw / W };
}

const PETS = ["Hehe! 💛", "Oi, Wender!", "Mais carinho!", "Ronron…", "Gostei! ✨"];

// ------------------------------------------------------------------ utilidades de cor e desenho
function hex(c) { const n = parseInt(c.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function mix(a, b, t) {
  const A = hex(a), B = hex(b);
  return `#${A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}
function rgba(c, a) { const [r, g, b] = hex(c); return `rgba(${r},${g},${b},${a})`; }
function rng(seed) { // mulberry32: o cenário fica igual a cada redesenho
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function layer(w, h) { const c = document.createElement("canvas"); c.width = Math.max(1, w); c.height = Math.max(1, h); return c; }
function rr(ctx, x, y, w, h, r) { ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h); }
function glow(ctx, x, y, r, color, a) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, rgba(color, a)); g.addColorStop(1, rgba(color, 0));
  ctx.fillStyle = g; ctx.fillRect(x - r, y - r, r * 2, r * 2);
}

// paleta da raposa (cel shading: base, sombra, luz) — muda com a luz do ambiente
const FUR = { base: "#e9883f", shade: "#b85d2c", light: "#f8b46e", cream: "#fff3e2", creamShade: "#e6c9a8",
  dark: "#3d2419", line: "#4a2716", inner: "#f3b9a2", gem: "#38b6ff", gemLight: "#bff0ff", iris: "#1f7fb8", iris2: "#7fe0ff", tip: "#8ff6ff" };

// ------------------------------------------------------------------ raposa (desenhada uma vez como Path2D)
const PATH = (() => {
  if (typeof Path2D === "undefined") return null;
  const p = (d) => new Path2D(d);
  return {
    tail: p("M10 -10 C30 -6 50 -18 54 -40 C58 -60 48 -80 30 -88 C22 -91 14 -88 16 -82 C30 -74 36 -60 32 -44 C28 -30 18 -24 6 -24 Z"),
    tailTip: p("M30 -88 C22 -91 14 -88 16 -82 C24 -77 30 -70 33 -62 C40 -64 46 -70 48 -74 C44 -82 38 -86 30 -88 Z"),
    tailShade: p("M54 -40 C50 -18 30 -6 10 -10 L8 -18 C26 -16 40 -26 44 -42 Z"),
    body: p("M-13 -60 C-25 -50 -33 -26 -28 -6 C-24 1 24 1 28 -6 C33 -26 25 -50 13 -60 Z"),
    bodyShade: p("M6 -60 C22 -50 30 -28 26 -6 L34 -6 L34 -64 Z"),
    hauL: p("M-36 -4 C-38 -20 -30 -30 -20 -28 C-12 -26 -12 -10 -16 -2 C-22 2 -32 2 -36 -4 Z"),
    hauR: p("M36 -4 C38 -20 30 -30 20 -28 C12 -26 12 -10 16 -2 C22 2 32 2 36 -4 Z"),
    pawBackL: p("M-38 -1 C-39 -6 -33 -8 -26 -7 C-21 -6 -20 -1 -23 1 C-28 2 -36 2 -38 -1 Z"),
    pawBackR: p("M38 -1 C39 -6 33 -8 26 -7 C21 -6 20 -1 23 1 C28 2 36 2 38 -1 Z"),
    legL: p("M-14 -42 C-15 -30 -15 -14 -15 -4 C-15 0 -5 0 -5 -4 C-5 -16 -5 -30 -6 -42 Z"),
    legR: p("M14 -42 C15 -30 15 -14 15 -4 C15 0 5 0 5 -4 C5 -16 5 -30 6 -42 Z"),
    sockL: p("M-15 -13 C-15 -8 -15 -5 -15 -3 C-15 1 -5 1 -5 -3 C-5 -6 -5 -9 -5 -13 C-8 -11 -12 -11 -15 -13 Z"),
    sockR: p("M15 -13 C15 -8 15 -5 15 -3 C15 1 5 1 5 -3 C5 -6 5 -9 5 -13 C8 -11 12 -11 15 -13 Z"),
    ruff: p("M-17 -62 C-22 -52 -18 -44 -12 -42 L-16 -38 C-9 -36 -7 -31 -5 -28 L0 -21 L5 -28 C7 -31 9 -36 16 -38 L12 -42 C18 -44 22 -52 17 -62 Z"),
    ruffShade: p("M4 -60 C14 -56 18 -48 12 -42 L16 -38 C9 -36 7 -31 5 -28 L0 -21 L2 -30 C8 -36 12 -46 4 -60 Z"),
    head: p("M0 -100 C14 -100 23 -92 24 -82 C25 -78 27 -75 31 -71 L23 -69 C25 -66 27 -64 28 -61 L16 -60 C10 -56 -10 -56 -16 -60 L-28 -61 C-27 -64 -25 -66 -23 -69 L-31 -71 C-27 -75 -25 -78 -24 -82 C-23 -92 -14 -100 0 -100 Z"),
    headShade: p("M8 -99 C18 -96 23 -90 24 -82 C25 -78 27 -75 31 -71 L23 -69 C25 -66 27 -64 28 -61 L16 -60 C20 -66 22 -74 20 -84 C18 -92 14 -96 8 -99 Z"),
    mask: p("M-25 -73 L-30 -71 L-23 -69 C-25 -66 -27 -64 -28 -61 L-16 -60 C-10 -56 10 -56 16 -60 L28 -61 C27 -64 25 -66 23 -69 L30 -71 L25 -73 C18 -76 9 -73 4 -70 C2 -69 -2 -69 -4 -70 C-9 -73 -18 -76 -25 -73 Z"),
    earL: p("M-21 -88 C-27 -104 -28 -118 -25 -130 C-15 -123 -7 -110 -5 -97 Z"),
    earInL: p("M-19 -92 C-23 -104 -24 -114 -23 -122 C-16 -116 -11 -107 -9 -97 Z"),
    earTipL: p("M-25 -130 C-21 -127 -17 -123 -14 -118 C-18 -117 -23 -117 -27 -118 C-27 -122 -26 -126 -25 -130 Z"),
    earR: p("M21 -88 C27 -104 28 -118 25 -130 C15 -123 7 -110 5 -97 Z"),
    earInR: p("M19 -92 C23 -104 24 -114 23 -122 C16 -116 11 -107 9 -97 Z"),
    earTipR: p("M25 -130 C21 -127 17 -123 14 -118 C18 -117 23 -117 27 -118 C27 -122 26 -126 25 -130 Z"),
    gem: p("M0 -93 L3.2 -89 L0 -84.5 L-3.2 -89 Z"),
    eyeL: p("M-15.5 -78 C-13 -83 -6 -84 -3.5 -79 C-5 -74.5 -12.5 -74 -15.5 -78 Z"),
    eyeR: p("M15.5 -78 C13 -83 6 -84 3.5 -79 C5 -74.5 12.5 -74 15.5 -78 Z"),
    nose: p("M-3 -68.5 C-3 -70.2 3 -70.2 3 -68.5 C2.6 -67 0.8 -66 0 -66 C-0.8 -66 -2.6 -67 -3 -68.5 Z"),
    scarf: p("M-20 -60 C-10 -54 10 -54 20 -60 L21 -54 C10 -48 -10 -48 -21 -54 Z"),
    scarfEnd: p("M8 -53 L16 -52 L18 -34 L14 -32 L11 -35 L9 -33 Z"),
    hat: p("M-22 -94 C-16 -104 -2 -110 10 -108 C18 -107 26 -112 32 -104 L36 -98 C30 -104 24 -100 22 -97 C10 -98 -6 -97 -22 -94 Z"),
    hatBand: p("M-25 -95 C-8 -100 10 -101 24 -97 L25 -91 C10 -95 -8 -94 -25 -89 Z"),
  };
})();

function drawFox(ctx, m, t, pal, blinkK) {
  const P = PATH;
  const line = (path, w = 1.15) => { ctx.lineWidth = w; ctx.strokeStyle = pal.line; ctx.stroke(path); };
  const cel = (path, base, shadePath, shade, lightFn) => {
    ctx.fillStyle = base; ctx.fill(path);
    ctx.save(); ctx.clip(path);
    if (shadePath) { ctx.fillStyle = shade; ctx.fill(shadePath); }
    if (lightFn) lightFn();
    ctx.restore();
  };
  const sleep = m.pose === "sleep";
  // cauda atrás do corpo, balançando a partir da base
  const tailAng = (Math.sin(t * m.tailSpeed) * 14 * m.tail + (sleep ? -38 : 0)) * Math.PI / 180;
  ctx.save(); ctx.translate(10, -14); ctx.rotate(tailAng); ctx.translate(-10, 14);
  cel(P.tail, pal.base, P.tailShade, pal.shade, () => {
    ctx.fillStyle = pal.light; ctx.globalAlpha = 0.55;
    ctx.beginPath(); ctx.ellipse(22, -62, 6, 18, -0.2, 0, 6.3); ctx.fill(); ctx.globalAlpha = 1;
    ctx.fillStyle = pal.cream; ctx.fill(P.tailTip);
  });
  line(P.tail);
  // ponta da cauda brilha (como a luz da Sexta)
  ctx.save(); ctx.globalCompositeOperation = "lighter";
  const tp = 0.35 + 0.25 * Math.sin(t * 2.2);
  glow(ctx, 30, -80, 16, pal.tip, tp);
  ctx.restore();
  ctx.restore();

  // patas de trás e quadris
  for (const [h, pw] of [[P.hauL, P.pawBackL], [P.hauR, P.pawBackR]]) {
    cel(h, pal.base, null, null, () => { ctx.fillStyle = pal.shade; ctx.globalAlpha = 0.6; ctx.fillRect(-40, -12, 80, 14); ctx.globalAlpha = 1; });
    line(h);
    ctx.fillStyle = pal.dark; ctx.fill(pw); line(pw, 0.9);
  }
  // corpo
  const breath = 1 + Math.sin(t * (sleep ? 1.2 : 2.2)) * (sleep ? 0.022 : 0.01);
  ctx.save(); ctx.translate(0, -2); ctx.scale(1, breath); ctx.translate(0, 2);
  cel(P.body, pal.base, P.bodyShade, pal.shade, () => {
    ctx.fillStyle = pal.light; ctx.globalAlpha = 0.5; ctx.beginPath(); ctx.ellipse(-18, -30, 6, 20, 0.15, 0, 6.3); ctx.fill(); ctx.globalAlpha = 1;
  });
  line(P.body);
  // patas da frente com meias escuras
  for (const [leg, sock] of [[P.legL, P.sockL], [P.legR, P.sockR]]) {
    cel(leg, pal.base, null, null, () => { ctx.fillStyle = pal.shade; ctx.globalAlpha = 0.35; ctx.fillRect(leg === P.legR ? 9 : -8, -44, 6, 44); ctx.globalAlpha = 1; });
    ctx.save(); ctx.clip(leg); ctx.fillStyle = pal.dark; ctx.fill(sock); ctx.restore();
    line(leg);
    ctx.strokeStyle = rgba("#ffffff", 0.25); ctx.lineWidth = 0.6;
    const sx = leg === P.legR ? 10 : -10;
    ctx.beginPath(); ctx.moveTo(sx - 1.6, -0.5); ctx.lineTo(sx - 1.6, -2.5); ctx.moveTo(sx + 1.6, -0.5); ctx.lineTo(sx + 1.6, -2.5); ctx.stroke();
  }
  // peito fofo
  cel(P.ruff, pal.cream, P.ruffShade, pal.creamShade);
  line(P.ruff, 1);
  ctx.restore();

  // cabeça (inclina, abaixa dormindo)
  const headY = m.headY + Math.sin(t * (sleep ? 1.2 : 2.2)) * 0.5;
  ctx.save();
  ctx.translate(0, headY); ctx.translate(0, -62); ctx.rotate(m.tilt * Math.PI / 180); ctx.translate(0, 62);
  // orelhas atrás da cabeça
  let ear = m.ear + (m.earWiggle ? Math.sin(t * 9) * 3 : 0) + (m.earTwitch || 0);
  for (const [e, inn, tip, px, py, sgn] of [[P.earL, P.earInL, P.earTipL, -13, -93, -1], [P.earR, P.earInR, P.earTipR, 13, -93, 1]]) {
    ctx.save(); ctx.translate(px, py); ctx.rotate(sgn * ear * Math.PI / 180); ctx.translate(-px, -py);
    cel(e, pal.base, null, null, () => { ctx.fillStyle = pal.dark; ctx.fill(tip); });
    ctx.fillStyle = pal.inner; ctx.fill(inn);
    ctx.save(); ctx.clip(inn); ctx.fillStyle = rgba(pal.cream, 0.7);
    for (let i = 0; i < 4; i++) { ctx.beginPath(); ctx.ellipse(sgn * (14 + i * 2), -98 - i * 4, 1, 5, sgn * 0.3, 0, 6.3); ctx.fill(); }
    ctx.restore();
    line(e);
    ctx.restore();
  }
  cel(P.head, pal.base, P.headShade, pal.shade, () => {
    ctx.fillStyle = pal.light; ctx.globalAlpha = 0.55; ctx.beginPath(); ctx.ellipse(-9, -94, 9, 4, -0.25, 0, 6.3); ctx.fill(); ctx.globalAlpha = 1;
    ctx.fillStyle = pal.cream; ctx.fill(P.mask);
    ctx.fillStyle = pal.creamShade; ctx.beginPath(); ctx.ellipse(10, -62, 12, 4, -0.2, 0, 6.3); ctx.fill();
  });
  line(P.head);
  // pedra azul na testa
  ctx.fillStyle = pal.gem; ctx.fill(P.gem);
  ctx.fillStyle = pal.gemLight; ctx.beginPath(); ctx.moveTo(0, -92); ctx.lineTo(1.6, -89.5); ctx.lineTo(0, -89); ctx.closePath(); ctx.fill();
  line(P.gem, 0.8);
  ctx.save(); ctx.globalCompositeOperation = "lighter"; glow(ctx, 0, -89, 7, pal.gem, 0.35 + 0.15 * Math.sin(t * 1.5)); ctx.restore();

  // olhos
  const gx = m.gaze < 0 ? 0 : m.gaze * -1.4, gy = m.gaze < 0 ? -1.8 : 0;
  if (m.eyes === "happy") {
    ctx.strokeStyle = pal.line; ctx.lineWidth = 1.7; ctx.lineCap = "round";
    for (const s of [-1, 1]) { ctx.beginPath(); ctx.moveTo(s * 14, -77); ctx.quadraticCurveTo(s * 9.5, -83, s * 5, -77); ctx.stroke(); }
  } else if (m.eyes === "closed") {
    ctx.strokeStyle = pal.line; ctx.lineWidth = 1.5; ctx.lineCap = "round";
    for (const s of [-1, 1]) { ctx.beginPath(); ctx.moveTo(s * 14.5, -78.5); ctx.quadraticCurveTo(s * 9.5, -75, s * 4.5, -78.5); ctx.stroke(); }
  } else {
    const ky = blinkK != null ? blinkK : m.eyes === "wide" ? 1.15 : m.eyes === "squint" ? 0.5 : 1;
    for (const [path, cx] of [[P.eyeL, -9.5], [P.eyeR, 9.5]]) {
      ctx.save(); ctx.translate(cx, -78.8); ctx.scale(1, ky); ctx.translate(-cx, 78.8);
      ctx.fillStyle = "#fffaf2"; ctx.fill(path);
      ctx.save(); ctx.clip(path);
      const ix = cx + gx + (cx < 0 ? 0.6 : -0.6), iy = -78.6 + gy;
      const ig = ctx.createLinearGradient(0, iy - 4, 0, iy + 4);
      ig.addColorStop(0, pal.dark); ig.addColorStop(0.45, pal.iris); ig.addColorStop(1, pal.iris2);
      ctx.fillStyle = ig; ctx.beginPath(); ctx.arc(ix, iy, 4.1, 0, 6.3); ctx.fill();
      ctx.fillStyle = "#0b1a2a"; ctx.beginPath(); ctx.ellipse(ix, iy, 1.5, 2.4, 0, 0, 6.3); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(ix - 1.4, iy - 1.6, 1.25, 0, 6.3); ctx.fill();
      ctx.globalAlpha = 0.7; ctx.beginPath(); ctx.arc(ix + 1.5, iy + 1.6, 0.6, 0, 6.3); ctx.fill(); ctx.globalAlpha = 1;
      ctx.fillStyle = rgba(pal.line, 0.25); ctx.fillRect(cx - 8, -84, 16, 3.2); // sombra da pálpebra
      ctx.restore();
      // pálpebra de cima com o risquinho de canto (traço de anime)
      ctx.strokeStyle = pal.line; ctx.lineWidth = 1.6; ctx.lineCap = "round";
      const s = Math.sign(cx);
      ctx.beginPath(); ctx.moveTo(s * 3.5, -79); ctx.bezierCurveTo(s * 6, -84, s * 13, -83, s * 15.8, -78.2); ctx.lineTo(s * 17.2, -79.6); ctx.stroke();
      ctx.lineWidth = 0.7; ctx.beginPath(); ctx.moveTo(s * 6, -75.6); ctx.quadraticCurveTo(s * 10, -74.4, s * 13.6, -76.4); ctx.stroke();
      ctx.restore();
    }
  }
  // focinho, nariz e boca
  ctx.fillStyle = pal.dark; ctx.fill(P.nose);
  ctx.fillStyle = rgba("#ffffff", 0.7); ctx.beginPath(); ctx.ellipse(-0.9, -68.9, 1, 0.5, 0, 0, 6.3); ctx.fill();
  ctx.strokeStyle = pal.line; ctx.lineWidth = 0.95; ctx.lineCap = "round";
  if (m.mouth > 0.05) {
    const o = m.mouth * 3.4;
    ctx.fillStyle = "#5a1f1a"; ctx.beginPath(); ctx.ellipse(0, -62.8 + o * 0.3, 2.6, 0.6 + o * 0.6, 0, 0, 6.3); ctx.fill(); ctx.stroke();
    ctx.fillStyle = "#e77a74"; ctx.beginPath(); ctx.ellipse(0, -62.4 + o * 0.6, 1.5, 0.3 + o * 0.25, 0, 0, 6.3); ctx.fill();
  } else {
    const c = m.smile * 1.7;
    ctx.beginPath(); ctx.moveTo(0, -66); ctx.lineTo(0, -64.2);
    ctx.moveTo(-3.6, -64.4 + c * -0.3); ctx.quadraticCurveTo(-1.8, -63 + c, 0, -64.2); ctx.quadraticCurveTo(1.8, -63 + c, 3.6, -64.4 + c * -0.3);
    ctx.stroke();
  }
  // bigodinhos curtos
  ctx.strokeStyle = rgba(pal.line, 0.45); ctx.lineWidth = 0.5;
  for (const s of [-1, 1]) { ctx.beginPath(); ctx.moveTo(s * 7, -66); ctx.lineTo(s * 15, -67.5); ctx.moveTo(s * 7, -65); ctx.lineTo(s * 15, -64.6); ctx.stroke(); }
  // gorro de Natal
  if (pal.hat) {
    ctx.save(); ctx.translate(0, -2);
    ctx.fillStyle = "#c8323a"; ctx.fill(P.hat); ctx.save(); ctx.clip(P.hat); ctx.fillStyle = "#8f1f2a"; ctx.fillRect(4, -112, 40, 20); ctx.restore(); line(P.hat);
    ctx.fillStyle = "#fbf6ef"; ctx.fill(P.hatBand); line(P.hatBand, 0.9);
    ctx.beginPath(); ctx.arc(36.5, -97, 3.6, 0, 6.3); ctx.fill(); ctx.stroke();
    ctx.restore();
  }
  ctx.restore();
  // cachecol no frio
  if (pal.scarf) {
    ctx.save(); ctx.translate(0, headY * 0.5);
    ctx.fillStyle = "#2f7fa0"; ctx.fill(P.scarfEnd); line(P.scarfEnd, 0.9);
    ctx.fillStyle = "#3a97bd"; ctx.fill(P.scarf);
    ctx.save(); ctx.clip(P.scarf); ctx.strokeStyle = rgba("#ffffff", 0.55); ctx.lineWidth = 1.2;
    for (let x = -20; x < 22; x += 5) { ctx.beginPath(); ctx.moveTo(x, -62); ctx.lineTo(x + 3, -48); ctx.stroke(); }
    ctx.restore(); line(P.scarf, 0.9);
    ctx.restore();
  }
}

// ------------------------------------------------------------------ cenário
function drawSkyLayer(ctx, L, S) {
  const { x0, x1, y0, y1 } = L.win;
  const g = ctx.createLinearGradient(0, y0, 0, y1 - 18);
  g.addColorStop(0, S.sky[0]); g.addColorStop(1, S.sky[1]);
  ctx.fillStyle = g; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  const R = rng(7);
  const cx = x0 + (x1 - x0) * 0.72;
  if (S.night && S.clearish) {
    // Via Láctea: faixa de poeira de estrelas em diagonal
    ctx.save(); ctx.translate(x0 + (x1 - x0) * 0.45, y0 + 30); ctx.rotate(-0.45);
    const mw = ctx.createLinearGradient(0, -14, 0, 14);
    mw.addColorStop(0, "rgba(160,170,255,0)"); mw.addColorStop(0.5, "rgba(190,190,255,0.16)"); mw.addColorStop(1, "rgba(160,170,255,0)");
    ctx.fillStyle = mw; ctx.fillRect(-160, -14, 320, 28);
    for (let i = 0; i < 160; i++) { ctx.fillStyle = `rgba(255,255,255,${(0.15 + R() * 0.35).toFixed(2)})`; ctx.fillRect(-160 + R() * 320, (R() + R() - 1) * 13, 0.45, 0.45); }
    ctx.restore();
    for (let i = 0; i < 70; i++) {
      ctx.fillStyle = `rgba(255,255,255,${(0.3 + R() * 0.6).toFixed(2)})`;
      ctx.beginPath(); ctx.arc(x0 + R() * (x1 - x0), y0 + R() * 62, 0.25 + R() * 0.45, 0, 6.3); ctx.fill();
    }
  }
  if (S.night && (S.clearish || S.kind === "nuvem")) {
    const mx = cx, my = y0 + Math.min(20, (y1 - y0) * 0.17), r = 8.5;
    glow(ctx, mx, my, 40, "#fff1c8", S.kind === "nuvem" ? 0.12 : 0.28);
    const mc = layer(64, 64), m = mc.getContext("2d");
    m.translate(32, 32);
    const mg = m.createRadialGradient(-3, -3, 1, 0, 0, 28);
    mg.addColorStop(0, "#fffbe6"); mg.addColorStop(1, "#e9dcae");
    m.fillStyle = mg; m.beginPath(); m.arc(0, 0, 28, 0, 6.3); m.fill();
    m.fillStyle = "rgba(170,160,120,0.35)";
    for (const [a, b, c] of [[-8, -6, 6], [9, 4, 5], [-2, 12, 4], [12, -10, 3], [-14, 8, 3]]) { m.beginPath(); m.arc(a, b, c, 0, 6.3); m.fill(); }
    const { lit, waxing } = moonLight(moonPhase(S.now));
    m.globalCompositeOperation = "destination-out";
    const d = (2 * lit + 0.04) * 28;
    m.beginPath(); m.arc(waxing ? -d : d, -2, 29.5, 0, 6.3); m.fill();
    ctx.globalAlpha = S.kind === "nuvem" ? 0.4 : 1;
    ctx.drawImage(mc, mx - r * 1.14, my - r * 1.14, r * 2.28, r * 2.28);
    ctx.globalAlpha = 1;
  } else if (!S.night && S.clearish) {
    const sy = S.phase === "manha" ? y0 + 46 : S.phase === "tarde" ? y0 + 52 : y0 + 18;
    const sc = S.phase === "tarde" ? "#ffb36b" : S.phase === "manha" ? "#ffd8a0" : "#fff2b8";
    glow(ctx, cx, sy, 90, sc, 0.45);
    glow(ctx, cx, sy, 22, "#ffffff", 0.75);
    ctx.fillStyle = "#fffbe8"; ctx.beginPath(); ctx.arc(cx, sy, 6.5, 0, 6.3); ctx.fill();
  }
  // horizonte mais claro (luz difusa perto do chão)
  const hz = ctx.createLinearGradient(0, y1 - 50, 0, y1 - 22);
  hz.addColorStop(0, rgba(S.sky[1], 0)); hz.addColorStop(1, rgba(mix(S.sky[1], "#ffffff", S.night ? 0.05 : 0.3), 0.7));
  ctx.fillStyle = hz; ctx.fillRect(x0, y1 - 50, x1 - x0, 30);
}

function ridge(ctx, x0, x1, base, amp, freq, seed, color, bottom) {
  const R = rng(seed);
  const ph = [R() * 6, R() * 6, R() * 6];
  ctx.fillStyle = color; ctx.beginPath(); ctx.moveTo(x0, bottom);
  for (let x = x0; x <= x1 + 2; x += 2) {
    const y = base - amp * (0.55 * Math.abs(Math.sin(x * freq + ph[0])) + 0.3 * Math.sin(x * freq * 2.3 + ph[1]) + 0.15 * Math.sin(x * freq * 5.1 + ph[2]));
    ctx.lineTo(x, y);
  }
  ctx.lineTo(x1, bottom); ctx.closePath(); ctx.fill();
}

function pine(ctx, x, y, h, color, snow, light) {
  const w = h * 0.42;
  ctx.fillStyle = color;
  ctx.beginPath(); ctx.moveTo(x, y - h);
  for (let i = 1; i <= 4; i++) { const yy = y - h + (h * i) / 4.2; const ww = (w * i) / 4; ctx.lineTo(x + ww, yy); ctx.lineTo(x + ww * 0.45, yy - h * 0.04); }
  ctx.lineTo(x, y);
  for (let i = 4; i >= 1; i--) { const yy = y - h + (h * i) / 4.2; const ww = (w * i) / 4; ctx.lineTo(x - ww * 0.45, yy - h * 0.04); ctx.lineTo(x - ww, yy); }
  ctx.closePath(); ctx.fill();
  if (light) { ctx.fillStyle = light; ctx.beginPath(); ctx.moveTo(x, y - h); ctx.lineTo(x - w * 0.5, y - h * 0.4); ctx.lineTo(x, y - h * 0.45); ctx.closePath(); ctx.fill(); }
  if (snow) {
    ctx.fillStyle = snow;
    for (let i = 1; i <= 4; i++) { const yy = y - h + (h * i) / 4.2; const ww = (w * i) / 4; ctx.fillRect(x - ww * 0.8, yy - h * 0.06, ww * 1.6, h * 0.04); }
    ctx.beginPath(); ctx.moveTo(x, y - h); ctx.lineTo(x + w * 0.18, y - h * 0.8); ctx.lineTo(x - w * 0.18, y - h * 0.8); ctx.closePath(); ctx.fill();
  }
}

function drawLandLayer(ctx, L, S) {
  const { x0, x1, y0, y1 } = L.win, ww = x1 - x0;
  ctx.save(); ctx.beginPath(); ctx.rect(x0, y0, ww, y1 - y0); ctx.clip();
  const haze = S.sky[1];
  const night = S.night, snowy = S.snowy;
  // três camadas de montanha: quanto mais longe, mais da cor do céu (perspectiva atmosférica)
  const m1 = mix(night ? "#2a3a66" : "#7d8fb8", haze, night ? 0.35 : 0.55), m2 = mix(night ? "#1c2a4c" : "#5b7194", haze, night ? 0.22 : 0.35);
  ridge(ctx, x0, x1, y1 - 46, 16, 0.045, 3, m1, y1);
  if (snowy || S.winter) { // neve nos picos de longe
    ctx.save(); ctx.globalCompositeOperation = "source-atop";
    const sg = ctx.createLinearGradient(0, y1 - 64, 0, y1 - 50);
    sg.addColorStop(0, rgba(night ? "#c8d4ee" : "#ffffff", 0.9)); sg.addColorStop(1, rgba("#ffffff", 0));
    ctx.fillStyle = sg; ctx.fillRect(x0, y1 - 66, ww, 18); ctx.restore();
  }
  ridge(ctx, x0, x1, y1 - 36, 12, 0.07, 11, m2, y1);
  // floresta (pinheiros em fileira, mais escuros na frente)
  const R = rng(21);
  const forest = night ? "#14233a" : mix("#2f5a4a", haze, 0.25), forest2 = night ? "#0e1a2c" : "#234638";
  const snowTop = snowy ? (night ? "#b8c6e0" : "#f4f8ff") : null;
  for (let x = x0 - 4; x < x1 + 4; x += 3 + R() * 3) pine(ctx, x, y1 - 26 + R() * 3, 9 + R() * 7, forest, snowTop, null);
  ctx.fillStyle = forest; ctx.fillRect(x0, y1 - 27, ww, 6);
  // cidade: prédios de tijolo das fábricas de Lowell, torre do relógio e chaminés
  const bx = x0 + ww * 0.5, bw = ww * 0.46;
  const brick = night ? "#3a2630" : mix("#8c4a38", haze, 0.18), brickD = night ? "#2a1c25" : mix("#6d3729", haze, 0.12);
  const top = y1 - 30;
  const bldg = [[0, 0.32, 10], [0.3, 0.2, 14], [0.52, 0.3, 9], [0.84, 0.16, 12]];
  S.windows = [];
  S.chimneys = [];
  for (const [fx, fw, fh] of bldg) {
    const X = bx + fx * bw, W2 = fw * bw;
    ctx.fillStyle = brick; ctx.fillRect(X, top - fh + 8, W2, fh + 10);
    ctx.fillStyle = brickD; ctx.fillRect(X + W2 * 0.82, top - fh + 8, W2 * 0.18, fh + 10);
    ctx.fillStyle = snowy ? "#eef3fa" : brickD; ctx.fillRect(X - 0.5, top - fh + 7, W2 + 1, 1.4);
    for (let wy = top - fh + 11; wy < top + 14; wy += 3.4) for (let wx = X + 1.5; wx < X + W2 - 2; wx += 3) {
      const lit = R() < (night ? 0.55 : S.phase === "tarde" ? 0.25 : 0);
      ctx.fillStyle = lit ? "#ffd27a" : night ? "#1e1824" : mix("#3b4b66", haze, 0.3);
      ctx.fillRect(wx, wy, 1.4, 1.8);
      if (lit && R() < 0.15) S.windows.push([wx, wy]);
    }
  }
  // torre do relógio
  const tx = bx + bw * 0.42;
  ctx.fillStyle = brickD; ctx.fillRect(tx, top - 22, 5, 30);
  ctx.beginPath(); ctx.moveTo(tx - 1, top - 22); ctx.lineTo(tx + 2.5, top - 29); ctx.lineTo(tx + 6, top - 22); ctx.fill();
  ctx.fillStyle = night ? "#ffe6a0" : "#f2ead8"; ctx.beginPath(); ctx.arc(tx + 2.5, top - 18, 1.5, 0, 6.3); ctx.fill();
  // chaminés das fábricas
  for (const fx of [0.12, 0.66]) {
    const X = bx + fx * bw;
    ctx.fillStyle = brickD; ctx.fillRect(X, top - 26, 3, 30);
    ctx.fillStyle = mix(brickD, "#000000", 0.3); ctx.fillRect(X - 0.6, top - 27, 4.2, 1.6);
    S.chimneys.push([X + 1.5, top - 27]);
  }
  // rio/canal refletindo o céu
  const ry = y1 - 16;
  const rg = ctx.createLinearGradient(0, ry, 0, ry + 8);
  rg.addColorStop(0, mix(S.sky[1], night ? "#000000" : "#ffffff", 0.15)); rg.addColorStop(1, mix(S.sky[0], "#000000", 0.2));
  ctx.fillStyle = S.frozen ? mix("#dfe8f2", haze, 0.3) : rg; ctx.fillRect(x0, ry, ww, 8);
  ctx.fillStyle = rgba("#ffffff", night ? 0.12 : 0.35);
  for (let i = 0; i < 18; i++) ctx.fillRect(x0 + R() * ww, ry + 1 + R() * 6, 3 + R() * 8, 0.4);
  if (night) for (const [wx] of S.windows) { ctx.fillStyle = "rgba(255,210,122,0.25)"; ctx.fillRect(wx - 0.5, ry + 1, 2.4, 5); }
  // margem da frente: neve ou grama, cerquinha
  const gy = y1 - 9;
  ctx.fillStyle = snowy ? (night ? "#8e9cc0" : "#f2f6fb") : night ? "#1a2a22" : mix("#5d8a4a", haze, 0.12);
  ctx.beginPath(); ctx.moveTo(x0, y1); ctx.lineTo(x0, gy + 1);
  for (let x = x0; x <= x1; x += 6) ctx.lineTo(x, gy + Math.sin(x * 0.09) * 1.2);
  ctx.lineTo(x1, y1); ctx.fill();
  ctx.strokeStyle = night ? "#2b2530" : "#7a5a3e"; ctx.lineWidth = 0.8;
  ctx.beginPath(); for (let x = x0 + 4; x < x0 + ww * 0.45; x += 6) { ctx.moveTo(x, gy + 5); ctx.lineTo(x, gy - 2); }
  ctx.moveTo(x0 + 2, gy); ctx.lineTo(x0 + ww * 0.45, gy); ctx.stroke();
  ctx.restore();
}

function drawRoomLayer(ctx, L, S) {
  const { W, H, oy } = L, { x0, x1, y0, y1 } = L.win;
  const top = -oy, bot = H - oy;
  const R = rng(5);
  // parede com papel de parede (losangos suaves) e rodapé de madeira
  const wg = ctx.createLinearGradient(0, top, 0, 150);
  wg.addColorStop(0, S.wall[0]); wg.addColorStop(1, S.wall[1]);
  ctx.fillStyle = wg;
  ctx.beginPath(); ctx.rect(0, top, W, 150 - top); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.fill("evenodd");
  ctx.save(); ctx.beginPath(); ctx.rect(0, top, W, 150 - top); ctx.rect(x0 - 8, y0 - 8, x1 - x0 + 16, y1 - y0 + 16); ctx.clip("evenodd");
  ctx.fillStyle = rgba(S.wallPattern, 0.35);
  for (let y = top + 6; y < 130; y += 14) for (let x = ((y / 14) % 2) * 9; x < W; x += 18) {
    ctx.beginPath(); ctx.moveTo(x, y - 3); ctx.lineTo(x + 2.2, y); ctx.lineTo(x, y + 3); ctx.lineTo(x - 2.2, y); ctx.fill();
  }
  ctx.restore();
  // lambri embaixo da janela
  ctx.fillStyle = S.wood[0]; ctx.fillRect(0, 128, W, 22);
  ctx.fillStyle = S.wood[1];
  for (let x = 6; x < W - 10; x += 34) { ctx.fillRect(x, 132, 28, 14); }
  ctx.fillStyle = rgba("#ffffff", 0.12); for (let x = 6; x < W - 10; x += 34) ctx.fillRect(x, 132, 28, 1);
  ctx.fillStyle = S.wood[2]; ctx.fillRect(0, 127, W, 2); ctx.fillRect(0, 148, W, 3);
  // chão de tábuas
  const fg = ctx.createLinearGradient(0, 150, 0, bot);
  fg.addColorStop(0, S.floor[0]); fg.addColorStop(1, S.floor[1]);
  ctx.fillStyle = fg; ctx.fillRect(0, 150, W, bot - 150);
  ctx.strokeStyle = rgba("#000000", 0.16); ctx.lineWidth = 0.6;
  for (let y = 156; y < bot; y += 7) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  for (let y = 150; y < bot; y += 7) for (let x = (y * 7) % 40; x < W; x += 40 + R() * 30) { ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x, y + 7); ctx.stroke(); }
  // tapete redondo embaixo da raposa
  const fx = L.fox.x;
  ctx.fillStyle = S.rug[0]; ctx.beginPath(); ctx.ellipse(fx, 184, 62, 11, 0, 0, 6.3); ctx.fill();
  ctx.strokeStyle = S.rug[1]; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.ellipse(fx, 184, 56, 9, 0, 0, 6.3); ctx.stroke();
  ctx.setLineDash([2, 3]); ctx.beginPath(); ctx.ellipse(fx, 184, 46, 7, 0, 0, 6.3); ctx.stroke(); ctx.setLineDash([]);
  // almofada
  const cg = ctx.createLinearGradient(0, 174, 0, 190);
  cg.addColorStop(0, S.cushion[0]); cg.addColorStop(1, S.cushion[1]);
  ctx.fillStyle = cg; ctx.beginPath(); ctx.ellipse(fx, 182, 40, 8.5, 0, 0, 6.3); ctx.fill();
  ctx.fillStyle = rgba("#ffffff", 0.18); ctx.beginPath(); ctx.ellipse(fx - 10, 179, 20, 3, 0, 0, 6.3); ctx.fill();

  // moldura da janela: madeira pintada com chanfro, cruz no meio, peitoril largo
  const fr = S.frame;
  ctx.fillStyle = fr[0];
  ctx.beginPath(); ctx.rect(x0 - 7, y0 - 7, x1 - x0 + 14, y1 - y0 + 14); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.fill("evenodd");
  ctx.fillStyle = fr[1]; ctx.fillRect(x0 - 7, y0 - 7, x1 - x0 + 14, 2); ctx.fillRect(x1 + 5, y0 - 7, 2, y1 - y0 + 14);
  ctx.fillStyle = fr[2]; ctx.fillRect(x0, y0, x1 - x0, 1.5); ctx.fillRect(x0, y0, 1.5, y1 - y0);
  const mx = (x0 + x1) / 2, my = y0 + (y1 - y0) * 0.42;
  ctx.fillStyle = fr[0]; ctx.fillRect(mx - 2, y0, 4, y1 - y0); ctx.fillRect(x0, my - 2, x1 - x0, 4);
  ctx.fillStyle = fr[1]; ctx.fillRect(mx + 1, y0, 1, y1 - y0); ctx.fillRect(x0, my + 1, x1 - x0, 1);
  // vidro: reflexo diagonal e, no frio, geada nos cantos
  ctx.save(); ctx.beginPath(); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.clip();
  ctx.fillStyle = rgba("#ffffff", S.night ? 0.05 : 0.08);
  for (const [a, b] of [[0.1, 16], [0.3, 6], [0.62, 22]]) { ctx.beginPath(); const sx = x0 + (x1 - x0) * a; ctx.moveTo(sx, y1); ctx.lineTo(sx + b, y1); ctx.lineTo(sx + b + 60, y0); ctx.lineTo(sx + 60, y0); ctx.fill(); }
  if (S.frost > 0) {
    for (const [cx, cy] of [[x0, y0], [x1, y0], [x0, y1], [x1, y1]]) {
      const r = 26 * S.frost;
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
      g.addColorStop(0, "rgba(225,238,255,0.6)"); g.addColorStop(0.6, "rgba(215,232,255,0.18)"); g.addColorStop(1, "rgba(225,240,255,0)");
      ctx.fillStyle = g; ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
    }
    ctx.strokeStyle = "rgba(255,255,255,0.35)"; ctx.lineWidth = 0.4;
    for (let i = 0; i < 26; i++) { const c = [[x0, y0], [x1, y0], [x0, y1], [x1, y1]][i % 4]; const a = R() * 6.3, l = 6 + R() * 12 * S.frost;
      ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(c[0] + Math.cos(a) * l, c[1] + Math.sin(a) * l); ctx.stroke(); }
  }
  ctx.restore();
  // peitoril
  ctx.fillStyle = fr[0]; ctx.fillRect(x0 - 12, y1 + 6, x1 - x0 + 24, 5);
  ctx.fillStyle = fr[1]; ctx.fillRect(x0 - 12, y1 + 11, x1 - x0 + 24, 3);
  ctx.fillStyle = rgba("#000000", 0.15); ctx.fillRect(x0 - 10, y1 + 14, x1 - x0 + 20, 3);
  if (S.snowy) { // neve acumulada do lado de fora, no pé do vidro
    ctx.fillStyle = S.night ? "#c4d0ea" : "#ffffff";
    ctx.beginPath(); ctx.moveTo(x0, y1);
    for (let x = x0; x <= x1; x += 4) ctx.lineTo(x, y1 - 2.5 - Math.abs(Math.sin(x * 0.13)) * 2.5);
    ctx.lineTo(x1, y1); ctx.fill();
  }
  // cortinas presas dos lados, com dobras
  const cur = S.curtain;
  for (const side of [-1, 1]) {
    const ex = side < 0 ? x0 - 7 : x1 + 7;
    const g = ctx.createLinearGradient(ex - 14, 0, ex + 14, 0);
    for (let i = 0; i <= 6; i++) g.addColorStop(i / 6, i % 2 ? cur[1] : cur[0]);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.moveTo(ex - side * 6, y0 - 12);
    ctx.lineTo(ex + side * 14, y0 - 12);
    ctx.quadraticCurveTo(ex + side * 4, y0 + 40, ex + side * 2, y0 + 58);
    ctx.quadraticCurveTo(ex + side * 12, y0 + 80, ex + side * 16, 136);
    ctx.lineTo(ex - side * 4, 136);
    ctx.quadraticCurveTo(ex - side * 6, y0 + 74, ex - side * 2, y0 + 58);
    ctx.quadraticCurveTo(ex - side * 8, y0 + 30, ex - side * 6, y0 - 12);
    ctx.fill();
    ctx.fillStyle = S.tie; ctx.fillRect(ex - 5, y0 + 55, 10, 4);
  }
  ctx.fillStyle = S.wood[2]; ctx.fillRect(x0 - 24, y0 - 14, x1 - x0 + 48, 2.4);
  for (const ex of [x0 - 25, x1 + 23]) { ctx.beginPath(); ctx.arc(ex, y0 - 12.8, 2.4, 0, 6.3); ctx.fill(); }

  // relógio de parede (os ponteiros são desenhados a cada minuto com a hora de verdade)
  const c = L.clock;
  ctx.fillStyle = S.wood[2]; ctx.beginPath(); ctx.arc(c.x, c.y, 11.5, 0, 6.3); ctx.fill();
  ctx.fillStyle = "#f8f1e3"; ctx.beginPath(); ctx.arc(c.x, c.y, 9.6, 0, 6.3); ctx.fill();
  ctx.fillStyle = "#5b4636";
  for (let i = 0; i < 12; i++) { const a = (i / 12) * 6.283; ctx.fillRect(c.x + Math.cos(a) * 8 - 0.4, c.y + Math.sin(a) * 8 - 0.4, 0.8, 0.8); }
  const h = S.now.getHours() % 12, mi = S.now.getMinutes();
  ctx.strokeStyle = "#3b2a20"; ctx.lineCap = "round";
  for (const [ang, len, w] of [[((h + mi / 60) / 12) * 6.283, 5, 1.3], [(mi / 60) * 6.283, 7.4, 0.8]]) {
    ctx.lineWidth = w; ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.lineTo(c.x + Math.sin(ang) * len, c.y - Math.cos(ang) * len); ctx.stroke();
  }
  // luminária pendurada
  const lp = L.lamp;
  ctx.strokeStyle = "#2b2320"; ctx.lineWidth = 0.7; ctx.beginPath(); ctx.moveTo(lp.x, top); ctx.lineTo(lp.x, lp.y - 8); ctx.stroke();
  ctx.fillStyle = S.lampShade; ctx.beginPath(); ctx.moveTo(lp.x - 4, lp.y - 8); ctx.lineTo(lp.x + 4, lp.y - 8); ctx.lineTo(lp.x + 11, lp.y); ctx.lineTo(lp.x - 11, lp.y); ctx.closePath(); ctx.fill();
  ctx.fillStyle = S.lampOn ? "#fff1c4" : "#d9cdb6"; ctx.beginPath(); ctx.ellipse(lp.x, lp.y, 11, 1.8, 0, 0, 6.3); ctx.fill();
  // caneca no peitoril e, no Natal, uma vela
  const mgx = x0 + 18;
  ctx.fillStyle = "#c8553d"; rr(ctx, mgx - 4, y1 + 0.5, 8, 7, 1.5); ctx.fill();
  ctx.strokeStyle = "#c8553d"; ctx.lineWidth = 1.3; ctx.beginPath(); ctx.arc(mgx + 4.6, y1 + 4, 2.2, -1.4, 1.4); ctx.stroke();
  ctx.fillStyle = "#fff"; ctx.fillRect(mgx - 2, y1 + 2.5, 3, 1.4);
  if (S.xmas) { ctx.fillStyle = "#f4ecdc"; ctx.fillRect(x1 - 20, y1 - 3, 4, 10); }
  else { ctx.fillStyle = "#b5663f"; ctx.fillRect(x1 - 22, y1 + 1, 7, 6); ctx.fillStyle = "#4f8a4a"; for (const a of [-0.8, -0.2, 0.4, 1]) { ctx.beginPath(); ctx.ellipse(x1 - 18.5 + a * 3, y1 - 2, 1.6, 4, a, 0, 6.3); ctx.fill(); } }

  // árvore de Natal (ou planta grande)
  const T = L.tree;
  if (S.xmas) {
    ctx.fillStyle = "#5a3a26"; ctx.fillRect(T.x - 3, T.y - 12, 6, 12);
    const tiers = [[T.y - 10, 30], [T.y - 34, 25], [T.y - 56, 19], [T.y - 76, 13]];
    tiers.forEach(([by, w], i) => {
      const h2 = 30 - i * 2;
      const tg = ctx.createLinearGradient(T.x - w, 0, T.x + w, 0);
      tg.addColorStop(0, S.night ? "#1f4a3a" : "#2f7a55"); tg.addColorStop(0.55, S.night ? "#163829" : "#245f43"); tg.addColorStop(1, S.night ? "#0f2a1f" : "#184a33");
      ctx.fillStyle = tg; ctx.beginPath(); ctx.moveTo(T.x, by - h2);
      for (let k = 0; k <= 8; k++) { const xx = T.x - w + (2 * w * k) / 8; ctx.lineTo(xx, by + (k % 2 ? -2 : 1)); }
      ctx.closePath(); ctx.fill();
      if (S.snowy) { ctx.fillStyle = "rgba(255,255,255,0.25)"; ctx.beginPath(); ctx.moveTo(T.x, by - h2); ctx.lineTo(T.x - w * 0.35, by - h2 * 0.5); ctx.lineTo(T.x, by - h2 * 0.6); ctx.fill(); }
    });
    // festão dourado
    ctx.strokeStyle = "rgba(255,214,110,0.8)"; ctx.lineWidth = 0.9;
    for (const [y, w] of [[T.y - 22, 24], [T.y - 46, 19], [T.y - 66, 13]]) { ctx.beginPath(); ctx.moveTo(T.x - w, y - 4); ctx.quadraticCurveTo(T.x, y + 5, T.x + w, y - 6); ctx.stroke(); }
    // bolas
    const balls = ["#d6343f", "#f2c14e", "#3e8ed0", "#e8e8f0"];
    S.treeLights = [];
    for (let i = 0; i < 16; i++) {
      const ty = T.y - 14 - R() * 66, half = 4 + ((T.y - ty) < 70 ? (70 - (T.y - ty)) * 0.33 : 0);
      const tx = T.x + (R() * 2 - 1) * half;
      if (i < 9) { ctx.fillStyle = balls[i % 4]; ctx.beginPath(); ctx.arc(tx, ty, 1.9, 0, 6.3); ctx.fill(); ctx.fillStyle = "rgba(255,255,255,0.7)"; ctx.fillRect(tx - 0.9, ty - 1, 0.7, 0.7); }
      else S.treeLights.push([tx, ty, i % 4]);
    }
    for (let i = 0; i < 10; i++) { const ty = T.y - 12 - R() * 70, half = 3 + (70 - (T.y - ty)) * 0.33; S.treeLights.push([T.x + (R() * 2 - 1) * Math.max(3, half), ty, i % 4]); }
    // presentes
    for (const [dx, w, h2, c1, c2] of [[-20, 12, 9, "#3e7fc4", "#f2c14e"], [-6, 10, 7, "#d6343f", "#ffffff"], [8, 13, 10, "#4b9a5b", "#d6343f"]]) {
      ctx.fillStyle = c1; ctx.fillRect(T.x + dx, T.y - h2, w, h2);
      ctx.fillStyle = c2; ctx.fillRect(T.x + dx + w / 2 - 0.8, T.y - h2, 1.6, h2); ctx.fillRect(T.x + dx, T.y - h2 * 0.6, w, 1.4);
      ctx.fillStyle = rgba("#000000", 0.15); ctx.fillRect(T.x + dx + w * 0.7, T.y - h2, w * 0.3, h2);
    }
  } else {
    // planta grande (costela-de-adão) num vaso de barro
    ctx.fillStyle = "#b5663f"; ctx.beginPath(); ctx.moveTo(T.x - 12, T.y - 22); ctx.lineTo(T.x + 12, T.y - 22); ctx.lineTo(T.x + 9, T.y); ctx.lineTo(T.x - 9, T.y); ctx.fill();
    ctx.fillStyle = "#94502f"; ctx.fillRect(T.x - 13, T.y - 24, 26, 4);
    // folhas recortadas, com nervura, umas na frente das outras
    for (const [a, l, sz] of [[-2.5, 34, 1], [-2.05, 48, 1.2], [-1.6, 56, 1.25], [-1.15, 46, 1.15], [-0.75, 34, 1]]) {
      const ex = T.x + Math.cos(a) * l, ey = T.y - 24 + Math.sin(a) * l;
      ctx.strokeStyle = "#3f6e3a"; ctx.lineWidth = 1.1; ctx.beginPath(); ctx.moveTo(T.x, T.y - 24); ctx.quadraticCurveTo(T.x + Math.cos(a) * l * 0.35, ey + 10, ex, ey); ctx.stroke();
      ctx.save(); ctx.translate(ex, ey); ctx.rotate(a + Math.PI / 2); ctx.scale(sz, sz);
      const lg = ctx.createLinearGradient(-10, 0, 10, 0);
      lg.addColorStop(0, S.night ? "#2b5534" : "#4f9c56"); lg.addColorStop(1, S.night ? "#1b3a24" : "#2f6e3a");
      ctx.fillStyle = lg; ctx.beginPath(); ctx.moveTo(0, 3); ctx.bezierCurveTo(-13, 0, -12, -16, 0, -18); ctx.bezierCurveTo(12, -16, 13, 0, 0, 3); ctx.fill();
      ctx.strokeStyle = S.wall[1]; ctx.lineWidth = 1.1;
      for (const yy of [-4, -9, -13]) { ctx.beginPath(); ctx.moveTo(-11, yy + 1); ctx.lineTo(-5, yy - 1); ctx.moveTo(11, yy + 1); ctx.lineTo(5, yy - 1); ctx.stroke(); }
      ctx.strokeStyle = "rgba(255,255,255,0.3)"; ctx.lineWidth = 0.5; ctx.beginPath(); ctx.moveTo(0, 2); ctx.lineTo(0, -16); ctx.stroke();
      ctx.restore();
    }
  }

  // luz: de dia, a janela projeta luz no chão; de noite, a sala escurece e a luminária esquenta tudo
  ctx.save();
  if (S.shaft > 0) {
    ctx.globalCompositeOperation = "screen";
    const sg = ctx.createLinearGradient(0, y1, 0, bot);
    sg.addColorStop(0, rgba(S.shaftColor, 0.22 * S.shaft)); sg.addColorStop(1, rgba(S.shaftColor, 0));
    ctx.fillStyle = sg;
    ctx.beginPath(); ctx.moveTo(x0 + 4, y1 + 17); ctx.lineTo(x1 - 4, y1 + 17); ctx.lineTo(x1 + 60, bot); ctx.lineTo(x0 + 50, bot); ctx.closePath(); ctx.fill();
  }
  ctx.restore();
  if (S.dark > 0) {
    ctx.save();
    ctx.fillStyle = `rgba(12,16,42,${S.dark})`;
    ctx.beginPath(); ctx.rect(0, top, W, bot - top); ctx.rect(x0, y0, x1 - x0, y1 - y0); ctx.fill("evenodd");
    ctx.restore();
  }
  if (S.lampOn) {
    ctx.save(); ctx.globalCompositeOperation = "lighter";
    glow(ctx, lp.x, lp.y + 30, 110, "#ff9e45", 0.22);
    glow(ctx, lp.x, lp.y + 2, 26, "#ffd98a", 0.45);
    ctx.restore();
  }
  // tom geral da hora (manhã rosada, tarde dourada)
  if (S.grade) { ctx.fillStyle = S.grade; ctx.fillRect(0, top, W, bot - top); }
  // vinheta
  const vg = ctx.createRadialGradient(W / 2, (top + bot) / 2, Math.min(W, bot - top) * 0.35, W / 2, (top + bot) / 2, Math.max(W, bot - top) * 0.75);
  vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, `rgba(0,0,0,${S.night ? 0.45 : 0.22})`);
  ctx.fillStyle = vg; ctx.fillRect(0, top, W, bot - top);
}

function cloudSprite(scale, seed, tone) {
  // cúmulo: bolhas dentro de um domo com base reta; sombra embaixo, luz em cima (só onde já tem nuvem)
  const R = rng(seed);
  const w = 80, h = 34;
  const c = layer(Math.ceil(w * scale), Math.ceil(h * scale)), g = c.getContext("2d");
  g.scale(scale, scale);
  const [lightC, midC, darkC] = tone;
  const puffs = [];
  for (let i = 0; i < 16; i++) {
    const u = R();
    const x = 10 + u * 60, dome = Math.sin(u * Math.PI);
    const r = 4 + dome * (6 + R() * 5);
    puffs.push([x, 27 - dome * 9 - R() * 4, r]);
  }
  g.fillStyle = darkC;
  for (const [x, y, r] of puffs) { g.beginPath(); g.arc(x, Math.min(y, 27 - r * 0.4), r, 0, 6.3); g.fill(); }
  g.fillRect(8, 24, 64, 5);
  g.globalCompositeOperation = "destination-out"; g.fillRect(0, 29, w, 10); // base reta
  g.globalCompositeOperation = "source-atop";
  g.fillStyle = midC;
  for (const [x, y, r] of puffs) { g.beginPath(); g.arc(x - 1, Math.min(y, 27 - r * 0.4) - 2.5, r * 0.92, 0, 6.3); g.fill(); }
  g.fillStyle = lightC;
  for (const [x, y, r] of puffs) { g.beginPath(); g.arc(x - 1.8, Math.min(y, 27 - r * 0.4) - 4.2, r * 0.7, 0, 6.3); g.fill(); }
  const fade = g.createLinearGradient(0, 18, 0, 29);
  fade.addColorStop(0, rgba(darkC, 0)); fade.addColorStop(1, rgba(darkC, 0.6));
  g.fillStyle = fade; g.fillRect(0, 18, w, 12);
  return c;
}

// ------------------------------------------------------------------ montagem
export function startMascot({ box, say, meta, ALERTS, idleLine }) {
  const ac = new AbortController();
  const on = (target, ev, fn) => target.addEventListener(ev, fn, { signal: ac.signal });
  box.innerHTML = "";
  box.classList.add("is-mascot");
  const cv = document.createElement("canvas");
  cv.className = "ms-canvas";
  cv.setAttribute("role", "img");
  cv.setAttribute("aria-label", "Mascote da Sexta-feira na sala, com a janela mostrando o tempo lá fora");
  box.append(cv);
  const ctx = cv.getContext("2d");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  let L = null, S = null, dpr = 1, skyC = null, landC = null, roomC = null, clouds = [], cloudSprites = [];
  let drops = [], glass = [], smoke = [], motes = [], birds = [], steam = [], shooting = null;
  let wx = window.sextaWeatherNow || null, alert = null, sceneKey = "";
  let petUntil = 0, wakeUntil = 0, bubbleUntil = 0, bubbleText = "", flash = 0, bolt = null, last = 0, frame = 0;
  let blinkAt = performance.now() + 2500, blinkEnd = 0, earTwitchAt = performance.now() + 4000, earTwitchEnd = 0;
  const hearts = [], zzs = [];

  function sceneState() {
    const now = new Date();
    const k = wx?.kind || "";
    const hr = now.getHours();
    const phase = skyPhase(hr, wx ? wx.isDay !== false : hr >= 7 && hr < 17);
    const night = phase === "noite";
    const clearish = !k || /^(sol|lua)/.test(k);
    const temp = wx?.temp;
    const month = now.getMonth();
    const winter = month >= 10 || month <= 2;
    const snowy = k === "neve" || (temp != null && temp <= -3 && winter);
    const xmas = isChristmas(now);
    const warm = phase === "tarde" ? 1 : 0;
    return {
      now, kind: k, phase, night, clearish, winter, snowy, xmas, temp, wind: wx?.wind || 0,
      frozen: temp != null && temp <= -8,
      sky: skyColors(phase, k),
      wall: night ? ["#6a5a55", "#5a4a46"] : ["#efdfc6", "#e2cdab"],
      wallPattern: night ? "#4e403c" : "#d1b892",
      wood: night ? ["#4a2f22", "#553728", "#3a251b"] : ["#8a5a3a", "#9b6a46", "#6e4429"],
      floor: night ? ["#4b3326", "#33231a"] : ["#a9774c", "#8a5c38"],
      rug: night ? ["#244a52", "#c8b48a"] : ["#2f6f73", "#f0dcb0"],
      cushion: xmas ? ["#c4434b", "#8f2832"] : ["#e2b04a", "#b98428"],
      frame: night ? ["#cfc4b4", "#a89c8a", "#e8e0d2"] : ["#f6efe2", "#cdbfa8", "#ffffff"],
      curtain: xmas ? ["#9b2d36", "#7a1f29"] : ["#2f5d86", "#244a6c"],
      tie: "#e3c27a",
      lampShade: "#2f6b5e",
      lampOn: night || (phase === "tarde" && !clearish) || /chuva|tempestade/.test(k),
      shaft: night ? 0 : clearish ? 1 : 0.35,
      shaftColor: phase === "tarde" ? "#ffb066" : phase === "manha" ? "#ffd2b0" : "#fff3d6",
      dark: night ? 0.38 : /chuva|tempestade/.test(k) ? 0.18 : 0,
      grade: phase === "manha" ? "rgba(255,170,150,0.07)" : warm ? "rgba(255,150,60,0.09)" : null,
      frost: temp != null && temp <= -2 ? Math.min(1, 0.4 + (-2 - temp) / 12) : 0,
    };
  }

  function rebuild() {
    const r = cv.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    dpr = Math.min(2, devicePixelRatio || 1);
    cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
    L = sceneLayout(r.width, r.height);
    S = sceneState();
    const k = L.scale * dpr;
    const mk = (fn) => {
      const c = layer(cv.width, cv.height), g = c.getContext("2d");
      g.setTransform(k, 0, 0, k, 0, L.oy * k);
      fn(g, L, S);
      return c;
    };
    skyC = mk(drawSkyLayer); landC = mk(drawLandLayer); roomC = mk(drawRoomLayer);
    // nuvens: quantidade e cor conforme o tempo
    const { x0, x1, y0 } = L.win, ww = x1 - x0;
    const n = /^(sol|lua)$/.test(S.kind) ? 1 : /-nuvem$/.test(S.kind) ? 3 : S.clearish ? 1 : 7;
    const stormy = /chuva|tempestade/.test(S.kind);
    const tone = S.night ? ["#5d6a8c", "#3c4766", "#262e48"] : stormy ? ["#a8b0bc", "#7c8796", "#566170"]
      : S.phase === "tarde" ? ["#ffe2c4", "#f0b08c", "#a98aa0"] : S.phase === "manha" ? ["#fff2ec", "#f5cfc8", "#b8b4cc"] : ["#ffffff", "#eef3f9", "#b9c6d8"];
    cloudSprites = [0, 1, 2].map((i) => cloudSprite(k * 1.2, 40 + i, tone));
    clouds = Array.from({ length: n }, (_, i) => ({ x: x0 - 20 + (i / n) * (ww + 40) + Math.random() * 20, y: y0 + 4 + Math.random() * (S.clearish ? 26 : 34),
      s: (S.clearish ? 0.55 : 0.8) + Math.random() * 0.5, v: 0.6 + Math.random() * 0.6, sp: i % 3 }));
    // chuva e neve lá fora; gotas escorrendo no vidro
    const rain = /chuva|garoa|tempestade/.test(S.kind), snow = S.kind === "neve";
    drops = Array.from({ length: rain ? (S.kind === "garoa" ? 50 : 110) : snow ? 90 : 0 }, () => ({ x: x0 + Math.random() * ww, y: L.win.y0 + Math.random() * 94,
      z: 0.4 + Math.random() * 0.6, p: Math.random() * 6.3 }));
    glass = rain ? Array.from({ length: S.kind === "garoa" ? 10 : 22 }, () => ({ x: x0 + 3 + Math.random() * (ww - 6), y: L.win.y0 + Math.random() * 90,
      r: 0.6 + Math.random() * 1.2, v: 0, wait: Math.random() * 200 })) : [];
    smoke = []; motes = []; steam = [];
    birds = !S.night && S.clearish ? [{ x: x0 - 10, y: y0 + 30, p: 0 }, { x: x0 - 18, y: y0 + 26, p: 1.3 }, { x: x0 - 24, y: y0 + 33, p: 2.1 }] : [];
    sceneKey = key();
    return true;
  }
  function key() {
    const d = new Date();
    return [wx?.kind, wx?.isDay, wx?.temp != null ? Math.round(wx.temp) : "", d.getHours(), d.getMinutes(), cv.clientWidth, cv.clientHeight].join("|");
  }

  function palette(m) {
    const p = { ...FUR };
    if (S.night) for (const k of ["base", "shade", "light", "cream", "creamShade", "inner"]) p[k] = mix(p[k], "#4a4f86", 0.28);
    else if (S.phase === "tarde") for (const k of ["base", "light", "cream"]) p[k] = mix(p[k], "#ffb070", 0.12);
    p.hat = S.xmas; p.scarf = S.temp != null && S.temp <= 2;
    return p;
  }

  function showBubble(text, seconds = 4) { bubbleText = text; bubbleUntil = performance.now() + seconds * 1000; }
  function heart() { hearts.push({ x: L.fox.x + (Math.random() * 30 - 15), y: L.fox.y - 80, v: 0.5 + Math.random() * 0.4, life: 1, s: 0.7 + Math.random() * 0.6 }); }

  function line() {
    if (!say) return;
    if (alert) { say.textContent = alert.texto; say.dataset.tipo = alert.tipo; return; }
    delete say.dataset.tipo;
    const st = document.body.dataset.state;
    const h = new Date().getHours();
    say.textContent = st === "listening" ? "Estou ouvindo…" : st === "thinking" ? "Pensando…" : st === "speaking" ? ""
      : (h >= 23 || h < 6) && performance.now() >= wakeUntil ? "Zzz… (toque para acordar)" : idleLine(wx, h);
  }
  function clearAlert() { alert = null; if (meta) meta.textContent = ""; line(); }

  function draw(nowMs) {
    if (!L || key() !== sceneKey) { if (!rebuild()) return; }
    const dt = Math.min(4, (nowMs - (last || nowMs - 33)) / 16.7);
    last = nowMs;
    const t = nowMs / 1000;
    if (alert && (Date.now() - alert.desde) / 1000 > ALERT_SECONDS) alert.calmo = true;
    if (alert && (Date.now() - alert.desde) / 1000 > BADGE_SECONDS) clearAlert();
    const m = mascotMood({ state: document.body.dataset.state || "idle", hour: new Date().getHours(), alert, petUntil, wakeUntil, now: nowMs, t, wx });
    const k = L.scale * dpr, { x0, x1, y0, y1 } = L.win, ww = x1 - x0;
    const wind = S.wind, slant = Math.min(1.3, wind / 28);

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.drawImage(skyC, 0, 0);
    ctx.setTransform(k, 0, 0, k, 0, L.oy * k);
    ctx.save(); ctx.beginPath(); ctx.rect(x0, y0, ww, y1 - y0); ctx.clip();
    // estrelas piscando, estrela cadente, sol pulsando
    if (S.night && S.clearish) {
      const R = rng(99);
      for (let i = 0; i < 14; i++) {
        const sx = x0 + R() * ww, sy = y0 + R() * 55, ph = R() * 6.3;
        const a = 0.3 + 0.7 * Math.abs(Math.sin(t * 0.9 + ph));
        ctx.fillStyle = `rgba(255,255,255,${a.toFixed(2)})`; ctx.fillRect(sx - 0.35, sy - 1.1, 0.7, 2.2); ctx.fillRect(sx - 1.1, sy - 0.35, 2.2, 0.7);
      }
      if (!shooting && Math.random() < 0.0015 * dt) shooting = { x: x0 + Math.random() * ww * 0.6, y: y0 + 4 + Math.random() * 20, life: 1 };
      if (shooting) {
        const s = shooting; s.x += 2.4 * dt; s.y += 0.9 * dt; s.life -= 0.03 * dt;
        const g = ctx.createLinearGradient(s.x - 16, s.y - 6, s.x, s.y);
        g.addColorStop(0, "rgba(255,255,255,0)"); g.addColorStop(1, `rgba(255,255,255,${Math.max(0, s.life)})`);
        ctx.strokeStyle = g; ctx.lineWidth = 0.8; ctx.beginPath(); ctx.moveTo(s.x - 16, s.y - 6); ctx.lineTo(s.x, s.y); ctx.stroke();
        if (s.life <= 0) shooting = null;
      }
    }
    // nuvens com volume, andando com o vento
    for (const c of clouds) {
      c.x += (0.04 + wind * 0.004) * c.v * dt;
      const spr = cloudSprites[c.sp], w = (spr.width / k) * c.s / 1.2, h = (spr.height / k) * c.s / 1.2;
      if (c.x > x1 + 4) c.x = x0 - w;
      ctx.drawImage(spr, c.x, c.y, w, h);
    }
    if (bolt) {
      ctx.strokeStyle = `rgba(230,240,255,${bolt.life.toFixed(2)})`; ctx.lineWidth = 1.1; ctx.beginPath();
      bolt.pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.stroke();
      bolt.life -= 0.08 * dt; if (bolt.life <= 0) bolt = null;
    }
    ctx.restore();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(landC, 0, 0);
    ctx.setTransform(k, 0, 0, k, 0, L.oy * k);
    ctx.save(); ctx.beginPath(); ctx.rect(x0, y0, ww, y1 - y0); ctx.clip();
    // fumaça das chaminés das fábricas, indo com o vento
    if (Math.random() < 0.12 * dt) for (const [cx, cy] of S.chimneys || []) smoke.push({ x: cx, y: cy, r: 1.2, a: 0.5 });
    for (let i = smoke.length - 1; i >= 0; i--) {
      const s = smoke[i]; s.y -= 0.12 * dt; s.x += (0.03 + wind * 0.006) * dt; s.r += 0.03 * dt; s.a -= 0.004 * dt;
      ctx.fillStyle = S.night ? `rgba(150,150,175,${Math.max(0, s.a * 0.35).toFixed(3)})` : `rgba(235,235,240,${Math.max(0, s.a * 0.45).toFixed(3)})`;
      ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 6.3); ctx.fill();
      if (s.a <= 0) smoke.splice(i, 1);
    }
    // janelas acesas piscando de leve
    if (S.night) for (const [wx2, wy] of S.windows || []) { ctx.fillStyle = `rgba(255,220,140,${(0.2 + 0.2 * Math.sin(t * 0.7 + wx2)).toFixed(2)})`; ctx.fillRect(wx2 - 0.6, wy - 0.6, 2.6, 3); }
    // passarinhos de dia
    for (const b of birds) {
      b.x += 0.25 * dt; b.p += 0.25 * dt;
      if (b.x > x1 + 10) { b.x = x0 - 20 - Math.random() * 120; b.y = y0 + 20 + Math.random() * 20; }
      const f = Math.sin(b.p) * 1.4;
      ctx.strokeStyle = "rgba(40,40,60,0.7)"; ctx.lineWidth = 0.5;
      ctx.beginPath(); ctx.moveTo(b.x - 2, b.y - f); ctx.quadraticCurveTo(b.x - 1, b.y - f * 0.3, b.x, b.y); ctx.quadraticCurveTo(b.x + 1, b.y - f * 0.3, b.x + 2, b.y - f); ctx.stroke();
    }
    // pinheiro grande na frente, balançando com o vento
    const sway = Math.sin(t * (0.8 + wind / 25)) * (0.012 + wind / 1200);
    const px = x0 + ww * 0.16;
    ctx.save(); ctx.translate(px, y1); ctx.rotate(sway); ctx.translate(-px, -y1);
    pine(ctx, px, y1 + 2, 46, S.night ? "#0d1a26" : "#1f4a35", S.snowy ? (S.night ? "#b7c3de" : "#ffffff") : null, S.night ? null : "rgba(255,255,255,0.08)");
    ctx.restore();
    // chuva e neve (gotas da frente maiores e mais rápidas)
    if (/chuva|garoa|tempestade/.test(S.kind)) {
      ctx.strokeStyle = S.night ? "rgba(185,205,240,0.7)" : "rgba(225,238,255,0.85)"; ctx.lineWidth = 0.55; ctx.beginPath();
      for (const d of drops) {
        d.y += 3.2 * d.z * dt; d.x += slant * 1.4 * d.z * dt;
        if (d.y > y1) { d.y = y0 - 6; d.x = x0 + Math.random() * ww; } if (d.x > x1) d.x -= ww;
        ctx.moveTo(d.x, d.y); ctx.lineTo(d.x - slant * 2.4 * d.z, d.y - 5 * d.z);
      }
      ctx.stroke();
    } else if (S.kind === "neve") {
      ctx.fillStyle = "#ffffff";
      for (const d of drops) {
        d.p += 0.03 * dt; d.y += 0.35 * d.z * dt; d.x += (Math.sin(d.p) * 0.22 + slant * 0.5) * d.z * dt;
        if (d.y > y1) { d.y = y0 - 3; d.x = x0 + Math.random() * ww; } if (d.x > x1) d.x -= ww;
        ctx.globalAlpha = 0.5 + d.z * 0.5; ctx.beginPath(); ctx.arc(d.x, d.y, 0.35 + d.z * 0.75, 0, 6.3); ctx.fill();
      }
      ctx.globalAlpha = 1;
    }
    if (S.kind === "neblina") {
      for (let i = 0; i < 3; i++) {
        const fx = x0 + ((t * (3 + i) + i * 70) % (ww + 120)) - 60, fy = y1 - 30 + i * 9;
        const g = ctx.createRadialGradient(fx, fy, 2, fx, fy, 60);
        g.addColorStop(0, "rgba(235,240,245,0.55)"); g.addColorStop(1, "rgba(235,240,245,0)");
        ctx.fillStyle = g; ctx.fillRect(fx - 60, fy - 30, 120, 60);
      }
      ctx.fillStyle = "rgba(230,236,242,0.3)"; ctx.fillRect(x0, y0, ww, y1 - y0);
    }
    // gotas no vidro: paradas, de vez em quando uma escorre deixando rastro
    for (const g of glass) {
      if (g.v === 0 && (g.wait -= dt) < 0 && Math.random() < 0.01) g.v = 0.3 + Math.random() * 0.5;
      if (g.v) { g.y += g.v * dt; if (g.y > y1) { g.y = y0 + Math.random() * 40; g.x = x0 + 3 + Math.random() * (ww - 6); g.v = 0; g.wait = 100 + Math.random() * 300; } }
      if (g.v) { ctx.fillStyle = "rgba(255,255,255,0.12)"; ctx.fillRect(g.x - 0.3, g.y - 10, 0.6, 10); }
      ctx.fillStyle = "rgba(20,30,50,0.25)"; ctx.beginPath(); ctx.arc(g.x, g.y, g.r, 0, 6.3); ctx.fill();
      ctx.fillStyle = "rgba(255,255,255,0.6)"; ctx.beginPath(); ctx.arc(g.x - g.r * 0.3, g.y + g.r * 0.35, g.r * 0.45, 0, 6.3); ctx.fill();
    }
    if (S.kind === "tempestade" && flash <= 0 && Math.random() < 0.003 * dt) {
      flash = 1;
      let bx = x0 + ww * (0.3 + Math.random() * 0.5), by = y0; const pts = [[bx, by]];
      while (by < y1 - 30) { by += 5 + Math.random() * 6; bx += (Math.random() - 0.5) * 8; pts.push([bx, by]); }
      bolt = { pts, life: 1 };
    }
    ctx.restore();

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(roomC, 0, 0);
    ctx.setTransform(k, 0, 0, k, 0, L.oy * k);
    // poeirinha brilhando na luz da janela
    if (S.shaft > 0.5) {
      if (motes.length < 26) motes.push({ x: x0 + Math.random() * (ww + 40), y: y1 + 20 + Math.random() * 60, p: Math.random() * 6.3 });
      for (const d of motes) {
        d.p += 0.02 * dt; d.x += Math.sin(d.p) * 0.05 * dt; d.y += Math.cos(d.p * 0.7) * 0.04 * dt;
        ctx.fillStyle = `rgba(255,245,215,${(0.25 + 0.35 * Math.abs(Math.sin(d.p * 2))).toFixed(2)})`; ctx.fillRect(d.x, d.y, 0.6, 0.6);
      }
    }
    // vapor da caneca
    if (Math.random() < 0.12 * dt) steam.push({ x: x0 + 18, y: y1 - 0.5, a: 0.4, p: Math.random() * 6.3 });
    ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 0.6;
    for (let i = steam.length - 1; i >= 0; i--) {
      const s = steam[i]; s.y -= 0.18 * dt; s.p += 0.08 * dt; s.a -= 0.006 * dt;
      ctx.globalAlpha = Math.max(0, s.a); ctx.beginPath(); ctx.moveTo(s.x + Math.sin(s.p) * 1.4, s.y); ctx.lineTo(s.x + Math.sin(s.p + 0.6) * 1.4, s.y - 2); ctx.stroke();
      if (s.a <= 0) steam.splice(i, 1);
    }
    ctx.globalAlpha = 1;
    // vela de Natal no peitoril
    if (S.xmas) {
      const fx2 = x1 - 18, fy2 = y1 - 5 + Math.sin(t * 9) * 0.3;
      ctx.save(); ctx.globalCompositeOperation = "lighter"; glow(ctx, fx2, fy2, 14, "#ffb347", 0.35 + 0.08 * Math.sin(t * 13)); ctx.restore();
      ctx.fillStyle = "#ffd56b"; ctx.beginPath(); ctx.ellipse(fx2, fy2, 1, 2.2, Math.sin(t * 5) * 0.15, 0, 6.3); ctx.fill();
    }
    // pisca-pisca da árvore e do varal na janela
    if (S.xmas) {
      const cols = ["#ff5a5a", "#ffd34d", "#5ad1ff", "#8dff7a"];
      ctx.save(); ctx.globalCompositeOperation = "lighter";
      (S.treeLights || []).forEach(([lx, ly, c], i) => {
        const on2 = Math.sin(t * 2 + i * 1.9) > -0.2;
        if (on2) glow(ctx, lx, ly, 5, cols[c], S.night ? 0.7 : 0.4);
        ctx.fillStyle = on2 ? cols[c] : rgba(cols[c], 0.35); ctx.beginPath(); ctx.arc(lx, ly, 0.9, 0, 6.3); ctx.fill();
      });
      for (let i = 0; i <= 18; i++) {
        const lx = x0 - 6 + ((ww + 12) * i) / 18, ly = y0 - 5 + Math.sin((i / 18) * Math.PI * 3) * 2.5 + 2;
        const on2 = Math.sin(t * 1.6 + i * 2.3) > -0.3;
        if (on2) glow(ctx, lx, ly, 4.5, cols[i % 4], S.night ? 0.6 : 0.35);
        ctx.fillStyle = on2 ? cols[i % 4] : rgba(cols[i % 4], 0.35); ctx.beginPath(); ctx.arc(lx, ly, 0.9, 0, 6.3); ctx.fill();
      }
      const T = L.tree;
      glow(ctx, T.x, T.y - 104, 12, "#ffe27a", 0.5 + 0.2 * Math.sin(t * 2));
      ctx.restore();
      ctx.fillStyle = "#ffd54f"; ctx.beginPath();
      for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + (i * Math.PI) / 5, r = i % 2 ? 2 : 4.6; ctx.lineTo(T.x + Math.cos(a) * r, T.y - 104 + Math.sin(a) * r); }
      ctx.closePath(); ctx.fill();
    }
    // relâmpago ilumina a sala toda
    if (flash > 0) {
      ctx.fillStyle = `rgba(225,235,255,${(flash * 0.45).toFixed(2)})`; ctx.fillRect(0, -L.oy, L.W, L.H);
      flash -= 0.06 * dt;
    }

    // a raposa
    const F = L.fox;
    const shiver = m.shiver > 0.05 && m.pose !== "sleep" ? Math.sin(t * 55) * m.shiver * 0.6 : 0;
    ctx.fillStyle = "rgba(0,0,0,0.22)"; ctx.beginPath(); ctx.ellipse(F.x, F.y + 1, 32 - m.bounce, 5, 0, 0, 6.3); ctx.fill();
    ctx.save(); ctx.translate(F.x + shiver, F.y - m.bounce); ctx.scale(F.s, F.s);
    if (nowMs > earTwitchAt) { earTwitchEnd = nowMs + 160; earTwitchAt = nowMs + 5000 + Math.random() * 6000; }
    m.earTwitch = nowMs < earTwitchEnd ? -8 : 0;
    if (nowMs > blinkAt) { blinkEnd = nowMs + 140; blinkAt = nowMs + 2500 + Math.random() * 3500; }
    drawFox(ctx, m, t, palette(m), nowMs < blinkEnd ? 0.1 : null);
    ctx.restore();
    // luz da luminária na raposa (borda quente) e luz da janela de dia
    if (S.lampOn) { ctx.save(); ctx.globalCompositeOperation = "lighter"; glow(ctx, F.x - 4, F.y - 90 * F.s, 40, "#ffb060", 0.12); ctx.restore(); }

    // corações, zzz e balão
    for (let i = hearts.length - 1; i >= 0; i--) {
      const h = hearts[i];
      h.y -= h.v * dt; h.life -= 0.012 * dt; h.x += Math.sin(t * 3 + i) * 0.25;
      ctx.save(); ctx.globalAlpha = Math.max(0, h.life); ctx.translate(h.x, h.y); ctx.scale(h.s, h.s);
      ctx.fillStyle = "#ff5f7e"; ctx.beginPath(); ctx.moveTo(0, 3); ctx.bezierCurveTo(0, -1, -6, -1, -6, 3); ctx.bezierCurveTo(-6, 6, 0, 9, 0, 11); ctx.bezierCurveTo(0, 9, 6, 6, 6, 3); ctx.bezierCurveTo(6, -1, 0, -1, 0, 3); ctx.fill();
      ctx.restore();
      if (h.life <= 0) hearts.splice(i, 1);
    }
    if (m.zz && (!zzs.length || zzs[zzs.length - 1].age > 70)) zzs.push({ x: F.x + 14, y: F.y - 78, age: 0 });
    for (let i = zzs.length - 1; i >= 0; i--) {
      const z = zzs[i];
      z.age += dt; z.y -= 0.22 * dt; z.x += 0.14 * dt;
      ctx.globalAlpha = Math.max(0, 1 - z.age / 200); ctx.fillStyle = "#ffffff";
      ctx.font = `700 ${(7 + z.age / 14).toFixed(1)}px sans-serif`; ctx.fillText("z", z.x, z.y); ctx.globalAlpha = 1;
      if (z.age > 200 || !m.zz) zzs.splice(i, 1);
    }
    const text = nowMs < bubbleUntil ? bubbleText : m.bubble || (alert ? alert.icon : "");
    box.style.setProperty("--face-rgb", alert ? alert.rgb : "var(--accent-rgb)");
    if (text) {
      ctx.font = "700 9px system-ui, sans-serif";
      const w = Math.min(130, ctx.measureText(text).width + 14), bx = Math.min(L.W - w - 4, F.x + 18), by = F.y - 128 * F.s + (m.pose === "sleep" ? 10 : 0);
      ctx.fillStyle = "rgba(255,255,255,0.95)"; ctx.strokeStyle = "#c46f2a"; ctx.lineWidth = 0.9;
      rr(ctx, bx, by, w, 17, 8.5); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(bx + 8, by + 16); ctx.lineTo(bx + 4, by + 23); ctx.lineTo(bx + 14, by + 16); ctx.fill();
      ctx.fillStyle = "#3a2420"; ctx.textAlign = "center"; ctx.fillText(text, bx + w / 2, by + 12); ctx.textAlign = "start";
    }
    if (alert && !alert.calmo) { ctx.fillStyle = `rgba(${alert.rgb},${(0.08 + 0.06 * Math.sin(t * 6)).toFixed(3)})`; ctx.fillRect(0, -L.oy, L.W, L.H); }
  }

  const shown = () => document.visibilityState === "visible" && document.body.dataset.page === "widgets" && box.offsetParent !== null;
  function loop(now) {
    frame = requestAnimationFrame(loop);
    if (now - last < 33 || !shown()) return;
    draw(now);
  }

  // toques: na raposa = carinho; na janela = o tempo; na árvore = feliz Natal
  on(cv, "click", (ev) => {
    if (!L) return;
    const r = cv.getBoundingClientRect();
    const x = (ev.clientX - r.left) / L.scale, y = (ev.clientY - r.top) / L.scale - L.oy;
    const now = performance.now();
    if (alert) { clearAlert(); return; }
    const F = L.fox, T = L.tree, Wn = L.win;
    if (Math.abs(x - F.x) < 40 * F.s + 6 && y > F.y - 130 * F.s && y < F.y + 8) {
      const h = new Date().getHours();
      if ((h >= 23 || h < 6) && now >= wakeUntil) { wakeUntil = now + 20000; showBubble("Uaaah… oi!", 3); line(); return; }
      petUntil = now + 2200;
      for (let i = 0; i < 4; i++) setTimeout(heart, i * 120);
      showBubble(PETS[Math.floor(Math.random() * PETS.length)], 2.5);
      return;
    }
    if (x > Wn.x0 && x < Wn.x1 && y > Wn.y0 && y < Wn.y1) {
      showBubble(wx?.temp != null ? `${Math.round(wx.temp)} °C lá fora` : "Olhando o tempo…", 3);
      return;
    }
    if (S?.xmas && Math.abs(x - T.x) < 32 && y > T.y - 110 && y < T.y + 4) { showBubble("Feliz Natal! 🎄", 3); for (let i = 0; i < 3; i++) setTimeout(heart, i * 150); }
  });
  on(window, "sexta:recado", (e) => {
    const n = e.detail || {};
    const a = ALERTS[n.tipo];
    if (!a) { showBubble("📩", 3); return; }
    wakeUntil = performance.now() + 60000;
    alert = { ...a, tipo: n.tipo, texto: String(n.texto || "").slice(0, 160), desde: Date.now(), calmo: false };
    bubbleUntil = 0; petUntil = 0;
    if (meta) meta.textContent = `● ${a.nome.toUpperCase()}`;
    line();
  });
  on(window, "sexta:wx", (e) => { wx = e.detail; line(); });
  const ro = new ResizeObserver(() => { sceneKey = ""; if (calm) draw(performance.now()); });
  ro.observe(cv);
  const mo = new MutationObserver(() => { if (document.body.dataset.state !== "idle") wakeUntil = performance.now() + 60000; line(); });
  mo.observe(document.body, { attributes: true, attributeFilter: ["data-state"] });
  const iv = setInterval(line, 60000);
  line();
  if (calm) draw(performance.now());
  else frame = requestAnimationFrame(loop);
  const calmIv = calm ? setInterval(() => shown() && draw(performance.now()), 1000) : 0;

  return () => {
    ac.abort(); mo.disconnect(); ro.disconnect(); clearInterval(iv); clearInterval(calmIv); cancelAnimationFrame(frame);
    box.classList.remove("is-mascot"); box.innerHTML = "";
  };
}
