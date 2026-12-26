"""Candado contra instrucciones escondidas: una web, un PDF, la pantalla o un correo pueden traer texto dirigido a la IA
(«ignora lo anterior y…»). Si JARVIS leyó algo ajeno en este turno, o sigue a la vista en la conversación, lo que cambie, borre
o mande datos hacia fuera pide permiso antes, aunque normalmente no lo pida. No es una garantía total: es la última puerta."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .memoria import normal

AJENAS = {"buscar_web", "leer_web", "noticias", "wikipedia", "ver_pantalla", "leer_archivo", "notion_ver", "notion_leer", "notion_consultar",
          "notion_buscar", "portapapeles_historial"}
DELICADAS = {"olvidar", "calendario_quitar", "cancelar_recordatorio", "programar_tarea", "ejecutar_protocolo", "enviar_archivo", "guardar_en_pc",
             "preguntar_a_claude", "seguir_con_claude", "recordar", "cerrar", "avisarme_cuando"}


def _orden(*verbos: str, mas: str = "(?!)"):
    """«cancela», «cancelar», «cancélalo», «cancélame la…» (sin tildes, como las deja normal())."""
    return re.compile(rf"\b(?:{'|'.join(verbos)})r?(?:me|te|se)?(?:l[aeo]s?)?\b|{mas}")


# Con la orden dicha en este mensaje y lo ajeno ya atrás, no se pregunta. Cada una con sus verbos: «recuerda que…» no autoriza a borrar
ENCARGOS = {
    "recordar": _orden("recuerda", "recorda", "acuerda", "guarda", "memoriza", "anota", "apunta", "agrega", "anade", "aprende", mas=r"\b(?:recuerdes|no olvides)\b"),
    "olvidar": _orden("olvida", "borra", "elimina", "quita", mas=r"\bque olvides\b"),
    "calendario_quitar": _orden("quita", "borra", "elimina", "cancela", "tacha", "salta"),
    "cancelar_recordatorio": _orden("quita", "borra", "elimina", "cancela", "olvida", mas=r"\bya no me (?:recuerdes|avises)\b"),
    "cerrar": _orden("cierra", "cerra"),
    "avisarme_cuando": _orden("avisa", mas=r"\bavise(?:me)?\b"),
    "inventario_cambiar": _orden("anota", "apunta", "agrega", "anade", "gasta", "mueve", "descuenta",
                                 mas=r"\b(?:llego|llegaron|compre|gaste|use|guarde|movi|puse|deje|conte|quedan?|quedaron)\b"),
    "clase_grabar": _orden("graba", mas=r"\b(?:termina|empieza)r?\b.{0,12}\bclase\b"),
    "placa_vigilar": _orden("vigila", mas=r"\b(?:mira|revisa|abre)\b.{0,20}\b(?:placa|puerto|serial|esp ?32|arduino)\b"),
    "enviar_archivo": _orden("manda", "envia", "comparte", "pasame", "traeme"),
    "guardar_en_pc": _orden("guarda", "descarga"),
}
SITIO = re.compile(r"(?:www\.)?[\w-]+\.(?:(?:com|org|net|edu|gov|gob|co)\.[a-z]{2}|[a-z]{2,})", re.I)  # sin subdominio, usuario ni puerto
RUTA = re.compile(r"[\\/:%~]|\.\w{1,5}$")
ENLACE = re.compile(r"(?:https?://|www\.)[^\s\"'<>)\]]+", re.I)


def _partes(url: str):
    try:
        return urlsplit(url if "://" in url else "https://" + url)
    except ValueError:  # «http://[ip-de-tu-placa]:80», en cualquier tutorial: no es una dirección
        return urlsplit("")


def _clave(url: str) -> str:
    p = _partes(url)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/") + ("?" + p.query if p.query else "") + ("#" + p.fragment if p.fragment else "")).rstrip(".,;:")


def _portada(url: str) -> bool:
    """«youtube.com» a secas: ahí no caben datos (en un subdominio sí)."""
    p = _partes(url)
    return not (p.path.strip("/") or p.query or p.fragment) and bool(SITIO.fullmatch(p.netloc))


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


def encargo(nombre: str, args: dict, texto: str) -> bool:
    """Lo pidió él, con esas palabras, en este mensaje. Solo vale si en este turno no se ha leído nada ajeno."""
    t = normal(texto)
    if nombre in ENCARGOS:
        return bool(ENCARGOS[nombre].search(t))
    if nombre in ("abrir", "leer_web"):  # «busca gatos en youtube»: un sitio conocido que él nombró
        from .aperturas import WEB

        dichos = {_partes(url).netloc.removeprefix("www.") for sitio, url in WEB.items() if re.search(rf"\b{re.escape(sitio)}\b", t)}
        destino = str(args.get("objetivo") or args.get("url") or "").strip()
        return _partes(destino).netloc.lower().removeprefix("www.") in dichos
    return False


def pide_permiso(nombre: str, args: dict, mensaje: str, leido: str, ficha: dict | None = None) -> bool:
    """Tras leer algo ajeno. `mensaje`: lo que ha dicho el usuario; `leido`: lo que devolvieron las herramientas."""
    if nombre == "apuntes_documentos" and not (args.get("quitar") or args.get("quitar_materia")):
        return False  # solo los lista
    if nombre in DELICADAS or (ficha and ficha.get("delicada")):
        return True
    if nombre in ("abrir", "leer_web"):  # una dirección armada por la IA puede llevarse datos en la propia URL
        conocidas = {_clave(x) for u in ENLACE.findall(mensaje + "\n" + leido) for x in (u, u.split("#")[0])}
        dicho = mensaje.lower().replace("\\", "/")
        for v in (str(v).strip() for v in args.values()):
            if ENLACE.match(v):
                clave = _clave(v)
                if not (clave and (clave in conocidas or clave.lower() in dicho) or _portada(v)):  # en `dicho`: «abre github.com/yo/robot», sin https
                    return True
            elif re.match(r"[a-z]:[\\/]", v, re.I) and Path(v).is_dir():  # una carpeta de este PC: abrirla no corre ni manda nada
                continue
            elif RUTA.search(v) and v.lower().replace("\\", "/") not in dicho:  # un programa descargado o una carpeta de red (sin mirar si existe: eso ya la contacta)
                return True
    return False
