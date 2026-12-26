"""«¿De qué hablamos del robot la otra semana?»: busca en todas las conversaciones guardadas y devuelve los pedazos con su fecha.

El índice de palabras va en su propia tabla (recuerdos_fts) y se pone al día solo comparándose con los mensajes: lo que se borró
de la conversación sale también de aquí. Lo que pidió olvidar no se devuelve aunque siga escrito en alguna charla.
"""
import asyncio
import logging
import time
from datetime import date, datetime

from ..herramientas import DIAS, MESES, P, herramienta
from ..memoria import normal, parecido, raices

log = logging.getLogger("jarvis.recuerdos")
CADA = 300
MAXIMO, LARGO = 12, 320  # pedazos por respuesta y letras de cada uno
DE_AHORA = 120           # la propia pregunta ya está guardada: no es un recuerdo
# los pedidos de las tareas programadas no son charla suya
CHARLA = "m.rol IN ('user','assistant') AND m.contenido<>'' AND m.sesion NOT LIKE 'tareas:%'"


def poner_al_dia(memoria):
    """Suma lo nuevo y quita lo borrado, de una sola vez. Se compara id y hora: SQLite vuelve a usar el id de lo borrado."""
    with memoria.lock, memoria.db as db:
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS recuerdos_fts USING fts5(contenido, ts UNINDEXED, tokenize='unicode61 remove_diacritics 2')")
        db.execute("DELETE FROM recuerdos_fts WHERE rowid IN (SELECT r.rowid FROM recuerdos_fts r LEFT JOIN mensajes m ON m.id=r.rowid AND m.ts=r.ts WHERE m.id IS NULL)")
        db.execute(f"INSERT INTO recuerdos_fts(rowid, contenido, ts) SELECT m.id, m.contenido, m.ts FROM mensajes m WHERE {CHARLA} "
                   "AND m.id NOT IN (SELECT rowid FROM recuerdos_fts)")


def _pedazo(texto: str, claves: set[str]) -> str:
    """Las letras alrededor de la primera palabra buscada."""
    texto = " ".join(texto.split())
    n = normal(texto)
    donde = min((i for c in claves if (i := n.find(c)) >= 0), default=0)
    inicio = max(0, donde - LARGO // 3)
    return ("…" if inicio else "") + texto[inicio:inicio + LARGO].strip() + ("…" if inicio + LARGO < len(texto) else "")


def buscar(memoria, tema: str, desde: float = 0, hasta: float = 9e12, ahora: float | None = None) -> list[dict]:
    """[{rol, texto, ts}] en orden de fecha. Con tema, lo que más se parece; sin tema, lo que él dijo en esas fechas."""
    poner_al_dia(memoria)
    hasta, claves = min(hasta, (ahora or time.time()) - DE_AHORA), raices(tema)
    if claves:
        filas = memoria._q("SELECT m.rol, m.contenido, m.ts FROM recuerdos_fts r JOIN mensajes m ON m.id=r.rowid WHERE recuerdos_fts MATCH ? AND m.ts>=? AND m.ts<? "
                           "ORDER BY r.rank LIMIT 80", (" OR ".join(f'"{c}"*' for c in sorted(claves)[:12]), desde, hasta)).fetchall()
    else:
        filas = memoria._q(f"SELECT m.rol, m.contenido, m.ts FROM mensajes m WHERE {CHARLA} AND m.rol='user' AND m.ts>=? AND m.ts<? ORDER BY m.ts DESC LIMIT 400",
                           (desde, hasta)).fetchall()
    olvidados = [o["texto"] for o in memoria._q("SELECT texto FROM olvidados").fetchall()]
    filas = [f for f in filas if not any(parecido(f["contenido"], o) >= 0.6 for o in olvidados)]  # la misma vara con que no lo vuelve a aprender
    if not claves:  # repartidos por todo el rango, no solo lo último
        filas = filas[::max(1, -(-len(filas) // (2 * MAXIMO)))]
    return sorted(({"rol": f["rol"], "texto": _pedazo(f["contenido"], claves), "ts": f["ts"]} for f in filas[:MAXIMO if claves else None]), key=lambda f: f["ts"])


def _cuando(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}" + (f" de {d.year}" if d.year != date.today().year else "") + f", {d:%H:%M}"


@herramienta("buscar_conversaciones", "Busca en todo lo que han hablado antes, por tema y fecha: «¿de qué hablamos del robot la otra semana?», «¿qué me dijiste ayer del "
             "motor?». Resume lo que encuentre y di cuándo fue.",
             {"tema": P("string", "Palabras clave (vacío = todo lo de esas fechas)"), "cuando": P("string", "ayer, la semana pasada, noviembre… (vacío = siempre)")},
             ajeno=True,  # lo que JARVIS contó entonces pudo salir de una web o un documento
             palabras=("hablamos", "habiamos hablado", "hemos hablado", "te dije", "te habia dicho", "te conte", "me dijiste", "me habias dicho", "conversacion",
                       "te pregunte", "recuerdas cuando", "te acuerdas"))
async def buscar_conversaciones(ctx, tema="", cuando=""):
    from .diario import rango_de

    tema, cuando = str(tema or "").strip(), str(cuando or "").strip()
    rango = rango_de(cuando) if cuando else None
    if cuando and not rango:
        return f"No entendí la fecha «{cuando}»: puede ser ayer, la semana pasada, noviembre o un día."
    if not rango and not raices(tema):
        return "Dime de qué tema o de qué fecha busco."
    limites = [datetime(d.year, d.month, d.day).timestamp() for d in rango[:2]] if rango else []
    hallados = await asyncio.to_thread(buscar, ctx.memoria, tema, *limites)
    donde = f" {'en ' if rango[2][0].isalpha() and rango[2].split()[0] in MESES else ''}{rango[2]}" if rango else ""
    if not hallados:
        return f"No encontré nada{f' sobre «{tema}»' if tema else ''} en lo que hemos hablado{donde}."
    return "\n".join(f"[{_cuando(h['ts'])}] {'Él' if h['rol'] == 'user' else 'JARVIS'}: {h['texto']}" for h in hallados)


async def tarea(j):
    """Aunque no pregunte nada, lo borrado sale pronto del índice."""
    while True:
        await asyncio.to_thread(poner_al_dia, j.memoria)
        await asyncio.sleep(CADA)


PAGINA = {"titulo": "Buscar en lo que hemos hablado", "ruta": "", "icono": "💬", "que": "Encuentra una charla vieja por tema y fecha.",
          "frases": ["¿De qué hablamos del robot la otra semana?", "¿Qué me dijiste ayer del motor?"]}
