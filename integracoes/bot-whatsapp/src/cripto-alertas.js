// Alertas de cripto: avisa no WhatsApp dos donos (CASA_NUMEROS) e na tela da Sexta-feira quando uma moeda
// sobe ou cai mais que CRIPTO_ALERTA_PCT (padrão 10%) em 24 horas.
//  • Preços do CoinGecko (grátis, sem chave), lidos a cada 5 minutos.
//  • Um aviso por moeda quando passa de 10%; avisa de novo só se passar de 20%, 30%…, ou se virar
//    para o outro lado. Quando a variação volta para menos de 7%, zera e pode avisar de novo.
//  • WhatsApp: "!alertacripto", "!alertacripto 15", "!alertacripto desligar", "ligar", "padrão".
// .env (tudo opcional):
//   CRIPTO_ALERTAS=0          desliga
//   CRIPTO_ALERTA_PCT=10      porcentagem em 24 h
//   CRIPTO_MOEDAS=BTC:bitcoin,ETH:ethereum,...   (padrão: as do painel)
//   SEXTA_URL / SEXTA_TOKEN   para mostrar na tela da Sexta-feira
const fs = require('fs');
const path = require('path');

const ARQUIVO = process.env.CRIPTO_ARQUIVO || path.join(__dirname, '..', 'cripto-alertas.json');
const BUSCAR_CADA_MIN = 5;
const MOEDAS_PADRAO = 'BTC:bitcoin,ETH:ethereum,POL:polygon-ecosystem-token,UNI:uniswap,DOT:polkadot,LINK:chainlink';
const ZERAR = 0.7; // volta abaixo de 70% do limite (7% com limite 10%): pode avisar de novo

const semAcento = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const num = (v, padrao) => (Number.isFinite(Number(v)) && String(v).trim() !== '' ? Number(v) : padrao);

function moedas(raw) {
  const out = {};
  for (const par of String(raw || MOEDAS_PADRAO).split(',')) {
    const [s, id] = par.split(':').map((x) => (x || '').trim());
    if (s && id) out[s.toUpperCase()] = id;
  }
  return Object.keys(out).length ? out : moedas(MOEDAS_PADRAO);
}
function config(env = process.env) {
  return {
    ligado: env.CRIPTO_ALERTAS !== '0',
    pct: Math.min(100, Math.max(1, num(env.CRIPTO_ALERTA_PCT, 10))),
    moedas: moedas(env.CRIPTO_MOEDAS),
  };
}

const pct = (v) => `${v > 0 ? '+' : ''}${v.toFixed(1).replace('.', ',')}%`;
const dinheiro = (v, moeda) => `${moeda} ${v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 4 : 2 })}`;

/**
 * Preços { SIMBOLO: { usd, brl, chg } } + estado → avisos [{ simbolo, chg, usd, brl, texto }].
 * estado.moedas[SIMBOLO] = { nivel, lado } (nivel: múltiplo do limite já avisado; lado: 1 sobe, -1 cai)
 */
function decidir(estado, precos, limite) {
  const avisos = [];
  const mem = estado.moedas || (estado.moedas = {});
  for (const [s, p] of Object.entries(precos)) {
    if (!p || !Number.isFinite(p.chg)) continue;
    const abs = Math.abs(p.chg);
    const lado = p.chg >= 0 ? 1 : -1;
    const m = mem[s] || { nivel: 0, lado: 0 };
    if (abs < limite * ZERAR) { mem[s] = { nivel: 0, lado: 0 }; continue; }
    const nivel = Math.floor(abs / limite);
    if (nivel >= 1 && (nivel > m.nivel || lado !== m.lado)) {
      const seta = lado > 0 ? '📈' : '📉';
      const verbo = lado > 0 ? 'subiu' : 'caiu';
      const valor = Number.isFinite(p.usd) ? ` Agora: ${dinheiro(p.usd, 'US$')}${Number.isFinite(p.brl) ? ` (${dinheiro(p.brl, 'R$')})` : ''}.` : '';
      avisos.push({ simbolo: s, chg: p.chg, usd: p.usd, brl: p.brl,
        texto: `${seta} *${s}* ${verbo} ${pct(p.chg)} em 24 h.${valor}` });
      mem[s] = { nivel, lado };
    } else if (nivel >= 1) mem[s] = { nivel: Math.max(m.nivel, nivel), lado };
  }
  return avisos;
}

/** Resposta do CoinGecko simple/price → { SIMBOLO: { usd, brl, chg } }. */
function lerPrecos(dados, mapa) {
  const out = {};
  for (const [s, id] of Object.entries(mapa)) {
    const d = dados?.[id];
    if (!d) continue;
    out[s] = { usd: Number(d.usd), brl: Number(d.brl), chg: Number(d.usd_24h_change) };
  }
  return out;
}
async function buscarPrecos(mapa) {
  const ids = Object.values(mapa).join(',');
  const r = await fetch(`https://api.coingecko.com/api/v3/simple/price?ids=${encodeURIComponent(ids)}&vs_currencies=usd,brl&include_24hr_change=true`,
    { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(15000) });
  if (!r.ok) throw new Error(`CoinGecko respondeu ${r.status}`);
  return lerPrecos(await r.json(), mapa);
}

const AJUDA = '📈 *Alertas de cripto*\n'
  + '• *!alertacripto*: ver como está\n'
  + '• *!alertacripto 15*: avisar quando subir ou cair mais de 15% em 24 h\n'
  + '• *!alertacripto desligar* / *ligar*\n'
  + '• *!alertacripto padrão*: voltar ao do .env (10%)';

function entender(texto) {
  const t = semAcento(texto).trim();
  const m = /^!?\s*(?:alertas?\s*(?:de\s+|da\s+|do\s+)?(?:cripto|criptos|moedas?|bitcoin))\b\s*(.*)$/.exec(t);
  if (!m) return null;
  const resto = m[1].trim();
  if (!resto || /^(status|ver)$/.test(resto)) return { acao: 'ver' };
  if (/^(desligar|desliga|off|parar|para|nao)$/.test(resto)) return { acao: 'ligar', ligado: false };
  if (/^(ligar|liga|on|sim|voltar)$/.test(resto)) return { acao: 'ligar', ligado: true };
  if (/^(padrao|reset|resetar)$/.test(resto)) return { acao: 'padrao' };
  const n = /(\d+(?:[.,]\d+)?)\s*%?/.exec(resto);
  if (n) {
    const v = Number(n[1].replace(',', '.'));
    if (!(v >= 1 && v <= 100)) return { acao: 'erro' };
    return { acao: 'pct', pct: v };
  }
  return { acao: 'ajuda' };
}

/** Manda o alerta para a tela da Sexta-feira (POST /api/inbox). Sem SEXTA_TOKEN, não faz nada. */
async function mandarParaPainel(aviso, env = process.env) {
  if (!env.SEXTA_TOKEN) return false;
  const base = (env.SEXTA_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
  const r = await fetch(`${base}/api/inbox`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Sexta-Token': env.SEXTA_TOKEN },
    body: JSON.stringify({ texto: aviso.texto.replace(/\*/g, ''), de: 'Cripto', tipo: 'cripto' }),
    signal: AbortSignal.timeout(10000),
  });
  if (!r.ok) throw new Error(`painel respondeu ${r.status}`);
  return true;
}

function carregar(arquivo) {
  try { const j = JSON.parse(fs.readFileSync(arquivo, 'utf8')); return j && typeof j === 'object' ? j : {}; } catch { return {}; }
}
function salvar(estado, arquivo) {
  try { fs.writeFileSync(arquivo, JSON.stringify(estado, null, 2)); } catch (e) { console.error('Não consegui salvar os alertas de cripto:', e.message); }
}

function criarVigia({ arquivo = ARQUIVO, env = process.env, agora = () => Date.now(), buscar = buscarPrecos } = {}) {
  const estado = carregar(arquivo);
  let ultimaBusca = 0;
  let ultimos = null;
  const cfg = () => {
    const c = config(env);
    if (typeof estado.ligado === 'boolean') c.ligado = estado.ligado;
    if (Number.isFinite(estado.pct)) c.pct = estado.pct;
    return c;
  };
  async function passo(acoes) {
    const c = cfg();
    if (!c.ligado || agora() - ultimaBusca < BUSCAR_CADA_MIN * 60000) return [];
    ultimaBusca = agora();
    let precos;
    try { precos = await buscar(c.moedas); } catch (e) { console.error('Preços de cripto falharam:', e.message); return []; }
    ultimos = precos;
    const avisos = decidir(estado, precos, c.pct);
    if (avisos.length) {
      const texto = avisos.map((a) => a.texto).join('\n');
      await acoes.enviar(avisos.length > 1 ? `🚨 Cripto mexendo forte:\n${texto}` : texto);
      if (acoes.painel) await acoes.painel({ texto }).catch((e) => console.error('Alerta de cripto no painel falhou:', e.message));
    }
    salvar(estado, arquivo);
    return avisos;
  }
  function comando(p) {
    if (p.acao === 'ajuda') return AJUDA;
    if (p.acao === 'erro') return '📈 Use de 1% a 100%. Ex.: *!alertacripto 15*';
    if (p.acao === 'ligar') { estado.ligado = p.ligado; salvar(estado, arquivo); return p.ligado ? `📈 Alertas de cripto ligados (${cfg().pct}% em 24 h).` : '📈 Alertas de cripto desligados. Para voltar: *!alertacripto ligar*'; }
    if (p.acao === 'padrao') { delete estado.ligado; delete estado.pct; salvar(estado, arquivo); return `📈 Voltei ao padrão: ${config(env).pct}% em 24 h.`; }
    if (p.acao === 'pct') { estado.pct = p.pct; estado.moedas = {}; salvar(estado, arquivo); return `📈 Combinado: aviso quando uma moeda subir ou cair mais de ${String(p.pct).replace('.', ',')}% em 24 h.`; }
    const c = cfg();
    const lista = ultimos ? Object.entries(ultimos).map(([s, v]) => `• ${s}: ${pct(v.chg)}`).join('\n') : '';
    return `📈 Alertas de cripto *${c.ligado ? 'ligados' : 'desligados'}*: aviso quando subir ou cair mais de ${c.pct}% em 24 h.\n`
      + `Moedas: ${Object.keys(c.moedas).join(', ')}.${lista ? `\nÚltimas 24 h:\n${lista}` : ''}\n\nPara mudar: *!alertacripto 15*, *!alertacripto desligar*`;
  }
  return { passo, comando, config: cfg, estado };
}

module.exports = { config, moedas, decidir, lerPrecos, entender, criarVigia, buscarPrecos, mandarParaPainel, AJUDA, ARQUIVO };
