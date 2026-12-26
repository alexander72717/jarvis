"""Modo exposición: el celular pasa las diapositivas del PC, lleva el tiempo y vibra al acabarse.

Las teclas salen por el control remoto (y solo si está prendido). Mientras dura, el PC no se duerme ni saca notificaciones;
si el celular deja de dar señales 90 segundos, todo vuelve a como estaba.
"""
import asyncio
import ctypes
import logging
import threading
import time

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from .. import config, control_remoto, enfoque, extras
from ..herramientas import P, herramienta

log = logging.getLogger("jarvis.expo")
SIN_SENALES = 90
# lo único que esta página puede teclear. «recargar» es F5; la B oscurece la pantalla en PowerPoint y en Presentaciones de Google
TECLAS = {"siguiente": {"t": "tecla", "v": "derecha"}, "anterior": {"t": "tecla", "v": "izquierda"}, "empezar": {"t": "atajo", "v": "recargar"},
          "terminar": {"t": "tecla", "v": "esc"}, "negra": {"t": "tecla", "v": "negra"}}


def _despierto(si: bool):
    """Pide a Windows no apagar la pantalla ni dormirse. Vale para el hilo que lo pide: por eso lo lleva Sesion."""
    if config.ES_WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if si else 0x80000000)  # CONTINUOUS | SYSTEM | DISPLAY


class Sesion:
    """Una exposición en curso: un hilo que mantiene el PC despierto hasta que se termine o falten los latidos."""
    def __init__(self):
        self.candado = threading.Lock()
        self.hilo: threading.Thread | None = None
        self.fin = threading.Event()
        self.visto = 0.0

    def activa(self) -> bool:
        return bool(self.hilo and self.hilo.is_alive() and not self.fin.is_set())

    def empezar(self, minutos: int):
        """También es el latido: si se había vencido (el celular estuvo bloqueado un rato), arranca de nuevo."""
        with self.candado:
            self.visto = time.monotonic()
            if self.activa():
                return
            if self.hilo:
                self.hilo.join(5)  # que la anterior alcance a dejar todo como estaba
            self.fin = threading.Event()
            self.hilo = threading.Thread(target=self._cuidar, args=(self.fin, minutos), daemon=True)
            self.hilo.start()

    def terminar(self):
        self.fin.set()

    def _cuidar(self, fin: threading.Event, minutos: int):
        nuestro = None
        try:
            _despierto(True)
            try:
                if not enfoque.activo():  # si él ya estaba en enfoque, ese es suyo y no se toca
                    enfoque.empezar(minutos + 60)  # con margen: que no anuncie que acabó en plena exposición
                    nuestro = enfoque._estado().get("hasta")
            except OSError as e:  # sin poder callar a Windows, la exposición sigue
                log.warning("no pude silenciar las notificaciones: %s", e)
            while not fin.wait(min(5, SIN_SENALES / 3)) and time.monotonic() - self.visto < SIN_SENALES:
                _despierto(True)
        finally:
            fin.set()
            _despierto(False)
            if nuestro and enfoque._estado().get("hasta") == nuestro:
                enfoque.terminar()


SESION = Sesion()


def _minutos(valor) -> int:
    try:
        return max(1, min(int(float(valor)), 180))
    except (TypeError, ValueError, OverflowError):
        return 10


@herramienta("modo_exposicion", "Abre los botones grandes para pasar las diapositivas del PC desde el celular, con cronómetro: «voy a exponer», «quiero pasar las "
             "diapositivas con el celular».", {"minutos": P("integer", "Cuánto dura la exposición (por defecto 10)")}, solo_pc=True,
             palabras=("exposicion", "exponer", "diapositiva", "presentacion", "powerpoint", "sustentar", "sustentacion"))
async def modo_exposicion(ctx, minutos=10):
    n = _minutos(minutos)
    await extras.mostrar_pagina(ctx, PAGINA["titulo"], f"/expo?minutos={n}")
    if not control_remoto.activo():
        return "Está lista la página, pero para mandar las teclas hace falta el control remoto. Ofrécele prenderlo con interruptor_control_remoto."
    return f"Lista, con {n} minutos. Se usa desde el celular: en la app, Todo lo que sabe hacer, Exposición. En el PC deja la presentación al frente."


# ---------- página ----------
PAGINA = {"titulo": "Exposición", "ruta": "/expo", "icono": "🎤", "que": "Pasa las diapositivas con el celular, con cronómetro que vibra.",
          "frases": ["Voy a exponer 10 minutos", "Quiero pasar las diapositivas con el celular"]}
rutas = APIRouter()


@rutas.get("/expo")
async def pagina():
    return FileResponse(config.WEB / "expo.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/expo")
async def api_estado():
    return {"control": control_remoto.activo(), "activa": SESION.activa()}


@rutas.post("/api/expo")
async def api_accion(datos: dict):
    accion = datos.get("accion")
    if not isinstance(accion, str) or accion not in (*TECLAS, "latido"):
        return JSONResponse({"error": "Ese botón no existe."}, 400)
    if accion == "terminar":  # aunque hayan apagado el control a mitad, el PC tiene que volver a lo normal
        SESION.terminar()
    if not control_remoto.activo():
        return JSONResponse({"error": "El control remoto está apagado en el PC.", "control": False}, 409)
    if accion in ("empezar", "latido"):
        await asyncio.to_thread(SESION.empezar, _minutos(datos.get("minutos")))
    if accion in TECLAS:
        await asyncio.to_thread(control_remoto.accion, TECLAS[accion])
    return {"control": True, "activa": SESION.activa()}
