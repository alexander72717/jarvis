"""Cohetería: a qué horas se puede lanzar según el tiempo, y si el registro de un vuelo (o de una prueba de mesa) quedó sano.

La revisión solo dice lo que está medido en el archivo: huecos, muestras perdidas, sensores mudos o pegados. No rellena nada.
"""
import asyncio
import io
import math
import os
import re
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import APIRouter, File, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .. import config, extras, herramientas
from ..herramientas import CODIGOS_CLIMA, DIAS, MESES, P, herramienta

MAX_CSV = 250 * 1024 * 1024
# (nombre, dato, «bien» hasta, «con cuidado» hasta, unidad). 32 km/h es el tope del código de seguridad de cohetes modelo (NAR).
LIMITES = (("viento", "wind_speed_10m", 15, 25, "km/h"), ("ráfagas", "wind_gusts_10m", 22, 32, "km/h"), ("probabilidad de lluvia", "precipitation_probability", 20, 45, "%"),
           ("lluvia", "precipitation", 0, .2, "mm"), ("nubes bajas", "cloud_cover_low", 50, 80, "%"))
VER = 5000  # metros de visibilidad mínima
NIVELES = ("bien", "con cuidado", "no")


# ---------- cuándo lanzar ----------
def juzgar(d: dict) -> tuple[int, list[str]]:
    """(0 bien, 1 con cuidado, 2 no; por qué) de una hora del pronóstico."""
    nivel, razones = 0, []
    for nombre, dato, bien, tope, u in LIMITES:
        x = d.get(dato)
        if x is None:
            continue
        suyo = 0 if x <= bien else 1 if x <= tope else 2
        nivel = max(nivel, suyo)
        if suyo:
            razones.append(f"{nombre} {x:g} {u}")
    if (d.get("weather_code") or 0) >= 95:
        nivel, razones = 2, ["tormenta eléctrica", *razones]
    if d.get("visibility") is not None and d["visibility"] < VER:
        nivel, razones = 2, [*razones, f"solo se ven {d['visibility'] / 1000:.1f} km"]
    if d.get("wind_speed_10m") is None or d.get("wind_gusts_10m") is None:
        nivel, razones = 2, ["no hay dato de viento"]
    return nivel, razones


def deriva(d: dict, altura: float, descenso: float) -> int:
    """Metros que el viento se lleva el cohete mientras baja con el paracaídas."""
    viento = max(d.get("wind_speed_80m") or 0, d.get("wind_speed_10m") or 0) / 3.6
    return round(viento * altura / descenso)


def ventanas(datos: dict, altura: float = 200, descenso: float = 5) -> list[dict]:
    """Por día, sus horas de luz que faltan: [{fecha, dia, horas: [{hora, nivel, razones, viento, rafagas, deriva, cielo}], mejores: «7:00 a 10:00»}]"""
    horas, sol = datos["hourly"], datos["daily"]
    ahora, dias = datos.get("current", {}).get("time", ""), []
    for i, fecha in enumerate(sol["time"]):
        suyas = []
        for k, t in enumerate(horas["time"]):
            # la hora entera tiene que ser de día: el cohete también hay que encontrarlo
            if t[:10] != fecha or t < sol["sunrise"][i] or t[:11] + "59" > sol["sunset"][i][:11] + "59" or t[:13] + ":59" > sol["sunset"][i] or t[:13] < ahora[:13]:
                continue
            d = {c: v[k] for c, v in horas.items() if c != "time"}
            nivel, razones = juzgar(d)
            suyas.append({"hora": t[11:16], "nivel": nivel, "razones": razones, "viento": d.get("wind_speed_10m"), "rafagas": d.get("wind_gusts_10m"),
                          "deriva": deriva(d, altura, descenso), "cielo": CODIGOS_CLIMA.get(d.get("weather_code"), "variable")})
        if suyas:
            f = datetime.fromisoformat(fecha)
            dias.append({"fecha": fecha, "dia": f"{DIAS[f.weekday()]} {f.day} de {MESES[f.month - 1]}", "horas": suyas, "mejores": _tramos(suyas)})
    return dias


def _tramos(horas: list[dict]) -> str:
    """El nivel más bajo que haya, en tramos seguidos: «7:00 a 10:00 y 16:00 a 17:00»."""
    mejor = min(h["nivel"] for h in horas)
    if mejor == 2:
        return ""
    tramos = []
    for h in horas:
        n = int(h["hora"][:2])
        if h["nivel"] == mejor:
            if tramos and tramos[-1][1] == n:
                tramos[-1][1] = n + 1
            else:
                tramos.append([n, n + 1])
    return " y ".join(f"{a}:00 a {b}:00" for a, b in tramos)


async def pronostico(lugar: str = "", dias: int = 3, altura: float = 200, descenso: float = 5) -> dict:
    u = await herramientas.geocodificar(lugar) if lugar else await herramientas.ubicacion()
    if not u or u.get("lat") is None:
        raise ValueError(f"No encontré «{lugar}»: prueba con el municipio." if lugar else "No sé dónde estás: dime el municipio.")
    r = await herramientas.http.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": u["lat"], "longitude": u["lon"], "timezone": "auto", "forecast_days": max(1, min(int(dias), 7)) + 1, "current": "temperature_2m", "daily": "sunrise,sunset",
        "hourly": "wind_speed_10m,wind_gusts_10m,wind_speed_80m,precipitation,precipitation_probability,cloud_cover_low,visibility,weather_code"})
    r.raise_for_status()
    return {"lugar": ", ".join(x for x in (u.get("ciudad"), u.get("region")) if x), "altura": altura, "dias": ventanas(r.json(), altura, descenso)[:max(1, min(int(dias), 7))]}  # el de más: de noche, a hoy ya no le quedan horas


def contar_ventana(p: dict) -> str:
    lineas = []
    for d in p["dias"]:
        nivel = min(h["nivel"] for h in d["horas"])
        if nivel == 2:
            peor = d["horas"][len(d["horas"]) // 2]
            lineas.append(f"{d['dia']}: no se debería lanzar ({'; '.join(peor['razones'][:2]) or 'mal tiempo'} a las {peor['hora']})")
            continue
        suyas = [h for h in d["horas"] if h["nivel"] == nivel]
        cuidado = sorted({r.rsplit(" ", 2)[0] for h in suyas for r in h["razones"]})
        lineas.append(f"{d['dia']}: {'bien' if not nivel else 'con cuidado por ' + ', '.join(cuidado)} de {d['mejores']}, viento hasta {max(h['viento'] for h in suyas):g} km/h, "
                      f"deriva hasta {max(h['deriva'] for h in suyas)} m bajando de {p['altura']:g} m")
    return f"Para lanzar en {p['lugar']}. " + ". ".join(lineas or ["Hoy ya no quedan horas de luz"]) + ". Es un pronóstico: mide el viento en el sitio y sigue las normas del lugar."


# ---------- revisar un registro ----------
TIEMPOS = {"t_ms": .001, "ms": .001, "millis": .001, "tiempo_ms": .001, "time_ms": .001, "timestamp_ms": .001, "t_us": 1e-6, "us": 1e-6, "micros": 1e-6, "time_us": 1e-6,
           "t": 1, "s": 1, "t_s": 1, "time": 1, "tiempo": 1, "time_s": 1, "tiempo_s": 1, "seconds": 1, "segundos": 1}
SIN_UNIDAD = {"t", "time", "tiempo"}
EJE = re.compile(r"^(?:(?P<antes>\w+?)_)?(?:a|acc|accel|acel)_?(?P<eje>[xyz])(?:_(?P<despues>\w+))?$", re.I)


def _dt(s: float) -> str:
    return f"{s * 1000:.0f} ms" if s < 1 else f"{s:.1f} s" if s < 120 else f"{s / 60:.1f} min"


def revisar(texto: str) -> dict:
    """{resumen: [frases], problemas: [frases], serie: {t, a, alt}, columnas}. ValueError si no es un registro con tiempo."""
    lineas = io.StringIO(texto)
    primera = next((x for x in lineas if x.strip() and not x.startswith("#")), "")
    sep = max(",;\t", key=primera.count)
    cab = [c.strip().strip('"').lstrip("\ufeff") for c in primera.strip().split(sep)]
    it = next((i for i, c in enumerate(cab) if re.sub(r"[\s\[\]()]+", "_", c.lower()).strip("_") in TIEMPOS), None)
    if it is None or len(cab) < 2:
        raise ValueError("ese archivo no tiene una columna de tiempo que reconozca (t_ms, time, tiempo…)")
    reloj = re.sub(r"[\s\[\]()]+", "_", cab[it].lower()).strip("_")
    factor = TIEMPOS[reloj]
    bloques, filas, rotas = [], [], 0
    for linea in lineas:  # sin csv: en un registro cortado, una comilla suelta se traga las filas que siguen
        if not linea.strip():
            continue
        f = linea.replace('"', "").rstrip("\r\n").split(sep)
        try:
            t = float(f[it])
            if len(f) != len(cab) or not math.isfinite(t):
                raise ValueError
            filas.append([float(x) if x.strip() else math.nan for x in f])
        except (ValueError, IndexError):
            rotas += 1
        if len(filas) >= 20000:  # por bloques: una hora a 400 Hz en listas de Python no cabe en memoria
            bloques.append(np.array(filas))
            filas = []
    m = np.concatenate([*bloques, np.array(filas)] if filas else bloques or [np.empty((0, len(cab)))])
    if len(m) < 10:
        raise ValueError("ese archivo casi no tiene filas que se puedan leer")
    # una fila cuyo reloj salta y a la siguiente vuelve está dañada: ni es un hueco ni la placa se reinició
    antes, t, luego = np.r_[-np.inf, m[:-1, it]], m[:, it], np.r_[m[1:, it], np.inf]
    sueltas = (antes <= luego) & ((t < antes) | (t > luego))
    m = m[~sueltas]
    t = m[:, it]
    if factor == 1e-6:  # micros() vuelve a cero cada 71,6 minutos
        t = t + 2.0 ** 32 * np.r_[0, np.cumsum(np.diff(t) < -.98 * 2 ** 32)]
    supuesta = dudosa = ""
    if reloj in SIN_UNIDAD:
        avances = np.diff(t)[np.diff(t) > 0]
        salto, enteros = float(np.median(avances)) if len(avances) else 0, bool((t == np.round(t)).all())
        if enteros and 2 <= salto < 1000:
            factor, supuesta = .001, f"La columna «{cab[it]}» no dice su unidad: la tomé como milisegundos."
        elif not enteros and salto < 1:
            supuesta = f"La columna «{cab[it]}» no dice su unidad: la tomé como segundos."
        else:
            dudosa = f"La columna «{cab[it]}» no dice su unidad y no es claro cuál es: la tomé como segundos. Si no lo son, los tiempos de este informe están mal."
    t = t * factor
    saltos = np.diff(t)
    reinicios = int((saltos < 0).sum())
    entero, a, b, primero = m, 0, len(t), t
    if reinicios:  # el reloj volvió a cero: la placa se reinició. Se revisa el tramo más largo
        cortes = [0, *(np.flatnonzero(saltos < 0) + 1), len(t)]
        a, b = max(zip(cortes, cortes[1:]), key=lambda c: c[1] - c[0])
        m, t, primero = m[a:b], t[a:b], t[:cortes[1]]
        saltos = np.diff(t)
    if len(t) < 10 or t[-1] <= t[0]:
        raise ValueError("el tiempo no avanza en ese archivo")
    paso, dura = float(np.median(saltos[saltos > 0])), float(t[-1] - t[0])
    # con el reloj en milisegundos, una muestra cada 2,5 ms se ve como 2 o 3: el ritmo real sale del promedio de los saltos normales
    normales = saltos[(saltos > 0) & (saltos <= paso * 3)]
    paso = float(normales.mean())
    huecos = np.flatnonzero(saltos > max(paso * 4, .02))
    en_huecos = float(saltos[huecos].sum()) if len(huecos) else 0.0
    problemas = [dudosa] if dudosa else []
    if reinicios:
        problemas.append(f"El reloj volvió atrás {reinicios} {'vez' if reinicios == 1 else 'veces'}: la placa se reinició. Revisé el tramo más largo.")
    if len(huecos):
        peor = huecos[np.argmax(saltos[huecos])]
        problemas.append(f"Hay {len(huecos)} hueco{'s' if len(huecos) > 1 else ''} sin datos, {_dt(en_huecos)} en total ({en_huecos / dura:.1%}). El más largo, de {_dt(float(saltos[peor]))}, a los {_dt(float(t[peor] - t[0]))}.")
    if rotas:
        problemas.append(f"{rotas} fila{'s' if rotas > 1 else ''} dañada{'s' if rotas > 1 else ''} que no se {'pueden' if rotas > 1 else 'puede'} leer.")
    if n := int(sueltas.sum()):
        problemas.append(f"{n} fila{'s' if n > 1 else ''} con el tiempo dañado: no la{'s' if n > 1 else ''} conté.")
    nombres = [c.lower() for c in cab]
    if "perdidas" in nombres:
        p = m[:, nombres.index("perdidas")]
        p = p[np.isfinite(p)]
        if len(p) and p[-1] > p[0]:
            problemas.append(f"La placa descartó {p[-1] - p[0]:.0f} muestras porque la tarjeta no daba abasto.")
    vacias, pegadas = [], []
    for i, c in enumerate(cab):
        if i == it or nombres[i] == "perdidas":
            continue
        x = m[:, i]
        buenos = x[np.isfinite(x)]
        if len(buenos) < len(x) * .02:
            vacias.append(c)
        elif len(buenos) > 200 and re.search(r"a_?[xyz]|g_?[xyz]|p_?hpa|pres|alt", c, re.I):
            igual = np.diff(buenos) == 0
            if igual.mean() > .98 and not re.search(r"p_?hpa|pres|alt", c, re.I):
                pegadas.append(c)
            elif len(buenos) < len(x) * .95 and not re.search(r"p_?hpa|pres|alt|temp", c, re.I):  # el barómetro va más lento que el resto
                problemas.append(f"«{c}» falta en el {1 - len(buenos) / len(x):.0%} de las filas.")
    if vacias:
        nada = not np.isfinite(m[:, [cab.index(c) for c in vacias]]).any()
        problemas.append(f"{'Sin ningún dato' if nada else 'Sin datos en casi todo el archivo'}: {', '.join(vacias)}.")
    if pegadas:
        problemas.append(f"Siempre el mismo valor (sensor pegado o desconectado): {', '.join(pegadas)}.")
    # aceleración total de cada sensor
    grupos: dict[str, dict] = {}
    for i, c in enumerate(cab):
        if (e := EJE.match(c)) and c not in vacias:
            grupos.setdefault(e["antes"] or e["despues"] or "", {})[e["eje"].lower()] = i
    totales = {s: np.sqrt(sum(m[:, i] ** 2 for i in ejes.values())) for s, ejes in grupos.items() if len(ejes) == 3}
    resumen = [f"{len(t)} filas en {_dt(dura)}, {1 / paso:.0f} por segundo.", *([supuesta] if supuesta else [])]
    serie = {}
    if totales:
        quieto = {s: float(np.nanmedian(a)) for s, a in totales.items()}
        g = 9.80665 if np.median(list(quieto.values())) > 4 else 1.0  # m/s² o g
        junto = np.array(list(totales.values())) / g
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # filas donde ningún sensor contestó
            media = np.nanmedian(junto, axis=0)
        pico = int(np.nanargmax(media))
        resumen.append(f"Aceleración máxima medida: {media[pico]:.1f} g a los {_dt(float(t[pico] - t[0]))}" + (f" (mediana de {len(totales)} sensores)." if len(totales) > 1 else "."))
        for s, q in quieto.items():
            if not .85 < q / g < 1.15:
                problemas.append(f"El acelerómetro {s or 'único'} marca {q / g:.2f} g la mayor parte del tiempo y en reposo debería ser 1: revisa su escala o si pasó el rato en movimiento.")
        serie["a"] = media
    ip = next((i for i, c in enumerate(nombres) if re.search(r"p_?h?pa|pres", c) and cab[i] not in vacias), None)
    if ip is not None:
        p, p0 = m[:, ip], entero[:len(primero), ip]
        hay, hay0 = np.isfinite(p) & (p > 0), np.isfinite(p0) & (p0 > 0)
        if hay.sum() > 5 and hay0.sum() < 3:
            problemas.append("No sé desde qué presión contar la altura: el barómetro no dio datos antes del reinicio.")
        elif hay.sum() > 5:
            pb, tb, t0 = p[hay], t[hay], primero[hay0]
            # la base es el comienzo del archivo, no el del tramo: tras un reinicio el tramo puede empezar en el aire
            base = float(np.median(p0[hay0][:max(3, int((t0 <= t0[0] + 1).sum()))]))
            alt = 44330 * (1 - (pb / base) ** .190294957)
            # mediana de 5 lecturas: un pico suelto del barómetro no es altura. La misma lectura se repite en varias filas, así que cuenta una vez
            nueva = np.r_[True, np.diff(pb) != 0]
            lecturas = alt[nueva]
            limpias = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(lecturas, 2, "reflect"), 5), axis=1)
            if malas := int((abs(lecturas - limpias) > 30).sum()):
                problemas.append(f"El barómetro dio {malas} lectura{'s' if malas > 1 else ''} que no cuadra{'n' if malas > 1 else ''} con las vecinas: no la{'s' if malas > 1 else ''} conté para la altura.")
            cruda, alt = alt, limpias[np.cumsum(nueva) - 1]
            # el barómetro se quedó mudo aunque las filas siguieran llegando; lo que dura un hueco no cuenta, que ya se dijo
            corre = t - np.r_[0, np.cumsum(np.where(saltos > max(paso * 4, .02), saltos, 0))]
            cb, bordes = corre[hay], np.r_[t[0], tb, t[-1]]
            pausas = np.diff(np.r_[corre[0], cb, corre[-1]])
            larga = pausas > max(1, 5 * float(np.median(np.diff(cb))))
            mudos = [(bordes[k], bordes[k + 1], pausas[k]) for k in np.flatnonzero(larga)]
            # o repitiendo la última lectura: en el aire no se queda quieto 2 s, y del suelo no salta 30 m de una lectura a otra
            ini = np.flatnonzero(nueva | larga[:-1])
            fin = np.r_[ini[1:] - 1, len(pb) - 1]
            rara = (cruda[ini] >= 10) | np.r_[abs(np.diff(cruda[ini])) > 30, False]
            mudos += [(tb[ini[k]], tb[fin[k]], cb[fin[k]] - cb[ini[k]]) for k in np.flatnonzero((cb[fin] - cb[ini] > 2) & rara)]
            if mudos:
                desde, _, largo = max(mudos, key=lambda x: x[2])
                problemas.append(f"El barómetro se quedó mudo {f'{len(mudos)} veces, la más larga de ' if len(mudos) > 1 else ''}{_dt(float(largo))} desde los {_dt(float(desde - t[0]))}, aunque las filas seguían llegando. "
                                 "Si subió más en ese rato, no quedó medido.")
            elif len(lecturas) == 1 and len(pb) > 200:
                problemas.append("El barómetro dio siempre el mismo valor: puede estar pegado.")
            i = int(alt.argmax())
            resumen.append(f"Altura máxima medida por el barómetro: {alt[i]:.0f} m a los {_dt(float(tb[i] - t[0]))}{' del tramo que revisé' if reinicios else ''}, contando desde el primer segundo del archivo." if alt[i] >= 10
                           else "El barómetro no pasó de 10 m en el tramo que revisé; del resto no puedo decirlo." if reinicios
                           else "El barómetro no pasó de 10 m en lo que alcanzó a medir." if mudos or len(lecturas) == 1 else "No subió: el barómetro no pasó de 10 m.")
            if alt[i] >= 10 and ((t[huecos] - 2 < tb[i]) & (tb[i] < t[huecos + 1] + 2)).any():
                problemas.append("Hay un hueco pegado a la altura máxima: el apogeo real pudo ser mayor.")
            elif alt[i] >= 10 and (a and tb[i] < t[0] + 2 or b < len(entero) and tb[i] > t[-1] - 2):
                problemas.append("La placa se reinició cerca de la altura máxima: el apogeo real pudo ser mayor.")
            serie["alt"] = np.interp(t, tb, alt)
            for desde, hasta, _ in mudos:
                serie["alt"][(t > desde) & (t < hasta)] = math.nan  # en la gráfica tampoco se rellena
    if not problemas:
        resumen.append("No le encontré huecos, pérdidas ni sensores mudos.")
    # para la gráfica: 500 cubetas con su máximo, así no desaparece un pico corto
    orillas = np.linspace(0, len(t), min(500, len(t)) + 1).astype(int)
    cubetas = [(a, b) for a, b in zip(orillas, orillas[1:]) if b > a]
    dibujo = {"t": [round(float(t[a] - t[0]), 2) for a, _ in cubetas]}
    for k, x in serie.items():
        dibujo[k] = [None if not np.isfinite(x[a:b]).any() else round(float(np.nanmax(x[a:b])), 2) for a, b in cubetas]
    return {"resumen": resumen, "problemas": problemas, "serie": dibujo, "huecos": [round(float(t[h] - t[0]), 2) for h in huecos[:200]]}


NOMBRE = re.compile(r"(vuelo|flight|telemetr|datalog|^log)\w*.*\.csv$", re.I)
SALTAR = {"node_modules", ".venv", "venv", ".git", "appdata", "site-packages", "__pycache__", ".pio", "$recycle.bin", "system volume information"}


def buscar_registro(cual: str = "") -> Path | None:
    """El CSV que dijo (ruta o nombre) o, sin decir, el registro más reciente. Mira también las tarjetas y memorias conectadas."""
    cual = str(cual or "").strip().strip('"')
    if cual and (p := Path(cual)).is_file() and p.suffix.lower() in (".csv", ".txt"):
        return p
    raices = [Path.home() / c for c in ("Desktop", "Downloads", "Documents")]
    if config.ES_WINDOWS:
        import ctypes

        letras = ctypes.windll.kernel32.GetLogicalDrives()
        raices = [Path(f"{chr(65 + i)}:/") for i in range(26) if letras >> i & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{chr(65 + i)}:\\") == 2] + raices  # 2: extraíble
    clave, mejores, fin = herramientas._sin_tildes(Path(cual).stem).replace(" ", ""), [], time.monotonic() + 8
    for raiz in raices:
        for carpeta, sub, archivos in os.walk(raiz):
            sub[:] = [s for s in sub if s.lower() not in SALTAR]
            for a in archivos:
                if a.lower().endswith(".csv") and (clave in herramientas._sin_tildes(a).replace(" ", "") if clave else NOMBRE.search(a)):
                    p = Path(carpeta, a)
                    try:
                        mejores.append((p.stat().st_mtime, p))
                    except OSError:
                        pass
            if time.monotonic() > fin:
                break
    return max(mejores, default=(0, None))[1]


def _leer(ruta: Path) -> tuple[str, str]:
    """(texto, aviso si es tan grande que solo se leyó el comienzo)."""
    entero = ruta.stat().st_size
    with open(ruta, "rb") as f:
        texto = f.read(MAX_CSV).decode("utf-8", "replace")
    if entero <= MAX_CSV:
        return texto, ""
    return texto[:texto.rfind("\n") + 1], f"Ojo: es muy grande y solo revisé el primer {MAX_CSV / entero:.0%}."


# ---------- herramientas ----------
@herramienta("ventana_lanzamiento", "A qué horas se puede lanzar un cohete (o volar un dron) según viento, ráfagas, lluvia y nubes, y cuánto lo arrastra el viento al bajar.",
             {"lugar": P("string", "Municipio (vacío = donde está)"), "dias": P("integer", "Cuántos días mirar contando hoy, 1 a 7: para mañana, 2"), "altura": P("number", "Altura en metros, solo si la dijo"),
              "descenso": P("number", "Velocidad con paracaídas en m/s, solo si la dijo")}, ajeno=True,
             palabras=("lanzamiento", "lanzar", "cohete", "volar el dron", "ventana de"))
async def ventana_lanzamiento(ctx, lugar="", dias=3, altura=200, descenso=5):
    try:
        altura, descenso = min(max(float(altura or 200), 1), 30000), min(max(float(descenso or 5), .5), 50)
        p = await pronostico(str(lugar or "").strip(), int(dias or 3), altura, descenso)
    except (ValueError, TypeError) as e:
        return str(e)
    except Exception:  # noqa: BLE001 - sin internet o el servicio caído
        return "No pude traer el pronóstico: inténtalo en un rato."
    return contar_ventana(p)


@herramienta("vuelo_revisar", "Revisa el registro CSV de un vuelo o de una prueba de mesa del cohete: huecos, muestras perdidas, sensores mudos o pegados y máximos medidos.",
             {"archivo": P("string", "Ruta o nombre (vacío = el más reciente, también en la microSD)")}, solo_pc=True, ajeno=True, timeout=60,
             palabras=("vuelo", "cohete", "registro", "telemetria", "microsd", "csv", "caja negra"))
async def vuelo_revisar(ctx, archivo=""):
    def hacer():
        ruta = buscar_registro(archivo)
        if not ruta:
            return f"No encontré {f'«{archivo}»' if archivo else 'ningún registro de vuelo'}. Dime la ruta, o ábrelo desde la página Cohete."
        texto, aviso = _leer(ruta)
        r = revisar(texto)
        if aviso:
            r["resumen"].insert(0, aviso)
        cuando = datetime.fromtimestamp(ruta.stat().st_mtime)
        return f"{ruta.name}, del {cuando.day} de {MESES[cuando.month - 1]} ({ruta.parent.name}). " + " ".join(r["resumen"] + (["Problemas:"] + r["problemas"] if r["problemas"] else []))
    try:
        return await asyncio.to_thread(hacer)
    except (OSError, ValueError) as e:
        return f"No pude revisarlo: {e}."


# ---------- página ----------
PAGINA = {"titulo": "Cohete", "ruta": "/vuelo", "icono": "🚀", "que": "A qué horas se puede lanzar y si el registro del vuelo quedó sano.",
          "frases": ["¿A qué hora puedo lanzar mañana en Guatapé?", "Revisa el último vuelo", "¿La prueba de mesa perdió datos?"]}
rutas = APIRouter()


@rutas.get("/vuelo")
async def pagina():
    return FileResponse(config.WEB / "vuelo.html", headers={"Cache-Control": "no-cache"})


@rutas.post("/api/vuelo/ventana")
async def api_ventana(datos: dict):
    try:
        altura, descenso = min(max(float(datos.get("altura") or 200), 1), 30000), min(max(float(datos.get("descenso") or 5), .5), 50)
        return await pronostico(str(datos.get("lugar") or "").strip()[:80], 5, altura, descenso)
    except (ValueError, TypeError) as e:
        return JSONResponse({"error": str(e)}, 400)
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "No pude traer el pronóstico: inténtalo en un rato."}, 503)


@rutas.post("/api/vuelo/revisar")
async def api_revisar(archivo: UploadFile = File(...)):
    datos = await archivo.read(MAX_CSV + 1)
    if len(datos) > MAX_CSV:
        return JSONResponse({"error": "Ese archivo es demasiado grande."}, 413)
    try:
        return await asyncio.to_thread(lambda: revisar(datos.decode("utf-8", "replace")))
    except ValueError as e:
        return JSONResponse({"error": f"No pude revisarlo: {e}."}, 400)
