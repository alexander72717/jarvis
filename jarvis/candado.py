"""Candado contra instrucciones escondidas: una web, un PDF, la pantalla o un correo pueden traer texto dirigido a la IA
(«ignora lo anterior y…»). Si en un turno JARVIS leyó algo ajeno, lo que cambie, borre o mande datos hacia fuera pide permiso
antes, aunque normalmente no lo pida. No es una garantía total: es la última puerta."""
import re
from urllib.parse import urlsplit

AJENAS = {"buscar_web", "leer_web", "noticias", "wikipedia", "ver_pantalla", "leer_archivo", "notion_ver", "notion_leer", "notion_consultar",
          "notion_buscar", "portapapeles_historial"}
DELICADAS = {"olvidar", "calendario_quitar", "cancelar_recordatorio", "programar_tarea", "ejecutar_protocolo", "enviar_archivo", "guardar_en_pc",
             "preguntar_a_claude", "seguir_con_claude", "recordar", "cerrar", "avisarme_cuando"}
ENLACE = re.compile(r"(?:https?://|www\.)[^\s\"'<>)\]]+", re.I)


def _clave(url: str) -> str:
    p = urlsplit(url if "://" in url else "https://" + url)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/") + ("?" + p.query if p.query else "")).rstrip(".,;:")


def es_ajena(nombre: str, args: dict, ficha: dict | None = None) -> bool:
    return nombre in AJENAS or bool(ficha and ficha.get("ajeno")) or (nombre == "portapapeles" and args.get("accion") != "escribir")


def pide_permiso(nombre: str, args: dict, mensaje: str, leido: str, ficha: dict | None = None) -> bool:
    """Tras leer algo ajeno en este turno. `mensaje`: lo que pidió el usuario; `leido`: lo que devolvieron las herramientas."""
    if nombre in DELICADAS or (ficha and ficha.get("delicada")):
        return True
    if nombre in ("abrir", "leer_web"):  # una dirección armada por la IA puede llevarse datos en la propia URL
        conocidas = {_clave(u) for u in ENLACE.findall(mensaje + "\n" + leido)}
        destino = next((str(v) for v in args.values() if ENLACE.search(str(v))), "")
        return bool(destino) and _clave(destino) not in conocidas and bool(urlsplit(destino).query or len(urlsplit(destino).path) > 40)
    return False
