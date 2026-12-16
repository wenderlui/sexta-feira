# Casa conectada

A Sexta-feira controla a casa de dois jeitos, configurados em **AJUSTES > CONEXÕES** no iPad:

1. **Home Assistant** (recomendado): a central que conversa com quase tudo.
2. **Govee direto**: só os LEDs Govee, pela chave da API da Govee.

Depois de conectar, os aparelhos aparecem em **AJUSTES > CASA** (toque para ligar/desligar) e
você pode pedir por voz: "Sexta-feira, acende a luz da sala", "desliga a TV", "põe o ar em 22 graus".

## Home Assistant no PC Windows

O jeito mais simples no Windows é o Home Assistant OS numa máquina virtual (VirtualBox ou Hyper-V),
que liga junto com o PC. Depois de instalar, abra `http://homeassistant.local:8123`, crie a conta e:

| Aparelho | Integração no Home Assistant |
|---|---|
| TV Samsung | SmartThings (ou Samsung Smart TV) |
| TV TCL | Android TV Remote / Google Cast (Google TV) ou Roku (Roku TV) |
| Câmeras Blink | Blink |
| LEDs Govee | Govee Lights Local (pela rede) ou a conexão Govee direta da Sexta-feira |
| Ar-condicionado | Integração da marca, ou um controle IR (Broadlink, SwitchBot) |
| PC | Wake on LAN para ligar; HASS.Agent para desligar/bloquear |

Para conectar a Sexta-feira: no Home Assistant, clique no seu nome > **Segurança** >
**Tokens de acesso de longa duração** > **Criar token**. Cole o endereço e o token em
AJUSTES > CONEXÕES > Home Assistant e toque em **SALVAR E TESTAR**.

O token fica guardado só no PC (`data/ajustes.json`) e nunca volta para o iPad.

## Vigia das câmeras (madrugada)

Regra padrão: **pessoa ou carro entre 00:00 e 05:00** vira alerta no painel (foto, descrição e voz).
Ajuste em AJUSTES > CÂMERAS. Fora do horário a IA nem é chamada.

Como funciona com as Blink (que só mandam imagem quando detectam movimento):

1. A Blink detecta movimento e o Home Assistant chama a Sexta-feira (`POST /api/cameras/event`,
   com o cabeçalho `X-Sexta-Token`, mostrado em AJUSTES > CÂMERAS junto com o YAML pronto).
2. A Sexta-feira pega a foto da câmera no Home Assistant e pergunta ao modelo de visão local
   (qwen2.5vl) se há pessoa, carro ou animal. Nada sai do PC.
3. Se bater com a regra, o alerta aparece em vermelho no centro do painel e ela fala o aviso.
   Fotos e alertas ficam em `data/alertas/` e `data/alertas.jsonl` no PC.

Para vigiar o vídeo o tempo todo seriam necessárias câmeras com RTSP (Reolink, Tapo) e o Frigate.

## Bot do WhatsApp: carro, câmeras, cartas e recados

O bot do Fichário ([fichario-tcg/bot](https://github.com/wenderlui/fichario-tcg/tree/main/bot)) roda no
mesmo PC e já fala com o carro (Hyundai Bluelink), as câmeras Blink e o banco das coleções de cartas.
Em vez de configurar tudo de novo aqui, o painel lê do bot por uma ponte que só escuta em
`127.0.0.1:8787` e pede senha.

**Ligar (uma vez):**

1. No `.env` do bot (`C:\fichario-tcg\fichario-tcg-main\bot\.env`):
   - `PAINEL_TOKEN=` uma senha longa inventada por você;
   - `SEXTA_TOKEN=` o token que aparece no painel em AJUSTES > RECADOS;
   - `PAINEL_USUARIO=` o seu usuário no app do Fichário;
   - opcional, para Lorcana: `LORCANA_SUPABASE_URL` e `LORCANA_SUPABASE_SERVICE_ROLE_KEY`.
   Feche e abra o bot de novo.
2. No painel: AJUSTES > CONEXÕES > **Bot do WhatsApp**, endereço `http://127.0.0.1:8787` e a mesma
   senha de `PAINEL_TOKEN`. **SALVAR E TESTAR** mostra o que o bot tem ligado.

**O que aparece (botão ▦ CASA, ou deslize para o lado):**

- **Câmeras Blink:** a última foto de cada câmera, com a hora, a bateria e a temperatura; o painel
  recarrega as fotos a cada minuto. Toque numa câmera para ampliar e em **FOTO NOVA** (ou ⟳) para a
  câmera tirar uma foto agora. **ARMAR/DESARMAR** no topo. A Blink **não transmite vídeo ao vivo** para
  fora do app dela (nem no Home Assistant): a foto nova gasta um pouco de bateria, por isso só quando
  você toca. Câmeras com RTSP pelo Home Assistant aparecem com o selo **AO VIVO**.
- **Carro:** travado ou não, motor, ar, combustível, autonomia, hodômetro, bateria 12 V, pneus e o
  botão **ONDE ESTÁ**. É o último estado que o carro mandou: o painel não acorda o carro nem gasta
  a cota diária da Hyundai (para pedir agora, use `!carro atualizar` no WhatsApp).
- **Cartas:** valor das coleções de Pokémon e Lorcana do app (mesmo cálculo do app: variante, estado
  e graduação), em US$ e R$ pelo dólar do dia, e as cartas mais valiosas.
- **Recados:** tudo o que chega do celular.

**Recados do celular:** para o bot, no privado, de um número de `CASA_NUMEROS`:
`!painel comprar leite`, `!painel https://…`, uma foto com a legenda `!painel` (ou responder uma foto
com `!painel`), ou escreva normal: _manda pro painel: dentista quinta 15h_. Aparece na hora no iPad,
em verde no centro, e ela lê em voz alta (a não ser que esteja em SEM VOZ). Também dá para mandar de
um Atalho do iPhone: `POST /api/inbox` com o cabeçalho `X-Sexta-Token` (veja AJUSTES > RECADOS).
Os recados ficam no PC em `data/recados.jsonl` e `data/recados/`.
