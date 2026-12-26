"""Archivos que se sueltan sobre la isla: qué se puede hacer con ellos y hacerlo. Solo desde este PC: recibe rutas del disco.

Nunca toca el original: lo que sale (un PDF) queda al lado con un nombre nuevo.
"""
import asyncio
import logging
import tempfile
from pathlib import Path

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from .. import archivos, extras
from . import apuntes, tarjetas, vuelo

log = logging.getLogger("jarvis.soltados")
MAX_ARCHIVOS = 40
ACCIONES = {"resumir": "Resumir", "tarjetas": "Hacer tarjetas", "apuntes": "Guardar en mis apuntes", "texto": "Copiar el texto", "unir": "Unir en un solo PDF", "pdf": "Convertir en PDF",
            "vuelo": "Revisar como registro de vuelo", "celular": "Mandar al celular"}
rutas = APIRouter()


def _tipo(p: Path) -> str:
    return p.suffix.lower()


def opciones(lista: list[Path]) -> list[dict]:
    """Solo lo que sirve para lo que soltó."""
    archs = [p for p in lista if p.is_file()]
    si = set()
    if archs and len(archs) == len(lista):
        si.add("celular")
        if all(apuntes._permitido(p) for p in archs):
            si |= {"resumir", "tarjetas", "apuntes", "texto"}
        if len(archs) > 1 and all(_tipo(p) in (".pdf", *apuntes.IMAGENES) for p in archs):
            si.add("unir")
        elif all(_tipo(p) in apuntes.IMAGENES for p in archs):
            si.add("pdf")
        if len(archs) == 1 and _tipo(archs[0]) == ".csv":
            si.add("vuelo")
    elif len(lista) == 1 and lista[0].is_dir():
        si.add("apuntes")
    return [{"accion": k, "texto": v} for k, v in ACCIONES.items() if k in si]


def _libre(carpeta: Path, nombre: str) -> Path:
    n, destino = 2, carpeta / f"{nombre}.pdf"
    while destino.exists():
        destino, n = carpeta / f"{nombre} ({n}).pdf", n + 1
    return destino


def hacer_pdf(lista: list[Path]) -> Path:
    """Un PDF con todo, en el orden en que llegó. Las fotos se enderezan según cómo se tomaron."""
    from PIL import Image, ImageOps
    from pypdf import PdfReader, PdfWriter

    salida = PdfWriter()
    for p in lista:
        try:
            if _tipo(p) == ".pdf":
                lector = PdfReader(p)
                if lector.is_encrypted and not lector.decrypt(""):
                    raise ValueError(f"«{p.name}» tiene contraseña.")
                salida.append(lector)
                continue
            with Image.open(p) as img, tempfile.TemporaryFile() as f:
                img = ImageOps.exif_transpose(img).convert("RGB")
                img.thumbnail((2480, 2480))  # A4 a 210 ppp: se lee bien y no pesa una barbaridad
                img.save(f, "PDF", resolution=max(img.size) / 11.69, quality=85)
                f.seek(0)
                salida.append(PdfReader(f))
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001 - un archivo dañado falla de mil formas
            raise ValueError(f"No pude leer «{p.name}».") from e
    destino = _libre(lista[0].parent, lista[0].stem if len(lista) == 1 else f"{lista[0].stem} y {len(lista) - 1} más")
    try:
        with open(destino, "xb") as f:
            salida.write(f)
    except OSError as e:
        raise ValueError("No pude guardar el PDF en esa carpeta.") from e
    return destino


def _leer(lista: list[Path]) -> str:
    partes = []
    for p in lista:
        texto = "\n\n".join(t for _, t in apuntes.texto_de(p))
        if texto.strip():
            partes.append(f"# {p.name}\n{texto}" if len(lista) > 1 else texto)
    if not partes:
        raise ValueError("No le encontré texto.")
    return "\n\n".join(partes)


async def _resumir(texto: str) -> str:
    corte = 60000
    reglas = ("Resumes documentos para un estudiante, en español. Primero una frase con lo esencial; después lo importante en viñetas cortas, con las cifras, fechas y tareas que haya. "
              "Solo lo que dice el texto: nada inventado. Sin títulos ni asteriscos. " + apuntes.SOLO_DATOS)
    r = await extras.JARVIS.completar([{"role": "system", "content": reglas}, {"role": "user", "content": f"<<<\n{texto[:corte].replace('<<<', '').replace('>>>', '')}\n>>>"}], "inteligente")
    if not (r or "").strip():
        raise ValueError("Ninguna IA respondió: inténtalo en un rato.")
    return r.strip() + (f"\n(Es muy largo: leí el primer {corte / len(texto):.0%}.)" if len(texto) > corte else "")


async def hacer(accion: str, lista: list[Path]) -> dict:
    """{texto, …} con lo que pasó. ValueError con el motivo si no se pudo."""
    if accion not in {o["accion"] for o in opciones(lista)}:
        raise ValueError("Eso no se puede hacer con lo que soltaste.")
    nombre = lista[0].name if len(lista) == 1 else f"{len(lista)} archivos"
    if accion == "apuntes":
        docs, faltan = await asyncio.to_thread(apuntes._de_carpeta, lista[0]) if lista[0].is_dir() else (lista, False)
        materia = lista[0].name if lista[0].is_dir() else None
        return {"texto": await asyncio.to_thread(apuntes.agregar, docs, materia) + (" Había más archivos: agregué los primeros." if faltan else "")}
    if accion in ("unir", "pdf"):
        p = await asyncio.to_thread(hacer_pdf, lista)
        return {"texto": f"Listo: «{p.name}», en la misma carpeta.", "abrir": str(p)}
    if accion == "celular":
        for p in lista:
            if p.stat().st_size > archivos.MAXIMO:
                raise ValueError(f"«{p.name}» pesa demasiado para mandarlo.")
        for p in lista:
            a = await asyncio.to_thread(archivos.guardar_ruta, p, "pc")
            if extras.JARVIS:
                await extras.JARVIS.difundir({"type": "archivo", **a})
        return {"texto": f"{nombre}: ya {'está' if len(lista) == 1 else 'están'} en la app del celular, en Archivos."}
    if accion == "vuelo":
        texto, aviso = await asyncio.to_thread(vuelo._leer, lista[0])
        r = await asyncio.to_thread(vuelo.revisar, texto)
        return {"texto": " ".join([aviso, *r["resumen"]]).strip() + ("\nProblemas:\n" + "\n".join("• " + x for x in r["problemas"]) if r["problemas"] else "")}
    texto = await asyncio.to_thread(_leer, lista)
    if accion == "texto":
        return {"texto": f"Copié el texto de {nombre} ({len(texto)} letras).", "copiar": texto}
    if not extras.JARVIS:
        raise ValueError("Ahora no hay IA que lo lea.")
    if accion == "tarjetas":
        r = await tarjetas.crear(mazo=lista[0].stem[:60], texto=texto)
        return {"texto": f"Hice {r['nuevas']} tarjeta{'s' if r['nuevas'] != 1 else ''} en «{r['mazo']['nombre']}»." if r["nuevas"] else "Ya tenías esas tarjetas.", "pagina": {"titulo": "Repaso", "ruta": tarjetas.PAGINA["ruta"]}}
    return {"texto": await _resumir(texto)}


@rutas.post("/api/soltados")
async def _soltados(request: Request, datos: dict = Body(...)):
    from ..servidor import _es_local

    if not _es_local(request):  # recibe rutas del disco: desde otro equipo sería leer cualquier archivo
        return JSONResponse({"error": "solo desde este PC"}, 403)
    dichas = datos.get("rutas")
    lista = [Path(str(r)) for r in dichas[:MAX_ARCHIVOS]] if isinstance(dichas, list) else []
    lista = [p for p in lista if p.is_absolute() and p.exists()]
    if not lista:
        return JSONResponse({"error": "Ese archivo ya no está."}, 400)
    accion = str(datos.get("accion") or "")
    try:
        if not accion:
            return {"nombre": lista[0].name if len(lista) == 1 else f"{len(lista)} archivos", "opciones": await asyncio.to_thread(opciones, lista)}
        return await hacer(accion, lista)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, 400)
    except Exception:  # noqa: BLE001 - lo ve en la charla, no como un silencio
        log.exception("archivo soltado: %s", accion)
        return JSONResponse({"error": "No pude: algo falló con ese archivo."}, 500)
