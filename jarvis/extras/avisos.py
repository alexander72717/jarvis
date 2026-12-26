"""Que cualquier programa de este PC avise a la isla cuando termina algo largo (ver scripts/avisar.py).

Solo se acepta desde este mismo PC, uno por segundo, y el texto se muestra tal cual: nunca pasa por la IA.
"""
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .. import extras

rutas = APIRouter()
_ultimo = 0.0


def _limpio(valor, maximo: int) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(valor or "")).split())[:maximo]


@rutas.post("/api/avisar")
async def avisar(request: Request, datos: dict):
    global _ultimo
    from ..servidor import _es_local

    if not _es_local(request):
        return JSONResponse({"error": "solo desde este PC"}, 403)
    texto, titulo = _limpio(datos.get("texto"), 200), _limpio(datos.get("titulo"), 40)
    if not texto:
        return JSONResponse({"error": "falta el texto"}, 400)
    if time.monotonic() - _ultimo < 1:
        return JSONResponse({"error": "un aviso por segundo"}, 429)
    if not extras.JARVIS:
        return JSONResponse({"error": "JARVIS todavía está arrancando"}, 503)
    _ultimo = time.monotonic()
    await extras.JARVIS.avisar(f"{titulo}: {texto}" if titulo else texto)
    return {"ok": True}
