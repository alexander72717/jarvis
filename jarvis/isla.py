"""La isla de arriba al centro de la pantalla (la dibuja scripts/jarvis_lateral.pyw): lo que vale la pena ver de un
vistazo. Lo que suena (con su portada y controles), lo próximo de tu día y los avisos de JARVIS.

La música es del PC (controles multimedia de Windows); el calendario y los recordatorios viven en el cerebro.
"""
import base64
import time
from datetime import date, datetime

from . import config

PAUSA_VISIBLE = 10 * 60  # una canción en pausa se sigue mostrando un rato, no para siempre
AVISO_VISIBLE = 12
HORIZONTE = 3 * 3600  # lo que viene en las próximas 3 horas
AVISOS: list[dict] = []
_portadas: dict[tuple, str | None] = {}
_sonaba: dict[tuple, float] = {}


def avisar(texto: str):
    AVISOS.append({"texto": " ".join(texto.split())[:220], "ts": time.time()})
    del AVISOS[:-5]


def agenda(memoria, ahora: float | None = None) -> dict:
    """Lo próximo: un recordatorio o una tarea con hora en las próximas 3 h; si no, cuántas quedan hoy."""
    from . import calendario

    ahora = ahora or time.time()
    hoy = date.fromtimestamp(ahora)
    proximas = [{"texto": r["texto"], "cuando": r["vence"], "tipo": "recordatorio"} for r in memoria.recordatorios()
                if ahora - 60 <= r["vence"] <= ahora + HORIZONTE]
    tareas = [i for i in calendario.del_dia(hoy) if not i["hecha"]]
    for i in tareas:
        if i["hora"]:
            cuando = datetime.combine(hoy, datetime.strptime(i["hora"], "%H:%M").time()).timestamp()
            if ahora - 15 * 60 <= cuando <= ahora + HORIZONTE:
                proximas.append({"texto": i["texto"], "cuando": cuando, "tipo": "tarea"})
    proximas.sort(key=lambda p: p["cuando"])
    return {"proxima": proximas[0] if proximas else None, "pendientes": len(tareas),
            "primera": tareas[0]["texto"] if tareas else None}


async def _portada(s, clave: tuple) -> str | None:
    if clave in _portadas:
        return _portadas[clave]
    imagen = None
    try:
        from winrt.windows.storage.streams import DataReader

        p = await s.try_get_media_properties_async()
        if p.thumbnail:
            flujo = await p.thumbnail.open_read_async()
            lector = DataReader(flujo.get_input_stream_at(0))
            await lector.load_async(flujo.size)
            datos = bytearray(flujo.size)
            lector.read_bytes(datos)
            imagen = base64.b64encode(bytes(datos)).decode()
    except Exception:  # noqa: BLE001 - sin portada la isla igual funciona
        imagen = None
    if len(_portadas) > 30:
        _portadas.clear()
    _portadas[clave] = imagen
    return imagen


async def musica() -> dict | None:
    """Lo que suena; si hay varias, la que está sonando. Una pausa vieja ya no se muestra."""
    if not config.ES_WINDOWS:
        return None
    from .musica import REPRODUCIENDO, _sonando

    ahora = time.time()
    sesiones = [x for x in await _sonando() if x["titulo"] and not x["voz"]]
    for x in sesiones:
        if x["estado"] == REPRODUCIENDO:
            _sonaba[(x["titulo"], x["artista"])] = ahora
    vivas = [x for x in sesiones if x["estado"] == REPRODUCIENDO or ahora - _sonaba.get((x["titulo"], x["artista"]), 0) < PAUSA_VISIBLE]
    if not vivas:
        return None
    x = max(vivas, key=lambda s: (s["estado"] == REPRODUCIENDO, _sonaba.get((s["titulo"], s["artista"]), 0)))
    clave = (x["titulo"], x["artista"])
    app = x["app"].split("!")[-1].split(".")[0].replace("_", " ")
    return {"titulo": x["titulo"], "artista": x["artista"], "app": app, "sonando": x["estado"] == REPRODUCIENDO,
            "portada": await _portada(x["sesion"], clave)}


async def controlar(accion: str) -> bool:
    from .musica import REPRODUCIENDO, _sonando

    sesiones = [x for x in await _sonando() if x["titulo"] and not x["voz"]]
    if not sesiones:
        return False
    s = max(sesiones, key=lambda x: (x["estado"] == REPRODUCIENDO, _sonaba.get((x["titulo"], x["artista"]), 0)))["sesion"]
    metodo = {"pausa": s.try_toggle_play_pause_async, "siguiente": s.try_skip_next_async, "anterior": s.try_skip_previous_async}.get(accion)
    return bool(metodo and await metodo())


async def hablando() -> bool:
    """JARVIS está hablando: su voz suena en Edge como una sesión multimedia más."""
    if not config.ES_WINDOWS:
        return False
    from .musica import REPRODUCIENDO, _sonando

    return any(x["voz"] and x["estado"] == REPRODUCIENDO for x in await _sonando())


def aviso_reciente(ahora: float | None = None) -> str | None:
    ahora = ahora or time.time()
    return AVISOS[-1]["texto"] if AVISOS and ahora - AVISOS[-1]["ts"] < AVISO_VISIBLE else None
