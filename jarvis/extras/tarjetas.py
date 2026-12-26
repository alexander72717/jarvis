"""Tarjetas con repetición espaciada (FSRS): cada una vuelve justo antes de que se olvide. También de idiomas, con pronunciación, y quices.

Viven en data/tarjetas.db. Los plazos se cuentan por días de calendario, no por horas: lo repasado anoche toca hoy desde la mañana.
"""
import asyncio
import logging
import random
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Body
from fastapi.responses import FileResponse, JSONResponse, Response
from fsrs import Card, Rating, Scheduler, State

from .. import config, extras, voz
from ..herramientas import P, herramienta
from ..memoria import normal

log = logging.getLogger("jarvis.tarjetas")
RUTA = config.DATOS / "tarjetas.db"
rutas = APIRouter()
PAGINA = {"titulo": "Repaso", "ruta": "/repaso", "icono": "🧠", "que": "Tarjetas que vuelven justo antes de que las olvides, y quices.",
          "frases": ["Hazme tarjetas de la tabla periódica", "Hazme 10 tarjetas de comida en ruso", "¿Qué me toca repasar?", "Hazme un quiz de biología"]}

IDIOMAS = {"ru": ("ruso", "ru-RU-SvetlanaNeural"), "en": ("inglés", "en-US-AvaNeural"), "fr": ("francés", "fr-FR-YvetteNeural"),
           "pt": ("portugués", "pt-BR-FranciscaNeural"), "de": ("alemán", "de-DE-TanjaNeural"), "it": ("italiano", "it-IT-IsabellaNeural"),
           "ja": ("japonés", "ja-JP-NanamiNeural")}
ESCRITURA = {"ru": re.compile(r"[а-яё]", re.I), "ja": re.compile(r"[぀-ヿ一-鿿]")}  # una palabra «en ruso» sin cirílico no sirve
CAMPOS = {"frente": 300, "dorso": 700, "pista": 200, "fuente": 200, "translit": 200, "frase": 300, "traduccion": 300}
MAX_CREAR = 30
HORA = "18:00"
FSRS = Scheduler(enable_fuzzing=False)  # sin azar: lo que promete el botón es lo que pasa

_db = {"ruta": None, "con": None}
_candado = threading.RLock()


def _q(sql: str, args=()) -> list[sqlite3.Row]:
    with _candado:
        if _db["ruta"] != RUTA:
            if _db["con"]:
                _db["con"].close()
            con = sqlite3.connect(RUTA, check_same_thread=False, isolation_level=None)
            con.row_factory = sqlite3.Row
            con.executescript(f"""
                CREATE TABLE IF NOT EXISTS mazos(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, idioma TEXT);
                CREATE TABLE IF NOT EXISTS tarjetas(id INTEGER PRIMARY KEY AUTOINCREMENT, mazo INTEGER, {' TEXT, '.join(CAMPOS)} TEXT, fsrs TEXT, vence REAL);
                CREATE INDEX IF NOT EXISTS ix_vence ON tarjetas(mazo, vence);
                CREATE TABLE IF NOT EXISTS repasos(id INTEGER PRIMARY KEY, tarjeta INTEGER, mazo INTEGER, nota INTEGER, ts REAL);
                CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT);
            """)
            _db.update(ruta=RUTA, con=con)
        return _db["con"].execute(sql, args).fetchall()


def _ajuste(clave: str, defecto: str = "") -> str:
    return next((f["valor"] for f in _q("SELECT valor FROM ajustes WHERE clave=?", (clave,))), defecto)


def _ajustar(clave: str, valor: str):
    _q("INSERT INTO ajustes VALUES(?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor", (clave, valor))


# ---------- mazos y tarjetas ----------
def _idioma(dicho) -> str:
    d = normal(str(dicho or "")).strip()
    return next((c for c, (nombre, _) in IDIOMAS.items() if d and (d == c or normal(nombre) in d)), "")


def mazos() -> list[dict]:
    aciertos = {f["mazo"]: round(100 * f["bien"] / f["n"]) for f in _q("SELECT mazo, SUM(nota > 1) bien, COUNT(*) n FROM repasos GROUP BY mazo")}
    filas = _q("""SELECT m.*, COUNT(t.id) total, COALESCE(SUM(t.vence < ?), 0) hoy FROM mazos m LEFT JOIN tarjetas t ON t.mazo = m.id
                  GROUP BY m.id ORDER BY hoy DESC, m.nombre""", (_manana(),))
    return [{**dict(f), "acierto": aciertos.get(f["id"])} for f in filas]


def buscar_mazo(nombre) -> dict | None:
    """Por como lo llame. Sin nombre: el que más tarjetas tiene para hoy."""
    todos, n = mazos(), re.sub(r"^(el |mi )?mazo( de)? ", "", normal(str(nombre or "")).strip())
    if not n:
        return todos[0] if todos else None
    return (next((m for m in todos if normal(m["nombre"]) == n), None)
            or next((m for m in todos if n in normal(m["nombre"]) or normal(m["nombre"]) in n), None))


def _mazo(nombre: str, idioma: str = "") -> dict:
    """El mazo con ese nombre exacto; si no existe lo crea."""
    nombre = " ".join(str(nombre or "").split())[:60] or (IDIOMAS[idioma][0].capitalize() if idioma else "General")
    ya = next((m for m in mazos() if normal(m["nombre"]) == normal(nombre)), None)
    if ya and idioma and ya["idioma"] != idioma:
        if ya["total"]:
            raise ValueError(f"El mazo «{ya['nombre']}» ya existe y no es de {IDIOMAS[idioma][0]}: usa otro nombre.")
        _q("UPDATE mazos SET idioma=? WHERE id=?", (idioma, ya["id"]))
        return {**ya, "idioma": idioma}
    if not ya:
        _q("INSERT INTO mazos(nombre, idioma) VALUES(?,?)", (nombre, idioma))
        return _mazo(nombre)
    return ya


def _texto(valor, maximo: int) -> str:
    return " ".join(unicodedata.normalize("NFC", str(valor)).split())[:maximo] if isinstance(valor, (str, int, float)) else ""


def _clave(texto: str) -> str:
    """Para no repetir tarjetas. Solo quita la tilde aguda: en ruso «мой» y «мои» son palabras distintas."""
    return " ".join(unicodedata.normalize("NFD", texto).replace("\u0301", "").casefold().split()).strip(" .,;:¿?¡!«»\"'")


def guardar(mazo: dict, lista) -> int:
    """Valida y guarda; devuelve cuántas eran nuevas de verdad."""
    with _candado:
        ya = {_clave(f["frente"]) for f in _q("SELECT frente FROM tarjetas WHERE mazo=?", (mazo["id"],))}
        nuevas = 0
        for t in lista if isinstance(lista, list) else []:
            t = {c: _texto(t.get(c), n) for c, n in CAMPOS.items()} if isinstance(t, dict) else {}
            escritura = ESCRITURA.get(mazo["idioma"])
            if not t or not t["frente"] or not t["dorso"] or _clave(t["frente"]) in ya or (escritura and not escritura.search(t["frente"])):
                continue
            ya.add(_clave(t["frente"]))
            _q(f"INSERT INTO tarjetas(mazo, {', '.join(CAMPOS)}, fsrs, vence) VALUES({','.join('?' * (len(CAMPOS) + 3))})",
               (mazo["id"], *t.values(), Card().to_json(), time.time()))
            nuevas += 1
    return nuevas


async def crear(mazo: str = "", tema: str = "", texto: str = "", de_apuntes: bool = False, materia: str | None = None, cantidad: int = 10,
                idioma: str = "") -> dict:
    """{mazo, nuevas}: tarjetas hechas por la IA de un tema, de un texto o de sus apuntes. ValueError con el motivo si no salió."""
    from .apuntes import SOLO_DATOS, buscar, cita, contexto, lista_json, muestra

    if not extras.JARVIS:
        raise ValueError("Ahora no puedo pensar tarjetas: no hay IA.")
    tema, texto, idioma = _texto(tema, 200), str(texto or "").replace("<<<", "").replace(">>>", "").strip()[:12000], _idioma(idioma)
    trozos = []
    if de_apuntes:
        materia = materia or (mazo if not tema else None)
        trozos = await asyncio.to_thread(buscar, tema, materia, 20) if tema else await asyncio.to_thread(muestra, materia, 20)
        if not trozos:
            raise ValueError(f"No encontré «{tema or materia}» en tus apuntes." if tema or materia else "Todavía no hay nada en tus apuntes.")
    if not (tema or texto or trozos):
        raise ValueError("¿De qué tema hago las tarjetas?")
    conocido = next((m for m in mazos() if mazo and normal(m["nombre"]) == normal(mazo)), None)
    idioma = idioma or (conocido or {}).get("idioma") or ""
    titulo = mazo or (IDIOMAS[idioma][0].capitalize() if idioma else materia or tema or "Mis textos")
    conocido = conocido or next((m for m in mazos() if normal(m["nombre"]) == normal(titulo)), None)
    if conocido and idioma and conocido["idioma"] != idioma:
        _mazo(titulo, idioma)  # se queja ahora y no después de gastar la IA
    ya = [f["frente"] for f in _q("SELECT frente FROM tarjetas WHERE mazo=? ORDER BY id DESC LIMIT 80", (conocido["id"],))] if conocido else []
    if idioma:
        forma = (f'{{"frente": palabra o expresión en {IDIOMAS[idioma][0]} con su escritura propia, "translit": cómo se lee, con letras latinas, "dorso": significado en '
                 f'español, "frase": frase corta de ejemplo en {IDIOMAS[idioma][0]}, "traduccion": la frase en español}}')
    else:
        forma = '{"frente": pregunta concreta, "dorso": respuesta corta, "pista": ayuda que no regala la respuesta' + (', "fuente": número del fragmento' if trozos else "") + "}"
    reglas = (f"Haces tarjetas de estudio. Devuelve SOLO un arreglo JSON de {cantidad} objetos {forma}. Una sola idea por tarjeta, sin repetir. "
              "En español, salvo lo que se pide en otro idioma. " + ("Usa solo lo que dice el material. " if trozos or texto else "") + SOLO_DATOS)
    pedido = f"Tema: {tema or titulo}" + (f"\nMaterial:\n{contexto(trozos)}" if trozos else f"\nMaterial:\n<<<\n{texto}\n>>>" if texto else "")
    if ya:
        pedido += "\nYa tiene estas, no las repitas: " + "; ".join(ya)[:3000]
    hechas = []
    for _ in range(2):  # las gratis a veces devuelven charla en vez de JSON
        try:
            hechas = lista_json(await extras.JARVIS.completar([{"role": "system", "content": reglas}, {"role": "user", "content": pedido}], "inteligente"))
        except Exception as e:  # noqa: BLE001
            log.info("sin tarjetas: %s", e)
            raise ValueError("Ninguna IA respondió: inténtalo en un rato.") from e
        hechas = [t for t in hechas if isinstance(t, dict)]
        if trozos:  # de los apuntes solo valen las que dicen de qué fragmento salieron
            for t in hechas:
                n = re.search(r"\d+", str(t.get("fuente") or ""))
                t["fuente"] = cita(trozos[int(n[0]) - 1]).strip("[]") if n and 0 < int(n[0]) <= len(trozos) else ""
            hechas = [t for t in hechas if t["fuente"]]
        else:
            hechas = [{**t, "fuente": ""} for t in hechas]
        if hechas:
            break
    if not hechas:
        raise ValueError("La IA no me dio tarjetas que sirvan. Prueba a decirlo de otra forma.")
    destino = _mazo(titulo, idioma)
    return {"mazo": destino, "nuevas": guardar(destino, hechas[:cantidad])}


# ---------- repasar ----------
def _medianoche(ts: float | None = None) -> datetime:
    return datetime.combine(date.fromtimestamp(ts or time.time()), datetime.min.time()).astimezone()


def _manana() -> float:
    return datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp()


def _siguiente(fsrs: str, nota: int, ahora: datetime) -> Card:
    c, _ = FSRS.review_card(Card.from_json(fsrs), Rating(nota), ahora)
    if c.state == State.Review:  # por días de calendario (ver arriba)
        hoy = _medianoche(ahora.timestamp())
        c.due, c.last_review = (hoy + (c.due - ahora)).astimezone(timezone.utc), hoy.astimezone(timezone.utc)
    return c


def _plazo(c: Card, ahora: datetime) -> str:
    if c.state != State.Review:
        return f"{max(1, round((c.due - ahora).total_seconds() / 60))} min"
    dias = (c.due.astimezone().date() - ahora.astimezone().date()).days
    if dias < 31:
        return f"{dias} día{'s' if dias != 1 else ''}"
    if dias < 365:
        return f"{round(dias / 30.4)} mes{'es' if round(dias / 30.4) != 1 else ''}"
    return f"{dias / 365:.1f} años".replace(".", ",").replace(",0 ", " ").replace("1 años", "1 año")


def _publica(f: sqlite3.Row) -> dict:
    ahora = datetime.now(timezone.utc)
    return {**{k: f[k] for k in ("id", "mazo", "idioma", *CAMPOS)}, "plazos": [_plazo(_siguiente(f["fsrs"], n, ahora), ahora) for n in (1, 2, 3, 4)]}


def tarjeta(ident: int) -> sqlite3.Row | None:
    return next(iter(_q("SELECT t.*, m.idioma FROM tarjetas t JOIN mazos m ON m.id = t.mazo WHERE t.id=?", (ident,))), None)


def pendientes(mazo: int | None = None) -> list[dict]:
    filas = _q("SELECT t.*, m.idioma FROM tarjetas t JOIN mazos m ON m.id = t.mazo WHERE vence < ? AND (? IS NULL OR mazo = ?) ORDER BY vence, t.id LIMIT 200", (_manana(), mazo, mazo))
    return [_publica(f) for f in filas]


def calificar(ident: int, nota: int) -> dict | None:
    """Anota el repaso. La tarjeta de vuelta si todavía toca hoy (para verla otra vez en esta sesión)."""
    with _candado:
        f = tarjeta(ident)
        if not f:
            return None
        # ya la calificó en otra pantalla: no cuenta dos veces. Las que se están aprendiendo vuelven en minutos, aunque pase la medianoche
        aprendiendo = Card.from_json(f["fsrs"]).state != State.Review and f["vence"] < time.time() + 1800
        if f["vence"] >= _manana() and not aprendiendo:
            return {"ok": True, "otra_vez": None}
        c = _siguiente(f["fsrs"], nota, datetime.now(timezone.utc))
        _q("UPDATE tarjetas SET fsrs=?, vence=? WHERE id=?", (c.to_json(), c.due.timestamp(), ident))
        _q("INSERT INTO repasos(tarjeta, mazo, nota, ts) VALUES(?,?,?,?)", (ident, f["mazo"], nota, time.time()))
        return {"ok": True, "otra_vez": _publica(tarjeta(ident)) if c.state != State.Review else None}


def racha() -> int:
    """Días seguidos repasando; hoy sin repasar todavía no la rompe."""
    dias = {f[0] for f in _q("SELECT DISTINCT date(ts, 'unixepoch', 'localtime') FROM repasos")}
    d = date.today() if date.today().isoformat() in dias else date.today() - timedelta(days=1)
    n = 0
    while (d - timedelta(days=n)).isoformat() in dias:
        n += 1
    return n


def repaso_hoy() -> bool:
    return bool(_q("SELECT 1 FROM repasos WHERE ts >= ? LIMIT 1", (_medianoche().timestamp(),)))


def resumen() -> str:
    tocan = [m for m in mazos() if m["hoy"]]
    if not tocan:
        return "No te toca repasar nada hoy." if mazos() else "Todavía no tienes tarjetas. Dime de qué tema las hago."
    n, r = sum(m["hoy"] for m in tocan), racha()
    return (f"Te toca{'n' if n != 1 else ''} {n} tarjeta{'s' if n != 1 else ''}: " + ", ".join(f"{m['hoy']} de {m['nombre']}" for m in tocan[:6]) + "."
            + (f" Llevas {r} día{'s' if r != 1 else ''} seguido{'s' if r != 1 else ''}." if r else ""))


# ---------- quiz ----------
async def quiz(mazo: dict, cantidad: int = 10) -> list[dict]:
    """[{pregunta, opciones, correcta}]. Las opciones falsas salen de otras tarjetas del mazo; si hay pocas, las inventa la IA."""
    from .apuntes import SOLO_DATOS, lista_json

    todas = [dict(f) for f in _q("SELECT id, frente, dorso FROM tarjetas WHERE mazo=?", (mazo["id"],))]
    elegidas = random.sample(todas, min(len(todas), cantidad))
    respuestas = list({_clave(t["dorso"]): t["dorso"] for t in todas}.values())
    inventadas = {}
    if len(respuestas) < 4 and extras.JARVIS and elegidas:
        try:
            r = await extras.JARVIS.completar([
                {"role": "system", "content": 'Inventas respuestas falsas pero creíbles para un quiz. Devuelve SOLO un arreglo JSON [{"n": número, "falsas": [tres textos '
                                              f'del mismo estilo y largo que la correcta]}}]. {SOLO_DATOS}'},
                {"role": "user", "content": "<<<\n" + "\n".join(f"{i}. {t['frente']} → {t['dorso']}" for i, t in enumerate(elegidas)) + "\n>>>"}], "rapido")
            inventadas = {x["n"]: [_texto(f, 300) for f in x["falsas"]] for x in lista_json(r) if isinstance(x, dict) and isinstance(x.get("falsas"), list) and isinstance(x.get("n"), int)}
        except Exception as e:  # noqa: BLE001 - con menos opciones, pero hay quiz
            log.info("sin respuestas falsas: %s", e)
    preguntas = []
    for i, t in enumerate(elegidas):
        otras = [r for r in respuestas if _clave(r) != _clave(t["dorso"])]
        falsas = {_clave(f): f for f in random.sample(otras, len(otras)) + inventadas.get(i, []) if f and _clave(f) != _clave(t["dorso"])}
        opciones = [t["dorso"], *list(falsas.values())[:3]]
        if len(opciones) < 2:
            continue
        random.shuffle(opciones)
        preguntas.append({"pregunta": t["frente"], "opciones": opciones, "correcta": opciones.index(t["dorso"])})
    return preguntas


# ---------- aviso del día ----------
def _hora(dicho: str) -> str | None:
    """«18:30», «7 pm», «8 de la noche» -> HH:MM."""
    t = normal(dicho)
    m = re.search(r"\b(\d{1,2})(?:[:.h](\d{2}))?\b", t)
    if not m:
        return None
    h, minutos = int(m[1]), int(m[2] or 0)
    if h < 12 and re.search(r"\d\s*p\.?\s?m|tarde|noche", t):
        h += 12
    elif h == 12 and re.search(r"\d\s*a\.?\s?m|manana|medianoche", t):
        h = 0
    return f"{h:02}:{minutos:02}" if h < 24 and minutos < 60 else None


def aviso(ahora: datetime) -> str | None:
    """Lo que toca decir en este momento, o None: una vez al día, desde la hora elegida y nunca si ya repasó."""
    hora = _ajuste("hora", HORA)
    if hora == "no" or ahora.strftime("%H:%M") < hora or _ajuste("avisado") == ahora.date().isoformat() or repaso_hoy() or not any(m["hoy"] for m in mazos()):
        return None
    _ajustar("avisado", ahora.date().isoformat())
    return resumen()


async def tarea(j):
    while True:
        await asyncio.sleep(60)
        if texto := await asyncio.to_thread(aviso, datetime.now()):
            await j.avisar(texto + " Están en Repaso.")


# ---------- herramientas ----------
def _numero(valor, defecto: int) -> int:
    m = re.search(r"\d+", str(valor if valor is not None else ""))
    return max(1, min(MAX_CREAR, int(m[0]))) if m else defecto


def _si(valor) -> bool:
    return normal(str(valor)).strip() in ("true", "1", "si", "yes")


@herramienta("tarjetas_crear", "Hace tarjetas de estudio con IA de un tema, un texto o sus apuntes, también de vocabulario de un idioma: «hazme tarjetas de…», «10 palabras de comida en ruso».",
             {"tema": P("string", "De qué"), "texto": P("string", "Texto de donde salen, si lo dio"), "de_apuntes": P("boolean", "true = solo de sus apuntes"),
              "materia": P("string", "Materia de sus apuntes"), "mazo": P("string", "Mazo donde van, si lo dijo"),
              "cantidad": P("integer", "Cuántas (10)"), "idioma": P("string", "Si son para aprender un idioma: ruso, inglés…")},
             palabras=("tarjeta", "flashcard", "mazo", "vocabulario", "palabras en "))
async def tarjetas_crear(ctx, tema="", texto="", de_apuntes=False, materia=None, mazo="", cantidad=10, idioma=""):
    if idioma and not _idioma(idioma):
        return f"De ese idioma todavía no puedo: tengo {', '.join(n for n, _ in IDIOMAS.values())}."
    try:
        r = await crear(_texto(mazo, 60), tema, texto, _si(de_apuntes), materia, _numero(cantidad, 10), idioma)
    except ValueError as e:
        return str(e)
    if not r["nuevas"]:
        return f"No agregué ninguna: las que pensé ya estaban en «{r['mazo']['nombre']}»."
    await extras.mostrar_pagina(ctx, "Repaso", f"/repaso?mazo={r['mazo']['id']}")
    return f"Listo: {r['nuevas']} tarjeta{'s' if r['nuevas'] != 1 else ''} nueva{'s' if r['nuevas'] != 1 else ''} en «{r['mazo']['nombre']}»."


@herramienta("tarjeta_agregar", "Guarda una tarjeta tal como él la dicta: «agrega una tarjeta: capital de Perú, Lima».",
             {"frente": P("string", "La pregunta o palabra"), "dorso": P("string", "La respuesta"), "mazo": P("string", "Mazo, si lo dijo"), "pista": P("string", "Pista, si la dio")},
             ["frente", "dorso"], palabras=("tarjeta", "flashcard", "mazo"))
async def tarjeta_agregar(ctx, frente, dorso, mazo="", pista=""):
    m = (buscar_mazo(mazo) if mazo else None) or _mazo(_texto(mazo, 60))
    if guardar(m, [{"frente": frente, "dorso": dorso, "pista": pista}]):
        return f"Guardada en «{m['nombre']}»."
    return f"No la guardé en «{m['nombre']}»: ya estaba, le falta un lado o no está escrita en el idioma del mazo."


@herramienta("repaso_hoy", "Dice qué tarjetas le tocan hoy y su racha, y abre el repaso: «¿qué me toca repasar?», «quiero repasar», «repasemos ruso».",
             {"empezar": P("boolean", "true si quiere repasar ya"), "mazo": P("string", "Solo ese mazo")}, palabras=("repas", "tarjeta", "flashcard", "mazo"))
async def repaso_de_hoy(ctx, empezar=False, mazo=None):
    if _si(empezar):
        m = buscar_mazo(mazo) if mazo else None
        if mazo and not m:
            return f"No tienes un mazo «{mazo}». {resumen()}"
        await extras.mostrar_pagina(ctx, "Repaso", f"/repaso?repasar={m['id'] if m else 'todo'}")
    return resumen()


@herramienta("quiz_hacer", "Abre un quiz de opción múltiple con puntaje, de un mazo de tarjetas: «hazme un quiz de biología», «ponme a prueba».",
             {"mazo": P("string", "Tema o mazo"), "cantidad": P("integer", "Preguntas (10)")}, palabras=("quiz", "cuestionario", "ponme a prueba", "opcion multiple", "opción múltiple"))
async def quiz_hacer(ctx, mazo=None, cantidad=10):
    m = buscar_mazo(mazo)
    if not m or not m["total"]:
        return f"No hay tarjetas{f' de «{mazo}»' if mazo else ''} para el quiz. Créalas primero con tarjetas_crear y vuelve a llamar esta herramienta."
    n = min(_numero(cantidad, 10), m["total"])
    await extras.mostrar_pagina(ctx, "Quiz", f"/repaso?quiz={m['id']}&cantidad={n}")
    return f"En pantalla: quiz de «{m['nombre']}» con {n} pregunta{'s' if n != 1 else ''}."


@herramienta("repaso_aviso", "Cambia la hora del aviso diario de repaso o lo apaga: «recuérdame repasar a las 7 pm», «no me avises de las tarjetas».",
             {"hora": P("string", "HH:MM, o «no» para apagarlo")}, ["hora"], palabras=("repas", "tarjeta"))
async def repaso_aviso(ctx, hora):
    if normal(str(hora)).strip() in ("no", "nunca", "apagar", "apagado", "false"):
        _ajustar("hora", "no")
        return "Listo, no te aviso más del repaso."
    h = _hora(str(hora))
    if not h:
        return "No entendí la hora. Dímela como «18:30» o «7 pm»."
    _ajustar("hora", h)
    return f"Listo: te aviso a las {h} los días que tengas tarjetas y no hayas repasado."


# ---------- página ----------
def _error(texto: str, estado: int = 404) -> JSONResponse:
    return JSONResponse({"error": texto}, estado)


def _uno(mazo_id: int) -> dict | None:
    return next((m for m in mazos() if m["id"] == mazo_id), None)


@rutas.get("/repaso")
async def _pagina():
    return FileResponse(config.WEB / "repaso.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/tarjetas")
async def _inicio():
    return {"mazos": mazos(), "racha": racha(), "hoy_repaso": repaso_hoy(), "idiomas": {c: n for c, (n, _) in IDIOMAS.items()}}


@rutas.get("/api/tarjetas/repaso")
async def _repaso(mazo: int | None = None):
    return await asyncio.to_thread(pendientes, mazo)


@rutas.get("/api/tarjetas/quiz")
async def _quiz(mazo: int, cantidad: int = 10):
    m = _uno(mazo)
    return await quiz(m, max(1, min(MAX_CREAR, cantidad))) if m else _error("Ese mazo ya no existe.")


@rutas.get("/api/tarjetas/mazo/{ident}")
async def _ver_mazo(ident: int):
    m = _uno(ident)
    return {**m, "tarjetas": [{k: f[k] for k in ("id", *CAMPOS)} for f in _q("SELECT * FROM tarjetas WHERE mazo=? ORDER BY id DESC", (ident,))]} if m else _error("Ese mazo ya no existe.")


@rutas.post("/api/tarjetas/mazo/{ident}/borrar")
async def _borrar_mazo(ident: int):
    with _candado:
        _q("DELETE FROM tarjetas WHERE mazo=?", (ident,))
        _q("DELETE FROM mazos WHERE id=?", (ident,))
    return {"ok": True}


@rutas.get("/api/tarjetas/audio/{ident}")
async def _audio(ident: int, frase: bool = False):
    f = tarjeta(ident)
    idioma = f["idioma"] if f else ""
    texto = f["frase" if frase else "frente"] if idioma else ""
    if not texto:
        return _error("Esa tarjeta no tiene pronunciación.")
    audio = await voz.sintetizar(texto.replace("\u0301", ""), IDIOMAS[idioma][1], "-10%")
    return Response(audio, media_type=voz.tipo_de_audio(audio), headers={"Cache-Control": "no-cache"}) if audio else _error("Sin internet no puedo pronunciarla.", 503)


@rutas.post("/api/tarjetas/crear")
async def _crear(datos: dict = Body(...)):
    try:
        r = await crear(_texto(datos.get("mazo"), 60), datos.get("tema"), datos.get("texto"), bool(datos.get("de_apuntes")), None, _numero(datos.get("cantidad"), 10), datos.get("idioma"))
    except ValueError as e:
        return _error(str(e), 400)
    return {"mazo": r["mazo"]["id"], "nuevas": r["nuevas"]}


@rutas.post("/api/tarjetas")
async def _agregar(datos: dict = Body(...)):
    try:
        m = _uno(datos["mazo"]) if isinstance(datos.get("mazo"), int) else _mazo(_texto(datos.get("mazo"), 60), _idioma(datos.get("idioma")))
    except ValueError as e:
        return _error(str(e), 400)
    if not m:
        return _error("Ese mazo ya no existe.")
    if not guardar(m, [datos]):
        return _error("Esa tarjeta ya está, le falta un lado o no está escrita en el idioma del mazo.", 400)
    return {"mazo": m["id"]}


@rutas.post("/api/tarjetas/{ident}")
async def _editar(ident: int, datos: dict = Body(...)):
    f = tarjeta(ident)
    if not f:
        return _error("Esa tarjeta ya no existe.")
    nuevos = {c: _texto(datos[c], n) if c in datos else f[c] for c, n in CAMPOS.items()}
    if not nuevos["frente"] or not nuevos["dorso"]:
        return _error("La tarjeta necesita los dos lados.", 400)
    _q(f"UPDATE tarjetas SET {', '.join(c + '=?' for c in CAMPOS)} WHERE id=?", (*nuevos.values(), ident))
    return _publica(tarjeta(ident))


@rutas.post("/api/tarjetas/{ident}/borrar")
async def _borrar(ident: int):
    _q("DELETE FROM tarjetas WHERE id=?", (ident,))
    return {"ok": True}


@rutas.post("/api/tarjetas/{ident}/nota")
async def _nota(ident: int, datos: dict = Body(...)):
    if datos.get("nota") not in (1, 2, 3, 4):
        return _error("La nota va de 1 a 4.", 400)
    return await asyncio.to_thread(calificar, ident, int(datos["nota"])) or _error("Esa tarjeta ya no existe.")
