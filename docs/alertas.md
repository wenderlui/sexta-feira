# Alertas automáticos (clima e cripto)

Quem decide os alertas é o bot do WhatsApp (`src/clima-alertas.js` e `src/cripto-alertas.js` no bot).
Ele manda no WhatsApp dos donos e, com `SEXTA_TOKEN`, também para a tela da Sexta-feira por `POST /api/inbox`.

## Clima
- Previsão de 15 em 15 min do Open-Meteo (lida a cada 10 min) + alertas oficiais do NWS (api.weather.gov) nos EUA.
- Chuva, garoa, neve, chuva congelante, tempestade com raios e vento forte (rajada ≥ `CLIMA_VENTO_KMH`, padrão 60 km/h).
- Aviso `CLIMA_ALERTA_MIN` (padrão 30) minutos antes de começar e antes de terminar. Chuva mais curta que isso: um aviso só, com a hora que para.
- Previsão mudou (atrasou 45 min ou mais, vai durar mais, ou não vem mais): manda "A previsão mudou".
- WhatsApp: `!alertaclima`, `!alertaclima 45`, `!alertaclima 1 hora`, `!alertaclima desligar|ligar|padrão`.

Na tela: o aviso aparece na faixa de baixo (âmbar) e é falado; o bloco TEMPO mostra os eventos até acabarem
(`GET /api/clima/alertas`). O aviso de fim tira o de começo da tela.

Formato enviado pelo bot:
```json
{"texto": "...", "de": "Clima", "tipo": "clima",
 "clima": {"id": "chuva-...", "fase": "inicio|fim|cancelado|vigor", "rotulo": "Chuva", "icone": "🌧️",
           "oficial": false, "inicio": "2026-12-20T21:00:00Z", "fim": "2026-12-20T23:00:00Z"}}
```

## Cripto
- CoinGecko a cada 5 min, moedas do painel (BTC, ETH, POL, UNI, DOT, LINK).
- Avisa quando a variação em 24 h passa de `CRIPTO_ALERTA_PCT` (padrão 10%); de novo só em 20%, 30%… ou se virar
  para o outro lado; zera quando volta para menos de 7%.
- WhatsApp: `!alertacripto`, `!alertacripto 15`, `!alertacripto desligar|ligar|padrão`.
- Na tela: recado `tipo: "cripto"` com o título ALERTA DE CRIPTO.
