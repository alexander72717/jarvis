"""«Hazme un podcast de…»: una conversación de 3 a 6 minutos entre dos voces, sobre un tema o sobre lo que dicen los apuntes.

Cada uno queda en data/podcasts/ como un .mp3 y un .json con su guion y lo que dura cada línea (así la página resalta la que suena).
"""
import asyncio
import json
import logging
import os
import re
import time
import uuid

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from .. import config, extras, voz
from ..herramientas import P, herramienta
from ..memoria import normal

log = logging.getLogger("jarvis.podcast")
CARPETA = config.DATOS / "podcasts"
VOCES = {"explica": "es-CO-SalomeNeural", "pregunta": "es-CO-GonzaloNeural"}
PALABRAS_MIN = 150  # las que caben en un minuto con estas voces
rutas = APIRouter()
PAGINA = {"titulo": "Podcasts", "ruta": "/podcasts", "icono": "🎧", "que": "Un tema o tus apuntes contados por dos voces, para oír donde sea.",
          "frases": ["Hazme un podcast de los agujeros negros", "Hazme un podcast de mis apuntes de historia"]}
_haciendo: dict[str, asyncio.Task] = {}


# ---------- guardar y leer ----------
def _ruta(ident: str, tipo: str):
    return CARPETA / f"{re.sub(r'[^a-f0-9]', '', ident)}.{tipo}"


def _guardar(p: dict):
    CARPETA.mkdir(parents=True, exist_ok=True)
    temporal = _ruta(p["id"], "tmp")
    temporal.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporal, _ruta(p["id"], "json"))


def leer(ident: str) -> dict | None:
    try:
        p = json.loads(_ruta(ident, "json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if p["estado"] == "haciendo" and ident not in _haciendo:  # JARVIS se cerró a la mitad
        p.update(estado="error", error="Se interrumpió. Pídelo otra vez.")
    return p


def todos() -> list[dict]:
    hallados = [leer(f.stem) for f in CARPETA.glob("*.json")] if CARPETA.is_dir() else []
    return sorted((p for p in hallados if p), key=lambda p: -p["creado"])


# ---------- duración de un MP3 ----------
TASAS = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), 2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
HERCIOS = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def duracion_mp3(datos: bytes) -> float:
    """Segundos, sumando los cuadros (MPEG capa III). Los que no son cuadros se saltan."""
    i, segundos = 0, 0.0
    if datos[:3] == b"ID3" and len(datos) > 10:
        i = 10 + sum((b & 127) << s for b, s in zip(datos[6:10], (21, 14, 7, 0)))
    while i + 4 <= len(datos):
        a, b, c = datos[i], datos[i + 1], datos[i + 2]
        version, tasa, hz = (b >> 3) & 3, c >> 4, (c >> 2) & 3
        if a != 255 or b >> 5 != 7 or version == 1 or (b >> 1) & 3 != 1 or not 0 < tasa < 15 or hz == 3:
            i += 1
            continue
        muestras, hercios = (1152 if version == 3 else 576), HERCIOS[version][hz]
        i += muestras // 8 * TASAS[1 if version == 3 else 2][tasa] * 1000 // hercios + ((c >> 1) & 1)
        segundos += muestras / hercios
    return segundos


# ---------- guion ----------
def _guion(crudo: str) -> dict | None:
    """{titulo, lineas: [{quien, texto}]} validado, o None si no sirve."""
    m = re.search(r"\{.*\}", crudo or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("lineas"), list):
        return None
    lineas = []
    for x in d["lineas"][:80]:
        if not isinstance(x, dict) or not isinstance(x.get("texto"), str):
            continue
        quien, texto = normal(str(x.get("quien"))).strip(), voz.limpiar(x["texto"])
        if quien in VOCES and texto:
            # partida en frases si es muy larga: la voz falla con textos largos y se resalta mejor
            for trozo in re.findall(r".{1,380}[.!?…](?=\s|$)|.{1,380}(?:\s|$)|.{1,380}", texto):
                if trozo.strip():
                    lineas.append({"quien": quien, "texto": trozo.strip()})
    if len(lineas) < 6 or len({x["quien"] for x in lineas}) < 2:
        return None
    return {"titulo": " ".join(str(d.get("titulo") or "").split())[:80], "lineas": lineas}


def _palabras(g: dict) -> int:
    return sum(len(x["texto"].split()) for x in g["lineas"])


async def _escribir(tema: str, minutos: int, trozos: list[dict]) -> dict:
    from .apuntes import SOLO_DATOS, contexto

    meta = minutos * PALABRAS_MIN
    reglas = (
        "Escribes el guion de un podcast en español para un estudiante: dos amigos conversan con naturalidad. «explica» sabe del tema y lo cuenta claro, con ejemplos y "
        "comparaciones; «pregunta» tiene curiosidad, duda y resume con sus palabras. Empieza directo con algo que enganche y cierra con lo más importante. Turnos de 1 a 4 "
        "frases, para oírse: sin listas, símbolos, fórmulas escritas ni acotaciones, y sin nombres propios para ellos. "
        f"Unas {meta} palabras en total. " + ("Usa SOLO lo que dicen los fragmentos de sus apuntes; si algo no está, no lo cuentes. " if trozos else "Solo datos de los que estés seguro. ")
        + SOLO_DATOS + ' Devuelve SOLO este JSON: {"titulo": "corto", "lineas": [{"quien": "explica" o "pregunta", "texto": "…"}]}')
    mensajes = [{"role": "system", "content": reglas}, {"role": "user", "content": f"Tema: {tema}" + (f"\n{contexto(trozos)}" if trozos else "")}]
    mejor = None
    for _ in range(2):  # si sale mal o cortísimo, se pide una vez más
        g = _guion(await extras.JARVIS.completar(mensajes, "inteligente"))
        if g and (not mejor or _palabras(g) > _palabras(mejor)):
            mejor = g
        if mejor and _palabras(mejor) >= meta * 0.6:
            break
        mensajes = [mensajes[0], {"role": "user", "content": mensajes[1]["content"] + f"\n\nRecuerda: el JSON completo y de unas {meta} palabras."}]
    if not mejor:
        raise ValueError("la IA no me dio un guion que sirva")
    while _palabras(mejor) > 7 * PALABRAS_MIN and len(mejor["lineas"]) > 8:
        del mejor["lineas"][-3]  # se pasó de largo: se recorta antes de la despedida
    return mejor


# ---------- grabar ----------
async def _grabar(lineas: list[dict]) -> bytes:
    turno = asyncio.Semaphore(3)

    async def una(x):
        async with turno:
            return await voz.sintetizar(x["texto"], VOCES[x["quien"]])

    audios = list(await asyncio.gather(*map(una, lineas)))
    for i, x in enumerate(lineas):
        audios[i] = audios[i] or await una(x)  # una frase suelta a veces falla: se intenta otra vez al final
        if not audios[i]:
            raise ValueError("no pude grabar las voces (¿hay internet?)")
        x["segundos"] = round(duracion_mp3(audios[i]), 3)
    return b"".join(audios)


async def _hacer(p: dict, minutos: int, trozos: list[dict]):
    try:
        g = await _escribir(p["tema"], minutos, trozos)
        p.update(titulo=g["titulo"] or p["titulo"], lineas=g["lineas"])
        audio = await _grabar(p["lineas"])
        await asyncio.to_thread(_ruta(p["id"], "mp3").write_bytes, audio)
        p.update(estado="listo", segundos=round(sum(x["segundos"] for x in p["lineas"])))
    except Exception as e:  # noqa: BLE001 - corre solo en el fondo: si falla, que se sepa
        log.warning("podcast «%s»: %s", p["tema"], e)
        p.update(estado="error", error=f"No salió: {e}." if isinstance(e, ValueError) else "No salió: ninguna IA respondió.")
    await asyncio.to_thread(_guardar, p)
    if p["estado"] == "listo":
        await extras.JARVIS.avisar(f"Tu podcast «{p['titulo']}» está listo: dura {max(1, round(p['segundos'] / 60))} minutos. Está en Podcasts.")
    else:
        await extras.JARVIS.avisar(f"El podcast de «{p['tema']}» falló. {p['error']}")


@herramienta("podcast_crear", "Graba un podcast corto a dos voces sobre un tema o sobre sus apuntes, para oírlo en el celular: «hazme un podcast de…».",
             {"tema": P("string", "De qué trata"), "de_apuntes": P("boolean", "true = solo con lo que dicen sus apuntes"), "materia": P("string", "Materia de sus apuntes"),
              "minutos": P("integer", "De 3 a 6 (4)")}, ["tema"], palabras=("podcast", "pódcast"))
async def podcast_crear(ctx, tema, de_apuntes=False, materia=None, minutos=4):
    tema = " ".join(str(tema or "").split())[:200]
    if not tema:
        return "¿De qué tema hago el podcast?"
    if not extras.JARVIS:
        return "Ahora no puedo hacer podcasts: no hay IA."
    if _haciendo:
        return "Todavía estoy grabando otro podcast; pídeme este otra vez cuando te avise."
    m, trozos = re.search(r"\d+", str(minutos or "")), []
    if normal(str(de_apuntes)).strip() in ("true", "1", "si"):
        from .apuntes import buscar

        trozos = await asyncio.to_thread(buscar, tema, materia, 20)
        if not trozos:
            return f"No encontré «{tema}» en tus apuntes, así que no lo hice."
    p = {"id": uuid.uuid4().hex[:12], "titulo": tema[:80], "tema": tema, "estado": "haciendo", "creado": time.time(), "lineas": [],
         "fuentes": list(dict.fromkeys(f"{t['archivo']}, p. {t['pagina']}" for t in trozos))}
    _haciendo[p["id"]] = asyncio.create_task(_hacer(p, max(3, min(6, int(m[0]))) if m else 4, trozos))
    _haciendo[p["id"]].add_done_callback(lambda _t: _haciendo.pop(p["id"], None))
    _guardar(p)
    return f"Estoy grabando el podcast de «{tema}». Tarda un par de minutos; te aviso cuando esté."


@herramienta("podcasts_ver", "Abre los podcasts grabados: «pon mi podcast de…», «¿qué podcasts tengo?».", {"cual": P("string", "Tema o título")}, palabras=("podcast", "pódcast"))
async def podcasts_ver(ctx, cual=None):
    lista = todos()
    if not lista:
        return "Todavía no hay podcasts. Dime un tema y lo grabo."
    pedidas = set(re.findall(r"\w{4,}", normal(str(cual or ""))))
    p = next((p for p in lista if pedidas and pedidas & set(re.findall(r"\w{4,}", normal(p["titulo"] + " " + p["tema"])))), None)
    await extras.mostrar_pagina(ctx, "Podcasts", f"/podcasts?id={p['id']}" if p else "/podcasts")
    if p:
        return f"En pantalla: «{p['titulo']}»."
    return "En pantalla. Hay " + ", ".join(f"«{x['titulo']}»" + ("" if x["estado"] == "listo" else " (grabándose)" if x["estado"] == "haciendo" else " (falló)") for x in lista[:8]) + "."


# ---------- página ----------
@rutas.get("/podcasts")
async def _pagina():
    return FileResponse(config.WEB / "podcasts.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/podcasts")
async def _lista():
    return [{k: v for k, v in p.items() if k != "lineas"} for p in await asyncio.to_thread(todos)]


@rutas.get("/api/podcasts/{ident}")
async def _uno(ident: str):
    return leer(ident) or JSONResponse({"error": "Ese podcast ya no existe."}, 404)


@rutas.get("/api/podcasts/{ident}/audio")
async def _audio(ident: str):
    ruta = _ruta(ident, "mp3")
    return FileResponse(ruta, media_type="audio/mpeg") if ruta.is_file() else JSONResponse({"error": "Ese podcast ya no existe."}, 404)


@rutas.post("/api/podcasts/{ident}/borrar")
async def _borrar(ident: str):
    if ident in _haciendo:
        return JSONResponse({"error": "Todavía se está grabando."}, 409)
    for tipo in ("mp3", "json"):
        _ruta(ident, tipo).unlink(missing_ok=True)
    return {"ok": True}
