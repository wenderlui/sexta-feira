import asyncio
import io
import json

from PIL import Image, ImageDraw

from sexta import olhar


def jpeg(bright=120, box=None):
    im = Image.new("RGB", (640, 480), (bright, bright, bright))
    d = ImageDraw.Draw(im)
    d.rectangle((50, 300, 200, 470), fill=(bright // 2,) * 3)  # um sofá
    if box:
        d.rectangle(box, fill=(250, 30, 30))
    b = io.BytesIO(); im.save(b, "JPEG"); return b.getvalue()


def test_luz_nao_conta_mas_pessoa_conta():
    base = jpeg(120)
    assert olhar.change_ratio(base, jpeg(170)) < olhar.CHANGED       # acendeu a luz
    assert olhar.change_ratio(base, jpeg(120, (300, 100, 420, 400))) > olhar.CHANGED  # alguém entrou


def test_olhos_chamam_a_ia_so_quando_muda():
    calls = []

    async def vision(imgs, prompt, schema):
        calls.append(len(imgs))
        return json.dumps({"mudou": True, "pessoas": 1, "pacote": False, "descricao": "Uma pessoa entrou na sala"})
    eyes = olhar.CameraEyes(vision)
    run = asyncio.run
    assert run(eyes.look("blink:1", "Sala", jpeg(120))) is None          # primeira foto: só guarda
    assert run(eyes.look("blink:1", "Sala", jpeg(160))) is None          # só luz
    ev = run(eyes.look("blink:1", "Sala", jpeg(160, (300, 100, 420, 400))))
    assert calls == [2] and ev["pessoas"] == 1 and olhar.CameraEyes.important(ev)
    assert olhar.CameraEyes.text(ev) == "📷 Sala: Uma pessoa entrou na sala (1 pessoa)"
