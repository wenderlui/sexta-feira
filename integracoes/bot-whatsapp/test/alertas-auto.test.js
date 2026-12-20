const test = require('node:test');
const assert = require('node:assert');
const os = require('os');
const path = require('path');
const fs = require('fs');
const clima = require('../src/clima-alertas');
const cripto = require('../src/cripto-alertas');

const MIN = 60000;
const T0 = Date.UTC(2026, 11, 20, 20, 0); // 15:00 em Lowell
const op = (agora, extra = {}) => ({ agora, minutos: 30, cidade: 'Lowell', tz: 'America/New_York', ...extra });

/** Previsão de 15 em 15 min a partir de T0: lista de [minutoInicial, minutoFinal, codigo, mm, cm, rajada]. */
function previsao(trechos, { faixas = 96, rajada = 10 } = {}) {
  const m = { time: [], precipitation: [], snowfall: [], weather_code: [], wind_gusts_10m: [] };
  for (let i = 0; i < faixas; i++) {
    const min = i * 15;
    const tr = trechos.find(([a, b]) => min >= a && min < b);
    m.time.push((T0 + min * MIN) / 1000);
    m.weather_code.push(tr ? tr[2] : 3);
    m.precipitation.push(tr ? tr[3] ?? 0.5 : 0);
    m.snowfall.push(tr ? tr[4] ?? 0 : 0);
    m.wind_gusts_10m.push(tr && tr[5] != null ? tr[5] : rajada);
  }
  return { minutely_15: m };
}
const eventos = (dados) => clima.eventosDasFaixas(clima.faixasDaPrevisao(dados));

test('tipos de tempo pelo código da OMM', () => {
  assert.strictEqual(clima.tipoDoCodigo(63), 'chuva');
  assert.strictEqual(clima.tipoDoCodigo(81), 'chuva');
  assert.strictEqual(clima.tipoDoCodigo(53), 'garoa');
  assert.strictEqual(clima.tipoDoCodigo(73), 'neve');
  assert.strictEqual(clima.tipoDoCodigo(66), 'congelante');
  assert.strictEqual(clima.tipoDoCodigo(95), 'trovoada');
  assert.strictEqual(clima.tipoDoCodigo(3), null);
  assert.strictEqual(clima.tipoDoCodigo(null, 0.4, 0), 'chuva');
  assert.strictEqual(clima.tipoDoCodigo(null, 0.4, 1), 'neve');
});

test('acha a chuva com começo e fim, juntando pausas curtas', () => {
  const ev = eventos(previsao([[60, 120, 63, 1], [135, 180, 61, 0.5]]));
  assert.strictEqual(ev.length, 1);
  assert.strictEqual(ev[0].inicio, T0 + 60 * MIN);
  assert.strictEqual(ev[0].fim, T0 + 180 * MIN);
  assert.strictEqual(clima.rotulo(ev[0]), 'Chuva');
});

test('pausa longa separa em duas chuvas; chuvisco de 15 min é ignorado', () => {
  const ev = eventos(previsao([[60, 120, 63], [240, 300, 63], [400, 415, 51, 0.1]]));
  assert.deepStrictEqual(ev.map((e) => (e.inicio - T0) / MIN), [60, 240]);
});

test('chuva virando neve vira "Neve e chuva"; vento forte é outro evento', () => {
  const ev = eventos(previsao([[60, 120, 63, 1, 0, 70], [120, 180, 73, 0.5, 1.2, 40]]));
  const chuva = ev.find((e) => e.familia === 'chuva');
  assert.strictEqual(clima.rotulo(chuva), 'Neve e chuva');
  assert.strictEqual(clima.icone(chuva), '🌨️');
  const vento = ev.find((e) => e.familia === 'vento');
  assert.ok(vento);
  assert.strictEqual(vento.rajada, 70);
});

test('previsão por hora entra depois da de 15 min', () => {
  const d = previsao([], { faixas: 8 });
  d.hourly = { time: [], weather_code: [], precipitation: [], snowfall: [], wind_gusts_10m: [] };
  for (let h = 0; h < 6; h++) {
    d.hourly.time.push((T0 + h * 60 * MIN) / 1000);
    d.hourly.weather_code.push(h === 4 ? 65 : 3);
    d.hourly.precipitation.push(h === 4 ? 5 : 0);
    d.hourly.snowfall.push(0);
    d.hourly.wind_gusts_10m.push(10);
  }
  const ev = eventos(d);
  assert.strictEqual(ev.length, 1);
  assert.strictEqual(ev[0].inicio, T0 + 240 * MIN);
  assert.strictEqual(ev[0].fim, T0 + 300 * MIN);
  assert.strictEqual(clima.rotulo(ev[0]), 'Chuva forte');
});

test('avisa 30 min antes de começar e 30 min antes de terminar, uma vez cada', () => {
  const ev = eventos(previsao([[60, 180, 63, 1]])); // 16:00 às 18:00
  const est = {};
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0)), []);
  const a1 = clima.decidir(est, ev, op(T0 + 30 * MIN));
  assert.strictEqual(a1.length, 1);
  assert.strictEqual(a1[0].fase, 'inicio');
  assert.match(a1[0].texto, /\*Chuva\* em Lowell começa por volta das 16:00 \(em 30 min\)/);
  assert.match(a1[0].texto, /Deve terminar lá pelas 18:00/);
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0 + 31 * MIN)), []);
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0 + 120 * MIN)), []);
  const a2 = clima.decidir(est, ev, op(T0 + 150 * MIN));
  assert.strictEqual(a2.length, 1);
  assert.strictEqual(a2[0].fase, 'fim');
  assert.match(a2[0].texto, /deve terminar por volta das 18:00 \(em 30 min\)/);
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0 + 160 * MIN)), []);
});

test('antecedência configurável e aviso atrasado diz quanto falta', () => {
  const ev = eventos(previsao([[60, 240, 73, 0.3, 2]]));
  const est = {};
  const a = clima.decidir(est, ev, op(T0, { minutos: 60 }));
  assert.strictEqual(a[0].fase, 'inicio');
  assert.match(a[0].texto, /em 1 h\)/);
  assert.match(a[0].texto, /cm de neve/);
  const est2 = {};
  assert.match(clima.decidir(est2, ev, op(T0 + 50 * MIN))[0].texto, /em 10 min/);
});

test('chuva curta: o aviso de começo já diz a hora que para', () => {
  const ev = eventos(previsao([[60, 90, 82, 3]]));
  const est = {};
  const a = clima.decidir(est, ev, op(T0 + 30 * MIN));
  assert.strictEqual(a.length, 1);
  assert.match(a[0].texto, /Deve terminar lá pelas 16:30/);
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0 + 60 * MIN)), []);
  // chuva de 1 hora: o fim tem aviso próprio
  const est2 = {};
  const uma = eventos(previsao([[60, 120, 82, 3]]));
  clima.decidir(est2, uma, op(T0 + 30 * MIN));
  assert.strictEqual(clima.decidir(est2, uma, op(T0 + 90 * MIN))[0].fase, 'fim');
});

test('quando o bot liga com a chuva já caindo, só avisa o fim', () => {
  const ev = eventos(previsao([[0, 120, 63]]));
  const est = {};
  assert.deepStrictEqual(clima.decidir(est, ev, op(T0 + 10 * MIN)), []);
  assert.strictEqual(clima.decidir(est, ev, op(T0 + 90 * MIN))[0].fase, 'fim');
});

test('previsão atrasou: avisa de novo com "A previsão mudou"', () => {
  const est = {};
  clima.decidir(est, eventos(previsao([[60, 180, 63]])), op(T0 + 30 * MIN));
  const atrasou = eventos(previsao([[150, 240, 63]]));
  assert.deepStrictEqual(clima.decidir(est, atrasou, op(T0 + 40 * MIN)), []);
  const a = clima.decidir(est, atrasou, op(T0 + 120 * MIN));
  assert.strictEqual(a[0].fase, 'inicio');
  assert.match(a[0].texto, /^🔄 A previsão mudou/);
  assert.match(a[0].texto, /17:30/);
});

test('chuva avisada que sumiu da previsão duas vezes: avisa que não vem mais', () => {
  const est = {};
  clima.decidir(est, eventos(previsao([[60, 180, 63]])), op(T0 + 30 * MIN));
  assert.deepStrictEqual(clima.decidir(est, [], op(T0 + 40 * MIN)), []);
  assert.deepStrictEqual(clima.decidir(est, [], op(T0 + 45 * MIN, { nova: false })), []); // mesma leitura não conta
  const a = clima.decidir(est, [], op(T0 + 50 * MIN));
  assert.strictEqual(a[0].fase, 'cancelado');
  assert.match(a[0].texto, /não deve mais acontecer/);
  assert.strictEqual(est.eventos.length, 0);
});

test('chuva que passa do fim da previsão não ganha hora de terminar', () => {
  const dados = previsao([[60, 24 * 60, 63]]);
  const faixas = clima.faixasDaPrevisao(dados);
  const horizonte = faixas.at(-1).t + faixas.at(-1).dur;
  const est = {};
  const a = clima.decidir(est, clima.eventosDasFaixas(faixas), op(T0 + 30 * MIN, { horizonte }));
  assert.match(a[0].texto, /Sem hora para parar/);
  assert.deepStrictEqual(clima.decidir(est, clima.eventosDasFaixas(faixas), op(T0 + 23 * 60 * MIN, { horizonte })), []);
});

test('alertas oficiais dos EUA: em português, com começo e fim', () => {
  const geo = { features: [
    { properties: { event: 'Winter Storm Warning', severity: 'Severe', status: 'Actual', messageType: 'Alert',
      onset: new Date(T0 + 120 * MIN).toISOString(), ends: new Date(T0 + 600 * MIN).toISOString() } },
    { properties: { event: 'Special Weather Statement', severity: 'Minor', onset: new Date(T0).toISOString() } },
  ] };
  const ev = clima.eventosDoNws(geo);
  assert.strictEqual(ev.length, 1);
  assert.strictEqual(clima.rotulo(ev[0]), 'Alerta de tempestade de neve');
  const est = {};
  const a = clima.decidir(est, ev, op(T0 + 90 * MIN));
  assert.match(a[0].texto, /⚠️ \*Alerta de tempestade de neve\*/);
  assert.match(a[0].texto, /Winter Storm Warning/);
  // alerta oficial que já está valendo quando aparece: avisa na hora
  const ja = clima.eventosDoNws({ features: [{ properties: { event: 'Wind Advisory', severity: 'Moderate',
    onset: new Date(T0 - 60 * MIN).toISOString(), ends: new Date(T0 + 300 * MIN).toISOString() } }] });
  const b = clima.decidir({}, ja, op(T0));
  assert.strictEqual(b[0].fase, 'vigor');
  assert.match(b[0].texto, /valendo agora até 20:00/);
});

test('comando !alertaclima', () => {
  assert.deepStrictEqual(clima.entender('!alertaclima'), { acao: 'ver' });
  assert.deepStrictEqual(clima.entender('!alertaclima 45'), { acao: 'minutos', minutos: 45 });
  assert.deepStrictEqual(clima.entender('alerta de clima 1 hora'), { acao: 'minutos', minutos: 60 });
  assert.deepStrictEqual(clima.entender('!alertaclima desligar'), { acao: 'ligar', ligado: false });
  assert.deepStrictEqual(clima.entender('!alertaclima padrão'), { acao: 'padrao' });
  assert.deepStrictEqual(clima.entender('!alertaclima 2'), { acao: 'erro', motivo: 'faixa' });
  assert.strictEqual(clima.entender('vai chover hoje?'), null);
  assert.strictEqual(clima.entender('!clima'), null);
});

test('vigia: lê a previsão a cada 10 min, avisa e guarda a configuração', async () => {
  const arquivo = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'clima-')), 'c.json');
  let agora = T0;
  let buscas = 0;
  const v = clima.criarVigia({ arquivo, env: {}, agora: () => agora,
    buscar: async () => { buscas++; return { eventos: eventos(previsao([[60, 180, 63]])), horizonte: null }; } });
  const enviados = [];
  const painel = [];
  const acoes = { enviar: async (t) => enviados.push(t), painel: async (a) => painel.push(a) };
  await v.passo(acoes);
  agora += 30 * MIN;
  await v.passo(acoes);
  assert.strictEqual(enviados.length, 1);
  assert.strictEqual(painel[0].fase, 'inicio');
  assert.strictEqual(buscas, 2);
  agora += MIN;
  await v.passo(acoes);
  assert.strictEqual(buscas, 2);
  assert.match(v.comando({ acao: 'minutos', minutos: 45 }), /45 min antes/);
  assert.strictEqual(v.config().minutos, 45);
  assert.match(v.comando({ acao: 'ver' }), /Chuva: 16:00 até 18:00/);
  v.comando({ acao: 'ligar', ligado: false });
  const v2 = clima.criarVigia({ arquivo, env: {}, agora: () => agora, buscar: async () => { throw new Error('não devia buscar'); } });
  assert.strictEqual(v2.config().ligado, false);
  assert.deepStrictEqual(await v2.passo(acoes), []);
});

test('vigia: previsão fora do ar não derruba nada', async () => {
  const arquivo = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'clima-')), 'c.json');
  const v = clima.criarVigia({ arquivo, env: {}, agora: () => T0, buscar: async () => { throw new Error('sem rede'); } });
  const erro = console.error; console.error = () => {};
  try { assert.deepStrictEqual(await v.passo({ enviar: async () => assert.fail() }), []); } finally { console.error = erro; }
});

test('url do Open-Meteo pede 15 em 15 min e por hora', () => {
  const u = clima.urlOpenMeteo(clima.config({}));
  assert.match(u, /minutely_15=precipitation/);
  assert.match(u, /forecast_minutely_15=96/);
  assert.match(u, /timeformat=unixtime/);
});

// ---------------- cripto ----------------
test('cripto: avisa acima de 10% em 24 h, sem repetir', () => {
  const est = {};
  assert.deepStrictEqual(cripto.decidir(est, { BTC: { usd: 1, chg: 9.9 } }, 10), []);
  const a = cripto.decidir(est, { BTC: { usd: 98000, brl: 540000, chg: 12.34 }, ETH: { usd: 3000, chg: -3 } }, 10);
  assert.strictEqual(a.length, 1);
  assert.match(a[0].texto, /📈 \*BTC\* subiu \+12,3% em 24 h\. Agora: US\$ 98\.000,00 \(R\$ 540\.000,00\)/);
  assert.deepStrictEqual(cripto.decidir(est, { BTC: { usd: 1, chg: 14 } }, 10), []);
  assert.strictEqual(cripto.decidir(est, { BTC: { usd: 1, chg: 21 } }, 10).length, 1); // passou de 20%
  assert.deepStrictEqual(cripto.decidir(est, { BTC: { usd: 1, chg: 12 } }, 10), []);
  cripto.decidir(est, { BTC: { usd: 1, chg: 5 } }, 10); // voltou ao normal: zera
  assert.strictEqual(cripto.decidir(est, { BTC: { usd: 1, chg: 11 } }, 10).length, 1);
});

test('cripto: virou para o outro lado avisa de novo', () => {
  const est = {};
  cripto.decidir(est, { POL: { usd: 0.2, chg: -11 } }, 10);
  const a = cripto.decidir(est, { POL: { usd: 0.25, chg: 10.5 } }, 10);
  assert.strictEqual(a.length, 1);
  const b = cripto.decidir({}, { POL: { usd: 0.2, chg: -15 } }, 10);
  assert.match(b[0].texto, /📉 \*POL\* caiu -15,0%.*US\$ 0,20/);
});

test('cripto: lê o CoinGecko e o comando', () => {
  const p = cripto.lerPrecos({ bitcoin: { usd: 100, brl: 550, usd_24h_change: -10.2 } }, { BTC: 'bitcoin', ETH: 'ethereum' });
  assert.deepStrictEqual(p, { BTC: { usd: 100, brl: 550, chg: -10.2 } });
  assert.deepStrictEqual(cripto.moedas('btc:bitcoin, eth:ethereum'), { BTC: 'bitcoin', ETH: 'ethereum' });
  assert.strictEqual(cripto.config({}).moedas.POL, 'polygon-ecosystem-token');
  assert.deepStrictEqual(cripto.entender('!alertacripto 15%'), { acao: 'pct', pct: 15 });
  assert.deepStrictEqual(cripto.entender('alerta de cripto desligar'), { acao: 'ligar', ligado: false });
  assert.deepStrictEqual(cripto.entender('!alertacripto'), { acao: 'ver' });
  assert.strictEqual(cripto.entender('!cripto'), null);
});

test('cripto: vigia junta várias moedas numa mensagem e lê a cada 5 min', async () => {
  const arquivo = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'cripto-')), 'c.json');
  let agora = T0;
  let buscas = 0;
  const v = cripto.criarVigia({ arquivo, env: {}, agora: () => agora,
    buscar: async () => { buscas++; return { BTC: { usd: 1, chg: 11 }, ETH: { usd: 1, chg: -12 } }; } });
  const enviados = [];
  await v.passo({ enviar: async (t) => enviados.push(t) });
  assert.strictEqual(enviados.length, 1);
  assert.match(enviados[0], /^🚨 Cripto mexendo forte:\n📈 \*BTC\*.*\n📉 \*ETH\*/);
  agora += 60000;
  await v.passo({ enviar: async (t) => enviados.push(t) });
  assert.strictEqual(buscas, 1);
  agora += 5 * 60000;
  await v.passo({ enviar: async (t) => enviados.push(t) });
  assert.strictEqual(enviados.length, 1);
  assert.match(v.comando({ acao: 'pct', pct: 15 }), /15%/);
  assert.strictEqual(cripto.criarVigia({ arquivo, env: {} }).config().pct, 15);
});
