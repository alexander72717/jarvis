"""Pruebas de los podcasts: guion validado, voces en orden y de a tres, duración de los MP3 y la página.
Ejecutar: python -m tests.test_podcast
"""
import asyncio
import json
import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import config, extras
from jarvis import herramientas as h
from jarvis.extras import apuntes
from jarvis.extras import podcast as p

BASE = Path(tempfile.mkdtemp()).resolve()
p.CARPETA, apuntes.RUTA = BASE / "podcasts", BASE / "apuntes.db"
CTX = h.Contexto(router=None, memoria=None)
CUADRO = bytes.fromhex("fff364c4") + b"\0" * 140  # MPEG-2 capa III, 48 kbps, 24 kHz: 144 bytes y 24 ms


def guion(n=8, palabras=60, **mas):
    return json.dumps({"titulo": "Prueba", "lineas": [{"quien": ("explica", "pregunta")[i % 2], "texto": f"Línea {i} " + "bla " * palabras + "fin."} for i in range(n)], **mas})


def duracion():
    assert abs(p.duracion_mp3(CUADRO * 100) - 2.4) < 1e-6 and p.duracion_mp3(b"") == 0 and p.duracion_mp3(b"\xff" * 50) == 0
    mpeg1 = bytes.fromhex("fffb9000") + b"\0" * 413  # 128 kbps, 44,1 kHz: 417 bytes
    assert abs(p.duracion_mp3(mpeg1 * 10) - 10 * 1152 / 44100) < 1e-6
    assert abs(p.duracion_mp3(b"ID3\x04\x00\x00\x00\x00\x00\x05basur" + CUADRO * 2 + b"cola") - 0.048) < 1e-6
    print("✓ mide lo que dura un MP3 por sus cuadros")


def guiones():
    assert p._guion("Claro:\n```json\n" + guion() + "\n```")["titulo"] == "Prueba"
    assert p._guion("no") is None and p._guion("{mal}") is None and p._guion(guion(4)) is None and p._guion('{"lineas": 3}') is None
    solo_uno = {"lineas": [{"quien": "explica", "texto": "hola"}] * 9}
    assert p._guion(json.dumps(solo_uno)) is None, "hacen falta los dos"
    sucio = {"lineas": json.loads(guion())["lineas"] + ["x", {"quien": "intruso", "texto": "a"}, {"quien": "Explica", "texto": "Uno. " * 200}, {"quien": "pregunta", "texto": "z" * 900}]}
    lineas = p._guion(json.dumps(sucio))["lineas"]
    assert all(len(x["texto"]) <= 381 and x["quien"] in p.VOCES for x in lineas) and "".join(x["texto"] for x in lineas).count("Uno.") == 200
    assert "".join(x["texto"] for x in lineas).count("z") == 900, "partir no pierde texto"
    print("✓ el guion se valida y las líneas largas se parten por frases")


async def esperar():
    while p._haciendo:
        await asyncio.gather(*p._haciendo.values())


async def grabacion():
    avisos, pedidos, cola, a_la_vez, dichas = [], [], [], [0, 0], []

    async def completar(mensajes, nivel="rapido", vision=False):
        pedidos.append(mensajes)
        r = cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    async def avisar(texto, forzar=False):
        avisos.append(texto)

    fallan = set()

    async def voz_falsa(texto, voz=None, velocidad="+0%"):
        a_la_vez[0] += 1
        a_la_vez[1] = max(a_la_vez)
        n = int(texto.split()[1])
        await asyncio.sleep(0.01 * (3 - n % 3))  # terminan en desorden
        a_la_vez[0] -= 1
        dichas.append((n, voz))
        if n in fallan:
            fallan.discard(n)
            return b""
        return CUADRO[:4] + bytes([n]) * 140 + CUADRO * n

    p.voz.sintetizar = voz_falsa
    assert "no hay IA" in await p.podcast_crear(CTX, "Volcanes")
    extras.JARVIS = extras.Jarvis(None, completar, avisar, avisar)
    cola += ["cualquier cosa", guion(9)]
    fallan.add(4)
    assert "te aviso" in await p.podcast_crear(CTX, "Volcanes", minutos="4 minutos")
    assert p.todos()[0]["estado"] == "haciendo" and "otra vez" in await p.podcast_crear(CTX, "Otro"), "no promete lo que no va a hacer"
    await esperar()
    d = p.todos()[0]
    assert d["estado"] == "listo" and "está listo" in avisos[-1] and len(pedidos) == 2 and "600 palabras" in pedidos[0][0]["content"], d
    audio = (p.CARPETA / f"{d['id']}.mp3").read_bytes()
    assert audio == b"".join(CUADRO[:4] + bytes([n]) * 140 + CUADRO * n for n in range(9)), "en orden aunque terminen en desorden"
    assert [x["segundos"] for x in d["lineas"]] == [round(0.024 * (n + 1), 3) for n in range(9)] and a_la_vez[1] == 3
    assert dict(dichas)[0] != dict(dichas)[1] and len(set(p.VOCES.values())) == 2
    print("✓ graba dos voces en orden, de a tres, reintenta la que falla y avisa")

    assert "No encontré" in await p.podcast_crear(CTX, "volcanes", de_apuntes="true") and "¿De qué" in await p.podcast_crear(CTX, " ")
    (BASE / "geo.txt").write_text("Los volcanes expulsan magma.", encoding="utf-8")
    apuntes.indexar(BASE / "geo.txt")
    cola += [guion(9)]
    await p.podcast_crear(CTX, "volcanes", de_apuntes=True)
    await esperar()
    assert p.todos()[0]["fuentes"] == ["geo.txt, p. 1"] and "SOLO lo que dicen" in pedidos[-1][0]["content"] and "magma" in pedidos[-1][1]["content"]
    for malas, motivo in ((["nada", "nada"], "guion"), ([Exception("x")], "ninguna IA")):
        cola[:] = malas
        await p.podcast_crear(CTX, "Fallido")
        await esperar()
        assert p.todos()[0]["estado"] == "error" and motivo in avisos[-1], avisos[-1]
    cola[:] = [guion(9)]

    async def muda(*_a):
        return b""
    p.voz.sintetizar = muda
    await p.podcast_crear(CTX, "Sin internet")
    await esperar()
    assert "internet" in p.todos()[0]["error"] and not (p.CARPETA / f"{p.todos()[0]['id']}.mp3").exists()
    p._guardar({**d, "id": "abc123", "estado": "haciendo", "creado": 1})
    assert p.leer("abc123")["estado"] == "error", "si JARVIS se cerró a la mitad, no queda «grabando» para siempre"
    cola[:] = [guion(40, 60)]
    assert p._palabras(await p._escribir("x", 6, [])) <= 7 * p.PALABRAS_MIN
    print("✓ de los apuntes usa solo sus fragmentos, y si algo falla lo dice")
    return d["id"]


def pagina(ident):
    app = FastAPI()
    app.include_router(p.rutas)
    c = TestClient(app)
    assert c.get("/podcasts").status_code == 200 and "lineas" not in c.get("/api/podcasts").json()[0]
    assert len(c.get(f"/api/podcasts/{ident}").json()["lineas"]) == 9
    r = c.get(f"/api/podcasts/{ident}/audio", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and len(r.content) == 10 and r.headers["content-type"] == "audio/mpeg"
    assert c.get("/api/podcasts/..%2Fx/audio").status_code == 404 and c.get("/api/podcasts/fff").status_code == 404
    p._haciendo[ident] = None
    assert c.post(f"/api/podcasts/{ident}/borrar").status_code == 409
    p._haciendo.clear()
    assert "En pantalla: «Prueba»" in asyncio.run(p.podcasts_ver(CTX, "el de volcanes")) and "Hay" in asyncio.run(p.podcasts_ver(CTX))
    assert c.post(f"/api/podcasts/{ident}/borrar").json()["ok"] and not list(p.CARPETA.glob(f"{ident}*"))
    assert "podcast_crear" in h.relevantes("hazme un pódcast de historia")
    print("✓ la página lista, sirve el audio por partes y borra")


if __name__ == "__main__":
    assert config.DATOS not in p.CARPETA.parents
    original = p.voz.sintetizar
    try:
        duracion()
        guiones()
        pagina(asyncio.run(grabacion()))
    finally:
        p.voz.sintetizar, extras.JARVIS = original, None
    print("\nTodo bien ✓")
