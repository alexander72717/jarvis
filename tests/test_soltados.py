"""Archivos soltados en la isla, sin red ni ventanas a la vista. Ejecutar: python -m tests.test_soltados"""
import asyncio
import os
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["JARVIS_DATA"] = str(TMP / "datos")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from jarvis import extras, servidor  # noqa: E402
from jarvis.extras import soltados as s  # noqa: E402

F = TMP / "mis cosas"
F.mkdir()
for n, tam in (("uno.jpg", (400, 200)), ("dos.png", (200, 400))):
    Image.new("RGB", tam, "white").save(F / n)
girada = Image.new("RGB", (400, 200), "white").getexif()
girada[274] = 6
Image.new("RGB", (400, 200), "white").save(F / "girada.jpg", exif=girada)
(F / "tarea.txt").write_text("La mitocondria produce energía. Entregar el informe el viernes.", encoding="utf-8")
(F / "contraseñas.txt").write_text("nada", encoding="utf-8")
(F / "vuelo.csv").write_text("t_ms,ax,ay,az\n" + "\n".join(f"{k * 10},0.{k % 7},0,{9.8 + (30 if k == 50 else 0)}" for k in range(200)), encoding="utf-8")
(F / "roto.pdf").write_bytes(b"%PDF-1.4 basura")
(F / "programa.exe").write_bytes(b"MZ")


def puede(*nombres):
    return [o["accion"] for o in s.opciones([F / n for n in nombres])]


assert puede("tarea.txt") == ["resumir", "tarjetas", "apuntes", "texto", "celular"] and puede("programa.exe") == ["celular"] and puede("vuelo.csv") == ["vuelo", "celular"]
assert puede("contraseñas.txt") == ["celular"], "lo que parece secreto no se le da a leer a la IA"
assert "pdf" in puede("uno.jpg") and "unir" not in puede("uno.jpg") and "unir" in puede("uno.jpg", "roto.pdf") and "pdf" not in puede("uno.jpg", "roto.pdf")
assert [o["accion"] for o in s.opciones([F])] == ["apuntes"] and s.opciones([F, F / "tarea.txt"]) == []

p = s.hacer_pdf([F / "uno.jpg", F / "dos.png", F / "girada.jpg"])
hojas = PdfReader(p).pages
assert p.name == "uno y 2 más.pdf" and [h.mediabox.width > h.mediabox.height for h in hojas] == [True, False, False], "en orden y derechas"
assert s.hacer_pdf([F / "uno.jpg", F / "dos.png", F / "girada.jpg"]).name == "uno y 2 más (2).pdf", "nunca pisa un archivo"
assert len(PdfReader(s.hacer_pdf([p, F / "uno.jpg"])).pages) == 4
antes = set(F.iterdir())
for mala in ([F / "uno.jpg", F / "roto.pdf"],):
    try:
        s.hacer_pdf(mala)
        raise SystemExit("debía fallar")
    except ValueError as e:
        assert "roto.pdf" in str(e)
assert set(F.iterdir()) == antes, "si algo falla no deja un PDF a medias"
print("✓ ofrece solo lo que sirve y arma el PDF sin tocar los originales")

pedidos, eventos = [], []


async def completar(mensajes, nivel="rapido", vision=False):
    pedidos.append(mensajes)
    return '[{"frente": "¿Qué produce energía?", "dorso": "La mitocondria"}]' if "tarjetas" in mensajes[0]["content"] else "  Habla de la mitocondria.  "


async def difundir(ev):
    eventos.append(ev)


async def main():
    extras.JARVIS = extras.Jarvis(None, completar, None, difundir)
    t = [F / "tarea.txt"]
    assert (await s.hacer("resumir", t))["texto"] == "Habla de la mitocondria." and "mitocondria produce" in pedidos[-1][1]["content"]
    r = await s.hacer("tarjetas", t)
    assert r["texto"] == "Hice 1 tarjeta en «tarea».", r
    assert "tus apuntes: 1" in (await s.hacer("apuntes", t))["texto"]
    assert (await s.hacer("texto", t))["copiar"].startswith("La mitocondria")
    assert "Aceleración máxima" in (await s.hacer("vuelo", [F / "vuelo.csv"]))["texto"]
    assert "app del celular" in (await s.hacer("celular", t))["texto"] and eventos[0]["nombre"] == "tarea.txt" and str(F) not in str(eventos)
    assert Path((await s.hacer("pdf", [F / "dos.png"]))["abrir"]).name == "dos.pdf"
    for accion, lista in (("resumir", [F / "programa.exe"]), ("borrar", t)):
        try:
            await s.hacer(accion, lista)
            raise SystemExit("debía fallar")
        except ValueError:
            pass
asyncio.run(main())
app = FastAPI()
app.include_router(s.rutas)
with TestClient(app) as c:
    cuerpo = {"rutas": [str(F / "tarea.txt")]}
    assert c.post("/api/soltados", json=cuerpo).status_code == 403, "desde otro equipo no se leen archivos por su ruta"
    servidor._es_local = lambda _c: True
    r = c.post("/api/soltados", json=cuerpo).json()
    assert r["nombre"] == "tarea.txt" and len(r["opciones"]) == 5
    assert c.post("/api/soltados", json={"rutas": [str(F / "no.txt")]}).status_code == 400 and c.post("/api/soltados", json={"rutas": "x"}).status_code == 400
    assert c.post("/api/soltados", json={"rutas": [str(F / "roto.pdf")], "accion": "texto"}).status_code == 400
print("✓ resume, hace tarjetas, guarda, manda al celular, y solo atiende a este PC")
