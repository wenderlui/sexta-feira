import asyncio
import json
import re
import hashlib

from sexta import memoria as mm


def fake_embed_factory(dim=64):
    syn = {"cafe": "cafe", "café": "cafe", "cafezinho": "cafe", "acucar": "acucar", "açúcar": "acucar",
           "esposa": "esposa", "mulher": "esposa"}

    async def embed(texts):
        out = []
        for t in texts:
            v = [0.0] * dim
            for w in re.findall(r"\w+", mm._plain(t)):
                if len(w) < 3 or w in mm._STOP:
                    continue
                w = syn.get(w, w)
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dim] += 1
            out.append(v)
        return out
    return embed


def run(c):
    return asyncio.run(c)


def test_guarda_busca_e_respeita_pessoa(tmp_path):
    m = mm.Memory(tmp_path / "m.db", embed=fake_embed_factory())
    run(m.remember("O Wender toma café sem açúcar", "Wender", "preferencia"))
    run(m.remember("A Rafaela é a esposa do Wender e faz aniversário em 3 de março", "Wender", "pessoa"))
    run(m.remember("A Rafaela gosta de luz amarela no quarto", "Rafaela", "preferencia"))
    run(m.remember("O carro da casa é um Hyundai Santa Fe 2022", "Wender", "casa"))
    hits = run(m.search("eu tomo cafezinho com açúcar?", "Wender"))
    assert hits and "café" in hits[0]["texto"]
    # lembrança da Rafaela não aparece para o Wender; a da casa aparece para todos
    assert not any("luz amarela" in h["texto"] for h in run(m.search("luz do quarto amarela", "Wender")))
    assert any("Santa Fe" in h["texto"] for h in run(m.search("qual o carro da casa Hyundai", "Rafaela")))


def test_recusa_sensivel_e_igual_reforca(tmp_path):
    m = mm.Memory(tmp_path / "m.db", embed=fake_embed_factory())
    assert run(m.remember("A senha do banco do Wender é 1234", "Wender"))["acao"] == "recusada"
    assert run(m.remember("O cartão é 4111 1111 1111 1111", "Wender"))["acao"] == "recusada"
    a = run(m.remember("O Wender toma café sem açúcar", "Wender", "preferencia"))
    b = run(m.remember("O Wender toma café sem açúcar.", "Wender", "preferencia"))
    assert b == {"acao": "igual", "id": a["id"]}
    assert m.stats()["ativas"] == 1


def test_atualiza_quando_a_ia_diz_que_mudou(tmp_path):
    async def chat(msgs, schema):
        txt = msgs[-1]["content"]
        ids = re.findall(r"\[(\d+)\]", txt)
        return json.dumps({"acao": "atualiza", "id": int(ids[0])})
    m = mm.Memory(tmp_path / "m.db", embed=fake_embed_factory(), chat=chat)
    a = run(m.remember("O Wender trabalha no turno da manhã", "Wender", "rotina"))
    b = run(m.remember("O Wender agora trabalha no turno da noite", "Wender", "rotina"))
    assert b["acao"] == "atualizou" and b["antiga"].endswith("manhã")
    assert m.get(a["id"])["ativo"] is False and m.get(b["id"])["substitui"] == a["id"]


def test_aprende_da_conversa_com_filtro(tmp_path):
    async def chat(msgs, schema):
        return json.dumps({"memorias": [
            {"texto": "O Wender tem um cachorro chamado Thor", "tipo": "pessoa"},
            {"texto": "A temperatura agora está em -5 graus", "tipo": "fato"},
            {"texto": "A senha do wifi é abc", "tipo": "casa"}]})
    m = mm.Memory(tmp_path / "m.db", embed=fake_embed_factory(), chat=chat)
    out = run(m.learn("Wender", [{"role": "user", "content": "meu cachorro Thor está latindo muito hoje"},
                                 {"role": "assistant", "content": "Coitado do Thor!"}]))
    assert [o["texto"] for o in out] == ["O Wender tem um cachorro chamado Thor"]
    ctx = run(m.context("o Thor comeu?", "Wender"))
    assert "Thor" in ctx


def test_sem_embeddings_busca_por_palavras(tmp_path):
    m = mm.Memory(tmp_path / "m.db")
    run(m.remember("O Wender coleciona cartas de Pokémon e Lorcana", "Wender", "preferencia"))
    assert run(m.search("quais cartas eu coleciono", "Wender"))


def test_editar_desligar_apagar_e_revisao(tmp_path):
    m = mm.Memory(tmp_path / "m.db", embed=fake_embed_factory())
    a = run(m.remember("O Wender mora em Lowell", "Wender", "fato"))
    assert run(m.edit(a["id"], texto="O Wender mora em Lowell, Massachusetts"))["confirmado"] is True
    assert [x["id"] for x in m.pending_review(0)] == []  # editada já conta como confirmada
    b = run(m.remember("O Wender gosta de neve", "Wender", "preferencia"))
    assert [x["id"] for x in m.pending_review(0)] == [b["id"]]
    m.set_active(b["id"], False)
    assert not run(m.search("gosta de neve", "Wender"))
    assert m.delete(b["id"]) and m.get(b["id"]) is None
    assert mm.parse_review_reply("Esquece 2 e 3") == {"acao": "esquecer", "numeros": [2, 3]}
    assert mm.parse_review_reply("ok") == {"acao": "confirmar"}
    assert mm.parse_review_reply("que horas são") is None


def test_historico_curto(tmp_path):
    m = mm.Memory(tmp_path / "m.db")
    m.log_turn("Wender", "whatsapp", "user", "oi")
    m.log_turn("Wender", "whatsapp", "assistant", "olá")
    m.log_turn("Wender", "ipad", "user", "outro canal")
    assert m.recent_history("Wender", "whatsapp") == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]
