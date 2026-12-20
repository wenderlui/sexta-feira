# Alertas automáticos no bot do WhatsApp (clima e cripto)

Arquivos novos (copiar para `C:\fichario-tcg\fichario-tcg-main\bot`):
- `src/clima-alertas.js`, `src/cripto-alertas.js`
- `test/alertas-auto.test.js` (`node --test test/alertas-auto.test.js`)

## Junção no `src/index.js`

```js
// perto dos outros require
const climaAlertas = require('./clima-alertas');
const criptoAlertas = require('./cripto-alertas');
const vigiaClima = climaAlertas.criarVigia();
const vigiaCripto = criptoAlertas.criarVigia();

// em onMessage, logo depois de tratarDespertador:
if (await tratarAlertasAuto(msg, text, reply)) return;

// função nova
/** !alertaclima / !alertacripto: só os donos (CASA_NUMEROS). */
async function tratarAlertasAuto(msg, texto, reply) {
  const pc = climaAlertas.entender(texto);
  const pk = !pc && criptoAlertas.entender(texto);
  if (!pc && !pk) return false;
  if (!acesso.podeCasa(msg)) return false;
  await reply({ text: pc ? vigiaClima.comando(pc) : vigiaCripto.comando(pk) });
  return true;
}

// em start(), junto com iniciarAlertas(sock):
iniciarAlertasAuto(sock);

let alertasAutoTimer = null;
function iniciarAlertasAuto(sock) {
  clearInterval(alertasAutoTimer);
  if (!acesso.numeros.length) return;
  const enviar = async (texto) => {
    for (const n of acesso.numeros) await sock.sendMessage(await jidDe(sock, n), { text: texto }).catch((e) => console.error('Alerta automático falhou:', e.message));
  };
  let rodando = false;
  alertasAutoTimer = setInterval(async () => {
    if (rodando) return;
    rodando = true;
    try {
      await vigiaClima.passo({ enviar, painel: (a) => climaAlertas.mandarParaPainel(a) });
      await vigiaCripto.passo({ enviar, painel: (a) => criptoAlertas.mandarParaPainel(a) });
    } catch (e) { console.error('Alertas automáticos falharam:', e.message); } finally { rodando = false; }
  }, 60000);
}
```

`mandarParaPainel` usa `SEXTA_URL` (padrão http://127.0.0.1:8000) e `SEXTA_TOKEN`, os mesmos do `!painel`.
Se o `painel.js` do PC usa outro nome para a URL da Sexta, troque ao instalar.

## .env (opcional)
```
CLIMA_ALERTA_MIN=30
CLIMA_VENTO_KMH=60
CRIPTO_ALERTA_PCT=10
```
