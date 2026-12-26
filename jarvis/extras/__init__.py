"""Funciones que se suman a JARVIS cada una en su archivo, sin tocar el resto.

Un módulo de esta carpeta se carga solo y puede traer:
- herramientas (@herramienta con «palabras»: cuándo se le ofrecen a la IA);
- `rutas`: un APIRouter con sus páginas y su API (quedan detrás del mismo control de acceso que las demás);
- `PAGINA = {"titulo", "ruta", "icono", "que"}`: su sitio en la página «Todo lo que sabe hacer» (/mas);
- `async def tarea(j)`: un vigilante de fondo. `j` es Jarvis (abajo);
- `def instruccion()`: texto que se suma a lo que sabe la IA en cada turno («» si no toca);
- `def a_mano()`: herramientas que la IA debe tener a mano ahora aunque no se nombren;
- `def exige(texto)`: la herramienta con la que hay que responder esto («» si ninguna). Si la IA contesta de memoria, se le devuelve.
Si uno falla al cargar, se anota en el registro y los demás siguen.
"""
import importlib
import logging
import pkgutil
from dataclasses import dataclass

log = logging.getLogger("jarvis.extras")
MODULOS = []


@dataclass
class Jarvis:
    """Lo que un extra puede usar del núcleo."""
    memoria: object
    completar: object  # async (mensajes, nivel="rapido", vision=False) -> texto de una IA
    avisar: object     # async (texto, forzar=False): lo dice en las pantallas y, si no estás, en el celular
    difundir: object   # async (evento): a todas las pantallas
    transcribir: object = None  # async (audio, nombre, pista) -> texto


JARVIS: Jarvis | None = None  # lo pone el servidor al arrancar; antes de eso (pruebas) es None


async def mostrar_pagina(ctx, titulo: str, ruta: str):
    """Abre una página propia de JARVIS: en el visor del PC o en la app del celular, según de dónde se pidió."""
    if ctx.difundir:
        await ctx.difundir({"type": "pagina_mostrar", "titulo": titulo, "ruta": ruta})


def cargar():
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        try:
            MODULOS.append(importlib.import_module(f"{__name__}.{m.name}"))
        except Exception:  # noqa: BLE001 - una función rota no puede dejar a JARVIS sin arrancar
            log.exception("no pude cargar «%s»", m.name)


def instruccion() -> str:
    return "".join(m.instruccion() for m in MODULOS if hasattr(m, "instruccion"))


def exige(texto: str) -> str:
    return next((h for m in MODULOS if hasattr(m, "exige") and (h := m.exige(texto))), "")


def a_mano() -> set:
    return set().union(*(m.a_mano() for m in MODULOS if hasattr(m, "a_mano")))


def paginas() -> list[dict]:
    return [m.PAGINA for m in MODULOS if getattr(m, "PAGINA", None)]
