"""O que deixa o modelo local mais esperto no WhatsApp: calculadora, assunto da conversa, consulta ao
carro e conferência dos números. Nada aqui chama a IA; são contas e regras feitas pelo código.
"""

from __future__ import annotations

import ast
import operator
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from . import fuel


def plain(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------- calculadora
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def _eval(n: ast.AST) -> float:
    if isinstance(n, ast.Constant) and type(n.value) in (int, float):
        return n.value
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.operand))
    if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and (abs(b) > 20 or abs(a) > 1e6):
            raise ValueError("potência grande demais")
        return _OPS[type(n.op)](a, b)
    raise ValueError("use só números e + - * / ( )")


def calcular(conta: str) -> str:
    """Conta com + - * / ^ % e parênteses, com vírgula ou ponto. '15% de 80' também vale."""
    t = str(conta or "").strip()[:200]
    t = re.sub(r"(US\$|R\$|\$|=\s*\??\s*$)", "", t)
    t = re.sub(r"\d{1,3}(?:\.\d{3})+,\d+", lambda m: m[0].replace(".", ""), t)  # 1.234,56
    t = re.sub(r"\d{1,3}(?:,\d{3})+\.\d+", lambda m: m[0].replace(",", ""), t)  # 1,234.56
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    t = t.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    t = re.sub(r"(?<=[\d)\s])x(?=[\d(\s])", "*", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*(?:de|of)\s*", r"(\1/100)*", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", t)
    try:
        v = _eval(ast.parse(t.strip(), mode="eval").body)
        r = round(float(v), 6)
    except ZeroDivisionError:
        return "Não dá para dividir por zero."
    except (ValueError, SyntaxError, TypeError, OverflowError, RecursionError, MemoryError):
        return "Não entendi a conta. Mande só números e sinais, ex.: 4.89 * 3.40"
    return f"{conta} = {r:.6f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- assunto da conversa
TOPICOS = {
    "carro": r"\b(carro|santa fe|hyundai|gasolina|combustivel|tanque|abastec\w*|galao|galoes|autonomia|hodometro|litros?|rodei|quilometr\w*)\b",
    "cripto": r"\b(cripto\w*|bitcoin|btc|eth|ethereum|pol|uni|dot|link|usdt|carteira|aave|pool|uniswap|trade|moedas?|patrimonio|liquida\w*)\b",
    "cambio": r"\b(dolar\w*|reais|real|cambio|cotacao|usd|brl)\b",
    "tempo": r"\b(tempo|clima|chov\w*|chuva|neve|nevar|frio|calor|temperatura|graus|previsao|guarda.chuva|casaco)\b",
    "noticias": r"\b(noticias?|manchetes?|jornal|aconteceu)\b",
    "web": r"\b(pesquis\w*|busc\w*|procur\w*|internet|google|quem (?:ganhou|venceu)|placar|jogo|resultado|campeonato|lancamento)\b",
    "casa": r"\b(luz|luzes|lampadas?|tv|televisao|ar.condicionado|tomada|acend\w*|apag\w*|brilho|aparelhos?)\b",
    "lembretes": r"\b(lembr(?:a|e|ar|ete|etes)|agenda|compromissos?|reuniao|consulta|medico|dentista|amanha as|cancela\w*)\b",
    "compras": r"\b(lista|compras?|mercado|supermercado)\b",
    "encomendas": r"\b(encomendas?|pacotes?|entregas?|pedidos?|amazon|correio|rastre\w*)\b",
    "presenca": r"\b(em casa|chegou|saiu)\b",
    "cartas": r"\b(cartas?|pokemon|lorcana|colecao)\b",
    "memoria": r"\b(sabe sobre|sabe de mim|memoria|regras?)\b",
}
_TOP = {k: re.compile(v) for k, v in TOPICOS.items()}

DADOS = {"carro": ("car",), "cripto": ("crypto", "usdtbrl", "usdbrl", "carteira", "chart"), "tempo": ("weather",),
         "cambio": ("usdbrl", "usdtbrl"),
         "noticias": ("news",), "cartas": ("tcg", "usdbrl"), "lembretes": ("recados",)}
SEM_MEMORIA = {"carro", "cripto", "cambio", "tempo", "noticias", "casa", "compras", "encomendas", "presenca", "cartas"}
SEMPRE = {"calculadora", "lembrar", "esquecer", "aprender_regra"}
FERRAMENTAS = {
    "carro": {"consulta_carro"}, "cripto": {"buscar_web"}, "tempo": {"buscar_web"}, "cambio": {"buscar_web"},
    "noticias": {"buscar_noticias", "buscar_web"}, "web": {"buscar_web", "buscar_noticias"},
    "casa": {"controlar_casa"}, "lembretes": {"lembrete", "agenda"}, "compras": {"lista_compras"},
    "encomendas": {"encomendas"}, "presenca": {"quem_esta_em_casa"}, "cartas": {"buscar_web"},
    "memoria": {"o_que_voce_sabe"},
}


def assuntos(historico: list[dict]) -> set[str] | None:
    """Assuntos da última mensagem. Frase curta ("em dólares", "e ontem?") continua o assunto anterior.
    None = não reconheceu: o modelo recebe tudo."""
    falas = [plain(m["content"]) for m in historico if m["role"] == "user"]
    if not falas:
        return None
    acha = lambda t: {k for k, rx in _TOP.items() if rx.search(t)}
    agora = acha(falas[-1])
    if len(falas[-1].split()) <= 7:
        for t in reversed(falas[-4:-1]):
            antes = acha(t)
            if antes:
                return agora | antes
    return agora or None


def filtrar_painel(painel: dict[str, Any], temas: set[str] | None) -> dict[str, Any]:
    if temas is None:
        return painel
    chaves = {c for t in temas for c in DADOS.get(t, ())}
    return {k: v for k, v in painel.items() if k in chaves}


def filtrar_ferramentas(tools: list[dict], temas: set[str] | None) -> list[dict]:
    if temas is None:
        return tools
    nomes = SEMPRE.union(*(FERRAMENTAS[t] for t in temas))
    return [t for t in tools if t["function"]["name"] in nomes]


BATE_PAPO = re.compile(r"^(oi+|ola|bom dia|boa tarde|boa noite|valeu|obrigad[oa]|ok|beleza|blz|show|tchau|legal|top)[!. ]*$")
CORRIGINDO = re.compile(r"\b(errad[oa]|erro|nao e assim|nao e isso|o certo e|o correto e|na verdade|corrig\w+|voce (?:errou|precisa)|"
                        r"de agora em diante|a partir de agora|daqui (?:pra|para) frente|sempre que|nunca mais)\b")


# ---------------------------------------------------------------- carro, dia a dia
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _linha_dia(d: dict) -> str:
    dia = date.fromisoformat(d["dia"])
    nome = f"{DIAS[dia.weekday()]} {dia:%d/%m}"
    if not d["leituras"]:
        return f"{nome}: sem leitura do carro nesse dia"
    t = f"{nome}: gastou {d['galoes']:.2f} galões, US$ {d['custo_usd']:.2f} ({d['pct']:g}% do tanque; nível {d['inicio_pct']:g}% → {d['fim_pct']:g}%)"
    if d["abasteceu_galoes"]:
        t += f"; abasteceu {d['abasteceu_galoes']:.2f} galões, US$ {d['abasteceu_usd']:.2f}"
    return t


def _qual_dia(txt: str, hoje: date) -> date | None:
    t = plain(txt)
    if "anteontem" in t:
        return hoje - timedelta(days=2)
    if "ontem" in t:
        return hoje - timedelta(days=1)
    if "hoje" in t:
        return hoje
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    try:
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", t)
        if m:
            d = date(hoje.year, int(m[2]), int(m[1]))
            return d if d <= hoje else date(hoje.year - 1, int(m[2]), int(m[1]))
    except ValueError:
        return None
    for i, nome in enumerate(DIAS):
        if plain(nome) in t:
            return hoje - timedelta(days=(hoje.weekday() - i) % 7)
    return None


def consulta_carro(rows: list[dict], tz_name: str, tanque_l: float, preco: float, quando: str = "",
                   now: datetime | None = None, recibos=()) -> str:
    """Gasto por dia e abastecimentos, em texto, a partir do histórico do tanque."""
    if not rows:
        return "Ainda não há leituras do tanque."
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    calc = lambda d: fuel.day_usage(rows, datetime(d.year, d.month, d.day, 12, tzinfo=tz), tz, tanque_l, preco, recibos)
    preco_hoje = fuel.price_at(recibos, now, preco)
    primeiro = min(fuel._when(r, tz) for r in rows).date()
    cab = f"Preço usado: US$ {preco_hoje:.2f} o galão. Tanque cheio: {tanque_l / fuel.L_PER_GAL:.1f} galões. Leituras desde {primeiro:%d/%m}."
    dia = _qual_dia(quando, now.date())
    if dia:
        if dia < primeiro or dia > now.date():
            return f"{cab}\nNão há leitura do carro em {dia:%d/%m}."
        return f"{cab}\n{_linha_dia(calc(dia))}."
    t = plain(quando)
    if "mes" in t:
        ini = now.date().replace(day=1)
    else:
        ini = now.date() - timedelta(days=6)
    ini = max(ini, primeiro)
    ds = [calc(ini + timedelta(days=i)) for i in range((now.date() - ini).days + 1)]
    gal, usd = sum(d["galoes"] for d in ds), sum(d["custo_usd"] for d in ds)
    linhas = [_linha_dia(d) for d in ds]
    linhas.append(f"Total de {ini:%d/%m} até hoje: {gal:.2f} galões, US$ {usd:.2f}")
    ult = fuel.refuels(rows, tz, tanque_l, last=3, price_gal=preco, recibos=recibos)
    if ult:
        linhas.append("Últimos abastecimentos: " + "; ".join(
            f"{fuel._when({'t': r['quando']}, tz):%d/%m às %H:%M} ({r['de_pct']:g}% → {r['para_pct']:g}%, {r['galoes']:.2f} galões, "
            f"{'pagou' if r['recibo'] else 'uns'} US$ {r['usd']:.2f})" for r in ult))
    return cab + "\n" + "\n".join(linhas) + "."


# ---------------------------------------------------------------- conferência dos números
_FORA = re.compile(r"\b\d{1,2}[:h]\d{2}\b|\b\d{1,2}h\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}(?:T[\d:]+Z?)?\b|https?://\S+")
_NUM = re.compile(r"(?<![\w.,])(US\$\s*|R\$\s*|\$\s*)?(\d+(?:[.,]\d+)*)(\s*(?:%|gal\w*|litros?|km|mi(?:lhas)?\b|graus|°|reais|real|dolar\w*|usd))?", re.I)


def _valores(txt: str) -> list[float]:
    """Um número escrito pode ter mais de uma leitura: '1.234' é 1234 ou 1,234."""
    seps = [c for c in txt if c in ".,"]
    if not seps:
        return [float(txt)]
    if len(set(seps)) == 2:
        dec = txt[max(txt.rfind("."), txt.rfind(","))]
        mil = "," if dec == "." else "."
        partes = txt.replace(mil, "").replace(dec, ".")
        return [float(partes)] if partes.count(".") == 1 else []
    s = seps[0]
    out = []
    if len(seps) == 1:
        out.append(float(txt.replace(s, ".")))
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", txt):
        out.append(float(txt.replace(s, "")))
    return out


def _casas(txt: str) -> int:
    m = re.search(r"[.,](\d+)$", txt)
    return len(m[1]) if m else 0


def _achar(txt: str) -> list[tuple[str, list[float], int, bool, bool]]:
    out = []
    for m in _NUM.finditer(_FORA.sub(" ", plain(txt))):
        moeda = bool(m[1]) or bool(m[3] and re.search(r"rea|dolar|usd", m[3]))
        out.append((m[2], _valores(m[2]), _casas(m[2]), moeda, bool(m[3])))
    return out


def numeros_sem_base(resposta: str, fontes: list[str], so_dinheiro: bool = False) -> list[str]:
    """Valores da resposta que não vieram de nenhuma fonte (dados, mensagens, ferramentas) nem de uma conta
    simples entre valores confirmados que a própria resposta mostra. Inteiros pequenos soltos são ignorados."""
    base = [v for f in fontes for _, vs, *_ in _achar(f) for v in vs]
    igual = lambda v, b, casas: abs(b - v) <= 0.5 * 10 ** -casas + 1e-9 or (abs(b) > 0 and abs(v - b) / abs(b) < 0.002)
    ok: list[float] = [100.0]
    duvida = []
    for txt, vs, casas, moeda, unidade in _achar(resposta):
        if not vs or not (moeda or (not so_dinheiro and (unidade or casas or max(vs) >= 100))):
            continue
        certo = next((v for v in vs if any(igual(v, b, casas) for b in base)), None)
        if certo is not None:
            ok.append(certo)
        else:
            duvida.append((txt, vs, casas))
    contas = [r for i, a in enumerate(ok) for j, b in enumerate(ok) if i != j
              for r in (a + b, a - b, a * b, a / b if b else 0, a * b / 100)]
    return [txt for txt, vs, casas in duvida if not any(igual(v, r, casas) for v in vs for r in contas)]
