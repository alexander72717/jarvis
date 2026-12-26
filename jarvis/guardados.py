"""Lo que JARVIS guarda para volver a verlo: listas con casillas y lo que dibuja (diagramas, comparaciones, paneles).

Vive en data/guardados/, un archivo por cosa, fuera de la charla: borrar la conversación no lo toca. Se cambia hablando o a
mano en la página /guardados, y el estado de ahora viaja en las instrucciones de JARVIS (instruccion), así que sabe siempre
qué está marcado aunque lo haya marcado el usuario con el dedo.
"""
import html as html_
import json
import os
import re
import time
import uuid
from datetime import datetime

from . import config
from .herramientas import P, herramienta
from .memoria import normal, raices

CARPETA = config.DATOS / "guardados"
RECIENTE = 12 * 3600  # lo último que se tocó va entero en las instrucciones durante estas horas
MAX_ITEMS, MAX_TEXTO = 300, 300
SIN_NOMBRE = set("lista listas diagrama dibujo esquema visual grafico la el mi de un una ultima ultimo esta este esa ese".split())
GENERICAS = raices("lista listas diagrama dibujo esquema visual gráfico tablero guardado guardada")


# ---------- guardar y leer ----------
def _ruta(ident: str):
    return CARPETA / f"{re.sub(r'[^a-z0-9]', '', ident.lower())}.json"


def leer(ident: str) -> dict | None:
    try:
        return json.loads(_ruta(ident).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def guardar(g: dict) -> dict:
    CARPETA.mkdir(parents=True, exist_ok=True)
    g["actualizado"] = time.time()
    temporal = _ruta(g["id"]).with_suffix(".tmp")
    temporal.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporal, _ruta(g["id"]))
    return g


def todos(tipo: str | None = None) -> list[dict]:
    """Del más reciente al más viejo."""
    hallados = [leer(f.stem) for f in CARPETA.glob("*.json")] if CARPETA.is_dir() else []
    return sorted((g for g in hallados if g and tipo in (None, g["tipo"])), key=lambda g: -g["actualizado"])


def _nuevo(tipo: str, titulo: str) -> dict:
    return {"id": uuid.uuid4().hex[:8], "tipo": tipo, "titulo": titulo, "creado": time.time()}


def _titulo(texto, tipo: str) -> str:
    return " ".join(str(texto or "").split())[:80] or ("Lista" if tipo == "lista" else "Diagrama")


def _por_titulo(titulo: str, tipo: str) -> dict | None:
    return next((g for g in todos(tipo) if normal(g["titulo"]) == normal(titulo)), None)


def _mejor(texto: str, opciones: list, nombre) -> object | None:
    """La opción que él nombró, aunque no la diga igual: idéntica, contenida o la que comparte más palabras."""
    n = normal(str(texto)).strip(" .,;«»\"'")
    if not n:
        return None
    claves = raices(n) - GENERICAS
    for prueba in (lambda o: normal(nombre(o)) == n, lambda o: re.search(rf"\b{re.escape(n)}\b", normal(nombre(o)))):
        if hallada := next((o for o in opciones if prueba(o)), None):
            return hallada
    puntos = [(len(claves & raices(nombre(o))) / len(claves), -i) for i, o in enumerate(opciones)] if claves else []
    mejor = max(puntos, default=(0, 0))
    return opciones[-mejor[1]] if mejor[0] > 0.5 else None


def buscar(nombre: str | None, tipo: str | None = None) -> dict | None:
    """Por id o por nombre; sin nombre (o «la lista», «el diagrama»), lo último que se tocó."""
    cosas = todos(tipo)
    if not set(re.findall(r"\w+", normal(nombre or ""))) - SIN_NOMBRE:
        return cosas[0] if cosas else None
    return next((g for g in cosas if g["id"] == str(nombre).strip("# ")), None) or _mejor(nombre, cosas, lambda g: g["titulo"])


def borrar(ident: str) -> bool:
    existe = _ruta(ident).exists()
    _ruta(ident).unlink(missing_ok=True)
    return existe


# ---------- listas ----------
def _textos(valor) -> list[str]:
    """Las IAs mandan a veces un texto con comas o renglones en vez de un arreglo."""
    if isinstance(valor, str):
        valor = valor.splitlines() if "\n" in valor else valor.split(",")
    limpios = (re.sub(r"^\s*(?:[-*•]|\d+[.)]|\[.?\])\s+", "", " ".join(str(v).split())).strip() for v in valor or [])
    return [t[:MAX_TEXTO] for t in limpios if t]


def _agregar(g: dict, textos) -> list[str]:
    ya = {normal(i["texto"]) for i in g["items"]}
    nuevos = [t for t in dict.fromkeys(_textos(textos)) if normal(t) not in ya][:MAX_ITEMS - len(g["items"])]
    g["items"] += [{"id": uuid.uuid4().hex[:6], "texto": t, "hecho": False} for t in nuevos]
    return nuevos


def crear_lista(titulo: str, items=None) -> tuple[dict, bool]:
    """(lista, si es nueva). Pedir otra vez la misma no la duplica: le suma lo que falte."""
    titulo = _titulo(titulo, "lista")
    g = _por_titulo(titulo, "lista")
    nueva = g is None
    g = g or {**_nuevo("lista", titulo), "items": []}
    _agregar(g, items)
    return guardar(g), nueva


def editar(ident: str, datos: dict) -> dict | None:
    """Lo que se cambia a mano en la página. None si no existe."""
    g, accion = leer(ident), datos.get("accion")
    if not g:
        return None
    texto = " ".join(str(datos.get("texto", "")).split())[:MAX_TEXTO]
    if accion == "deshacer" and g.get("anteriores"):
        g["html"] = g["anteriores"].pop()
    elif accion == "titulo":
        g["titulo"] = _titulo(texto, g["tipo"]) if texto else g["titulo"]
    elif g["tipo"] == "lista":
        item = next((i for i in g["items"] if i["id"] == datos.get("item")), None)
        if accion == "agregar" and texto:
            _agregar(g, [texto])
        elif accion == "marcar" and item:
            item["hecho"] = bool(datos.get("hecho"))
        elif accion == "texto" and item and texto:
            item["texto"] = texto
        elif accion == "quitar" and item:
            g["items"].remove(item)
        elif accion == "quitar_hechos":
            g["items"] = [i for i in g["items"] if not i["hecho"]]
        else:
            return g
    else:
        return g
    return guardar(g)


# ---------- visuales ----------
def guardar_visual(titulo: str, html: str, ident: str | None = None) -> dict:
    titulo = _titulo(titulo, "visual")
    g = (leer(ident) if ident else None) or _por_titulo(titulo, "visual")
    if g and g["tipo"] == "visual":  # la versión de antes se queda dentro, por si el cambio no gustó
        g["anteriores"] = (g.get("anteriores", []) + [g["html"]])[-3:]
        return guardar({**g, "titulo": titulo, "html": html})
    return guardar({**_nuevo("visual", titulo), "html": html})


def texto_plano(codigo: str) -> str:
    sin = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", codigo or "", flags=re.S | re.I)
    return " ".join(html_.unescape(re.sub(r"<[^>]+>", " · ", sin)).replace("·", " · ").split()).replace("· ·", "·").strip(" ·")


CSP = ("sandbox allow-scripts; default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data: blob:; font-src data:")


def documento(g: dict) -> str:
    """La página del dibujo, con la plantilla. Se sirve con CSP: aislada, sin red ni acceso a JARVIS."""
    css = (config.WEB / "lienzo.css").read_text(encoding="utf-8")
    flecha = ('<svg width="0" height="0" style="position:absolute"><defs><marker id="flecha" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
              'markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#a9bed4"/></marker></defs></svg>')
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<style>{css}</style></head><body>{flecha}<main class="lienzo-contenido">{g["html"]}</main></body></html>')


# ---------- lo que JARVIS sabe ----------
def _cuando(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return d.strftime("hoy %H:%M" if d.date() == datetime.now().date() else "%d/%m")


def detalle(g: dict, maximo: int = 1200) -> str:
    if g["tipo"] == "lista":
        hechas = sum(i["hecho"] for i in g["items"])
        cuerpo = " · ".join(f"[{'x' if i['hecho'] else ' '}] {i['texto']}" for i in g["items"]) or "(vacía)"
        return f"Lista «{g['titulo']}» ({hechas} de {len(g['items'])} hechas, {_cuando(g['actualizado'])}): {cuerpo}"[:maximo]
    return f"Diagrama «{g['titulo']}» ({_cuando(g['actualizado'])}), dice: {texto_plano(g['html'])}"[:maximo]


def instruccion(consulta: str = "") -> str:
    from . import analisis

    cosas = todos()
    claves = raices(consulta) - GENERICAS
    nombradas = [g for g in cosas if claves & (raices(g["titulo"]) - GENERICAS)][:3]
    enteras = nombradas + [g for g in cosas[:1] if g not in nombradas and time.time() - g["actualizado"] < RECIENTE]
    otras = [f"{'lista' if g['tipo'] == 'lista' else 'diagrama'} «{g['titulo']}»" for g in cosas if g not in enteras]
    otras += [f"tablero de análisis «{t['titulo']}»" for t in analisis.todos()[:6] if t["nodos"]]
    if not enteras and not otras:
        return ""
    lineas = [f"- {detalle(g)}" for g in enteras]
    if otras:
        lineas.append("- También guardado: " + ", ".join(otras[:15]))
    return ("\n\nLO QUE TIENE GUARDADO (él también lo cambia a mano: esto es lo que vale ahora, no lo que se dijo en la charla;"
            " las cifras de un diagrama son de cuando se dibujó):\n"
            + "\n".join(lineas))


# ---------- herramientas ----------
async def mostrar(ctx, g: dict):
    if ctx.difundir:
        await ctx.difundir({"type": "guardado_mostrar", "id": g["id"], "titulo": g["titulo"]})


ITEMS = {"type": "string"}


@herramienta("lista_crear", "Crea una lista con casillas, la muestra y queda guardada: compras, ideas, qué llevar, pasos… Para «hazme una lista de…». "
             "Lo que tiene fecha va en calendario_agregar.",
             {"titulo": P("string", "Nombre corto: «Compras», «Maleta»"), "items": P("array", "Los elementos, uno por uno", items=ITEMS)}, ["titulo"])
async def lista_crear(ctx, titulo, items=None):
    g, nueva = crear_lista(titulo, items)
    await mostrar(ctx, g)
    return ("Creada y en pantalla. " if nueva else "Ya existía: le sumé lo que faltaba y la mostré. ") + detalle(g) + " No la leas entera: dilo en una frase."


@herramienta("lista_cambiar", "Cambia una lista guardada: agrega, marca como hecho («ya compré la leche»), desmarca, quita o renombra.",
             {"lista": P("string", "Nombre de la lista (vacío = la última)"), "agregar": P("array", "Elementos nuevos", items=ITEMS),
              "marcar": P("array", "Los que ya están hechos", items=ITEMS), "desmarcar": P("array", "Los que vuelven a faltar", items=ITEMS),
              "quitar": P("array", "Los que se borran de la lista", items=ITEMS), "titulo": P("string", "Nombre nuevo, si pide cambiarlo")})
async def lista_cambiar(ctx, lista=None, agregar=None, marcar=None, desmarcar=None, quitar=None, titulo=None):
    g = buscar(lista, "lista")
    if not g:
        nombres = ", ".join(f"«{x['titulo']}»" for x in todos("lista"))
        return f"No cambié nada: no hay ninguna lista «{lista or ''}». " + (f"Están: {nombres}." if nombres else "Puedes crearla con lista_crear.")
    hechos, faltan = [], []
    for accion, pedidos in (("marqué", marcar), ("desmarqué", desmarcar), ("quité", quitar)):
        for texto in _textos(pedidos):
            item = _mejor(texto, g["items"], lambda i: i["texto"])
            if not item:
                faltan.append(texto)
                continue
            if accion == "quité":
                g["items"].remove(item)
            else:
                item["hecho"] = accion == "marqué"
            hechos.append(f"{accion} «{item['texto']}»")
    if agregar:
        nuevos = _agregar(g, agregar)
        hechos += [f"agregué «{t}»" for t in nuevos] or ["eso ya estaba"]
    if titulo:
        g["titulo"] = _titulo(titulo, "lista")
        hechos.append("la renombré")
    if hechos:
        guardar(g)
    return ((", ".join(hechos) or "No cambié nada") + "." + (f" No encontré: {', '.join(faltan)}." if faltan else "") + f" Ahora: {detalle(g)}")


@herramienta("guardado_abrir", "Muestra en pantalla una lista o un diagrama guardado: «abre la lista de compras», «muéstrame el diagrama de…».",
             {"nombre": P("string", "Su nombre (vacío = lo último)")})
async def guardado_abrir(ctx, nombre=None):
    g = buscar(nombre)
    if not g:
        return f"No hay nada guardado con el nombre «{nombre or ''}». Míralo todo con guardados."
    await mostrar(ctx, g)
    return f"En pantalla. {detalle(g)}"


@herramienta("guardado_leer", "Lee completo algo guardado, sin mostrarlo. De un diagrama da su HTML: úsala antes de cambiarlo con mostrar_visual.",
             {"nombre": P("string", "Su nombre (vacío = lo último)")})
async def guardado_leer(ctx, nombre=None):
    g = buscar(nombre)
    if not g:
        return f"No hay nada guardado con el nombre «{nombre or ''}»."
    return detalle(g, 12000) if g["tipo"] == "lista" else f"Diagrama «{g['titulo']}» (id {g['id']}):\n{g['html'][:20000]}"


@herramienta("guardados", "Abre la página con todas las listas, diagramas y tableros guardados, y dice cuáles son.")
async def guardados(ctx):
    if ctx.difundir:
        await ctx.difundir({"type": "guardado_mostrar", "id": "", "titulo": "Guardados"})
    return "\n".join(f"- {detalle(g, 160)}" for g in todos()[:20]) or "Todavía no hay listas ni diagramas guardados."


@herramienta("guardado_borrar", "Borra del todo una lista o un diagrama guardado.", {"nombre": P("string", "Su nombre")}, ["nombre"], peligrosa=True)
async def guardado_borrar(ctx, nombre):
    g = buscar(nombre) if raices(nombre or "") - GENERICAS or leer(str(nombre)) else None  # nunca «lo último» por adivinar
    if not g:
        return f"No borré nada: dime el nombre exacto. Hay: {', '.join('«' + x['titulo'] + '»' for x in todos()[:15]) or 'nada guardado'}."
    borrar(g["id"])
    return f"Borré {'la lista' if g['tipo'] == 'lista' else 'el diagrama'} «{g['titulo']}»."
