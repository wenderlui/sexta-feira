// Ícone de clima animado (SVG + CSS), pelo código WMO do Open-Meteo.
// Sem imagens externas: tudo desenhado aqui, na cor do tema.
export function weatherKind(code, isDay = true) {
  const c = Number(code);
  if (c === 0) return isDay ? "sol" : "lua";
  if (c === 1 || c === 2) return isDay ? "sol-nuvem" : "lua-nuvem";
  if (c === 3) return "nuvem";
  if (c === 45 || c === 48) return "neblina";
  if (c >= 51 && c <= 57) return "garoa";
  if ((c >= 61 && c <= 67) || (c >= 80 && c <= 82)) return "chuva";
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return "neve";
  if (c >= 95) return "tempestade";
  return "nuvem";
}

const sun = (x = 32, y = 30, r = 11) => `<g class="wx-sun"><circle cx="${x}" cy="${y}" r="${r}"/>
  <g class="wx-rays">${Array.from({ length: 8 }, (_, i) => {
    const a = (i * Math.PI) / 4, r1 = r + 5, r2 = r + 10;
    return `<line x1="${(x + r1 * Math.cos(a)).toFixed(1)}" y1="${(y + r1 * Math.sin(a)).toFixed(1)}" x2="${(x + r2 * Math.cos(a)).toFixed(1)}" y2="${(y + r2 * Math.sin(a)).toFixed(1)}"/>`;
  }).join("")}</g></g>`;
const moon = (x = 30, y = 28) => `<g class="wx-moon"><path d="M${x + 8} ${y - 12}a13 13 0 1 0 8 20a11 11 0 1 1 -8 -20z"/>
  <circle class="wx-star" cx="${x + 18}" cy="${y - 14}" r="1.4"/><circle class="wx-star s2" cx="${x - 14}" cy="${y - 10}" r="1.1"/></g>`;
const cloud = (dx = 0, dy = 0, cls = "wx-cloud") => `<path class="${cls}" transform="translate(${dx} ${dy})"
  d="M20 52h30a10 10 0 0 0 0-20a14 14 0 0 0-27-3a10 10 0 0 0-3 23z"/>`;
const drops = (n, cls) => Array.from({ length: n }, (_, i) =>
  `<line class="${cls}" style="animation-delay:${(i * 0.23).toFixed(2)}s" x1="${20 + i * 9}" y1="56" x2="${17 + i * 9}" y2="63"/>`).join("");
const flakes = (n) => Array.from({ length: n }, (_, i) =>
  `<circle class="wx-flake" style="animation-delay:${(i * 0.4).toFixed(2)}s" cx="${20 + i * 9}" cy="58" r="1.8"/>`).join("");

export function weatherSvg(code, isDay = true) {
  const k = weatherKind(code, isDay);
  const body = {
    sol: sun(32, 32, 12),
    lua: moon(28, 32),
    "sol-nuvem": sun(24, 24, 9) + cloud(6, 4),
    "lua-nuvem": moon(20, 24) + cloud(6, 4),
    nuvem: cloud(-6, -2, "wx-cloud back") + cloud(4, 4),
    neblina: cloud(0, -4) + `<g class="wx-fog"><line x1="12" y1="54" x2="52" y2="54"/><line x1="16" y1="60" x2="56" y2="60"/></g>`,
    garoa: cloud(0, -4) + drops(4, "wx-drop light"),
    chuva: cloud(0, -4) + drops(5, "wx-drop"),
    neve: cloud(0, -4) + flakes(5),
    tempestade: cloud(0, -4, "wx-cloud dark") + `<path class="wx-bolt" d="M34 46l-6 10h6l-4 9l10-13h-6l4-6z"/>` + drops(3, "wx-drop"),
  }[k];
  return `<svg class="wx wx-${k}" viewBox="0 0 64 68" role="img" aria-hidden="true">${body}</svg>`;
}

/** Fase da lua: 0 = nova, 0,5 = cheia (lua nova de referência: 6/1/2000 18:14 UTC). */
export function moonPhase(d = new Date()) {
  const days = (d.getTime() - Date.UTC(2000, 0, 6, 18, 14)) / 86400000;
  const p = (days / 29.530588853) % 1;
  return p < 0 ? p + 1 : p;
}
/** Quanto da lua está aceso (0 a 1) e de que lado: crescente acende a direita. */
export function moonLight(p) {
  return { lit: (1 - Math.cos(2 * Math.PI * p)) / 2, waxing: p < 0.5 };
}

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

