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
