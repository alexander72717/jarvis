"""Temporizadores, pomodoro y cronómetro que se ven en la isla y en el celular, y siguen contando aunque se reinicie el PC."""
import asyncio
import json
import logging
import math
import os
import time

from fastapi import APIRouter, Body
from fastapi.responses import FileResponse, JSONResponse

from .. import config
from ..herramientas import P, herramienta

log = logging.getLogger("jarvis.tiempos")
ARCHIVO = config.DATOS / "tiempos.json"
PAGINA = {"titulo": "Temporizadores", "ruta": "/tiempos", "icono": "⏱️", "que": "Cuentas atrás, pomodoro y cronómetro, a la vista en la isla.",
          "frases": ["ponme 10 minutos para la pasta", "empecemos un pomodoro de física", "¿cuánto le falta?", "inicia un cronómetro"]}
ESTUDIO, DESCANSO, LARGO, RONDAS = 25, 5, 15, 4
MAXIMO = 24 * 3600
rutas = APIRouter()
_lista: list | None = None


def lista() -> list:
    global _lista
    if _lista is None:
        try:
            _lista = json.loads(ARCHIVO.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _lista = []
    return _lista


def _guardar():
    try:
        ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
        tmp = ARCHIVO.with_suffix(".tmp")
        tmp.write_text(json.dumps(lista(), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ARCHIVO)
    except OSError:  # el tiempo ya corre y suena aunque no se pueda guardar; el próximo cambio pone el archivo al día
        log.exception("no pude guardar los temporizadores")


def queda(t: dict, ahora: float | None = None) -> float:
    """Segundos que faltan; en el cronómetro, los que lleva."""
    ahora = ahora or time.time()
    if t["tipo"] == "cronometro":
        return t["resto"] if t["pausado"] else ahora - t["inicio"]
    return t["resto"] if t["pausado"] else max(0.0, t["fin"] - ahora)


def decir(segundos: float) -> str:
    s = max(0, math.ceil(segundos))
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    partes = [f"{n} {nombre}{'s' if n != 1 else ''}" for n, nombre in ((h, "hora"), (m, "minuto"), (s, "segundo")) if n]
    return " y ".join(partes[:2]) or "0 segundos"


def crear(tipo: str = "cuenta", minutos: float | None = None, nombre: str = "", rondas: int = RONDAS) -> dict:
    ahora = time.time()
    if tipo not in ("cuenta", "pomodoro", "cronometro"):
        raise ValueError("tipo desconocido")
    dura = round(float(minutos or (ESTUDIO if tipo == "pomodoro" else 0)) * 60)
    if tipo != "cronometro" and not 1 <= dura <= MAXIMO:
        raise ValueError("¿De cuántos minutos? Puede ser de un segundo a 24 horas.")
    if len(lista()) >= 12:
        raise ValueError("Ya hay 12 en marcha: cancela alguno primero.")
    t = {"id": max((x["id"] for x in lista()), default=0) + 1, "tipo": tipo, "nombre": " ".join(str(nombre or "").split())[:60], "dura": dura,
         "inicio": ahora, "fin": ahora + dura, "pausado": False, "resto": 0.0}
    if tipo == "pomodoro":
        t |= {"fase": "estudio", "ronda": 1, "rondas": max(1, min(12, int(rondas or RONDAS))), "estudio": dura}
    lista().append(t)
    _guardar()
    return t


def cambiar(t: dict, accion: str, minutos: float = 1):
    ahora = time.time()
    if accion == "pausar" and not t["pausado"]:
        t["resto"], t["pausado"] = queda(t, ahora), True
    elif accion == "seguir" and t["pausado"]:
        t["pausado"] = False
        t["inicio"], t["fin"] = ahora - t["resto"], ahora + t["resto"]
    elif accion == "sumar" and t["tipo"] != "cronometro":
        extra = float(minutos or 1) * 60
        if t["pausado"]:
            t["resto"] = max(1.0, min(MAXIMO, t["resto"] + extra))
        else:
            t["fin"] = max(ahora + 1, min(ahora + MAXIMO, t["fin"] + extra))
        t["dura"] = max(t["dura"] + extra, queda(t, ahora))
    elif accion == "saltar" and t["tipo"] == "pomodoro":
        t["pausado"], t["fin"] = False, ahora
    elif accion == "cancelar":
        lista().remove(t)
    _guardar()


def vencer(ahora: float | None = None) -> list[str]:
    """Lo que terminó desde la última vez, ya listo para decirse. Un pomodoro pasa solo de estudio a descanso."""
    ahora, avisos = ahora or time.time(), []
    for t in list(lista()):
        if t["tipo"] == "cronometro" or t["pausado"] or t["fin"] > ahora:
            continue
        de = f" de {t['nombre']}" if t["nombre"] else ""
        viejo = ahora - t["fin"] > 600  # el PC estuvo apagado: se dice que ya pasó, y no se siguen encadenando rondas
        if t["tipo"] == "cuenta" or viejo:
            lista().remove(t)
            avisos.append(f"El tiempo{de} terminó hace {decir(ahora - t['fin'])}." if viejo else f"Terminó el tiempo{de}.")
        elif t["fase"] == "estudio":
            if t["ronda"] >= t["rondas"]:
                lista().remove(t)
                avisos.append(f"Terminaste las {t['rondas']} rondas{de}. Muy buen trabajo.")
                continue
            pausa = LARGO if t["ronda"] % 4 == 0 else DESCANSO
            t |= {"fase": "descanso", "dura": pausa * 60, "inicio": ahora, "fin": ahora + pausa * 60}
            avisos.append(f"Ronda {t['ronda']} de {t['rondas']} lista. Descansa {pausa} minutos.")
        else:
            t |= {"fase": "estudio", "ronda": t["ronda"] + 1, "dura": t["estudio"], "inicio": ahora, "fin": ahora + t["estudio"]}
            avisos.append(f"Se acabó el descanso: ronda {t['ronda']} de {t['rondas']}{de}.")
    if avisos:
        _guardar()
    return avisos


def _vivos() -> list:
    """El que más importa, primero: el que termina antes; si no hay ninguno contando, el cronómetro."""
    ahora = time.time()
    return sorted(lista(), key=lambda t: (t["pausado"], t["tipo"] == "cronometro", queda(t, ahora)))


def para_isla() -> dict | None:
    vivos = _vivos()
    if not vivos:
        return None
    t = vivos[0]
    return {k: t[k] for k in ("id", "tipo", "nombre", "dura", "inicio", "fin", "pausado", "resto")} | {
        "fase": t.get("fase"), "ronda": t.get("ronda"), "rondas": t.get("rondas"), "mas": len(vivos) - 1}


# a cuáles les hace algo cada acción: sin decir cuál, uno de esos va antes que el que más importa
SIRVE = {"seguir": lambda t: t["pausado"], "sumar": lambda t: t["tipo"] != "cronometro", "saltar": lambda t: t["tipo"] == "pomodoro"}


def _buscar(nombre: str | None, tipo: str | None = "", accion: str = "") -> dict | None:
    from ..herramientas import _sin_tildes

    n = _sin_tildes(str(nombre or "").strip())
    vivos = [t for t in _vivos() if tipo in ("", None, t["tipo"])]
    if accion in SIRVE:
        vivos.sort(key=SIRVE[accion], reverse=True)
    if not n:
        return vivos[0] if vivos else None
    return next((t for t in vivos if n in _sin_tildes(t["nombre"]) or _sin_tildes(t["nombre"]) in n and t["nombre"] or n == t["tipo"]), None)


def _cual(t: dict) -> str:
    return {"cuenta": "Temporizador", "pomodoro": "Pomodoro", "cronometro": "Cronómetro"}[t["tipo"]] + (f" «{t['nombre']}»" if t["nombre"] else "")


def _como(t: dict) -> str:
    fase = f", {t['fase']}, ronda {t['ronda']} de {t['rondas']}" if t["tipo"] == "pomodoro" else ""
    return f"{_cual(t)}{fase}: {'lleva' if t['tipo'] == 'cronometro' else 'faltan'} {decir(queda(t))}{' (en pausa)' if t['pausado'] else ''}."


@herramienta("temporizador", "Cuentas atrás, pomodoro y cronómetro: «pon 10 minutos para la pasta», «hagamos un pomodoro», «pausa el tiempo», "
             "«súmale 5 minutos», «¿cuánto falta?». Para recordar algo a una hora usa crear_recordatorio.",
             {"accion": P("string", "Qué hacer", enum=["iniciar", "pausar", "seguir", "sumar", "saltar", "cancelar", "ver"]),
              "tipo": P("string", "Cuál es; si ya está corriendo, solo si lo dijo", enum=["cuenta", "pomodoro", "cronometro"]), "minutos": P("number", "Cuánto dura, o cuánto sumar (0.5 = 30 segundos)"),
              "nombre": P("string", "Para qué es, corto"), "rondas": P("integer", "Rondas del pomodoro (4)")}, ["accion"],
             palabras=("temporizador", "pomodoro", "cronometro", "cronometra", "cuenta atras", "cuenta regresiva", " minuto", " segundos", "cuanto falta", "cuanto le falta",
                       "pausa el tiempo", "alarma"))
async def temporizador(ctx, accion, tipo="", minutos=None, nombre="", rondas=RONDAS):
    if accion == "iniciar":
        try:
            t = crear(tipo or "cuenta", minutos, nombre, rondas)
        except (ValueError, TypeError) as e:
            return str(e) if "¿" in str(e) or "12" in str(e) else "No entendí de cuánto tiempo."
        if t["tipo"] == "pomodoro":
            return f"Pomodoro en marcha: {t['rondas']} rondas de {decir(t['dura'])}, con descansos."
        return "Cronómetro en marcha." if t["tipo"] == "cronometro" else f"Listo: {decir(t['dura'])}{' para ' + t['nombre'] if t['nombre'] else ''}."
    if accion == "ver":
        return " ".join(_como(t) for t in lista()) or "No hay ningún tiempo corriendo."
    t = _buscar(nombre, tipo, accion)
    if not t:
        return "No hay ningún tiempo corriendo." if not lista() else "No encontré ese. Hay: " + " ".join(_como(x) for x in lista())
    try:
        cambiar(t, accion, minutos or 1)
    except (ValueError, TypeError):
        return "No entendí cuánto tiempo."
    return f"Cancelado: {_cual(t)}." if accion == "cancelar" else "Siguiente fase." if accion == "saltar" and t["tipo"] == "pomodoro" else _como(t)


@rutas.get("/tiempos")
async def pagina():
    return FileResponse(config.RAIZ / "web" / "tiempos.html")


@rutas.get("/api/tiempos")
async def ver():
    return {"ahora": time.time(), "tiempos": lista()}


@rutas.post("/api/tiempos")
async def nuevo(datos: dict = Body(...)):
    try:
        return crear(datos.get("tipo", "cuenta"), datos.get("minutos"), datos.get("nombre", ""), datos.get("rondas", RONDAS))
    except (ValueError, TypeError) as e:
        return JSONResponse({"error": str(e)}, 400)


@rutas.post("/api/tiempos/{cual}")
async def accion_tiempo(cual: int, datos: dict = Body(...)):
    t = next((x for x in lista() if x["id"] == cual), None)
    if not t or datos.get("accion") not in ("pausar", "seguir", "sumar", "saltar", "cancelar"):
        return JSONResponse({"error": "ese tiempo ya no está"}, 404)
    try:
        cambiar(t, datos["accion"], datos.get("minutos", 1))
    except (ValueError, TypeError):
        return JSONResponse({"error": "minutos inválidos"}, 400)
    return {"ok": True}


async def tarea(j):
    while True:
        for aviso in vencer():
            await j.avisar(aviso, forzar=True)
        await asyncio.sleep(0.5)
