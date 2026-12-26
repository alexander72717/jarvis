"""En qué se va el tiempo del PC: qué programa está al frente y cuánto rato, por categorías (proyectos, juegos, navegar…).

Se guarda SOLO el nombre del programa y la hora, nunca el título de la ventana, y solo en este PC (data/diario.db). Lo de más de
90 días se borra solo, y se puede pausar o borrar todo.
"""
import asyncio
import json
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from .. import config, extras
from ..herramientas import MESES, P, herramienta
from ..memoria import normal

RUTA = config.DATOS / "diario.db"
CADA, HUECO = 10, 25     # segundos entre miradas; más de HUECO sin mirar (PC dormido, pausa) corta el tramo
QUIETO = 180             # sin tocar nada este rato, no cuenta…
QUIETO_COMPLETA = 3 * 3600  # …salvo a pantalla completa (video, juego con mando), hasta el largo de una película
DIAS = 90
HORA_MINIMOS = 20        # a esta hora se avisa si falta para un «mínimo»
CANDADO = threading.Lock()

CATEGORIAS = {"proyectos": "Estudio y proyectos", "juegos": "Juegos", "navegar": "Navegar", "chat": "Chat", "musica": "Música", "otro": "Otro"}
# comienzos del nombre del .exe (sin espacios ni guiones) -> categoría; lo que diga el usuario manda sobre esto
REGLAS = {
    "proyectos": ("kicad", "pcbnew", "eeschema", "fusion", "arduino", "code", "vex", "bambustudio", "orcaslicer", "prusaslicer", "cura", "lightburn",
                  "blender", "freecad", "sldworks", "acad", "easyeda", "openrocket", "pycharm", "idea64", "devenv", "matlab", "githubdesktop",
                  "winword", "excel", "powerpnt", "onenote", "notion", "obsidian", "acrobat", "acrord", "sumatrapdf", "windowsterminal"),
    "juegos": ("steam", "epicgames", "minecraft", "riotclient", "leagueclient", "valorant", "roblox", "battlenet", "galaxyclient", "upc", "eadesktop",
               "xboxpcapp"),
    "navegar": ("chrome", "msedge", "firefox", "opera", "brave", "vivaldi"),
    "chat": ("whatsapp", "discord", "telegram", "msteams", "teams", "slack", "zoom", "signal", "messenger", "olk", "outlook"),
    "musica": ("spotify", "musicbee", "itunes", "applemusic", "amazonmusic", "deezer"),
}
CARPETAS_JUEGOS = ("\\steamapps\\", "\\epic games\\")
NOMBRES = {"code": "VS Code", "msedge": "Edge", "chrome": "Chrome", "explorer": "Explorador de archivos", "winword": "Word", "powerpnt": "PowerPoint",
           "excel": "Excel", "fusion360": "Fusion", "windowsterminal": "Terminal", "steamwebhelper": "Steam", "kicad": "KiCad", "bambustudio": "Bambu Studio",
           "lightburn": "LightBurn", "idea64": "IntelliJ", "msteams": "Teams", "olk": "Outlook"}
IGNORAR = {"", "lockapp", "logonui", "searchhost", "shellexperiencehost", "startmenuexperiencehost", "shellhost", "screenclippinghost"}


# ---------- guardar ----------
@contextmanager
def _db():
    with CANDADO, closing(sqlite3.connect(RUTA)) as db, db:
        db.executescript("""CREATE TABLE IF NOT EXISTS programas(clave TEXT PRIMARY KEY, nombre TEXT, categoria TEXT, manual INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tramos(id INTEGER PRIMARY KEY, clave TEXT, inicio REAL, fin REAL);
            CREATE INDEX IF NOT EXISTS ix_fin ON tramos(fin);
            CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT);""")
        yield db


def _ajuste(db, clave: str, defecto=None):
    fila = db.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return json.loads(fila[0]) if fila else defecto


def _ajustar(db, clave: str, valor):
    db.execute("INSERT OR REPLACE INTO ajustes VALUES(?,?)", (clave, json.dumps(valor)))


def _clave(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]", "", normal(nombre).removesuffix(".exe"))


def categorizar(clave: str, ruta: str = "") -> str:
    for categoria, comienzos in REGLAS.items():
        if clave.startswith(comienzos):
            return categoria
    return "juegos" if any(c in ruta.lower() for c in CARPETAS_JUEGOS) else "otro"


def anotar(visto: dict, ahora: float) -> bool:
    """Una mirada: alarga el tramo abierto o empieza otro. False si no cuenta (nadie usa el PC, o está en pausa)."""
    clave = _clave(visto["programa"])
    if clave in IGNORAR or visto["quieto"] > (QUIETO_COMPLETA if visto["completa"] else QUIETO):
        return False
    with _db() as db:
        if _ajuste(db, "pausado", False):
            return False
        nombre = visto["programa"].removesuffix(".exe")
        db.execute("INSERT OR IGNORE INTO programas VALUES(?,?,?,0)",
                   (clave, NOMBRES.get(clave) or nombre[0].upper() + nombre[1:], categorizar(clave, visto["ruta"])))
        ultimo = db.execute("SELECT id, clave, fin FROM tramos ORDER BY id DESC LIMIT 1").fetchone()
        seguido = bool(ultimo) and 0 <= ahora - ultimo[2] <= HUECO
        if seguido and ultimo[1] == clave:
            db.execute("UPDATE tramos SET fin=? WHERE id=?", (ahora, ultimo[0]))
        else:
            db.execute("INSERT INTO tramos(clave, inicio, fin) VALUES(?,?,?)", (clave, ultimo[2] if seguido else ahora, ahora))
            db.execute("DELETE FROM tramos WHERE fin<?", (ahora - DIAS * 86400,))
    return True


# ---------- mirar qué hay al frente ----------
def mirar() -> dict:
    """{programa, ruta, quieto (s), completa}. No lee el título de la ventana; la ruta solo sirve para saber si es un juego."""
    import ctypes
    from ctypes import wintypes as w

    import psutil

    class Entrada(ctypes.Structure):
        _fields_ = [("tam", w.UINT), ("tiempo", w.DWORD)]

    class Monitor(ctypes.Structure):
        _fields_ = [("tam", w.DWORD), ("todo", w.RECT), ("util", w.RECT), ("banderas", w.DWORD)]

    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = u.FindWindowExW.restype = u.MonitorFromWindow.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.LPCWSTR, w.LPCWSTR]
    ventana = ctypes.c_void_p(u.GetForegroundWindow())
    pid = w.DWORD()

    def proceso(v) -> tuple[str, str]:
        u.GetWindowThreadProcessId(v, ctypes.byref(pid))
        try:
            p = psutil.Process(pid.value)
            nombre = p.name()
        except (psutil.Error, ValueError):
            return "", ""
        try:
            return nombre, p.exe()
        except (psutil.Error, OSError):  # programas abiertos como administrador no dejan ver su ruta
            return nombre, ""

    nombre, ruta = proceso(ventana)
    if nombre.lower() == "applicationframehost.exe":  # las apps de la tienda van dentro de otra ventana
        if dentro := u.FindWindowExW(ventana, None, "Windows.UI.Core.CoreWindow", None):
            nombre, ruta = proceso(ctypes.c_void_p(dentro))
    entrada = Entrada(ctypes.sizeof(Entrada))
    u.GetLastInputInfo(ctypes.byref(entrada))
    quieto = ((ctypes.windll.kernel32.GetTickCount() - entrada.tiempo) & 0xFFFFFFFF) / 1000
    caja, monitor = w.RECT(), Monitor(ctypes.sizeof(Monitor))
    u.GetWindowRect(ventana, ctypes.byref(caja))
    u.GetMonitorInfoW(ctypes.c_void_p(u.MonitorFromWindow(ventana, 2)), ctypes.byref(monitor))
    lados = [(r.left, r.top, r.right, r.bottom) for r in (caja, monitor.todo)]
    return {"programa": nombre, "ruta": ruta, "quieto": quieto,
            "completa": lados[0] == lados[1] and nombre.lower() != "explorer.exe"}  # el escritorio vacío también mide toda la pantalla


# ---------- cuentas ----------
def _tramos(db, desde: float, hasta: float) -> list[tuple]:
    """(nombre, categoría, inicio, fin) recortados al rango."""
    return db.execute("SELECT p.nombre, p.categoria, MAX(t.inicio, ?1), MIN(t.fin, ?2) FROM tramos t JOIN programas p USING(clave) "
                      "WHERE t.fin>?1 AND t.inicio<?2 ORDER BY t.inicio", (desde, hasta)).fetchall()


def resumen(desde: float, hasta: float) -> dict:
    """{total, categorias: {cat: segundos}, programas: [{nombre, categoria, segundos}] del más usado al menos}."""
    with _db() as db:
        filas = _tramos(db, desde, hasta)
    categorias, programas = {}, {}
    for nombre, categoria, a, b in filas:
        categorias[categoria] = categorias.get(categoria, 0) + b - a
        programas[nombre, categoria] = programas.get((nombre, categoria), 0) + b - a
    return {"total": sum(categorias.values()), "categorias": dict(sorted(categorias.items(), key=lambda c: -c[1])),
            "programas": [{"nombre": n, "categoria": c, "segundos": s} for (n, c), s in sorted(programas.items(), key=lambda p: -p[1])]}


def _ts(dia: date) -> float:
    return datetime(dia.year, dia.month, dia.day).timestamp()


def por_horas(dia: date) -> list[dict]:
    """Las horas del día con uso: [{hora, categorias: {cat: segundos}}]."""
    horas = {}
    with _db() as db:
        filas = _tramos(db, _ts(dia), _ts(dia + timedelta(days=1)))
    for _, categoria, a, b in filas:
        while a < b:
            hora = datetime.fromtimestamp(a).hour
            corte = min(b, (a // 3600 + 1) * 3600)
            suyas = horas.setdefault(hora, {})
            suyas[categoria] = suyas.get(categoria, 0) + corte - a
            a = corte
    return [{"hora": h, "categorias": c} for h, c in sorted(horas.items())]


def semana(ahora: datetime) -> tuple[dict, dict]:
    """Esta semana, y la pasada hasta este mismo día y hora: comparar media semana con una entera engaña."""
    lunes = _ts(ahora.date() - timedelta(days=ahora.weekday()))
    antes = _ts(ahora.date() - timedelta(days=ahora.weekday() + 7))
    return resumen(lunes, ahora.timestamp()), resumen(antes, (ahora - timedelta(days=7)).timestamp())


def dura(segundos: float) -> str:
    minutos = round(segundos / 60)
    if minutos < 1:
        return "menos de 1 min"
    return " ".join(p for p in (f"{minutos // 60} h" if minutos >= 60 else "", f"{minutos % 60} min" if minutos % 60 else "") if p)


DIAS_SEMANA = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
NUMEROS = {"un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}


def rango_de(texto: str | None, hoy: date | None = None) -> tuple[date, date, str] | None:
    """«la semana pasada», «ayer», «noviembre», «2026-11-03», «del 1 al 15 de noviembre» -> (desde, hasta sin incluirlo, cómo se dice). None si no se entiende."""
    hoy, t = hoy or date.today(), " ".join(normal(str(texto or "hoy")).split())
    un_dia, lunes = timedelta(days=1), hoy - timedelta(days=hoy.weekday())

    def mes(anio: int, m: int):
        return date(anio, m, 1), date(anio + m // 12, m % 12 + 1, 1), f"{MESES[m - 1]} de {anio}"

    def cercano(d: str, nombre: str) -> date:
        """Sin año dicho, el último que ya pasó."""
        dia = date(hoy.year, MESES.index(nombre) + 1, int(d))
        return dia if dia <= hoy else dia.replace(year=hoy.year - 1)

    def un_solo(dia: date):
        return dia, dia + un_dia, f"el {dia.day} de {MESES[dia.month - 1]}" + (f" de {dia.year}" if dia.year != hoy.year else "")

    un = rf"(?:el )?(\d{{1,2}})(?: de ({'|'.join(MESES)}))?(?: del? (\d{{4}}))?"
    try:
        # de una fecha a otra, o desde una hasta hoy: antes que los días sueltos, que se quedarían con uno solo
        if m := re.fullmatch(r"(.*\bdesde |(?:la semana )?del? |los dias |entre )?(.+?)(?: (hasta|al?|y|-) |/)(.+)|.*\bdesde (.+)|hasta .+", t):
            a, b = re.fullmatch(un, m[2] or ""), re.match(un + r"\b(?!-)", m[4] or "")
            if a and b and (a[2] or b[2]):  # «del 1 al 15 de noviembre»: a cada una le puede faltar el mes o el año de la otra
                mes_a, mes_b = a[2] or b[2], b[2] or a[2]
                anio = int(a[3] or b[3] or cercano(a[1], mes_a).year)
                primero, ultimo = date(anio, MESES.index(mes_a) + 1, int(a[1])), date(int(b[3] or anio), MESES.index(mes_b) + 1, int(b[1]))
                if ultimo < primero and MESES.index(mes_a) > MESES.index(mes_b) and not (a[3] and b[3]):  # de diciembre a enero
                    primero, ultimo = (primero.replace(year=anio - 1), ultimo) if b[3] else (primero, ultimo.replace(year=anio + 1))
                desde, hasta = un_solo(primero), un_solo(ultimo)
            else:
                desde, hasta = rango_de(m[2] or m[5] or "-", hoy), rango_de(m[4] or "hoy", hoy)
            if desde and hasta and desde[0] < hasta[1]:
                return desde[0], hasta[1], f"desde {desde[2]}" + (f" hasta {hasta[2]}" if m[4] else "")
            if a and b or m[1] or m[3] == "hasta" or not m[4]:
                return None
        if m := re.search(r"\b(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\b", t):
            if not m[3]:
                return mes(int(m[1]), int(m[2]))
            return un_solo(date(int(m[1]), int(m[2]), int(m[3])))
        if m := re.search(rf"\b(\d{{1,2}}) de ({'|'.join(MESES)})(?: del? (\d{{4}}))?\b", t):
            return un_solo(date(int(m[3]), MESES.index(m[2]) + 1, int(m[1])) if m[3] else cercano(m[1], m[2]))
    except ValueError:
        return None
    if m := re.search(r"\b(\d+|" + "|".join(NUMEROS) + r") (dia|semana|mes)", t):
        n = min(int(NUMEROS.get(m[1]) or m[1]), 1000)
        if m[2] == "dia" and "hace" in t:
            return hoy - n * un_dia, hoy - (n - 1) * un_dia, f"hace {n} días"
        if m[2] == "semana" and "hace" in t:
            return lunes - 7 * n * un_dia, lunes - 7 * (n - 1) * un_dia, f"hace {n} semanas"
        largo = n * {"dia": 1, "semana": 7, "mes": 30}[m[2]]
        return hoy - (largo - 1) * un_dia, hoy + un_dia, f"los últimos {largo} días"
    if "fin de semana" in t:
        sabado = lunes - 2 * un_dia if hoy.weekday() < 5 or "pasado" in t else lunes + 5 * un_dia
        return sabado, sabado + 2 * un_dia, "el fin de semana"
    if "semana" in t:
        if re.search(r"pasad|otra|anterior", t):
            return lunes - 7 * un_dia, lunes, "la semana pasada"
        return lunes, hoy + un_dia, "esta semana"
    for m_, nombre in enumerate(MESES, 1):
        if re.search(rf"\b{nombre}\b", t):
            anio = re.search(r"\b20\d\d\b", t)
            return mes(int(anio[0]) if anio else hoy.year - (m_ > hoy.month), m_)
    if re.search(r"\bmes\b", t):
        if re.search(r"pasad|otro|anterior", t):
            previo = hoy.replace(day=1) - un_dia
            return *mes(previo.year, previo.month)[:2], "el mes pasado"
        return hoy.replace(day=1), hoy + un_dia, "este mes"
    if re.search(r"\bano\b", t):
        return date(hoy.year, 1, 1), hoy + un_dia, "este año"
    if re.search(r"\bantea?yer|\bantier", t):
        return hoy - 2 * un_dia, hoy - un_dia, "anteayer"
    if "ayer" in t or "anoche" in t:
        return hoy - un_dia, hoy, "ayer"
    for i, nombre in enumerate(DIAS_SEMANA):
        if nombre in t:
            dia = hoy - timedelta(days=(hoy.weekday() - i) % 7)
            return dia, dia + un_dia, f"el {nombre}"
    return (hoy, hoy + un_dia, "hoy") if re.search(r"\bhoy\b|\bdia\b", t) else None


# ---------- ajustar ----------
def _categoria(texto) -> str | None:
    palabra = next(iter(re.findall(r"[a-z]+", normal(str(texto or "")))), "")
    otras = {"estudio": "proyectos", "estudiar": "proyectos", "trabajo": "proyectos", "trabajar": "proyectos", "internet": "navegar",
             "navegador": "navegar", "jugar": "juegos"}
    return next((c for c in CATEGORIAS if palabra in (c, c.removesuffix("s"))), otras.get(palabra))


def _buscar(nombre: str) -> tuple[str, str] | None:
    """(clave, nombre) del programa visto que más se parece a como lo dijo."""
    clave = _clave(str(nombre))
    with _db() as db:
        vistos = db.execute("SELECT clave, nombre FROM programas ORDER BY LENGTH(clave)").fetchall()
    pruebas = (lambda v: clave in (v[0], _clave(v[1])), lambda v: len(clave) > 2 and (v[0].startswith(clave) or clave in _clave(v[1])))
    return next((v for prueba in pruebas for v in vistos if clave and prueba(v)), None)


def cambiar_categoria(programa: str, categoria: str) -> str:
    c, visto = _categoria(categoria), _buscar(programa)
    clave, nombre = visto or (_clave(str(programa)), " ".join(str(programa).split())[:60])
    if not c or not clave:
        return f"No cambié nada: dime el programa y una categoría de estas: {', '.join(CATEGORIAS.values())}."
    with _db() as db:
        db.execute("INSERT OR REPLACE INTO programas VALUES(?,?,?,1)", (clave, nombre, c))
    return f"Listo: {nombre} cuenta como «{CATEGORIAS[c]}», también lo que ya estaba anotado."


def _horas(valor) -> float | None:
    try:
        n = float(str(valor).replace(",", "."))
    except ValueError:
        return None
    return n if 0 <= n <= 24 else None


def poner_meta(categoria: str, tipo: str, horas) -> str:
    """tipo: «max» o «min» de horas al día. 0 la quita."""
    c, n = _categoria(categoria), _horas(horas)
    if not c or n is None or tipo not in ("max", "min"):
        return f"No puse la meta: dime la categoría ({', '.join(CATEGORIAS.values())}) y las horas al día, entre 0 y 24."
    with _db() as db:
        metas = _ajuste(db, "metas", {})
        suyas = metas.setdefault(c, {})
        suyas[tipo] = n
        metas[c] = {k: v for k, v in suyas.items() if v}
        _ajustar(db, "metas", {k: v for k, v in metas.items() if v})
    palabra = "máximo" if tipo == "max" else "mínimo"
    return f"Meta puesta: {palabra} {dura(n * 3600)} de {CATEGORIAS[c].lower()} al día." if n else f"Quité el {palabra} de {CATEGORIAS[c].lower()}."


def pausar(si: bool) -> str:
    with _db() as db:
        _ajustar(db, "pausado", si)
    return "En pausa: no anoto nada del uso del PC hasta que me digas." if si else "Vuelvo a anotar en qué programas se va el tiempo."


def borrar() -> str:
    with _db() as db:
        db.execute("DELETE FROM tramos")
        db.execute("DELETE FROM programas WHERE manual=0")
    with closing(sqlite3.connect(RUTA)) as db:
        db.execute("VACUUM")  # sin esto lo borrado sigue dentro del archivo
    return "Borré todo el diario de uso del PC. Las metas y las categorías que cambiaste se quedan."


def metas(ahora: datetime) -> list[dict]:
    with _db() as db:
        puestas = _ajuste(db, "metas", {})
    hoy = resumen(_ts(ahora.date()), ahora.timestamp())["categorias"]
    return [{"categoria": c, "tipo": tipo, "horas": n, "llevas": hoy.get(c, 0), "cumplida": (hoy.get(c, 0) <= n * 3600) == (tipo == "max")}
            for c, suyas in puestas.items() for tipo, n in suyas.items()]


def aviso_de_meta(ahora: datetime) -> str | None:
    """Un solo aviso al día en total, y en tono de amigo."""
    hoy = ahora.date().isoformat()
    with _db() as db:
        if not _ajuste(db, "metas") or _ajuste(db, "avisado") == hoy:
            return None
    for m in metas(ahora):
        nombre = CATEGORIAS[m["categoria"]].lower()
        if m["cumplida"] or (m["tipo"] == "min" and ahora.hour < HORA_MINIMOS):
            continue
        with _db() as db:
            _ajustar(db, "avisado", hoy)
        if m["tipo"] == "max":
            return f"Hoy llevas {dura(m['llevas'])} de {nombre}; tu meta era máximo {dura(m['horas'] * 3600)}. Tú decides."
        faltan = dura(m["horas"] * 3600 - m["llevas"])
        return f"Te faltan {faltan} de {nombre} para la meta de hoy. Todavía alcanzas si quieres."
    return None


async def tarea(j):
    if not config.ES_WINDOWS:
        return
    from .. import enfoque

    while True:
        ahora = time.time()
        cuenta = await asyncio.to_thread(lambda: anotar(mirar(), ahora))
        if cuenta and not enfoque.activo() and (aviso := await asyncio.to_thread(aviso_de_meta, datetime.fromtimestamp(ahora))):
            await j.avisar(aviso)
        await asyncio.sleep(CADA)


# ---------- herramientas ----------
def contar(rango: tuple[date, date, str], que: str = "", ahora: datetime | None = None) -> str:
    ahora = ahora or datetime.now()
    desde, hasta, cuando = rango
    r = resumen(_ts(desde), min(_ts(hasta), ahora.timestamp()))
    cuando = cuando[0].upper() + cuando[1:]
    if not r["total"]:
        return f"{cuando}: no tengo nada anotado del uso del PC."
    if que:
        if c := _categoria(que):
            suyos = [p for p in r["programas"] if p["categoria"] == c]
            total, nombre = r["categorias"].get(c, 0), CATEGORIAS[c].lower()
        else:
            visto = _buscar(que)
            if not visto:
                return f"No he visto abierto «{que}» desde que llevo el diario."
            suyos, nombre = [], visto[1]
            total = sum(p["segundos"] for p in r["programas"] if p["nombre"] == nombre)
        if not total:
            return f"{cuando}: nada de {nombre}."
        return f"{cuando}: {dura(total)} de {nombre}." + (" " + ", ".join(f"{p['nombre']} {dura(p['segundos'])}" for p in suyos[:4]) + "." if suyos else "")
    texto = f"{cuando}: {dura(r['total'])} de PC. " + ", ".join(f"{CATEGORIAS[c].lower()} {dura(s)}" for c, s in r["categorias"].items())
    texto += ". Lo más usado: " + ", ".join(f"{p['nombre']} {dura(p['segundos'])}" for p in r["programas"][:3]) + "."
    if cuando == "Esta semana":
        _, antes = semana(ahora)
        if antes["total"]:
            texto += f" La semana pasada a esta altura llevabas {dura(antes['total'])}."
    return texto


@herramienta("tiempo_pc", "En qué se fue el tiempo del PC: «¿en qué se me fue el día?», «¿cuánto jugué esta semana?», «¿cuánto trabajé en KiCad?».",
             {"periodo": P("string", "hoy, ayer, esta semana, la semana pasada, noviembre…"),
              "que": P("string", "Un programa o categoría (juegos, proyectos…); vacío = todo"),
              "mostrar": P("boolean", "true si pide verlo en pantalla")}, solo_pc=True,
             palabras=("se me fue el", "se me va el", "cuanto jugue", "cuanto he jugado", "cuanto trabaje", "cuanto he trabajado", "cuanto tiempo llevo",
                       "cuanto tiempo pas", "tiempo en el pc", "tiempo de pantalla", "uso del pc", "horas de juego", "cuanto use", "cuanto estudie"))
async def tiempo_pc(ctx, periodo="hoy", que="", mostrar=False):
    rango = rango_de(periodo)
    if not rango:
        return f"No entendí el periodo «{periodo}». Puede ser hoy, ayer, esta semana, la semana pasada, un mes o una fecha."
    if str(mostrar).lower() == "true":
        await extras.mostrar_pagina(ctx, PAGINA["titulo"], PAGINA["ruta"])
    return await asyncio.to_thread(contar, rango, str(que or "").strip())


@herramienta("tiempo_ajustar", "Ajusta el diario de uso del PC: a qué categoría va un programa («Blender es de proyectos»), metas de horas al día "
             "(«máximo 2 horas de juegos»), o pausarlo y reanudarlo.",
             {"programa": P("string", "Programa que cambia de categoría"), "categoria": P("string", "Categoría del programa o de la meta", list(CATEGORIAS)),
              "maximo_horas": P("number", "Máximo al día; 0 quita la meta"), "minimo_horas": P("number", "Mínimo al día; 0 quita la meta"),
              "registro": P("string", "Pausar o reanudar lo que se anota", ["pausar", "reanudar"])}, solo_pc=True, delicada=True,
             palabras=("es de proyecto", "es de estudio", "es un juego", "es de juego", "cuenta como", "maximo", "minimo", "meta de", "diario del pc", "uso del pc",
                       "deja de anotar", "horas al dia"))
async def tiempo_ajustar(ctx, programa="", categoria="", maximo_horas=None, minimo_horas=None, registro=""):
    hechos = []
    if registro in ("pausar", "reanudar"):
        hechos.append(await asyncio.to_thread(pausar, registro == "pausar"))
    if programa:
        hechos.append(await asyncio.to_thread(cambiar_categoria, programa, categoria))
    for tipo, horas in (("max", maximo_horas), ("min", minimo_horas)):
        # las IAs rellenan con 0 lo que no se pidió: 0 solo quita si viene sin programa
        if horas not in (None, "") and not (programa and not _horas(horas)):
            hechos.append(await asyncio.to_thread(poner_meta, categoria, tipo, horas))
    return " ".join(hechos) or "No cambié nada: dime un programa y su categoría, una meta de horas, o si pauso el registro."


@herramienta("tiempo_borrar", "Borra todo el diario de uso del PC.", peligrosa=True, solo_pc=True,
             palabras=("diario del pc", "uso del pc", "tiempo en el pc", "borra el diario"))
async def tiempo_borrar(ctx):
    return await asyncio.to_thread(borrar)


# ---------- página ----------
PAGINA = {"titulo": "En qué se va el tiempo", "ruta": "/tiempo", "icono": "⏳",
          "que": "Cuánto usas cada programa, comparado con la semana pasada, y tus metas.",
          "frases": ["¿En qué se me fue el día?", "¿Cuánto jugué esta semana?", "Máximo 2 horas de juegos al día", "Blender es de proyectos"]}
rutas = APIRouter()


def estado(ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now()
    esta, antes = semana(ahora)
    with _db() as db:
        pausado = _ajuste(db, "pausado", False)
    return {"pausado": pausado, "categorias": CATEGORIAS, "hoy": resumen(_ts(ahora.date()), ahora.timestamp()), "horas": por_horas(ahora.date()),
            "semana": [{"categoria": c, "segundos": esta["categorias"].get(c, 0), "antes": antes["categorias"].get(c, 0)}
                       for c in CATEGORIAS if c in esta["categorias"] or c in antes["categorias"]],
            "programas": esta["programas"][:12], "metas": metas(ahora)}


@rutas.get("/tiempo")
async def pagina():
    return FileResponse(config.WEB / "tiempo.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/tiempo")
async def api_estado():
    return await asyncio.to_thread(estado)


@rutas.post("/api/tiempo")
async def api_cambiar(datos: dict):
    acciones = {"pausar": lambda: pausar(True), "reanudar": lambda: pausar(False), "borrar": borrar,
                "categoria": lambda: cambiar_categoria(str(datos.get("programa", "")), str(datos.get("categoria", ""))),
                "meta": lambda: poner_meta(str(datos.get("categoria", "")), str(datos.get("tipo", "")), datos.get("horas"))}
    hacer = acciones.get(str(datos.get("accion")))
    if not hacer:
        return JSONResponse({"error": "acción desconocida"}, 400)
    return {"texto": await asyncio.to_thread(hacer), **await asyncio.to_thread(estado)}
