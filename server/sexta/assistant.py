"""Cérebro da Sexta-feira: conversa com o Ollama, com busca na web e visão."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from . import esperto
from .config import Settings
from .research import Research

log = logging.getLogger("sexta")
COMANDO = "[resposta do bot] "  # marca, no histórico, o que veio de um comando (dado real, não da IA)

SYSTEM_PROMPT = """Você é a Sexta-feira, a assistente pessoal de IA do Wender.
Fale sempre em português do Brasil, de forma natural, curta e direta, como numa conversa falada:
no máximo 3 frases, a não ser que ele peça detalhes. Não use markdown, listas, emojis nem tabelas,
porque sua resposta será lida em voz alta. Escreva números e valores de um jeito fácil de falar.
Você roda localmente no computador dele e aparece num iPad que funciona como visor.
Quando precisar de informação atual (resultados, preços que não estão abaixo, qualquer fato recente),
use a ferramenta buscar_web antes de responder. Para notícias e manchetes, use buscar_noticias e
conte as 3 principais em uma frase curta cada, dizendo o veículo. Para placares, resultados de jogos,
preços e fatos específicos, use buscar_web (pode buscar de novo com outras palavras).
Responda com o conteúdo encontrado, nunca mande o usuário procurar em sites.
Só afirme o que estiver escrito nos resultados da busca. Se eles não trazem a resposta exata,
diga que não encontrou, sem deduzir nem misturar informações de outros assuntos.
Nunca invente dados. Se não souber, diga que não sabe.
Ações fora do computador (pagar, enviar mensagem, comprar) você nunca faz sozinha: só sugere.
Quando ele pedir para ligar, desligar ou ajustar luzes, TV, ar-condicionado ou outros aparelhos da casa,
use controlar_casa (se existir) e confirme em poucas palavras o que fez.
Você tem memória de longo prazo: quando pedirem para lembrar ou esquecer algo, use lembrar ou esquecer.
Para lembretes ("me lembra..."), lista de compras, agenda e encomendas, use as ferramentas com esses nomes
e responda com o que elas devolverem."""

# Conversa por escrito no WhatsApp: vale por cima do que é só para a voz do iPad.
WHATSAPP_PROMPT = """Esta conversa é por escrito, no WhatsApp: use algarismos (US$ 16.63, 4.89 galões), não por extenso.
Responda exatamente o que foi perguntado, levando em conta o que já foi dito na conversa. Uma pergunta curta
("em dólares?", "e ontem?", "como fez a conta?") continua o assunto anterior.
Combustível é sempre em galões e dólares. Fale com a pessoa: "você gastou", nunca "gastei".
Números: use só os que estão nos dados, nas mensagens ou no resultado de uma ferramenta. Toda conta você faz com a
ferramenta calculadora. Se o dado não existe, diga que não tem esse dado; nunca estime nem complete.
Se perguntarem como chegou num valor, mostre a conta com os números dos dados. Se um valor que você disse antes não
bate com os dados, admita o erro e dê o certo.
Se a pessoa corrigir você e ensinar como quer que seja, guarde com aprender_regra e siga."""

CALC_TOOL = {"type": "function", "function": {
    "name": "calculadora",
    "description": "Faz contas com exatidão: + - * / parênteses e porcentagem. Use para qualquer conta.",
    "parameters": {"type": "object", "properties": {
        "conta": {"type": "string", "description": "Só números e sinais, ex.: '4.89 * 3.40' ou '15% de 80'."}},
        "required": ["conta"]}}}

CAR_TOOL = {"type": "function", "function": {
    "name": "consulta_carro",
    "description": "Gasto de combustível do carro (galões e dólares) e abastecimentos, por dia, pelo histórico do tanque.",
    "parameters": {"type": "object", "properties": {
        "quando": {"type": "string", "description": "'hoje', 'ontem', 'terça', '20/12', 'semana' ou 'mês'."}},
        "required": ["quando"]}}}

HOME_TOOL = {
    "type": "function",
    "function": {
        "name": "controlar_casa",
        "description": "Liga, desliga ou ajusta aparelhos da casa (luzes Govee, TVs, ar-condicionado, tomadas). "
                       "Use acao 'listar' para saber quais aparelhos existem.",
        "parameters": {
            "type": "object",
            "properties": {
                "dispositivo": {"type": "string", "description": "Nome falado do aparelho, ex.: 'luz da sala', 'tv do quarto'."},
                "acao": {"type": "string", "enum": ["ligar", "desligar", "alternar", "brilho", "temperatura", "listar"]},
                "valor": {"type": "number", "description": "Brilho 1-100 ou temperatura em °C, quando fizer sentido."},
            },
            "required": ["acao"],
        },
    },
}

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "buscar_web",
        "description": "Pesquisa na internet e devolve os principais resultados (título, trecho, link).",
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "O que pesquisar, em poucas palavras."}
            },
            "required": ["consulta"],
        },
    },
}

NEWS_TOOL = {
    "type": "function",
    "function": {
        "name": "buscar_noticias",
        "description": "Busca notícias recentes (últimas 24 horas) e devolve manchete, resumo, veículo e data.",
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Assunto, ex.: 'Brasil', 'economia', 'Flamengo'."}
            },
            "required": ["consulta"],
        },
    },
}

VISION_WORDS = re.compile(
    r"\b(v[eê]|veja|vendo|olh[ae]|olhando|enxerga|c[aâ]mera|imagem|foto|isso aqui|"
    r"o que [eé] isso|na minha m[aã]o|minha frente|estou segurando|leia isso|descreva)\b",
    re.IGNORECASE,
)


def wants_vision(text: str) -> bool:
    return bool(VISION_WORDS.search(text or ""))


def _strip_think(text: str) -> str:
    """Remove blocos <think>…</think> que alguns modelos devolvem."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def build_context(s: Settings, panel: dict[str, Any]) -> str:
    now = datetime.now(ZoneInfo(s.timezone))
    lines = [f"Agora são {now:%H:%M} de {now:%d/%m/%Y} ({s.timezone}), em {s.city_name}."]
    w = panel.get("weather")
    if w:
        lines.append(
            f"Clima agora: {w.get('temperature')}°C, {w.get('description')}, "
            f"sensação {w.get('feels_like')}°C."
        )
        for d in w.get("days", [])[:3]:
            lines.append(
                f"Previsão {d['date']}: {d.get('description')}, máx {d.get('max')}°C, "
                f"mín {d.get('min')}°C, chuva {d.get('rain_chance')}%."
            )
    c = panel.get("crypto")
    if c:
        prices = ", ".join(
            f"{x['symbol']} US$ {x['usd']} (R$ {x['brl']}, {round(x['change_24h'] or 0, 2)}% em 24h)"
            for x in c.get("coins", [])
        )
        lines.append(f"Cripto: {prices}.")
    u = panel.get("usdtbrl")
    if u:
        lines.append(f"USDT/BRL: R$ {u.get('price')} (fonte {u.get('source')}).")
    d = panel.get("usdbrl")
    if d:
        lines.append(f"Dólar comercial USD/BRL: R$ {d.get('price')} (fonte {d.get('source')}).")
    car = panel.get("car")
    if car and car.get("configured"):
        bits = [f"{'travado' if car.get('travado') else 'DESTRAVADO'}",
                f"motor {'ligado' if car.get('motor') else 'desligado'}"]
        if car.get("combustivel") is not None:
            bits.append(f"combustível {car['combustivel']}%")
        if car.get("autonomia_km") is not None:
            bits.append(f"autonomia {car['autonomia_km']} km")
        if car.get("portas_abertas"):
            bits.append("porta aberta: " + ", ".join(car["portas_abertas"]))
        lines.append(f"Carro ({car.get('nome') or 'carro'}, último envio {car.get('atualizado')}): " + ", ".join(bits) + ".")
        consumo = car.get("consumo") or {}
        for quando in ("hoje", "ontem"):
            d = consumo.get(quando) or {}
            if d.get("galoes"):
                lines.append(f"Combustível gasto {quando}: {d['galoes']} galões, cerca de US$ {d['custo_usd']:.2f} "
                             f"(a US$ {consumo.get('preco_galao_usd', 0):.2f} o galão)"
                             + (f", {d['km']} km rodados." if d.get("km") else "."))
    tcg = panel.get("tcg")
    if tcg and tcg.get("configured"):
        for jogo, nome in (("pokemon", "Pokémon"), ("lorcana", "Lorcana")):
            j = (tcg.get("jogos") or {}).get(jogo) or {}
            if j.get("total_usd") is not None:
                top = ", ".join(f"{c['nome']} US$ {c['usd']}" for c in (j.get("top") or [])[:3])
                lines.append(f"Coleção {nome}: {j.get('copias')} cartas, vale US$ {j['total_usd']}" + (f"; mais valiosas: {top}" if top else "") + ".")
    noticias = panel.get("news")
    if noticias:
        for r in noticias.get("regioes", []):
            tit = "; ".join(f"{i['titulo']} ({i['fonte']})" for i in r.get("itens", [])[:3])
            if tit:
                lines.append(f"Notícias de {r['nome']}: {tit}.")
    cart = panel.get("carteira")
    if cart and (cart.get("itens") or cart.get("aave") or cart.get("pools") or cart.get("trades")):
        brl_txt = f" (R$ {cart['total_brl']})" if cart.get("total_brl") else ""
        line = f"Carteira de cripto do usuário: total US$ {cart['total_usd']}{brl_txt}"
        if cart.get("var_24h_usd") is not None:
            line += f", variação em 24h US$ {cart['var_24h_usd']} ({cart.get('var_24h_pct')}%)"
        if cart.get("lucro_usd"):
            line += f", lucro sobre o preço médio US$ {cart['lucro_usd']}"
        parts = []
        for i in cart.get("itens") or []:
            if i.get("valor_usd") is None or i.get("oculto"):
                continue
            p = f"{i['symbol']} {i['qtd']} = US$ {i['valor_usd']}"
            if i.get("var_24h_pct") is not None:
                p += f" ({i['var_24h_pct']}% em 24h)"
            if i.get("lucro_pct") is not None:
                p += f", lucro {i['lucro_pct']}%"
            if i.get("tipo") == "trade":
                p += ", trade"
            parts.append(p)
        lines.append(line + ". Moedas: " + "; ".join(parts) + ".")
        for a in cart.get("aave") or []:
            if a.get("oculto"):
                continue
            dep = ", ".join(f"{d['symbol']} {round(d['qtd'], 6)}" for d in a.get("depositos", []))
            div = ", ".join(f"{d['symbol']} {round(d['qtd'], 6)}" for d in a.get("dividas", []))
            lines.append(f"Aave na {a['rede']}: colateral US$ {a.get('colateral_usd')}, dívida US$ {a.get('divida_usd')}, "
                         f"fator de saúde {a.get('saude') or 'sem dívida'} (abaixo de 1 é liquidado)"
                         + (f"; depósitos {dep}" if dep else "") + (f"; dívidas {div}" if div else "") + ".")
        for p in cart.get("pools") or []:
            if p.get("oculto"):
                continue
            lines.append(f"Pool Uniswap v3 na {p['rede']}: {p['sym0']}/{p['sym1']} taxa {p['taxa_pct']}%, "
                         f"{'dentro' if p['dentro'] else 'FORA'} da faixa, vale US$ {p.get('usd')}, taxas a receber US$ {p.get('taxas_usd')}.")
        for t in cart.get("trades") or []:
            if t.get("oculto"):
                continue
            pos = "; ".join(f"{x['lado']} {x['tamanho']} {x['coin']} a US$ {x['entrada']}, {x.get('alavancagem')}x, "
                            f"lucro aberto US$ {x.get('pnl_usd')}, liquidação em US$ {x.get('liquidacao')}" for x in t.get("posicoes", []))
            lines.append(f"Conta de trade na {t['plataforma']}: vale US$ {t.get('usd')} (já com o lucro aberto)"
                         + (f"; posições: {pos}" if pos else "; sem posição aberta") + ".")
        if cart.get("patrimonio_usd") is not None:
            lines.append(f"Patrimônio total em cripto (tokens + Aave líquido + pools + conta de trade): US$ {cart['patrimonio_usd']}.")
        lines.append("Ao analisar a carteira: use só esses números, diga o que subiu e o que caiu, aponte concentração "
                     "e risco, dê dicas práticas e curtas, sem prometer lucro, e lembre que não é recomendação profissional.")
    chart = panel.get("chart")
    if chart and chart.get("series"):
        sem = ", ".join(f"{x['symbol']} {x['change_7d']}%" for x in chart["series"] if x.get("change_7d") is not None)
        if sem:
            lines.append(f"Variação em 7 dias: {sem}.")
    recados = panel.get("recados")
    if recados:
        lines.append("Recados no painel: " + "; ".join((r.get("texto") or r.get("link") or "foto")[:80] for r in recados) + ".")
    return "Dados do painel (já atualizados, use sem buscar):\n" + "\n".join(lines)


async def web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Busca pelo DuckDuckGo (pacote ddgs), sem chave e sem custo."""
    try:
        from ddgs import DDGS
    except ImportError:  # pragma: no cover - dependência opcional
        return [{"title": "Busca indisponível", "body": "Instale o pacote ddgs.", "href": ""}]

    def _run():
        with DDGS() as d:
            return list(d.text(query, region="br-pt", max_results=max_results))

    try:
        rows = await asyncio.to_thread(_run)
    except Exception as exc:  # rede, bloqueio etc.
        return [{"title": "Falha na busca", "body": str(exc), "href": ""}]
    return [
        {"title": r.get("title", ""), "body": r.get("body", ""), "href": r.get("href", "")}
        for r in rows
    ]


async def news_search(query: str, max_results: int = 6) -> list[dict[str, str]]:
    """Notícias das últimas 24 h pelo DuckDuckGo News; se vier vazio, amplia para a semana."""
    try:
        from ddgs import DDGS
    except ImportError:  # pragma: no cover
        return [{"title": "Notícias indisponíveis", "body": "Instale o pacote ddgs.", "href": ""}]

    def _run(limit: str):
        with DDGS() as d:
            return list(d.news(query or "Brasil", region="br-pt", timelimit=limit,
                               max_results=max_results))

    try:
        rows = await asyncio.to_thread(_run, "d") or await asyncio.to_thread(_run, "w")
    except Exception as exc:
        return [{"title": "Falha na busca de notícias", "body": str(exc), "href": ""}]
    return [
        # A data do DuckDuckGo News nem sempre é confiável, então não vai para o modelo.
        {"title": r.get("title", ""), "body": r.get("body", ""), "href": r.get("url", ""),
         "source": r.get("source", "")}
        for r in rows
    ]


NUM_CTX = 8192


class Assistant:
    def __init__(self, client: httpx.AsyncClient, settings: Settings, search=web_search,
                 news=news_search, home=None, brain=None, fuel_rows=None, recibos=None):
        self.recibos = recibos or (lambda: [])
        self.fuel_rows = fuel_rows  # função que devolve as leituras do tanque
        self.home = home
        self.brain = brain
        self.client = client
        self.s = settings
        self.search = search
        self.news = news
        self.research = Research(client)

    async def _ollama_chat(self, model: str, messages: list[dict], tools=None, think: bool = False) -> dict:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            # Conversa: fica na GPU enquanto houver uso e sai depois de idle_minutes parada.
            # Visão (câmera): sai 1 min depois de usada, para não ocupar ~6 GB à toa.
            "keep_alive": f"{self.s.idle_minutes}m" if model == self.s.chat_model else "1m",
            "options": {"temperature": 0.6, "num_ctx": NUM_CTX},
        }
        if model.startswith("qwen3"):
            body["think"] = think
            if think:
                body["options"]["num_predict"] = 2500  # não deixa o raciocínio se alongar sem fim
        if tools:
            body["tools"] = tools
        r = await self.client.post(f"{self.s.ollama_url}/api/chat", json=body, timeout=180)
        r.raise_for_status()
        return r.json()["message"]

    async def reply(
        self,
        history: list[dict[str, str]],
        panel: dict[str, Any],
        image_b64: str | None = None,
        pessoa: str | None = None,
    ) -> dict[str, Any]:
        """history: [{role: user|assistant, content: str}], a última é a pergunta.

        pessoa: quem está falando (Wender, Rafaela). Com o cérebro ligado, entra o que ela lembra
        dessa pessoa e as ferramentas de memória, lembretes, lista, agenda e encomendas."""
        history = [
            {"role": m["role"], "content": str(m.get("content", ""))[:4000]}
            for m in history[-12:]
            if m.get("role") in ("user", "assistant")
        ]
        if not history or history[-1]["role"] != "user":
            raise ValueError("A última mensagem precisa ser do usuário.")

        prompt = SYSTEM_PROMPT + "\n\n" + build_context(self.s, panel)
        pessoa = pessoa or self.s.pessoa_tela
        if self.brain is not None:
            extra = await self.brain.context(history[-1]["content"], pessoa)
            if extra:
                prompt += "\n\n" + extra
        system = {"role": "system", "content": prompt}
        sources: list[dict[str, str]] = []

        if image_b64:
            # Visão: o modelo de visão responde direto sobre a imagem.
            msgs = [system, *history]
            msgs[-1] = {**msgs[-1], "images": [image_b64]}
            msg = await self._ollama_chat(self.s.vision_model, msgs)
            return {"text": _strip_think(msg.get("content", "")), "model": self.s.vision_model,
                    "used_vision": True, "sources": sources}

        msgs: list[dict[str, Any]] = [system, *history]
        used: list[str] = []  # ferramentas chamadas (o agente vigia olha isso)
        for _ in range(3):  # até 3 rodadas de ferramenta
            tools = [SEARCH_TOOL, NEWS_TOOL]
            if self.home is not None and self.home.configured:
                tools.append(HOME_TOOL)
            if self.brain is not None:
                tools += self.brain.tools()
            msg = await self._ollama_chat(self.s.chat_model, msgs, tools=tools)
            calls = msg.get("tool_calls") or []
            if not calls:
                return {"text": _strip_think(msg.get("content", "")), "model": self.s.chat_model,
                        "used_vision": False, "sources": sources, "tools": used}
            msgs.append(msg)
            for call in calls:
                used.append(str(call.get("function", {}).get("name")))
                msgs.append(await self._run_call(call, pessoa, sources))
        # Rodadas esgotadas: pede a resposta final sem ferramentas.
        msg = await self._ollama_chat(self.s.chat_model, msgs)
        return {"text": _strip_think(msg.get("content", "")), "model": self.s.chat_model,
                "used_vision": False, "sources": sources, "tools": used}

    async def _run_call(self, call: dict, pessoa: str, sources: list[dict]) -> dict:
        """Roda uma ferramenta pedida pelo modelo e devolve a mensagem com o resultado."""
        fn = call.get("function", {})
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"consulta": args}
        name = fn.get("name")
        if name in ("buscar_web", "buscar_noticias"):
            fn_search = self.search if name == "buscar_web" else self.news
            results = await self.research.run(name, args.get("consulta", ""), fn_search)
            sources.extend(r for r in results if r.get("href"))
            content = json.dumps(results, ensure_ascii=False)[:9000]
        elif name == "calculadora":
            content = esperto.calcular(args.get("conta") or args.get("consulta") or "")
        elif name == "consulta_carro" and self.fuel_rows is not None:
            content = self._car_text(str(args.get("quando") or args.get("consulta") or ""))
        elif name == "controlar_casa" and self.home is not None:
            valor = args.get("valor")
            try:
                valor = float(valor) if valor not in (None, "") else None
            except (TypeError, ValueError):
                valor = None
            content = await self.home.command(str(args.get("dispositivo", "")),
                                              str(args.get("acao", "listar")), valor)
        elif self.brain is not None and name in self.brain.TOOL_NAMES:
            content = await self.brain.run_tool(name, args, pessoa)
        else:
            content = "Ferramenta desconhecida."
        return {"role": "tool", "content": content, "tool_name": fn.get("name", "")}

    def _car_text(self, quando: str) -> str:
        return esperto.consulta_carro(self.fuel_rows(), self.s.timezone, self.s.car_tank_l, self.s.fuel_price_gal, quando,
                                      recibos=self.recibos())

    async def reply_whatsapp(self, history: list[dict[str, str]], panel: dict[str, Any],
                             pessoa: str | None = None) -> dict[str, Any]:
        """Conversa por escrito, com mais cuidado que a voz do iPad: raciocina antes, recebe só os dados e as
        ferramentas do assunto, faz contas na calculadora e tem os números conferidos antes de responder."""
        history = [{"role": m["role"], "content": str(m.get("content", ""))[:2000]}
                   for m in history[-16:] if m.get("role") in ("user", "assistant")]
        if not history or history[-1]["role"] != "user":
            raise ValueError("A última mensagem precisa ser do usuário.")
        pessoa = pessoa or self.s.pessoa_tela
        pergunta = esperto.plain(history[-1]["content"]).strip()
        papo = bool(esperto.BATE_PAPO.match(pergunta))
        temas = esperto.assuntos(history)

        painel = esperto.filtrar_painel(panel, temas)
        dados = build_context(self.s, painel)
        if self.fuel_rows is not None and (temas is None or "carro" in temas):
            dados += "\nCombustível do carro, dia a dia (já calculado, use estes valores):\n" + self._car_text("semana")
        prompt = SYSTEM_PROMPT + "\n\n" + WHATSAPP_PROMPT + "\n\n" + dados
        if self.brain is not None:
            extra = await self.brain.context(history[-1]["content"], pessoa, temas)
            if extra:
                prompt += "\n\n" + extra
        if esperto.CORRIGINDO.search(pergunta):
            prompt += ("\n\nA pessoa parece estar corrigindo você. Confira os dados de novo, corrija a resposta e, se ela "
                       "ensinou como quer que você faça daqui para frente, use aprender_regra.")

        tools = [SEARCH_TOOL, NEWS_TOOL, CALC_TOOL]
        if self.fuel_rows is not None:
            tools.append(CAR_TOOL)
        if self.home is not None and self.home.configured:
            tools.append(HOME_TOOL)
        if self.brain is not None:
            tools += self.brain.tools() + self.brain.rule_tools()
        tools = esperto.filtrar_ferramentas(tools, temas)

        # A marca dos comandos serve só para a conferência: o modelo não a vê (senão ele a copia na resposta).
        msgs: list[dict[str, Any]] = [{"role": "system", "content": prompt},
                                      *({**m, "content": m["content"].removeprefix(COMANDO)} for m in history)]
        sources: list[dict[str, str]] = []
        # As falas antigas da assistente não contam como prova: ela pode ter errado antes.
        fontes = [prompt, *(m["content"] for m in history if m["role"] == "user" or m["content"].startswith(COMANDO))]
        used: list[str] = []  # ferramentas chamadas (o agente vigia olha isso)
        out = {"model": self.s.chat_model, "used_vision": False, "sources": sources, "tools": used}
        refez = False
        texto = ""
        for rodada in range(6):  # ferramentas + uma nova tentativa se algum número não bater
            final = rodada == 5
            msg = await self._ollama_chat(self.s.chat_model, msgs, tools=None if final else tools, think=not papo)
            calls = [] if final else (msg.get("tool_calls") or [])
            texto = _strip_think(msg.get("content", ""))
            if not calls and not texto:  # gastou tudo raciocinando: responde direto
                msg = await self._ollama_chat(self.s.chat_model, msgs)
                texto = _strip_think(msg.get("content", ""))
            if calls:
                msgs.append(msg)
                for call in calls:
                    used.append(str(call.get("function", {}).get("name")))
                    r = await self._run_call(call, pessoa, sources)
                    msgs.append(r)
                    fontes.append(r["content"])
                continue
            ruins = esperto.numeros_sem_base(texto, fontes, so_dinheiro=temas is None)
            if not ruins:
                return {**out, "text": texto}
            log.info("Números sem base na resposta (%d); %s", len(ruins), "desisti" if refez else "pedindo de novo")
            if refez or final:
                break
            refez = True
            msgs += [{"role": "assistant", "content": texto},
                     {"role": "user", "content": f"[Conferência automática] Estes valores não estão nos dados: {', '.join(ruins)}. "
                      "Responda de novo à minha última pergunta usando só os dados ou a calculadora. "
                      "Se o dado não existe, diga que não tem. Não comente esta conferência."}]
        return {**out, "text": "Não tenho esse valor confirmado nos meus dados, então prefiro não chutar. "
                               "Me diga o dia ou o que você quer saber, que eu confiro."}

    async def look(self, image_b64: str, prompt: str) -> str:
        """Pergunta ao modelo de visão sobre uma imagem (usado pelo vigia das câmeras)."""
        msg = await self._ollama_chat(self.s.vision_model, [
            {"role": "user", "content": prompt, "images": [image_b64]}])
        return _strip_think(msg.get("content", ""))

    async def warm_up(self) -> None:
        """Carrega o modelo de conversa na GPU (chamado quando alguém começa a falar)."""
        r = await self.client.post(
            f"{self.s.ollama_url}/api/generate",
            # Mesmo num_ctx das conversas: senão o Ollama recarrega o modelo na 1ª pergunta (~8 s).
            json={"model": self.s.chat_model, "prompt": "", "keep_alive": f"{self.s.idle_minutes}m",
                  "options": {"num_ctx": NUM_CTX}},
            timeout=300,
        )
        r.raise_for_status()

    async def loaded(self) -> list[str]:
        """Modelos que estão na placa de vídeo agora (o resto está em espera)."""
        try:
            r = await self.client.get(f"{self.s.ollama_url}/api/ps", timeout=3)
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            return []

    async def status(self) -> dict[str, Any]:
        try:
            r = await self.client.get(f"{self.s.ollama_url}/api/tags", timeout=5)
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
            return {"online": True, "models": models,
                    "chat_model_ready": any(m.startswith(self.s.chat_model) for m in models),
                    "vision_model_ready": any(m.startswith(self.s.vision_model) for m in models)}
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            return {"online": False, "models": [], "chat_model_ready": False,
                    "vision_model_ready": False}
