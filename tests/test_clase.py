"""Grabar la clase: trozos, transcripción, apuntes, tareas y qué pasa si no hay internet. Sin micrófono ni IA real.
Ejecutar: python -m tests.test_clase
"""
import asyncio
import io
import json
import tempfile
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import calendario, extras
from jarvis.extras import apuntes, clase, tiempos

TMP = Path(tempfile.mkdtemp())
clase.CARPETA, tiempos.ARCHIVO, calendario.ARCHIVO, clase.TROZO = TMP / "clases", TMP / "t.json", TMP / "c.json", 4
for nombre in ("ARCHIVO", "RUTA", "BASE"):
    if hasattr(apuntes, nombre):
        setattr(apuntes, nombre, TMP / "apuntes.db")
APUNTES = {"titulo": "Leyes de Newton", "resumen": "Se vio la segunda ley.", "puntos": ["F = m·a", " "], "preguntas": ["¿Qué es la inercia?"],
           "tareas": [{"texto": "Ejercicios 1 al 5", "fecha": "2026-03-10"}, {"texto": "Leer", "fecha": "el viernes"}, "basura", {"texto": ""}]}
avisos, oidos = [], []
red = {"stt": True, "ia": True}


async def transcribir(audio, nombre, pista=""):
    if not red["stt"]:
        raise OSError("sin red")
    oidos.append((nombre, pista))
    return f"parte {nombre.rsplit('_', 1)[1][0]}"


async def completar(mensajes, *_):
    if not red["ia"]:
        raise OSError("sin red")
    completar.pidio = mensajes
    return "Claro:\n```json\n" + json.dumps(APUNTES) + "\n```"


async def avisar(texto, forzar=False):
    avisos.append(texto)


def tono(segundos, fuerza=3000):
    return (np.sin(np.arange(int(clase.HZ * segundos)) / 5) * fuerza).astype(np.int16)


class Flujo:
    def __init__(self, callback, **_):
        self.callback, self.abierto = callback, True

    def start(self):
        pass

    def stop(self):
        self.abierto = False

    close = stop

    def suena(self, x):
        for i in range(0, len(x), clase.HZ // 4):
            self.callback(x[i:i + clase.HZ // 4].tobytes(), 0, None, None)


async def main():
    extras.JARVIS = extras.Jarvis(None, completar, avisar, None, transcribir)
    import sounddevice

    flujos = []
    sounddevice.RawInputStream = lambda **k: flujos.append(Flujo(**k)) or flujos[-1]
    uso = SimpleNamespace(difundir=None)
    assert "No estoy grabando" in await clase.clase_grabar(uso, "terminar")
    assert "Grabando la clase de física" in await clase.clase_grabar(uso, "empezar", "física")
    assert "Ya estoy" in await clase.clase_grabar(uso, "empezar") and tiempos.lista()[0]["nombre"] == "● Grabando física"
    g = clase._grabador
    flujos[0].suena(np.concatenate([tono(3), tono(0.25, 5), tono(1.5)]))
    ruta = g.soltar()
    with wave.open(str(ruta)) as w:
        assert w.getnframes() / clase.HZ == 3, "corta en la pausa, no a mitad de palabra"
    assert g.soltar() is None, "lo que sobra espera a completar otro trozo"
    assert await clase._a_texto(g.ident, 0, ruta) and not ruta.exists(), "con el texto listo, el audio se borra"
    assert "Clase de física" in oidos[0][1]
    assert "dejé de grabar" in await clase.clase_grabar(uso, "terminar") and not flujos[0].abierto and not tiempos.lista()
    await asyncio.gather(*clase._tareas)
    c = clase.leer(g.ident)
    assert c["estado"] == "lista" and clase.transcripcion(c) == "parte 0 parte 1" and "parte 0 parte 1" in completar.pidio[1]["content"]
    assert c["apuntes"]["puntos"] == ["F = m·a"] and [(t["texto"], t["fecha"]) for t in c["apuntes"]["tareas"]] == [("Ejercicios 1 al 5", "2026-03-10"), ("Leer", "")]
    assert avisos == ["Tus apuntes de física están listos, con 2 tareas."] and not list(clase.CARPETA.glob("*_*"))
    assert "Ejercicios 1 al 5" in await clase.clases_ver(uso, "física") and "No tengo" in await clase.clases_ver(uso, "química")
    assert any("segunda ley" in t["texto"] for t in apuntes.buscar("segunda ley", "física")), "se le puede preguntar en «Mis apuntes»"
    print("✓ graba, transcribe por trozos, borra el audio y deja apuntes y tareas")

    red.update(stt=False)
    await clase.empezar_pc("química")
    flujos[1].suena(tono(2))
    ident = clase._grabador.ident
    await clase.terminar_pc()
    await asyncio.gather(*clase._tareas)
    assert clase.leer(ident)["estado"] == "pendiente" and list(clase.CARPETA.glob(f"{ident}_*.wav")), "sin internet, el audio no se pierde"
    red.update(stt=True, ia=False)
    await clase.terminar(ident)
    assert clase.leer(ident)["estado"] == "pendiente" and clase.transcripcion(clase.leer(ident))
    red.update(ia=True)
    await clase.terminar(ident)
    assert clase.leer(ident)["estado"] == "lista"
    await clase.empezar_pc()
    flujos[2].suena(tono(3, 20))
    mudo = clase._grabador.ident
    await clase.terminar_pc()
    await asyncio.gather(*clase._tareas)
    assert clase.leer(mudo)["estado"] == "vacia" and "no se oyó" in avisos[-1]
    print("✓ sin internet o sin IA lo guarda y lo reintenta; el silencio no se vuelve texto inventado")

    vigila = asyncio.create_task(clase.tarea(extras.JARVIS))
    await clase.empezar_pc("arte")
    tiempos.cambiar(tiempos.lista()[0], "cancelar")
    fin = time.time() + 5
    while clase._grabador and time.time() < fin:
        await asyncio.sleep(0.05)
    assert not clase._grabador and not flujos[3].abierto, "quitarla de la isla también deja de grabar"
    vigila.cancel()
    print("✓ quitarla de la isla apaga el micrófono")


def paginas():
    api = FastAPI()
    api.include_router(clase.rutas)
    with TestClient(api) as c:
        ident = c.post("/api/clases", json={"materia": "historia"}).json()["id"]
        buf = io.BytesIO(b"\x1aE\xdf\xa3 audio webm")
        assert c.post(f"/api/clases/{ident}/audio/0", files={"audio": ("t.webm", buf, "audio/webm")}).status_code == 200
        assert c.post(f"/api/clases/{ident}/audio/1", files={"audio": ("t.webm", b"", "audio/webm")}).status_code == 413
        assert c.post(f"/api/clases/{ident}/terminar", json={}).status_code == 200
        fin = time.time() + 5
        while c.get(f"/api/clases/{ident}").json()["estado"] != "lista":
            assert time.time() < fin, c.get(f"/api/clases/{ident}").json()
            time.sleep(0.05)
        assert c.post(f"/api/clases/{ident}/audio/2", files={"audio": ("t.webm", b"x", "audio/webm")}).status_code == 409, "terminada no recibe más audio"
        assert c.get(f"/api/clases/{ident}").json()["transcripcion"] == "parte 0"
        for _ in range(2):
            c.post(f"/api/clases/{ident}/agendar", json={"tarea": 0})
        assert len([i for i in json.loads(calendario.ARCHIVO.read_text(encoding="utf-8")) if "Ejercicios" in str(i)]) == 1, "no se anota dos veces"
        assert c.post(f"/api/clases/{ident}/agendar", json={"tarea": 40}).status_code == 404
        assert c.get("/api/clases/..%2f..%2fsecreto").status_code == 404 and c.post("/api/clases/nada/borrar").status_code == 404
        assert c.get("/clases").status_code == 200
        c.post(f"/api/clases/{ident}/borrar", json={})
        assert not list(clase.CARPETA.glob(f"{ident}*"))
    print("✓ desde el celular: sube los trozos, agenda una sola vez y se puede borrar")


if __name__ == "__main__":
    asyncio.run(main())
    paginas()
