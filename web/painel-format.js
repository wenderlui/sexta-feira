// Formatação usada pelo painel novo (testada em web/tests/painel.test.mjs).

/** "agora", "há 5 min", "há 2 h", "ontem 14:32", "12/12 09:10". */
export function timeAgo(iso, now = new Date()) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const s = Math.round((now - d) / 1000);
  if (s < 60) return "agora";
  if (s < 3600) return `há ${Math.floor(s / 60)} min`;
  if (s < 6 * 3600) return `há ${Math.floor(s / 3600)} h`;
  const hm = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const y = new Date(now); y.setDate(y.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return `hoje ${hm}`;
  if (d.toDateString() === y.toDateString()) return `ontem ${hm}`;
  return `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${hm}`;
}

/** Avisos do carro em frases curtas. */
export function carSummary(c = {}) {
  const alerts = [];
  if (c.travado === false) alerts.push("destravado");
  if (c.portas_abertas?.length) alerts.push(`porta aberta: ${c.portas_abertas.join(", ")}`);
  if (c.janelas_abertas?.length) alerts.push(`janela aberta: ${c.janelas_abertas.join(", ")}`);
  if (c.porta_malas) alerts.push("porta-malas aberto");
  if (c.capo) alerts.push("capô aberto");
  if (c.reserva || (Number.isFinite(c.combustivel) && c.combustivel < 15)) alerts.push("combustível na reserva");
  if (c.alerta_pneu) alerts.push("pressão dos pneus");
  return { alerts, ok: alerts.length === 0 };
}

export function brl(v) {
  if (!Number.isFinite(v)) return "";
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 }).format(v);
}

/** Gráfico de várias moedas num eixo só: variação em % desde o primeiro ponto (base comum). */
export function chartModel(series, w, h, pad = { l: 8, r: 52, t: 8, b: 16 }) {
  const lines = (series || []).filter((s) => s.points?.length >= 2).map((s) => {
    const base = s.points[0][1];
    return { ...s, pct: s.points.map(([t, p]) => [t, base ? (p / base - 1) * 100 : 0]) };
  });
  if (!lines.length) return null;
  const all = lines.flatMap((l) => l.pct);
  const t0 = Math.min(...all.map((p) => p[0])), t1 = Math.max(...all.map((p) => p[0]));
  let lo = Math.min(0, ...all.map((p) => p[1])), hi = Math.max(0, ...all.map((p) => p[1]));
  if (hi - lo < 1) { hi += 0.5; lo -= 0.5; }
  const x = (t) => pad.l + ((t - t0) / (t1 - t0 || 1)) * (w - pad.l - pad.r);
  const y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * (h - pad.t - pad.b);
  for (const l of lines) {
    l.d = l.pct.map(([t, v], i) => `${i ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join("");
    const [lt, lv] = l.pct.at(-1);
    l.end = { x: x(lt), y: y(lv), v: lv };
  }
  // Rótulos do fim da linha sem encostar um no outro (mínimo 13 px)
  const ends = [...lines].sort((a, b) => a.end.y - b.end.y);
  for (let i = 1; i < ends.length; i++) ends[i].labelY = Math.max(ends[i].end.y, (ends[i - 1].labelY ?? ends[i - 1].end.y) + 13);
  for (const l of lines) l.labelY = l.labelY ?? l.end.y;
  return { lines, x, y, t0, t1, lo, hi, zeroY: y(0), w, h, pad };
}

/** Ponto mais próximo de um instante, para a dica ao tocar no gráfico. */
export function nearestAt(points, t) {
  let best = null;
  for (const p of points || []) if (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
  return best;
}

/** Alerta de clima (vindo do bot) → linha curta do bloco do tempo: "Chuva · 16:00–18:00 · em 25 min". */
export function weatherAlertLine(a = {}, now = new Date()) {
  const hm = (iso) => {
    const d = new Date(iso);
    if (!iso || Number.isNaN(d.getTime())) return "";
    const t = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    const amanha = new Date(now); amanha.setDate(amanha.getDate() + 1);
    return d.toDateString() === now.toDateString() ? t : d.toDateString() === amanha.toDateString() ? `amanhã ${t}` : `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${t}`;
  };
  const ini = a.inicio ? new Date(a.inicio) : null;
  const fim = a.fim ? new Date(a.fim) : null;
  const min = (d) => Math.max(1, Math.round((d - now) / 60000));
  const falta = (d) => { const m = min(d); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`; };
  const ja = ini && ini <= now;
  const periodo = ja ? (fim ? `até ${hm(a.fim)}` : "agora") : `${hm(a.inicio)}${fim ? `–${hm(a.fim)}` : ""}`;
  const quando = ja ? (fim ? `para em ${falta(fim)}` : "agora") : ini ? `em ${falta(ini)}` : "";
  return { icon: a.icone || (a.oficial ? "⚠️" : "🌧️"), title: a.rotulo || "Alerta de clima", period: periodo, when: quando, now: Boolean(ja), official: Boolean(a.oficial) };
}

/** Título do aviso grande na tela, conforme o tipo do recado. */
export function noteTitle(n = {}) {
  if (n.tipo === "clima") return "ALERTA DE CLIMA";
  if (n.tipo === "cripto") return "ALERTA DE CRIPTO";
  return `RECADO${n.de ? ` DE ${String(n.de).toUpperCase()}` : ""}`;
}
