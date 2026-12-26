"""Ventana de lanzamiento y revisión de registros, sin internet. Ejecutar: python -m tests.test_vuelo"""
import asyncio
import math
import os
import re
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import herramientas
from jarvis.extras import vuelo as v

TMP = Path(tempfile.mkdtemp())
hora = dict(wind_speed_10m=8, wind_gusts_10m=15, wind_speed_80m=18, precipitation=0, precipitation_probability=5, cloud_cover_low=10, visibility=20000, weather_code=1)
assert v.juzgar(hora) == (0, []) and v.juzgar({**hora, "visibility": None})[0] == 0
for cambio, nivel, razon in (({"wind_speed_10m": 20}, 1, "viento 20"), ({"wind_gusts_10m": 40}, 2, "ráfagas 40"), ({"weather_code": 95}, 2, "tormenta"), ({"visibility": 900}, 2, "0.9 km"),
                             ({"precipitation": 2}, 2, "lluvia 2"), ({"wind_gusts_10m": None}, 2, "no hay dato")):
    n, r = v.juzgar({**hora, **cambio})
    assert n == nivel and razon in " ".join(r), (cambio, n, r)
assert v.deriva(hora, 200, 5) == 200  # 18 km/h = 5 m/s durante 40 s
tiempos = [f"2026-03-{d:02}T{h:02}:00" for d in (10, 11, 12) for h in range(24)]
por_hora = [{**hora, "wind_gusts_10m": 40 if t[8:10] == "12" else 28 if 10 <= int(t[11:13]) < 15 else 15} for t in tiempos]
datos = {"current": {"time": "2026-03-10T15:30"}, "daily": {"time": ["2026-03-10", "2026-03-11", "2026-03-12"], "sunrise": [f"2026-03-{d}T06:05" for d in (10, 11, 12)], "sunset": [f"2026-03-{d}T18:10" for d in (10, 11, 12)]},
         "hourly": {"time": tiempos, **{k: [h[k] for h in por_hora] for k in hora}}}


class R:
    def json(self):
        return datos

    def raise_for_status(self):
        pass


async def geo(nombre):
    return {"ciudad": "Guatapé", "region": "Antioquia", "lat": 6, "lon": -75} if nombre == "Guatapé" else None


async def get(*_, **k):
    get.params = k["params"]
    return R()
herramientas.geocodificar, herramientas.http = geo, type("H", (), {"get": staticmethod(get)})
p = asyncio.run(v.pronostico("Guatapé"))
assert get.params["forecast_days"] == 4 and len(p["dias"]) == 3
assert [h["hora"] for h in p["dias"][0]["horas"]] == ["15:00", "16:00", "17:00"], "ni lo que ya pasó ni la hora en que oscurece"
assert p["dias"][1]["horas"][0]["hora"] == "07:00" and p["dias"][1]["mejores"] == "7:00 a 10:00 y 15:00 a 18:00" and p["dias"][2]["mejores"] == ""
dice = asyncio.run(v.ventana_lanzamiento(None, "Guatapé"))
assert "miércoles 11 de marzo: bien de 7:00 a 10:00 y 15:00 a 18:00" in dice and "jueves 12 de marzo: no se debería lanzar (ráfagas 40 km/h" in dice and "deriva hasta 200 m" in dice, dice
assert "No encontré" in asyncio.run(v.ventana_lanzamiento(None, "Narnia"))
print("✓ dice a qué horas, por qué no, y cuánto lo arrastra el viento")


def registro(quitar=(), pegado=False, mudo=False, perdidas=0, reinicio=False):
    filas = ["t_ms,p_hPa,temp_C,ax_A,ay_A,az_A,ax_B,ay_B,az_B,perdidas"]
    for k in range(4000):  # 40 s a 100 Hz: 2 s en rampa, sube a 150 m y baja
        t = k / 100
        if any(a <= t < b for a, b in quitar):
            continue
        h = 0 if t < 2 else max(0, 150 - 150 * ((t - 8) / 6) ** 2) if t < 8 else max(0, 150 - 6 * (t - 8))
        az = 9.8 + (80 if 2 <= t < 3 else 0) + .01 * math.sin(k)
        presion = f"{1013.25 * (1 - h / 44330) ** (1 / .190294957):.4f}" if k % 4 == 0 else ""
        b = ",," if mudo else f"0.1{k % 5},0.1{k % 3},{9.8 if pegado else az:.4f}"
        filas.append(f"{k * 10 if not reinicio or k < 500 else (k - 500) * 10},{presion},25,0.1{k % 7},0.1{k % 3},{az:.4f},{b},{perdidas if k > 2000 else 0}")
    return "\n".join(filas) + "\n"


r = v.revisar(registro())
todo = " ".join(r["resumen"])
assert not r["problemas"] and "100 por segundo" in todo and "9.2 g" in todo and "150 m a los 7.9 s" in todo and "No le encontré" in todo and len(r["serie"]["t"]) == 500 and max(r["serie"]["a"]) > 9, r["resumen"]
for texto, trozo in ((registro(quitar=((5, 5.5), (20, 23))), "2 huecos sin datos, 3.5 s en total"), (registro(quitar=((7, 7.8),)), "el apogeo real pudo ser mayor"), (registro(perdidas=37), "descartó 37 muestras"),
                     (registro(mudo=True), "Sin ningún dato: ax_B, ay_B, az_B"), (registro(pegado=True), "pegado o desconectado): az_B"), (registro(reinicio=True), "volvió atrás 1 vez"),
                     (registro() + "roto,,\n12", "2 filas dañadas")):
    assert trozo in " ".join(v.revisar(texto)["problemas"]), (trozo, v.revisar(texto)["problemas"])
g = v.revisar("time;accel_x;accel_y;accel_z\n" + "\n".join(f"{k / 50};0;0;{1 + (k == 60) * 4 + k % 3 / 1000}" for k in range(300)))
assert "5.0 g a los 1.2 s" in " ".join(g["resumen"]) and not g["problemas"], g
for malo in ("", "a,b\n1,2\n", "t_ms,x\n1,2\n", "t_ms,x\n" + "5,1\n" * 50):
    try:
        v.revisar(malo)
        raise SystemExit(f"debía fallar: {malo[:20]!r}")
    except ValueError:
        pass


def subida(cab="t_ms", reloj=lambda k: k * 10, malas=(), quitar=(0, 0), repite=1):
    """30 s a 100 Hz: sube 120 m entre los 4 y los 24 s, con el apogeo a los 14 s. `malas`: filas con el barómetro en 300 hPa."""
    filas = [f"{cab},p_hPa"]
    for k in range(3000):
        h = max(0, 120 - 1.2 * (k // repite * repite / 100 - 14) ** 2)
        if not quitar[0] <= k / 100 < quitar[1]:
            filas.append(f"{reloj(k)},{300 if k in malas else 1013.25 * (1 - h / 44330) ** (1 / .190294957):.4f}")
    return "\n".join(filas) + "\n"


def informe(texto):
    r = v.revisar(texto)
    return " ".join(r["resumen"] + r["problemas"])


assert "120 m a los 14.0 s" in informe(subida()) and "No le encontré" in informe(subida())
for malas, repite in (((2800,), 1), ((2999,), 1), (range(2800, 2808), 8)):  # la placa repite la misma lectura en varias filas
    dice = informe(subida(malas=malas, repite=repite))
    assert "120 m a los" in dice and "1 lectura que no cuadra" in dice and "No le encontré" not in dice, dice
for malo in (0, 99999999):  # una fila con el tiempo dañado, hacia atrás o hacia adelante
    dice = informe(subida(reloj=lambda k: malo if k == 1400 else k * 10))
    assert "120 m a los 14.0 s" in dice and "1 fila con el tiempo dañado" in dice and "reinició" not in dice and "hueco" not in dice, dice
dice = informe(subida(reloj=lambda k: k * 10 if k < 1300 else (k - 1300) * 10))  # se reinicia en el aire: la base sigue siendo el suelo
assert "120 m a los 970 ms del tramo que revisé" in dice and "reinició cerca de la altura máxima" in dice, dice
dice = informe(subida(reloj=lambda k: k * 10 if k < 2500 else (k - 2500) * 10))
assert "120 m a los 14.0 s" in dice and "reinició cerca" not in dice, dice
dice = informe("t_ms,p_hPa\n" + "\n".join(f"{k * 10 if k < 500 else (k - 500) * 10},1013.2{k % 3}" for k in range(1500)))
assert "No subió" not in dice and "del resto no puedo decirlo" in dice, dice
dice = informe("t_ms,p_hPa\n" + "\n".join(f"{k * 10 if k < 100 else (k - 100) * 10},{'' if k < 100 else 1013.2}" for k in range(1500)))
assert "No sé desde qué presión" in dice and "10 m" not in dice, dice
dice = informe(subida("t_us", lambda k: (4284967296 + k * 10000) % 2 ** 32))  # micros() da la vuelta a los 10 s
assert "120 m a los 14.0 s" in dice and "No le encontré" in dice, dice
for cola in ("\0" * 200000, '"' + "\0" * 10):
    dice = informe(subida() + cola)
    assert "120 m a los 14.0 s" in dice and "1 fila dañada" in dice, dice
dice = informe(subida().replace("\n5000,", '\n"5000,'))
assert "3000 filas" in dice and "120 m a los 14.0 s" in dice, dice
for cab, reloj, bien in (("time", lambda k: k * 10, "la tomé como milisegundos"), ("t", lambda k: k / 100, "la tomé como segundos.")):
    dice = informe(subida(cab, reloj))
    assert "120 m a los 14.0 s" in dice and bien in dice and "No le encontré" in dice, dice
for reloj in (lambda k: k, lambda k: k * 1000, lambda k: k * 10 + .5 * (k % 2)):  # ¿segundos, ms o µs?
    assert "no es claro cuál es" in informe(subida("tiempo", reloj)) and "No le encontré" not in informe(subida("tiempo", reloj))
dice = informe(subida(quitar=(12.5, 16.2)))  # lo más alto que quedó es la primera muestra después del hueco, o la última de antes
assert "el apogeo real pudo ser mayor" in dice and "el apogeo real pudo ser mayor" in informe(subida(quitar=(11, 14.8))) and "pudo ser mayor" not in informe(subida(quitar=(20, 22))), dice


def barometro(deja):
    """subida() con más datos por fila; `deja(k, p, antes)` es lo que el barómetro alcanza a escribir."""
    filas, antes = ["t_ms,ax,p_hPa"], ""
    for k, x in enumerate(subida().splitlines()[1:]):
        antes = deja(k, x.split(",")[1], antes)
        filas.append(f"{k * 10},{k % 7},{antes}")
    return "\n".join(filas) + "\n"


# el barómetro se calla (casillas vacías) o repite la última lectura mientras las filas siguen llegando: el apogeo es a los 14 s
for deja in (lambda k, p, _: "" if 900 < k < 1900 else p, lambda k, p, a: a if 1000 < k < 1700 else p, lambda k, p, _: "" if k > 800 else p, lambda k, p, a: a if k > 800 else p):
    dice = informe(barometro(deja))
    assert re.search(r"se quedó mudo \d+\.\d s desde", dice) and "no quedó medido" in dice and "No le encontré" not in dice, dice
assert None in v.revisar(barometro(lambda k, p, _: "" if 900 < k < 1900 else p))["serie"]["alt"], "la gráfica no rellena"
dice = informe(barometro(lambda k, p, _: "1013.2"))
assert "siempre el mismo valor" in dice and "No subió" not in dice, dice
for deja in (lambda k, p, _: "" if k % 50 else p, lambda k, p, a: a if k % 50 else p, lambda k, p, _: f"{float(p):.1f}"):  # solo es más lento, o tiene menos decimales
    assert "quedó mudo" not in informe(barometro(deja)), informe(barometro(deja))
assert "quedó mudo" not in informe(subida(quitar=(12, 17))), "un hueco ya se cuenta como hueco"
dice = informe(barometro(lambda k, p, _: p if k < 40 else ""))
assert "Sin datos en casi todo el archivo: p_hPa" in dice and "ningún dato" not in dice, dice
print("✓ encuentra huecos, pérdidas, reinicios y sensores mudos o pegados, y no se inventa nada")

(TMP / "vuelo001.csv").write_text(registro(), encoding="utf-8")
(TMP / "Mi Prueba.csv").write_text(registro(), encoding="utf-8")
os.utime(TMP / "vuelo001.csv", (time.time() - 100,) * 2)
v.Path.home = staticmethod(lambda: TMP)
(TMP / "Desktop").mkdir()
for f in ("vuelo001.csv", "Mi Prueba.csv"):
    os.replace(TMP / f, TMP / "Desktop" / f)
v.config.ES_WINDOWS = False
assert v.buscar_registro().name == "vuelo001.csv" and v.buscar_registro("mi prueba").name == "Mi Prueba.csv" and v.buscar_registro("nada que ver") is None
assert "Altura máxima medida" in asyncio.run(v.vuelo_revisar(None)) and "No encontré" in asyncio.run(v.vuelo_revisar(None, "otro"))
grande, v.MAX_CSV = v.MAX_CSV, 60000
assert "solo revisé el primer" in asyncio.run(v.vuelo_revisar(None))
v.MAX_CSV = grande
app = FastAPI()
app.include_router(v.rutas)
with TestClient(app) as c:
    assert c.get("/vuelo").status_code == 200 and c.post("/api/vuelo/ventana", json={"lugar": "Guatapé"}).json()["dias"][1]["mejores"]
    assert c.post("/api/vuelo/ventana", json={"lugar": "Narnia"}).status_code == 400
    assert c.post("/api/vuelo/revisar", files={"archivo": ("v.csv", registro())}).json()["resumen"] and c.post("/api/vuelo/revisar", files={"archivo": ("v.csv", b"\x00\xff")}).status_code == 400
print("✓ encuentra el archivo y la página responde")
