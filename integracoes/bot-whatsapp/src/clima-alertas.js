// Alertas de clima: avisa no WhatsApp dos donos (CASA_NUMEROS) e na tela da Sexta-feira quando vem
// chuva, neve, chuva congelante, tempestade com raios ou vento forte, e quando o evento vai terminar.
//  • Previsão de 15 em 15 minutos do Open-Meteo (grátis, sem chave), lida a cada 10 minutos.
//  • Alertas oficiais do Serviço Nacional de Meteorologia dos EUA (api.weather.gov), só para pontos nos EUA.
//  • Avisa CLIMA_ALERTA_MIN minutos antes de começar e antes de terminar (padrão 30). Dá para mudar pelo
//    WhatsApp: "!alertaclima 45", "!alertaclima desligar", "!alertaclima ligar", "!alertaclima padrão".
//  • Se a previsão mudar (atrasou, vai durar mais, não vem mais), manda "A previsão mudou".
// .env (tudo opcional):
//   CLIMA_ALERTAS=0             desliga
//   CLIMA_ALERTA_MIN=30         minutos de antecedência
//   CLIMA_CIDADE=Lowell  CLIMA_LAT=42.6334  CLIMA_LON=-71.3162  CLIMA_TZ=America/New_York
//   CLIMA_VENTO_KMH=60          rajada que conta como vento forte (0 desliga o aviso de vento)
//   CLIMA_NWS=0                 não usa os alertas oficiais dos EUA
//   SEXTA_URL=http://127.0.0.1:8000  SEXTA_TOKEN=...   para mostrar na tela da Sexta-feira
// A parte de entender a previsão e decidir os avisos é pura, para testar com `npm test`.
const fs = require('fs');
const path = require('path');

const ARQUIVO = process.env.CLIMA_ARQUIVO || path.join(__dirname, '..', 'clima-alertas.json');
const MIN = 60000;
const BUSCAR_CADA_MIN = 10;
const JUNTAR_MIN = 30; // pausa de até 30 min no meio da chuva ainda é a mesma chuva
const MUDOU_MIN = 45; // a previsão andou mais que isso: avisa de novo
const SUMIU_VEZES = 2; // some da previsão 2 leituras seguidas: acabou ou não vem mais

const semAcento = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const num = (v, padrao) => (Number.isFinite(Number(v)) && String(v).trim() !== '' ? Number(v) : padrao);

function config(env = process.env) {
  return {
    ligado: env.CLIMA_ALERTAS !== '0',
    minutos: Math.min(360, Math.max(5, num(env.CLIMA_ALERTA_MIN, 30))),
    cidade: env.CLIMA_CIDADE || 'Lowell',
    lat: num(env.CLIMA_LAT, 42.6334),
    lon: num(env.CLIMA_LON, -71.3162),
    tz: env.CLIMA_TZ || 'America/New_York',
    ventoKmh: Math.max(0, num(env.CLIMA_VENTO_KMH, 60)),
    nws: env.CLIMA_NWS !== '0',
  };
}

// ---------- tipos de tempo ----------
// gravidade: quanto maior, mais importante no título ("Chuva e neve" → ícone da neve)
const TIPOS = {
  garoa: { nome: 'Garoa', icone: '🌦️', grav: 1 },
  chuva: { nome: 'Chuva', icone: '🌧️', grav: 2 },
  neve: { nome: 'Neve', icone: '🌨️', grav: 3 },
  congelante: { nome: 'Chuva congelante', icone: '🧊', grav: 4 },
  trovoada: { nome: 'Tempestade com raios', icone: '⛈️', grav: 5 },
  vento: { nome: 'Vento forte', icone: '💨', grav: 0 },
};
const FORTES = new Set([55, 57, 65, 67, 75, 82, 86, 99]);

/** Código da OMM (Open-Meteo) + milímetros → tipo de precipitação, ou null se não for. */
function tipoDoCodigo(codigo, chuvaMm = 0, neveCm = 0) {
  const c = Number(codigo);
  if (c >= 95) return 'trovoada';
  if ([56, 57, 66, 67].includes(c)) return 'congelante';
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return 'neve';
  if ((c >= 61 && c <= 65) || (c >= 80 && c <= 82)) return 'chuva';
  if (c >= 51 && c <= 55) return 'garoa';
  if (codigo == null || Number.isNaN(c)) {
    if (neveCm > 0) return 'neve';
    if (chuvaMm >= 0.1) return 'chuva';
  }
  return null;
}

/** Resposta do Open-Meteo (timeformat=unixtime) → faixas de tempo { t, dur, tipo, forte, mm, cm, rajada }. */
function faixasDaPrevisao(dados) {
  const faixas = [];
  const ler = (bloco, durMin) => {
    const t = bloco?.time || [];
    for (let i = 0; i < t.length; i++) {
      const v = (k) => bloco[k]?.[i];
      if (v('weather_code') == null && v('precipitation') == null) continue; // sem dado nessa hora
      faixas.push({
        t: t[i] * 1000,
        dur: durMin * MIN,
        codigo: v('weather_code'),
        tipo: tipoDoCodigo(v('weather_code'), v('precipitation') || 0, v('snowfall') || 0),
        forte: FORTES.has(Number(v('weather_code'))),
        mm: Number(v('precipitation')) || 0,
        cm: Number(v('snowfall')) || 0,
        rajada: Number(v('wind_gusts_10m')) || 0,
      });
    }
  };
  ler(dados?.minutely_15, 15);
  const fim15 = faixas.length ? faixas[faixas.length - 1].t + faixas[faixas.length - 1].dur : 0;
  const antes = faixas.length;
  ler(dados?.hourly, 60);
  // a previsão por hora só entra depois do fim da de 15 min
  return faixas.slice(0, antes).concat(faixas.slice(antes).filter((f) => f.t >= fim15)).sort((a, b) => a.t - b.t);
}

/** Faixas → eventos { familia, tipos, inicio, fim, mm, cm, rajada, forte }. */
function eventosDasFaixas(faixas, { ventoKmh = 60 } = {}) {
  const out = [];
  const agrupar = (familia, cabe) => {
    let atual = null;
    for (const f of faixas) {
      if (!cabe(f)) continue;
      if (atual && f.t - atual.fim <= JUNTAR_MIN * MIN) {
        atual.fim = f.t + f.dur;
      } else {
        atual = { familia, tipos: [], inicio: f.t, fim: f.t + f.dur, mm: 0, cm: 0, rajada: 0, forte: false, faixas: 0 };
        out.push(atual);
      }
      if (familia === 'chuva' && !atual.tipos.includes(f.tipo)) atual.tipos.push(f.tipo);
      atual.mm += f.mm; atual.cm += f.cm; atual.faixas++;
      atual.rajada = Math.max(atual.rajada, f.rajada);
      atual.forte = atual.forte || f.forte;
    }
  };
  agrupar('chuva', (f) => Boolean(f.tipo));
  if (ventoKmh > 0) agrupar('vento', (f) => f.rajada >= ventoKmh);
  for (const e of out) if (e.familia === 'vento') e.tipos = ['vento'];
  // chuvisco de 15 minutos não vale aviso
  return out.filter((e) => e.familia === 'vento' || e.fim - e.inicio >= 30 * MIN || e.mm >= 0.5 || e.cm > 0 || e.tipos.includes('trovoada'))
    .map((e) => ({ ...e, mm: Math.round(e.mm * 10) / 10, cm: Math.round(e.cm * 10) / 10 }));
}

// ---------- alertas oficiais dos EUA (NWS) ----------
const NWS_NOMES = {
  'winter storm warning': 'Alerta de tempestade de neve',
  'winter storm watch': 'Possível tempestade de neve',
  'winter weather advisory': 'Aviso de tempo de inverno (neve/gelo)',
  'blizzard warning': 'Alerta de nevasca',
  'ice storm warning': 'Alerta de tempestade de gelo',
  'freezing rain advisory': 'Aviso de chuva congelante',
  'severe thunderstorm warning': 'Alerta de tempestade forte',
  'severe thunderstorm watch': 'Possível tempestade forte',
  'tornado warning': 'ALERTA DE TORNADO',
  'tornado watch': 'Possível tornado',
  'flood warning': 'Alerta de enchente',
  'flood watch': 'Possível enchente',
  'flash flood warning': 'Alerta de enchente repentina',
  'flood advisory': 'Aviso de alagamento',
  'wind advisory': 'Aviso de vento forte',
  'high wind warning': 'Alerta de ventania',
  'extreme cold warning': 'Alerta de frio extremo',
  'cold weather advisory': 'Aviso de frio intenso',
  'wind chill advisory': 'Aviso de sensação de frio intensa',
  'heat advisory': 'Aviso de calor',
  'excessive heat warning': 'Alerta de calor extremo',
  'dense fog advisory': 'Aviso de neblina densa',
  'coastal flood warning': 'Alerta de maré alta',
  'hurricane warning': 'ALERTA DE FURACÃO',
  'tropical storm warning': 'Alerta de tempestade tropical',
};

/** GeoJSON de api.weather.gov/alerts/active → eventos (só os que importam: moderado ou pior). */
function eventosDoNws(geo) {
  const out = [];
  for (const f of geo?.features || []) {
    const p = f?.properties || {};
    if (!['Extreme', 'Severe', 'Moderate'].includes(p.severity)) continue;
    if (p.status && p.status !== 'Actual') continue;
    if (p.messageType === 'Cancel') continue;
    const inicio = Date.parse(p.onset || p.effective || '');
    const fim = Date.parse(p.ends || '');
    if (!Number.isFinite(inicio)) continue;
    const nome = NWS_NOMES[String(p.event || '').toLowerCase()] || p.event || 'Alerta do tempo';
    out.push({ familia: `nws:${p.event}`, oficial: true, nome, original: p.event, tipos: ['nws'], inicio,
      fim: Number.isFinite(fim) ? fim : null, mm: 0, cm: 0, rajada: 0, forte: p.severity !== 'Moderate' });
  }
  return out;
}

// ---------- textos ----------
function rotulo(e) {
  if (e.oficial) return e.nome;
  const tipos = [...e.tipos].sort((a, b) => TIPOS[b].grav - TIPOS[a].grav);
  let r = tipos.slice(0, 2).map((t, i) => (i ? TIPOS[t].nome.toLowerCase() : TIPOS[t].nome)).join(' e ');
  if (e.forte && e.familia === 'chuva' && !tipos.includes('trovoada')) r += ' forte';
  return r;
}
function icone(e) {
  if (e.oficial) return '⚠️';
  return TIPOS[[...e.tipos].sort((a, b) => TIPOS[b].grav - TIPOS[a].grav)[0]]?.icone || '🌧️';
}
function hora(ms, tz, agora) {
  const f = (d, o) => new Intl.DateTimeFormat('pt-BR', { timeZone: tz, ...o }).format(d);
  const h = f(new Date(ms), { hour: '2-digit', minute: '2-digit' });
  const dia = (d) => f(d, { year: 'numeric', month: '2-digit', day: '2-digit' });
  if (dia(new Date(ms)) === dia(new Date(agora))) return h;
  if (dia(new Date(ms)) === dia(new Date(agora + 24 * 3600000))) return `${h} de amanhã`;
  return `${h} de ${f(new Date(ms), { weekday: 'long' })}`;
}
function emQuanto(ms) {
  const m = Math.max(0, Math.round(ms / MIN));
  if (m < 1) return 'agora';
  if (m < 60) return `em ${m} min`;
  const h = Math.floor(m / 60);
  return `em ${h} h${m % 60 ? ` ${m % 60} min` : ''}`;
}
function quanto(e) {
  const p = [];
  if (e.cm >= 0.5) p.push(`~${Math.round(e.cm)} cm de neve`);
  else if (e.mm >= 1) p.push(`~${Math.round(e.mm)} mm`);
  if (e.familia === 'vento' || e.rajada >= 50) p.push(`rajadas até ${Math.round(e.rajada)} km/h`);
  return p.length ? ` Previsão: ${p.join(', ')}.` : '';
}

/** Texto do aviso. fase: inicio | fim | cancelado | vigor (alerta oficial que já está valendo). */
function textoDoAviso(e, fase, { cidade, tz, agora, mudou = false }) {
  const r = rotulo(e);
  const pre = mudou ? '🔄 A previsão mudou. ' : '';
  const ate = e.fim ? hora(e.fim, tz, agora) : null;
  if (fase === 'cancelado') return `🌤️ A previsão mudou: ${e.oficial ? `o "${r}"` : r.toLowerCase()} das ${hora(e.inicio, tz, agora)} em ${cidade} não deve mais acontecer.`;
  if (fase === 'vigor') return `⚠️ *${r}* em ${cidade}, valendo agora${ate ? ` até ${ate}` : ''}.\n(${e.original}, Serviço Nacional de Meteorologia dos EUA)`;
  if (fase === 'fim') return `${pre}🌤️ ${e.oficial ? `O "${r}"` : r} em ${cidade} deve terminar por volta das ${ate} (${emQuanto(e.fim - agora)}).`;
  let t = `${pre}${icone(e)} *${r}* em ${cidade} começa por volta das ${hora(e.inicio, tz, agora)} (${emQuanto(e.inicio - agora)}).`;
  if (ate && !e.semFim) t += `\nDeve terminar lá pelas ${ate}.`;
  else if (!e.oficial) t += '\nSem hora para parar na previsão das próximas horas.';
  t += quanto(e);
  if (e.oficial) t += `\n(${e.original}, Serviço Nacional de Meteorologia dos EUA)`;
  return t;
}

// ---------- decidir os avisos ----------
let seq = 0;
const novoId = (e) => `${e.familia}-${Math.round(e.inicio / MIN)}-${(++seq).toString(36)}`;
const cruza = (a, b) => b.inicio <= (a.fim ?? a.inicio) + 60 * MIN && (b.fim ?? b.inicio) >= a.inicio - 60 * MIN;

/**
 * Junta a previsão nova com o que já foi avisado e diz o que mandar.
 * estado.eventos: [{ id, familia, ..., avisouInicio, avisadoInicio, avisouFim, avisadoFim, sumiu }]
 * Devolve [{ fase, evento, texto }] e muda `estado` no lugar.
 */
function decidir(estado, detectados, { agora, minutos, cidade, tz, horizonte = null, nova = true }) {
  const antes = minutos * MIN;
  const avisos = [];
  const lista = estado.eventos || (estado.eventos = []);
  const vistos = new Set();
  for (const d of detectados) {
    if (d.fim != null && d.fim <= agora) continue; // já passou
    const e = lista.find((x) => !vistos.has(x) && x.familia === d.familia && cruza(x, d));
    if (e) {
      vistos.add(e);
      if (e.inicio > agora) e.inicio = d.inicio; // depois que começou, o começo não muda mais
      Object.assign(e, { fim: d.fim, tipos: d.tipos, mm: d.mm, cm: d.cm, rajada: d.rajada, forte: d.forte, nome: d.nome, original: d.original, sumiu: 0 });
    } else {
      const novo = { ...d, id: novoId(d), avisouInicio: false, avisouFim: false, sumiu: 0, novo: true };
      lista.push(novo);
      vistos.add(novo);
    }
  }
  for (const e of [...lista]) {
    const fora = () => lista.splice(lista.indexOf(e), 1);
    if (!vistos.has(e)) {
      if (e.fim != null && e.fim <= agora) { fora(); continue; }
      if (!nova) continue; // mesma previsão de antes: nada sumiu de novo
      if (e.oficial && e.inicio <= agora) { fora(); continue; } // alerta oficial retirado
      if (++e.sumiu < SUMIU_VEZES) continue;
      if (e.avisouInicio && e.inicio > agora) avisos.push({ fase: 'cancelado', evento: { ...e }, texto: textoDoAviso(e, 'cancelado', { cidade, tz, agora }) });
      fora();
      continue;
    }
    // previsão que acaba no fim do que conseguimos ver: não sabemos a hora que termina
    e.semFim = Boolean(horizonte && e.fim != null && e.fim >= horizonte && !e.oficial);
    // começo
    if (e.avisouInicio && e.inicio > agora && e.avisadoInicio && e.inicio - e.avisadoInicio >= MUDOU_MIN * MIN) {
      e.avisouInicio = false; e.mudouInicio = true; // atrasou bastante: avisa de novo na hora nova
    }
    if (!e.avisouInicio) {
      if (e.inicio > agora && e.inicio - agora <= antes) {
        avisos.push({ fase: 'inicio', evento: { ...e }, texto: textoDoAviso(e, 'inicio', { cidade, tz, agora, mudou: e.mudouInicio }) });
        e.avisouInicio = true; e.avisadoInicio = e.inicio; e.mudouInicio = false;
        if (e.fim != null && !e.semFim && e.fim - e.inicio <= antes) { e.avisouFim = true; e.avisadoFim = e.fim; } // curta: o aviso de começo já diz a hora que para
      } else if (e.inicio <= agora) {
        // já tinha começado quando o bot viu: só o alerta oficial avisa na hora
        if (e.oficial && e.novo) avisos.push({ fase: 'vigor', evento: { ...e }, texto: textoDoAviso(e, 'vigor', { cidade, tz, agora }) });
        e.avisouInicio = true; e.avisadoInicio = e.inicio;
      }
    }
    e.novo = false;
    // fim
    if (e.fim == null || e.semFim) continue;
    if (e.avisouFim && e.avisadoFim && e.fim - e.avisadoFim >= MUDOU_MIN * MIN) { e.avisouFim = false; e.mudouFim = true; }
    if (!e.avisouFim && e.inicio - agora <= antes && e.fim > agora && e.fim - agora <= antes) {
      avisos.push({ fase: 'fim', evento: { ...e }, texto: textoDoAviso(e, 'fim', { cidade, tz, agora, mudou: e.mudouFim }) });
      e.avisouFim = true; e.avisadoFim = e.fim; e.mudouFim = false;
    }
  }
  return avisos;
}

// ---------- entender o comando ----------
const AJUDA = '🌦️ *Alertas de clima*\n'
  + '• *!alertaclima*: ver como está e o que vem por aí\n'
  + '• *!alertaclima 45*: avisar 45 min antes de começar e de terminar\n'
  + '• *!alertaclima desligar* / *ligar*\n'
  + '• *!alertaclima padrão*: voltar ao do .env (30 min)';

/** Frase → pedido, ou null se não for sobre alerta de clima. */
function entender(texto) {
  const t = semAcento(texto).trim();
  const m = /^!?\s*(?:alertas?\s*(?:de\s+|do\s+)?(?:clima|tempo|chuva)|avisos?\s*(?:de\s+|do\s+)?(?:clima|tempo|chuva))\b\s*(.*)$/.exec(t);
  if (!m) return null;
  const resto = m[1].trim();
  if (!resto || /^(status|ver|como esta)$/.test(resto)) return { acao: 'ver' };
  if (/^(ajuda|\?)$/.test(resto)) return { acao: 'ajuda' };
  if (/^(desligar|desliga|off|parar|para|nao)$/.test(resto)) return { acao: 'ligar', ligado: false };
  if (/^(ligar|liga|on|sim|voltar)$/.test(resto)) return { acao: 'ligar', ligado: true };
  if (/^(padrao|reset|resetar)$/.test(resto)) return { acao: 'padrao' };
  const n = /(\d+(?:[.,]\d+)?)\s*(h|hora|horas|min|minutos?)?/.exec(resto);
  if (n) {
    let v = Number(n[1].replace(',', '.'));
    if (/^h/.test(n[2] || '')) v *= 60;
    v = Math.round(v);
    if (v < 5 || v > 360) return { acao: 'erro', motivo: 'faixa' };
    return { acao: 'minutos', minutos: v };
  }
  return { acao: 'ajuda' };
}

// ---------- buscar ----------
async function buscarJson(url, opcoes = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 15000);
  try {
    const r = await fetch(url, { ...opcoes, signal: ctrl.signal });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return await r.json();
  } finally { clearTimeout(timer); }
}
function urlOpenMeteo(c) {
  const p = new URLSearchParams({
    latitude: c.lat, longitude: c.lon, timezone: 'GMT', timeformat: 'unixtime',
    minutely_15: 'precipitation,rain,snowfall,weather_code,wind_gusts_10m', forecast_minutely_15: '96',
    hourly: 'precipitation,snowfall,weather_code,wind_gusts_10m', forecast_hours: '48',
  });
  return `https://api.open-meteo.com/v1/forecast?${p}`;
}
const nosEua = (c) => c.lat > 18 && c.lat < 72 && c.lon < -60 && c.lon > -180;
async function buscarPrevisao(c) {
  const dados = await buscarJson(urlOpenMeteo(c));
  const faixas = faixasDaPrevisao(dados);
  const horizonte = faixas.length ? faixas[faixas.length - 1].t + faixas[faixas.length - 1].dur : null;
  const eventos = eventosDasFaixas(faixas, c);
  if (c.nws && nosEua(c)) {
    try {
      const geo = await buscarJson(`https://api.weather.gov/alerts/active?point=${c.lat.toFixed(4)},${c.lon.toFixed(4)}`,
        { headers: { 'User-Agent': 'sexta-feira-bot (alertas de clima)', Accept: 'application/geo+json' } });
      eventos.push(...eventosDoNws(geo));
    } catch (e) { console.error('Alertas oficiais (NWS) falharam:', e.message); }
  }
  return { eventos, horizonte };
}

/** Manda o alerta para a tela da Sexta-feira (POST /api/inbox). Sem SEXTA_TOKEN, não faz nada. */
async function mandarParaPainel(aviso, env = process.env) {
  const token = env.SEXTA_TOKEN;
  if (!token) return false;
  const base = (env.SEXTA_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
  const e = aviso.evento;
  const r = await fetch(`${base}/api/inbox`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Sexta-Token': token },
    body: JSON.stringify({
      texto: aviso.texto.replace(/\*/g, ''), de: 'Clima', tipo: 'clima',
      clima: { id: e.id, fase: aviso.fase, rotulo: rotulo(e), icone: icone(e), oficial: Boolean(e.oficial),
        inicio: new Date(e.inicio).toISOString(), fim: e.fim != null && !e.semFim ? new Date(e.fim).toISOString() : null },
    }),
    signal: AbortSignal.timeout(10000),
  });
  if (!r.ok) throw new Error(`painel respondeu ${r.status}`);
  return true;
}

// ---------- o vigia ----------
function carregar(arquivo) {
  try { const j = JSON.parse(fs.readFileSync(arquivo, 'utf8')); return j && typeof j === 'object' ? j : {}; } catch { return {}; }
}
function salvar(estado, arquivo) {
  try { fs.writeFileSync(arquivo, JSON.stringify(estado, null, 2)); } catch (e) { console.error('Não consegui salvar os alertas de clima:', e.message); }
}

/**
 * Cria o vigia. passo(acoes) roda a cada minuto: lê a previsão a cada 10 min e manda os avisos na hora certa.
 * acoes.enviar(texto) manda para os donos; acoes.painel(aviso) mostra na tela (opcional).
 */
function criarVigia({ arquivo = ARQUIVO, env = process.env, agora = () => Date.now(), buscar = buscarPrevisao } = {}) {
  const estado = carregar(arquivo);
  estado.eventos = Array.isArray(estado.eventos) ? estado.eventos : [];
  let ultima = { eventos: null, horizonte: null, em: 0 };
  const cfg = () => {
    const c = config(env);
    if (typeof estado.ligado === 'boolean') c.ligado = estado.ligado;
    if (Number.isFinite(estado.minutos)) c.minutos = estado.minutos;
    return c;
  };

  async function passo(acoes) {
    const c = cfg();
    if (!c.ligado) return [];
    const t = agora();
    let nova = false;
    if (!ultima.eventos || t - ultima.em >= BUSCAR_CADA_MIN * MIN) {
      try {
        ultima = { ...(await buscar(c)), em: t };
        nova = true;
      } catch (e) {
        console.error('Previsão do tempo falhou:', e.message);
        if (!ultima.eventos) return [];
        ultima.em = t - (BUSCAR_CADA_MIN - 2) * MIN; // tenta de novo em 2 min; até lá avisa com a previsão antiga
      }
    }
    // só conta "sumiu da previsão" quando a previsão é nova
    const avisos = decidir(estado, ultima.eventos, { agora: t, minutos: c.minutos, cidade: c.cidade, tz: c.tz, horizonte: ultima.horizonte, nova });
    for (const a of avisos) {
      await acoes.enviar(a.texto);
      if (acoes.painel) await acoes.painel(a).catch((e) => console.error('Alerta de clima no painel falhou:', e.message));
    }
    salvar(estado, arquivo);
    return avisos;
  }
  /** Responde ao comando do WhatsApp. */
  function comando(pedido) {
    const c0 = config(env);
    if (pedido.acao === 'ajuda') return AJUDA;
    if (pedido.acao === 'erro') return '🌦️ Use de 5 minutos a 6 horas. Ex.: *!alertaclima 45*';
    if (pedido.acao === 'ligar') { estado.ligado = pedido.ligado; salvar(estado, arquivo); return pedido.ligado ? `🌦️ Alertas de clima ligados (${cfg().minutos} min antes).` : '🌦️ Alertas de clima desligados. Para voltar: *!alertaclima ligar*'; }
    if (pedido.acao === 'padrao') { delete estado.ligado; delete estado.minutos; salvar(estado, arquivo); return `🌦️ Voltei ao padrão: ${c0.ligado ? `avisar ${c0.minutos} min antes` : 'desligado'}.`; }
    if (pedido.acao === 'minutos') {
      estado.minutos = pedido.minutos; salvar(estado, arquivo);
      // eventos que ainda não foram avisados entram na regra nova na próxima rodada
      return `🌦️ Combinado: aviso ${emQuanto(pedido.minutos * MIN).replace('em ', '')} antes de começar e antes de terminar.`;
    }
    const c = cfg();
    const t = agora();
    const prox = estado.eventos.filter((e) => e.fim == null || e.fim > t).sort((a, b) => a.inicio - b.inicio).slice(0, 5)
      .map((e) => `• ${icone(e)} ${rotulo(e)}: ${e.inicio <= t ? 'agora' : hora(e.inicio, c.tz, t)}${e.fim && !e.semFim ? ` até ${hora(e.fim, c.tz, t)}` : ''}`);
    return `🌦️ Alertas de clima *${c.ligado ? 'ligados' : 'desligados'}* para ${c.cidade}, ${c.minutos} min antes de começar e de terminar.\n`
      + (prox.length ? `Próximos:\n${prox.join('\n')}` : 'Nada de chuva, neve ou vento forte nas próximas horas.')
      + '\n\nPara mudar: *!alertaclima 45*, *!alertaclima desligar*';
  }

  return { passo, comando, config: cfg, estado };
}

module.exports = {
  config, tipoDoCodigo, faixasDaPrevisao, eventosDasFaixas, eventosDoNws, rotulo, icone, textoDoAviso, decidir,
  entender, criarVigia, buscarPrevisao, mandarParaPainel, urlOpenMeteo, AJUDA, ARQUIVO,
};
