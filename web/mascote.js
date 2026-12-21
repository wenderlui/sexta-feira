// Mascote da Sexta-feira: uma raposinha em desenho (personagem original) que mora numa salinha com
// janela. Lá fora o céu segue o tempo real de Lowell (sol, nuvens, chuva, neve, vento, neblina,
// tempestade), a hora (manhã, dia, fim de tarde, noite com lua e estrelas) e a época (Natal).
// Ela reage à voz (orelhas em pé ouvindo, olha para cima pensando, boca mexendo ao falar), aos avisos
// importantes (pula com o ícone do aviso) e ao toque (carinho com coraçõezinhos). De madrugada dorme.

import { moonPhase, moonLight } from "./weather-anim.js";

const NS = "http://www.w3.org/2000/svg";
const ALERT_SECONDS = 20;
const BADGE_SECONDS = 15 * 60;

// ------------------------------------------------------------------ partes puras (testadas)
export function isChristmas(d = new Date()) {
  const m = d.getMonth() + 1, day = d.getDate();
  return m === 12 || (m === 1 && day <= 6);
}

/** manha | dia | tarde | noite. De noite vale o is_day do Open-Meteo; senão, a hora. */
export function skyPhase(hour, isDay = true) {
  if (!isDay || hour < 5 || hour >= 21) return "noite";
  if (hour < 9) return "manha";
  if (hour >= 15) return "tarde";
  return "dia";
}

const SKY = {
  manha: ["#8fc9f0", "#ffd9b0"], dia: ["#4fa9ec", "#bfe5ff"], tarde: ["#5f6fc7", "#ffad73"], noite: ["#0a1433", "#25386c"],
};
const SKY_GRAY = { manha: ["#9aa9b8", "#d6d0c8"], dia: ["#8b9eb0", "#c9d3dc"], tarde: ["#6d7590", "#c9a58c"], noite: ["#121826", "#2a3245"] };

export function skyColors(phase, kind = "") {
  const gray = /nuvem$|^nuvem|chuva|garoa|tempestade|neve|neblina/.test(kind) && !/^(sol|lua)-nuvem$/.test(kind);
  const c = (gray ? SKY_GRAY : SKY)[phase] || SKY.dia;
  return kind === "tempestade" ? c.map((x) => shade(x, -0.25)) : c;
}

function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const f = (v) => Math.max(0, Math.min(255, Math.round(v + (k < 0 ? v * k : (255 - v) * k))));
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => f(v).toString(16).padStart(2, "0")).join("")}`;
}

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

const PETS = ["Hehe! 💛", "Oi, Wender!", "Mais carinho!", "Ronron…", "Gostei! ✨"];

// ------------------------------------------------------------------ desenho
function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.append(e);
  return e;
}

function cloudShape(g, x, y, s) {
  const c = el("g", { class: "ms-cloud", transform: `translate(${x} ${y}) scale(${s})` }, g);
  for (const [cx, cy, r] of [[0, 0, 9], [10, -5, 11], [22, 0, 9], [11, 4, 10]]) el("circle", { cx, cy, r }, c);
  return c;
}

const SCENE = `
<defs>
  <linearGradient id="ms-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" id="ms-sky0"/><stop offset="1" id="ms-sky1"/></linearGradient>
  <clipPath id="ms-win"><rect x="26" y="24" width="116" height="88" rx="3"/></clipPath>
  <mask id="ms-moonmask"><rect x="0" y="0" width="320" height="200" fill="#fff"/><circle class="ms-moonshadow" cx="123" cy="39" r="10.5" fill="#000"/></mask>
  <radialGradient id="ms-glow"><stop offset="0" stop-color="#ffe9a8" stop-opacity=".55"/><stop offset="1" stop-color="#ffe9a8" stop-opacity="0"/></radialGradient>
  <radialGradient id="ms-sunglow"><stop offset="0" stop-color="#fff3b0" stop-opacity=".9"/><stop offset="1" stop-color="#ffd34d" stop-opacity="0"/></radialGradient>
  <filter id="ms-blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="1.6"/></filter>
</defs>
<rect class="ms-wall" x="0" y="0" width="320" height="152"/>
<g class="ms-stripes"></g>
<g clip-path="url(#ms-win)" class="ms-out">
  <rect x="20" y="20" width="130" height="100" fill="url(#ms-sky)"/>
  <g class="ms-stars"></g>
  <g class="ms-sun"><circle cx="112" cy="46" r="22" fill="url(#ms-sunglow)"/><circle cx="112" cy="46" r="10" fill="#ffd54f"/></g>
  <g class="ms-moon"><circle cx="118" cy="44" r="18" fill="url(#ms-glow)"/><circle cx="118" cy="44" r="10" fill="#fff3c4" mask="url(#ms-moonmask)"/></g>
  <g class="ms-clouds"></g>
  <path class="ms-hill2" d="M20 96 Q50 80 82 92 T150 88 V120 H20Z"/>
  <path class="ms-hill" d="M20 104 Q60 94 100 102 T150 100 V120 H20Z"/>
  <g class="ms-tree">
    <rect x="58" y="88" width="4" height="14" fill="#6b4a2f"/>
    <path class="ms-pine" d="M60 58 L71 76 H66 L74 88 H46 L54 76 H49Z"/>
    <path class="ms-cap" d="M60 58 L65 66 H55Z M53 76 L57 72 L61 76Z M63 76 L67 72 L70 76Z"/>
  </g>
  <g class="ms-house"><rect x="104" y="86" width="22" height="16" fill="#c96f5a"/><path d="M101 87 L115 76 L129 87Z" fill="#7a4b3a"/>
    <path class="ms-roofsnow" d="M101 87 L115 76 L129 87 L126 87 L115 79 L104 87Z" fill="#fff"/>
    <rect class="ms-houselight" x="108" y="91" width="6" height="5" fill="#ffd77a"/><rect class="ms-houselight" x="117" y="91" width="6" height="5" fill="#ffd77a"/></g>
  <g class="ms-precip"></g>
  <rect class="ms-fog" x="20" y="20" width="130" height="100" fill="#e8eef3"/>
  <rect class="ms-flash" x="20" y="20" width="130" height="100" fill="#fff"/>
  <rect class="ms-pane" x="26" y="24" width="116" height="88"/>
</g>
<g class="ms-frame">
  <rect x="26" y="24" width="116" height="88" rx="3" fill="none" stroke="#fdf6ea" stroke-width="5"/>
  <line x1="84" y1="24" x2="84" y2="112" stroke="#fdf6ea" stroke-width="3.5"/>
  <line x1="26" y1="68" x2="142" y2="68" stroke="#fdf6ea" stroke-width="3.5"/>
  <rect x="20" y="111" width="128" height="7" rx="2" fill="#e9d9c0"/>
  <path class="ms-curtain" d="M14 16 Q24 60 18 120 L30 120 Q32 60 30 16Z"/>
  <path class="ms-curtain" d="M138 16 Q136 60 138 120 L150 120 Q144 60 154 16Z"/>
  <rect x="8" y="12" width="152" height="5" rx="2.5" fill="#8a6446"/>
</g>
<g class="ms-garland"></g>
<rect x="0" y="148" width="320" height="5" fill="#8f6240"/>
<rect class="ms-floor" x="0" y="152" width="320" height="48"/>
<g class="ms-planks"></g>
<ellipse cx="205" cy="176" rx="78" ry="14" fill="#5b8fb0" opacity=".9"/>
<ellipse cx="205" cy="176" rx="62" ry="10" fill="none" stroke="#e8f1f6" stroke-width="2" stroke-dasharray="6 5" opacity=".7"/>
<g class="ms-xmas">
  <rect x="283" y="136" width="6" height="12" fill="#6b4a2f"/>
  <path d="M286 62 L302 92 H295 L308 116 H298 L313 140 H259 L274 116 H264 L277 92 H270Z" fill="#2f8f4e" stroke="#20683a" stroke-width="1.5"/>
  <rect x="262" y="140" width="16" height="13" rx="2" fill="#d94b4b"/><rect x="268" y="140" width="4" height="13" fill="#ffd54f"/>
  <rect x="292" y="143" width="20" height="10" rx="2" fill="#3c7dd9"/><rect x="300" y="143" width="4" height="10" fill="#fff"/>
</g>
<g class="ms-plant"><path d="M282 150 h20 l-3 -18 h-14z" fill="#c77b52"/><path d="M292 132 C280 110 270 112 268 100 C282 104 288 112 292 128 C294 108 300 98 312 96 C306 110 298 116 293 132Z" fill="#3f9b5c"/></g>
<g class="ms-lamp"><rect x="166" y="40" width="3" height="20" fill="#8a6446"/><path d="M158 60 h19 l-4 -10 h-11z" fill="#f4c77a"/><circle class="ms-lampglow" cx="167" cy="62" r="46" fill="url(#ms-glow)"/></g>
<ellipse class="ms-shadow" cx="205" cy="168" rx="34" ry="6" fill="#000" opacity=".18"/>
<g class="ms-cushion"><ellipse cx="205" cy="163" rx="40" ry="11" fill="#c9474b"/><ellipse cx="205" cy="159" rx="36" ry="8" fill="#e2626a"/></g>
<g class="ms-pet">
  <g class="ms-tail">
    <path d="M222 150 C252 152 266 122 252 100 C247 92 237 94 239 104 C245 122 238 138 219 140Z" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5"/>
    <path class="ms-tailtip" d="M252 100 C247 92 237 94 239 104 C241 110 244 113 246 117 C252 112 256 106 252 100Z"/>
  </g>
  <g class="ms-body">
    <ellipse cx="190" cy="156" rx="11" ry="7" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5"/>
    <ellipse cx="220" cy="156" rx="11" ry="7" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5"/>
    <ellipse cx="205" cy="140" rx="24" ry="21" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5"/>
    <ellipse cx="205" cy="146" rx="13" ry="13" fill="#fff0d9"/>
    <ellipse cx="198" cy="159" rx="5.5" ry="4" fill="#fff0d9" stroke="#c46f2a" stroke-width="1.2"/>
    <ellipse cx="212" cy="159" rx="5.5" ry="4" fill="#fff0d9" stroke="#c46f2a" stroke-width="1.2"/>
  </g>
  <g class="ms-scarf"><path d="M183 122 Q205 134 227 122 L228 130 Q205 142 182 130Z" fill="#2ab0c5"/>
    <path d="M214 129 L222 128 L224 146 L216 147Z" fill="#2ab0c5"/><path d="M216 147 h8 M215 143 h8" stroke="#e8fbff" stroke-width="1.4"/></g>
  <g class="ms-head">
    <g class="ms-earL"><path d="M188 100 L177 64 Q187 66 201 90Z" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5" stroke-linejoin="round"/>
      <path d="M187 96 L181 72 Q187 76 196 91Z" fill="#ffb7b2"/></g>
    <g class="ms-earR"><path d="M222 100 L233 64 Q223 66 209 90Z" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5" stroke-linejoin="round"/>
      <path d="M223 96 L229 72 Q223 76 214 91Z" fill="#ffb7b2"/></g>
    <ellipse cx="205" cy="108" rx="25" ry="22" fill="#f0a04b" stroke="#c46f2a" stroke-width="1.5"/>
    <path d="M181 110 l-6 3 l7 1 M229 110 l6 3 l-7 1" stroke="#c46f2a" stroke-width="1.3" fill="none"/>
    <ellipse cx="205" cy="117" rx="15" ry="10" fill="#fff0d9"/>
    <ellipse class="ms-blush" cx="189" cy="115" rx="4.5" ry="2.6" fill="#ff8f8f"/>
    <ellipse class="ms-blush" cx="221" cy="115" rx="4.5" ry="2.6" fill="#ff8f8f"/>
    <g class="ms-eyes">
      <g class="ms-eyeL"><ellipse cx="196" cy="106" rx="4.6" ry="6" fill="#2b1d1a"/><circle cx="197.6" cy="103.6" r="1.7" fill="#fff"/><circle cx="194.6" cy="108.4" r=".8" fill="#fff"/></g>
      <g class="ms-eyeR"><ellipse cx="214" cy="106" rx="4.6" ry="6" fill="#2b1d1a"/><circle cx="215.6" cy="103.6" r="1.7" fill="#fff"/><circle cx="212.6" cy="108.4" r=".8" fill="#fff"/></g>
    </g>
    <path class="ms-eyesHappy" d="M191 108 Q196 101 201 108 M209 108 Q214 101 219 108" stroke="#2b1d1a" stroke-width="2.2" fill="none" stroke-linecap="round"/>
    <path class="ms-eyesClosed" d="M191 106 Q196 110 201 106 M209 106 Q214 110 219 106" stroke="#2b1d1a" stroke-width="2.2" fill="none" stroke-linecap="round"/>
    <path d="M202.6 112 L207.4 112 L205 114.8Z" fill="#3a2420"/>
    <path class="ms-mouth" fill="none" stroke="#3a2420" stroke-width="1.5" stroke-linecap="round"/>
    <ellipse class="ms-mouthOpen" cx="205" cy="119.5" rx="3.2" ry="0" fill="#8a2f2f"/>
    <path class="ms-gem" d="M205 86 L209.5 91.5 L205 97 L200.5 91.5Z"/>
    <g class="ms-hat"><path d="M191 90 Q196 66 214 60 Q224 70 219 90Z" fill="#d93b3b"/>
      <path d="M188 88 Q205 83 222 88 L222 94 Q205 89 188 94Z" fill="#fff"/><circle cx="214" cy="59" r="4.5" fill="#fff"/></g>
  </g>
</g>
<rect class="ms-shade" x="0" y="0" width="320" height="200" fill="#060a24"/>
<g class="ms-lights"></g>
<g class="ms-zz"></g>
<g class="ms-hearts"></g>
<g class="ms-bubble"><rect x="0" y="0" width="40" height="22" rx="11" fill="#fff" stroke="#c46f2a" stroke-width="1.2"/>
  <path d="M10 21 L6 29 L17 21Z" fill="#fff" stroke="#c46f2a" stroke-width="1.2" stroke-linejoin="round"/><rect x="8" y="19" width="12" height="3" fill="#fff"/>
  <text x="20" y="15" text-anchor="middle"></text></g>
`;

export function startMascot({ box, say, meta, ALERTS, idleLine }) {
  const ac = new AbortController();
  const on = (target, ev, fn) => target.addEventListener(ev, fn, { signal: ac.signal });
  box.innerHTML = "";
  box.classList.add("is-mascot");
  const svg = el("svg", { viewBox: "0 0 320 200", preserveAspectRatio: "xMidYMid slice", class: "ms-svg", role: "img",
    "aria-label": "Mascote da Sexta-feira na sala" }, box);
  svg.innerHTML = SCENE;
  const q = (s) => svg.querySelector(s);
  const P = {
    sky0: q("#ms-sky0"), sky1: q("#ms-sky1"), stars: q(".ms-stars"), sun: q(".ms-sun"), moon: q(".ms-moon"), clouds: q(".ms-clouds"),
    precip: q(".ms-precip"), fog: q(".ms-fog"), flash: q(".ms-flash"), tree: q(".ms-tree"), out: q(".ms-out"), wall: q(".ms-wall"),
    floor: q(".ms-floor"), shade: q(".ms-shade"), lampglow: q(".ms-lampglow"), xmas: q(".ms-xmas"), plant: q(".ms-plant"),
    lights: q(".ms-lights"), garland: q(".ms-garland"), pet: q(".ms-pet"), tail: q(".ms-tail"), head: q(".ms-head"), body: q(".ms-body"),
    earL: q(".ms-earL"), earR: q(".ms-earR"), eyes: q(".ms-eyes"), eyeL: q(".ms-eyeL"), eyeR: q(".ms-eyeR"), happy: q(".ms-eyesHappy"),
    closed: q(".ms-eyesClosed"), mouth: q(".ms-mouth"), mouthOpen: q(".ms-mouthOpen"), hat: q(".ms-hat"), scarf: q(".ms-scarf"),
    zz: q(".ms-zz"), hearts: q(".ms-hearts"), bubble: q(".ms-bubble"), bubbleText: q(".ms-bubble text"), bubbleRect: q(".ms-bubble rect"),
    shadow: q(".ms-shadow"), moonShadow: q(".ms-moonshadow"), houselights: [...svg.querySelectorAll(".ms-houselight")], stripes: q(".ms-stripes"), planks: q(".ms-planks"),
  };
  for (let x = 6; x < 320; x += 18) el("rect", { x, y: 0, width: 7, height: 148, class: "ms-stripe" }, P.stripes);
  for (let x = -10; x < 320; x += 46) el("line", { x1: x, y1: 152, x2: x + 22, y2: 200, class: "ms-plank" }, P.planks);
  const stars = Array.from({ length: 22 }, () => el("circle", { cx: (28 + Math.random() * 112).toFixed(1), cy: (26 + Math.random() * 56).toFixed(1),
    r: (0.5 + Math.random() * 0.9).toFixed(2), fill: "#fff" }, P.stars));
  const starPhase = stars.map(() => Math.random() * 6.28);
  const clouds = [cloudShape(P.clouds, 34, 40, 1), cloudShape(P.clouds, 84, 52, 0.8), cloudShape(P.clouds, 120, 34, 0.7), cloudShape(P.clouds, 60, 30, 0.6)];
  const cloudX = [34, 84, 120, 60];
  const xmasLights = [[280, 84], [292, 98], [274, 104], [287, 112], [300, 120], [270, 126], [282, 132], [298, 136], [286, 70]]
    .map(([cx, cy], i) => el("circle", { cx, cy, r: 2.4, class: `ms-bulb b${i % 4}` }, P.lights));
  const garland = Array.from({ length: 13 }, (_, i) => el("circle", { cx: 176 + i * 11, cy: 14 + Math.sin(i * 0.9) * 4 + (i % 2) * 3, r: 2.2, class: `ms-bulb b${i % 4}` }, P.garland));
  el("path", { d: "M170 12 Q205 26 240 12 T312 12", class: "ms-wire" }, P.garland).parentNode.prepend(P.garland.lastChild);
  const star = el("path", { d: "M286 54 l2.6 5.4 5.9.8 -4.3 4.1 1 5.9 -5.2-2.8 -5.2 2.8 1-5.9 -4.3-4.1 5.9-.8z", fill: "#ffd54f", class: "ms-topstar" }, P.lights);

  let drops = [], precipKind = "", wx = window.sextaWeatherNow || null, alert = null;
  let petUntil = 0, wakeUntil = 0, bubbleUntil = 0, bubbleText = "", flash = 0, last = 0, frame = 0;
  let blinkAt = performance.now() + 2500, blinkEnd = 0, earTwitchAt = performance.now() + 4000, earTwitchEnd = 0;
  const hearts = [], zzs = [];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function setPrecip() {
    const k = wx?.kind || "";
    const type = /chuva|garoa|tempestade/.test(k) ? "rain" : k === "neve" ? "snow" : "";
    if (type === precipKind) return;
    precipKind = type;
    P.precip.innerHTML = ""; drops = [];
    const n = type === "rain" ? (k === "garoa" ? 22 : 40) : type === "snow" ? 34 : 0;
    for (let i = 0; i < n; i++) {
      const e = el(type === "rain" ? "line" : "circle", type === "rain" ? { class: "ms-drop" } : { class: "ms-flake", r: (0.8 + Math.random() * 1.3).toFixed(2) }, P.precip);
      drops.push({ e, x: 22 + Math.random() * 126, y: 20 + Math.random() * 100, v: 0.7 + Math.random() * 0.6, p: Math.random() * 6.28 });
    }
  }

  function setScene() {
    const now = new Date();
    const k = wx?.kind || "";
    const phase = skyPhase(now.getHours(), wx ? wx.isDay !== false : now.getHours() >= 7 && now.getHours() < 17);
    const night = phase === "noite";
    const [a, b] = skyColors(phase, k);
    P.sky0.setAttribute("stop-color", a); P.sky1.setAttribute("stop-color", b);
    const clearish = !k || /^(sol|lua)/.test(k);
    const overcast = !clearish;
    P.sun.style.display = !night && clearish ? "" : "none";
    P.moon.style.display = night && (clearish || k === "nuvem") ? "" : "none";
    P.moon.style.opacity = k === "nuvem" ? 0.35 : 1;
    const ml = moonLight(moonPhase(now)); // lua na fase de verdade
    const d = 21 * ml.lit + 1;
    P.moonShadow.setAttribute("cx", (118 + (ml.waxing ? -d : d)).toFixed(1));
    P.moonShadow.setAttribute("cy", "42");
    P.stars.style.display = night && clearish ? "" : "none";
    const nClouds = /^(sol|lua)$/.test(k) ? 0 : /-nuvem$/.test(k) ? 2 : overcast ? 4 : 1;
    clouds.forEach((c, i) => { c.style.display = i < nClouds ? "" : "none"; });
    P.clouds.dataset.tone = night ? "noite" : /chuva|tempestade/.test(k) ? "chuva" : "dia";
    const snowy = k === "neve" || (wx?.temp != null && wx.temp <= -3 && (now.getMonth() >= 10 || now.getMonth() <= 2));
    svg.dataset.snow = snowy ? "1" : "0";
    P.fog.style.opacity = k === "neblina" ? 0.55 : 0;
    svg.dataset.phase = phase;
    P.shade.style.opacity = night ? 0.32 : phase === "tarde" ? 0.08 : 0;
    P.lampglow.style.opacity = night ? 1 : phase === "tarde" ? 0.5 : 0;
    P.houselights.forEach((h) => { h.style.opacity = night || phase === "tarde" ? 1 : 0.15; });
    const xmas = isChristmas(now);
    P.xmas.style.display = P.lights.style.display = P.garland.style.display = P.hat.style.display = xmas ? "" : "none";
    P.plant.style.display = xmas ? "none" : "";
    P.scarf.style.display = wx?.temp != null && wx.temp <= 2 ? "" : "none";
    setPrecip();
  }

  function showBubble(text, seconds = 4) { bubbleText = text; bubbleUntil = performance.now() + seconds * 1000; }
  function heart() {
    const e = el("path", { d: "M0 3 C0 -1 -6 -1 -6 3 C-6 6 0 9 0 11 C0 9 6 6 6 3 C6 -1 0 -1 0 3Z", class: "ms-heart" }, P.hearts);
    hearts.push({ e, x: 190 + Math.random() * 30, y: 96, v: 0.6 + Math.random() * 0.5, life: 1, s: 0.7 + Math.random() * 0.6 });
  }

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
    const dt = Math.min(4, (nowMs - (last || nowMs - 33)) / 16.7);
    last = nowMs;
    const t = nowMs / 1000;
    if (alert && (Date.now() - alert.desde) / 1000 > ALERT_SECONDS) alert.calmo = true;
    if (alert && (Date.now() - alert.desde) / 1000 > BADGE_SECONDS) clearAlert();
    const m = mascotMood({ state: document.body.dataset.state || "idle", hour: new Date().getHours(), alert, petUntil, wakeUntil, now: nowMs, t, wx });

    // lá fora: nuvens andando com o vento, chuva/neve inclinadas, árvore balançando, relâmpago
    const wind = wx?.wind || 0;
    clouds.forEach((c, i) => {
      cloudX[i] += (0.05 + wind * 0.004) * dt * (1 + i * 0.2);
      if (cloudX[i] > 150) cloudX[i] = -10;
      const tr = c.getAttribute("transform").replace(/translate\([^)]*\)/, `translate(${cloudX[i].toFixed(1)} ${[40, 52, 34, 30][i]})`);
      c.setAttribute("transform", tr);
    });
    const slant = Math.min(1.2, wind / 30);
    for (const d of drops) {
      if (precipKind === "rain") {
        d.y += 3.2 * d.v * dt; d.x += slant * 1.4 * dt;
        if (d.y > 118) { d.y = 18; d.x = 18 + Math.random() * 130; }
        if (d.x > 150) d.x -= 130;
        d.e.setAttribute("x1", d.x.toFixed(1)); d.e.setAttribute("y1", d.y.toFixed(1));
        d.e.setAttribute("x2", (d.x - slant * 2.5).toFixed(1)); d.e.setAttribute("y2", (d.y - 6).toFixed(1));
      } else {
        d.p += 0.03 * dt; d.y += 0.45 * d.v * dt; d.x += (Math.sin(d.p) * 0.25 + slant * 0.5) * dt;
        if (d.y > 118) { d.y = 18; d.x = 18 + Math.random() * 130; }
        if (d.x > 150) d.x -= 130;
        d.e.setAttribute("cx", d.x.toFixed(1)); d.e.setAttribute("cy", d.y.toFixed(1));
      }
    }
    const sway = Math.sin(t * (1 + wind / 20)) * (1.5 + wind / 6);
    P.tree.setAttribute("transform", `rotate(${sway.toFixed(2)} 60 102)`);
    if ((wx?.kind === "tempestade") && flash <= 0 && Math.random() < 0.003 * dt) flash = 1;
    P.flash.style.opacity = flash > 0 ? (flash * 0.8).toFixed(2) : 0;
    if (flash > 0) flash -= 0.06 * dt;
    stars.forEach((s, i) => { s.style.opacity = (0.4 + 0.6 * Math.abs(Math.sin(t * 0.8 + starPhase[i]))).toFixed(2); });
    [...xmasLights, ...garland].forEach((b, i) => { b.style.opacity = (0.35 + 0.65 * (Math.sin(t * 2.2 + i * 1.7) > 0 ? 1 : 0.3)).toFixed(2); });

    // mascote
    const shiver = m.shiver > 0.05 && m.pose !== "sleep" ? Math.sin(t * 55) * m.shiver * 1.1 : 0;
    const breath = Math.sin(t * (m.pose === "sleep" ? 1.2 : 2.2)) * (m.pose === "sleep" ? 1.4 : 0.8);
    P.pet.setAttribute("transform", `translate(${shiver.toFixed(2)} ${(-m.bounce).toFixed(2)})`);
    P.shadow.setAttribute("rx", (34 - m.bounce * 1.2).toFixed(1));
    P.body.setAttribute("transform", `translate(205 160) scale(1 ${(1 + breath * 0.012).toFixed(4)}) translate(-205 -160)`);
    const tailAng = Math.sin(t * m.tailSpeed) * 16 * m.tail + (m.pose === "sleep" ? 18 : 0);
    P.tail.setAttribute("transform", `rotate(${tailAng.toFixed(1)} 222 148)`);
    P.head.setAttribute("transform", `translate(0 ${(m.headY + breath * 0.4).toFixed(2)}) rotate(${m.tilt.toFixed(1)} 205 126)`);
    let ear = m.ear + (m.earWiggle ? Math.sin(t * 9) * 3 : 0);
    if (nowMs < earTwitchEnd) ear -= 8;
    if (nowMs > earTwitchAt) { earTwitchEnd = nowMs + 160; earTwitchAt = nowMs + 5000 + Math.random() * 6000; }
    P.earL.setAttribute("transform", `rotate(${(-ear).toFixed(1)} 192 96)`);
    P.earR.setAttribute("transform", `rotate(${ear.toFixed(1)} 218 96)`);
    // olhos
    if (nowMs > blinkAt) { blinkEnd = nowMs + 140; blinkAt = nowMs + 2500 + Math.random() * 3500; }
    const showOpen = m.eyes === "open" || m.eyes === "wide" || m.eyes === "squint";
    P.eyes.style.display = showOpen ? "" : "none";
    P.happy.style.display = m.eyes === "happy" ? "" : "none";
    P.closed.style.display = m.eyes === "closed" ? "" : "none";
    if (showOpen) {
      const ky = nowMs < blinkEnd ? 0.1 : m.eyes === "wide" ? 1.18 : m.eyes === "squint" ? 0.45 : 1;
      const gx = m.gaze < 0 ? 0 : m.gaze * -1.6, gy = m.gaze < 0 ? -2.2 : 0;
      P.eyeL.setAttribute("transform", `translate(${gx} ${gy}) translate(196 106) scale(1 ${ky}) translate(-196 -106)`);
      P.eyeR.setAttribute("transform", `translate(${gx} ${gy}) translate(214 106) scale(1 ${ky}) translate(-214 -106)`);
    }
    // boca: sorriso, tristeza ou falando
    const c = m.smile * 2.6;
    P.mouth.setAttribute("d", `M199.5 ${(117 - c * 0.3).toFixed(1)} Q202.2 ${(117 + c).toFixed(1)} 205 117.2 Q207.8 ${(117 + c).toFixed(1)} 210.5 ${(117 - c * 0.3).toFixed(1)}`);
    P.mouthOpen.setAttribute("ry", (m.mouth * 3.6).toFixed(2));
    P.mouth.style.display = m.mouth > 0.05 ? "none" : "";

    // balão, coraçõezinhos e zzz
    const text = nowMs < bubbleUntil ? bubbleText : m.bubble || (alert ? alert.icon : "");
    box.style.setProperty("--face-rgb", alert ? alert.rgb : "var(--accent-rgb)");
    P.bubble.style.display = text ? "" : "none";
    if (text && P.bubbleText.textContent !== text) {
      P.bubbleText.textContent = text;
      const w = Math.max(30, Math.min(120, [...text].length * 6.6 + 16));
      P.bubbleRect.setAttribute("width", w); P.bubbleText.setAttribute("x", w / 2);
      P.bubble.setAttribute("transform", `translate(${Math.min(316 - w, 226)} 54)`);
    }
    for (let i = hearts.length - 1; i >= 0; i--) {
      const h = hearts[i];
      h.y -= h.v * dt; h.life -= 0.012 * dt; h.x += Math.sin(t * 3 + i) * 0.3;
      h.e.setAttribute("transform", `translate(${h.x.toFixed(1)} ${h.y.toFixed(1)}) scale(${h.s.toFixed(2)})`);
      h.e.style.opacity = Math.max(0, h.life).toFixed(2);
      if (h.life <= 0) { h.e.remove(); hearts.splice(i, 1); }
    }
    if (m.zz && (!zzs.length || zzs[zzs.length - 1].age > 70)) {
      const e = el("text", { class: "ms-z" }, P.zz); e.textContent = "z";
      zzs.push({ e, x: 226, y: 92, age: 0 });
    }
    for (let i = zzs.length - 1; i >= 0; i--) {
      const z = zzs[i];
      z.age += dt; z.y -= 0.25 * dt; z.x += 0.15 * dt;
      z.e.setAttribute("x", z.x.toFixed(1)); z.e.setAttribute("y", z.y.toFixed(1));
      z.e.setAttribute("font-size", (8 + z.age / 12).toFixed(1));
      z.e.style.opacity = Math.max(0, 1 - z.age / 200).toFixed(2);
      if (z.age > 200 || !m.zz) { z.e.remove(); zzs.splice(i, 1); }
    }
  }

  const shown = () => document.visibilityState === "visible" && document.body.dataset.page === "widgets" && box.offsetParent !== null;
  function loop(now) {
    frame = requestAnimationFrame(loop);
    if (now - last < 33 || !shown()) return;
    draw(now);
  }

  // toques: no mascote = carinho; na janela = o tempo; na árvore = feliz Natal
  on(svg, "click", (ev) => {
    const now = performance.now();
    if (alert) { clearAlert(); return; }
    if (ev.target.closest(".ms-pet")) {
      const h = new Date().getHours();
      if ((h >= 23 || h < 6) && now >= wakeUntil) { wakeUntil = now + 20000; showBubble("Uaaah… oi!", 3); line(); return; }
      petUntil = now + 2200;
      for (let i = 0; i < 4; i++) setTimeout(heart, i * 120);
      showBubble(PETS[Math.floor(Math.random() * PETS.length)], 2.5);
      return;
    }
    if (ev.target.closest(".ms-out, .ms-frame")) {
      const w = wx;
      showBubble(w?.temp != null ? `${Math.round(w.temp)} °C lá fora` : "Olhando o tempo…", 3);
      return;
    }
    if (ev.target.closest(".ms-xmas, .ms-lights")) { showBubble("Feliz Natal! 🎄", 3); for (let i = 0; i < 3; i++) setTimeout(heart, i * 150); }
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
  on(window, "sexta:wx", (e) => { wx = e.detail; setScene(); line(); });
  const mo = new MutationObserver(() => { if (document.body.dataset.state !== "idle") wakeUntil = performance.now() + 60000; line(); });
  mo.observe(document.body, { attributes: true, attributeFilter: ["data-state"] });
  const iv = setInterval(() => { setScene(); line(); }, 60000);
  setScene(); line();
  if (calm) draw(performance.now());
  else frame = requestAnimationFrame(loop);
  const calmIv = calm ? setInterval(() => shown() && draw(performance.now()), 1000) : 0;

  return () => {
    ac.abort(); mo.disconnect(); clearInterval(iv); clearInterval(calmIv); cancelAnimationFrame(frame);
    box.classList.remove("is-mascot"); box.innerHTML = "";
  };
}
