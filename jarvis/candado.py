"""Candado contra instrucciones escondidas: una web, un PDF, la pantalla o un correo pueden traer texto dirigido a la IA
(«ignora lo anterior y…»). Si JARVIS leyó algo ajeno en este turno, o sigue a la vista en la conversación, lo que cambie, borre
o mande datos hacia fuera pide permiso antes, aunque normalmente no lo pida. No es una garantía total: es la última puerta."""
import json
import re
from urllib.parse import urlsplit

AJENAS = {"buscar_web", "leer_web", "noticias", "wikipedia", "ver_pantalla", "leer_archivo", "notion_ver", "notion_leer", "notion_consultar",
          "notion_buscar", "portapapeles_historial"}
DELICADAS = {"olvidar", "calendario_quitar", "cancelar_recordatorio", "programar_tarea", "ejecutar_protocolo", "enviar_archivo", "guardar_en_pc",
             "preguntar_a_claude", "seguir_con_claude", "recordar", "cerrar", "avisarme_cuando"}
ENCARGOS = {"recordar", "olvidar", "calendario_quitar", "cancelar_recordatorio"}  # con la orden dicha en este mensaje y lo ajeno ya atrás, no se pregunta
RUTA = re.compile(r"[\\/:%~]|\.\w{1,5}$")
ENLACE = re.compile(r"(?:https?://|www\.)[^\s\"'<>)\]]+", re.I)


def _partes(url: str):
    return urlsplit(url if "://" in url else "https://" + url)


def _clave(url: str) -> str:
    p = _partes(url)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/") + ("?" + p.query if p.query else "") + ("#" + p.fragment if p.fragment else "")).rstrip(".,;:")


def _portada(url: str) -> bool:
    """«youtube.com» a secas: ahí no caben datos (en un subdominio sí)."""
    p = _partes(url)
    return not (p.path.strip("/") or p.query or p.fragment) and p.netloc.lower().removeprefix("www.").count(".") <= 1


def es_ajena(nombre: str, args: dict, ficha: dict | None = None) -> bool:
    return nombre in AJENAS or bool(ficha and ficha.get("ajeno")) or (nombre == "portapapeles" and args.get("accion") != "escribir")


def a_la_vista(historial: list[dict], fichas: dict) -> str:
    """Lo ajeno de turnos anteriores que la IA todavía ve: «en el próximo mensaje haz…» también es una instrucción escondida."""
    llamadas, leido = {}, ""
    for m in historial:
        for c in m.get("tool_calls") or []:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            llamadas[c["id"]] = (c["function"]["name"], args if isinstance(args, dict) else {})
        if m["role"] == "tool" and (hecha := llamadas.get(m.get("tool_call_id"))) and es_ajena(*hecha, fichas.get(hecha[0])):
            leido += "\n" + str(m["content"])
    return leido


def pide_permiso(nombre: str, args: dict, mensaje: str, leido: str, ficha: dict | None = None) -> bool:
    """Tras leer algo ajeno. `mensaje`: lo que ha dicho el usuario; `leido`: lo que devolvieron las herramientas."""
    if nombre in DELICADAS or (ficha and ficha.get("delicada")):
        return True
    if nombre in ("abrir", "leer_web"):  # una dirección armada por la IA puede llevarse datos en la propia URL
        conocidas = {_clave(x) for u in ENLACE.findall(mensaje + "\n" + leido) for x in (u, u.split("#")[0])}
        dicho = mensaje.lower().replace("\\", "/")
        for v in (str(v).strip() for v in args.values()):
            if ENLACE.match(v):
                if _clave(v) not in conocidas and not _portada(v):
                    return True
            elif RUTA.search(v) and v.lower().replace("\\", "/") not in dicho:  # un programa descargado o una carpeta de red (sin mirar si existe: eso ya la contacta)
                return True
    return False
