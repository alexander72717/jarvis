"""Los juegos de Steam sin cuenta ni llave: lee los archivos que Steam deja en el PC. Solo lectura, nunca escribe ni desinstala."""
import asyncio
import random
import re
import time
from datetime import datetime
from pathlib import Path

from .. import config
from ..herramientas import MESES, P, herramienta
from ..memoria import normal, raices

NO_SON_JUEGOS = re.compile(r"redistributable|steamworks|proton|steam linux runtime|wallpaper engine", re.I)
ABANDONADO = 60 * 86400  # sin abrirlo este rato
FICHA = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\n]*|([^\s"{}]+)', re.S)


def leer_vdf(texto: str) -> dict:
    """El formato de Valve («clave» «valor» o «clave» { … }) a diccionarios, con las claves en minúsculas.
    Uno cortado a la mitad da lo que alcance a tener."""
    raiz: dict = {}
    pila, clave = [raiz], None
    for m in FICHA.finditer(texto):
        entre_comillas, llave, suelto = m.groups()
        if llave == "{":
            nuevo: dict = {}
            if clave is not None:
                pila[-1][clave] = nuevo
            pila.append(nuevo)
            clave = None
        elif llave == "}":
            if len(pila) > 1:
                pila.pop()
            clave = None
        elif entre_comillas is not None or suelto:
            valor = re.sub(r"\\(.)", r"\1", entre_comillas) if entre_comillas is not None else suelto
            if clave is None:
                clave = valor.lower()
            else:
                pila[-1][clave] = valor
                clave = None
    return raiz


def _vdf(ruta: Path) -> dict:
    try:
        return leer_vdf(ruta.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def _baja(d, *claves) -> dict:
    for c in claves:
        d = d.get(c) if isinstance(d, dict) else None
    return d if isinstance(d, dict) else {}


def _num(d: dict, clave: str) -> int:
    v = d.get(clave)
    return int(v) if isinstance(v, str) and v.isdigit() else 0


def carpeta() -> Path | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            ruta = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None
    return ruta if ruta.is_dir() else None


def juegos(steam: Path) -> list[dict]:
    """Los instalados: {id, nombre, bytes, ultima (0 = nunca), minutos, minutos_2sem}."""
    bibliotecas = {steam}
    for b in _baja(_vdf(steam / "steamapps" / "libraryfolders.vdf"), "libraryfolders").values():
        ruta = b.get("path") if isinstance(b, dict) else b  # antes la ruta iba suelta; hoy dentro de un bloque
        if isinstance(ruta, str) and Path(ruta).is_absolute():
            bibliotecas.add(Path(ruta))
    # si entraron varias cuentas, la que se usó de última: es la de quien está usando el PC
    cuentas = sorted(steam.glob("userdata/*/config/localconfig.vdf"), key=lambda f: f.stat().st_mtime)
    uso = _baja(_vdf(cuentas[-1]), "userlocalconfigstore", "software", "valve", "steam", "apps") if cuentas else {}
    hallados = {}
    for b in bibliotecas:
        for f in (b / "steamapps").glob("appmanifest_*.acf"):
            app = _baja(_vdf(f), "appstate")
            ident, nombre = str(app.get("appid", "")), str(app.get("name", "")).strip()
            if not ident or not nombre or NO_SON_JUEGOS.search(nombre):
                continue
            suyo = _baja(uso, ident)
            ultima = max(_num(suyo, "lastplayed"), _num(app, "lastplayed"))
            hallados[ident] = {"id": ident, "nombre": nombre, "bytes": _num(app, "sizeondisk"), "minutos": _num(suyo, "playtime"),
                               "minutos_2sem": _num(suyo, "playtime2wks"), "ultima": ultima if ultima > 1_000_000_000 else 0}
    return sorted(hallados.values(), key=lambda j: j["nombre"].lower())


# ---------- respuestas ----------
def _horas(minutos: int) -> str:
    return f"{round(minutos / 60)} h" if minutos >= 90 else f"{minutos} min"


def _gb(b: int) -> str:
    return f"{b / 1e9:.0f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB"


def _hace(ultima: int, ahora: float) -> str:
    if not ultima:
        return "nunca lo has abierto"
    dias = int((ahora - ultima) // 86400)
    if dias < 1:
        return "lo jugaste hace menos de un día"
    if dias < 60:
        return f"lo jugaste hace {dias} día{'s' if dias > 1 else ''}"
    d = datetime.fromtimestamp(ultima)
    return f"no lo abres desde {MESES[d.month - 1]} de {d.year}"


def _buscar(nombre: str, lista: list[dict]) -> dict | None:
    n = normal(nombre).strip()
    claves = raices(n)
    return next((j for j in lista if n and n in normal(j["nombre"])), None) or max(
        (j for j in lista if claves & raices(j["nombre"])), key=lambda j: len(claves & raices(j["nombre"])), default=None)


def abandonados(lista: list[dict], ahora: float) -> list[dict]:
    """Los que sí le gustaron (más de una hora) y dejó; primero los que más jugó."""
    return sorted((j for j in lista if j["minutos"] >= 60 and ahora - j["ultima"] > ABANDONADO), key=lambda j: -j["minutos"])


def responder(lista: list[dict], pregunta: str, juego: str = "", ahora: float | None = None, azar=random) -> str:
    ahora = ahora or time.time()
    if not lista:
        return "No encontré juegos instalados en Steam."
    dejados, nuevos = abandonados(lista, ahora), [j for j in lista if not j["ultima"]]
    if juego:
        j = _buscar(juego, lista)
        if not j:
            return f"No veo «{juego}» instalado en Steam. Las horas de un juego desinstalado no las puedo leer."
        reciente = f", {_horas(j['minutos_2sem'])} en las últimas dos semanas" if j["minutos_2sem"] else ""
        return f"{j['nombre']}: {_horas(j['minutos'])} en total{reciente}; {_hace(j['ultima'], ahora)}. Ocupa {_gb(j['bytes'])}."
    if pregunta == "abandonados":
        if not dejados and not nuevos:
            return "Ninguno: todo lo instalado lo has jugado en los últimos dos meses."
        partes = [f"{j['nombre']} ({_horas(j['minutos'])}, {_hace(j['ultima'], ahora)})" for j in dejados[:4]]
        texto = "Tienes abandonados: " + "; ".join(partes) + "." if partes else ""
        return (texto + (" Sin estrenar: " + ", ".join(j["nombre"] for j in nuevos[:4]) + "." if nuevos else "")).strip()
    if pregunta == "espacio":
        grandes = sorted(lista, key=lambda j: -j["bytes"])
        borrables = [j for j in grandes if ahora - j["ultima"] > ABANDONADO][:3]
        texto = "Los que más ocupan: " + ", ".join(f"{j['nombre']} {_gb(j['bytes'])}" for j in grandes[:5]) + f". En total {_gb(sum(j['bytes'] for j in lista))}."
        if not borrables:
            return texto + " Todos los has jugado hace poco: no te sugiero borrar ninguno."
        return (texto + " Yo quitaría " + "; ".join(f"{j['nombre']} ({_hace(j['ultima'], ahora)})" for j in borrables)
                + f": liberas {_gb(sum(j['bytes'] for j in borrables))}. Se desinstalan desde Steam; yo no borro nada.")
    if pregunta == "a_que_juego":
        actual = max((j for j in lista if j["minutos_2sem"]), key=lambda j: j["minutos_2sem"], default=None)
        opciones = [j for j in (dejados[:4] + nuevos[:2]) if j is not actual] or [j for j in lista if j is not actual] or lista
        elegido = azar.choice(opciones)
        porque = f"llevas {_horas(elegido['minutos'])} y {_hace(elegido['ultima'], ahora)}" if elegido["ultima"] else "lo tienes instalado sin estrenar"
        otra = f" Si prefieres seguir con lo de estos días: {actual['nombre']}." if actual and actual is not elegido else ""
        return f"Te propongo {elegido['nombre']}: {porque}.{otra} Dime «abre {elegido['nombre']}» y lo pongo."
    mas = sorted(lista, key=lambda j: -j["minutos"])[:6]
    return f"Tienes {len(lista)} juegos instalados. Los más jugados: " + ", ".join(f"{j['nombre']} {_horas(j['minutos'])}" for j in mas) + "."


@herramienta("juegos_steam", "Datos de sus juegos de Steam: «¿qué juego tengo abandonado?», «¿cuáles ocupan más y borro?», «¿cuánto llevo en X?», "
             "«¿a qué juego?». Solo informa: para abrir uno, abrir_juego.",
             {"pregunta": P("string", "Qué quiere saber", ["abandonados", "espacio", "a_que_juego", "resumen"]),
              "juego": P("string", "Nombre, si pregunta por uno solo")}, solo_pc=True,
             palabras=("juego", "jugar", "steam", "cuanto llevo en", "cuantas horas llevo"))
async def juegos_steam(ctx, pregunta="resumen", juego=""):
    raiz = await asyncio.to_thread(carpeta) if config.ES_WINDOWS else None
    if not raiz:
        return "No encontré Steam en este PC."
    return responder(await asyncio.to_thread(juegos, raiz), pregunta, str(juego or "").strip())


PAGINA = {"titulo": "Tus juegos de Steam", "ruta": "", "icono": "🎮", "que": "Horas, abandonados, espacio y qué jugar hoy, sin cuenta ni llave.",
          "frases": ["¿Qué juego tengo abandonado?", "¿Qué juegos ocupan más y cuál borro?", "¿A qué juego hoy?"]}
