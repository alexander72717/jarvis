"""Modo tutor: JARVIS pregunta en vez de dar la respuesta, o escucha una explicación y busca los huecos (Feynman).

Es un estado en data/tutor.json. Mientras está activo, instruccion() se suma a lo que la IA sabe en cada turno, y se apaga solo a las
2 horas sin que se anote nada: hablar de otra cosa no cuenta como seguir estudiando.
"""
import json
import os
import time

from .. import config, extras
from ..herramientas import P, herramienta
from ..memoria import normal

ARCHIVO = config.DATOS / "tutor.json"
CADUCA = 2 * 3600
MAXIMO = 30
HERRAMIENTAS_TUTOR = {"tutor_anotar", "tutor_terminar", "apuntes_preguntar"}
PAGINA = {"titulo": "Tutor", "ruta": "", "icono": "🎓", "que": "Te guía con preguntas en vez de darte la respuesta, o le explicas tú y encuentra los huecos.",
          "frases": ["Ayúdame a estudiar la segunda ley de Newton sin darme la respuesta", "Te explico yo la fotosíntesis, corrígeme", "Terminemos de estudiar"]}


def _leer() -> dict | None:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _guardar(t: dict):
    temporal = ARCHIVO.with_suffix(".tmp")
    temporal.write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporal, ARCHIVO)


def activo() -> dict | None:
    t = _leer()
    return t if t and not t["terminado"] and time.time() - t["usado"] < CADUCA else None


def instruccion() -> str:
    """Lo que se suma a las instrucciones de la IA mientras hay tutoría (vacío si no)."""
    t = activo()
    if not t:
        return ""
    if t["modo"] == "feynman":
        como = ("Él te lo explica a ti: haz de alumno curioso. No expliques tú. Pregunta por lo que quedó vago, saltado o mal, y pídele un ejemplo o que lo diga más simple. "
                "Si algo está mal, dilo claro y deja que lo corrija antes de corregirlo tú.")
    else:
        como = ("NUNCA des la respuesta ni resuelvas el ejercicio, aunque insista: haz una sola pregunta por turno que lo acerque al paso siguiente. Si se traba, da una pista "
                "pequeña; tras dos pistas sin éxito, explica solo ese paso con otro ejemplo y vuelve al suyo.")
    sabe = f" Ya domina: {', '.join(t['domina'][-8:])}." if t["domina"] else ""
    flojea = f" Flojea en: {', '.join(t['flojea'][-8:])}; vuelve a eso." if t["flojea"] else ""
    return (f"\n\nMODO TUTOR, tema «{t['tema']}». {como} Dos a cuatro frases. Cada vez que acierte un concepto o muestre un hueco llama a tutor_anotar, sin anunciarlo."
            f"{sabe}{flojea} Si pregunta otra cosa que no es del tema, respóndele normal. Si quiere parar, llama a tutor_terminar.")


def a_mano() -> set:
    return HERRAMIENTAS_TUTOR if activo() else set()


def _plano(valor, maximo: int = 100) -> str:
    return " ".join(str(valor or "").split())[:maximo]


@herramienta("tutor_empezar", "Modo tutor: lo guía con preguntas sin darle la respuesta («ayúdame a estudiar…», «sin decirme la respuesta»), o lo escucha explicar y busca huecos («te lo explico yo»).",
             {"tema": P("string", "Qué estudia"), "modo": P("string", "guiado, o feynman si explica él", enum=["guiado", "feynman"])}, ["tema"],
             palabras=("tutor", "feynman", "estudiar ", "estudiemos", "sin darme la respuesta", "sin decirme la respuesta", "te lo explico", "te explico", "tomame la leccion"))
async def tutor_empezar(ctx, tema, modo="guiado"):
    tema = _plano(tema)
    if not tema:
        return "¿Qué tema estudiamos?"
    modo = "feynman" if "feyn" in normal(str(modo)) or "explic" in normal(str(modo)) else "guiado"
    antes = _leer()
    sigue = antes if antes and normal(antes["tema"]) == normal(tema) else None  # el mismo tema otro día: se acuerda de lo que flojeaba
    _guardar({"tema": tema, "modo": modo, "domina": sigue["domina"] if sigue else [], "flojea": sigue["flojea"] if sigue else [], "usado": time.time(), "terminado": False})
    previo = f" La vez pasada flojeaba en: {', '.join(sigue['flojea'])}; empieza por ahí." if sigue and sigue["flojea"] else ""
    if modo == "feynman":
        return f"Modo tutor activo con «{tema}».{previo} Pídele que te lo explique como a alguien que no sabe nada, y luego pregunta por lo que quede flojo."
    return f"Modo tutor activo con «{tema}».{previo} No le expliques nada todavía: hazle una primera pregunta sencilla para ver qué sabe."


@herramienta("tutor_anotar", "En modo tutor, anota que entendió un concepto o que ahí tiene un hueco. Úsala sola, sin anunciarlo.",
             {"concepto": P("string", "El concepto, en pocas palabras"), "resultado": P("string", "domina o hueco", enum=["domina", "hueco"])}, ["concepto", "resultado"])
async def tutor_anotar(ctx, concepto, resultado):
    t, concepto = activo(), _plano(concepto)
    if not t:
        return "No hay ninguna tutoría en marcha."
    if not concepto:
        return "Falta el concepto."
    destino = "domina" if normal(str(resultado)).strip() in ("domina", "acierto", "bien", "entendio") else "flojea"
    for lista in ("domina", "flojea"):  # cada concepto está en un solo lado: vale lo último
        t[lista] = [c for c in t[lista] if normal(c) != normal(concepto)]
    t[destino] = (t[destino] + [concepto])[-MAXIMO:]
    _guardar({**t, "usado": time.time()})
    return f"Anotado ({destino}). Sigue con la tutoría."


@herramienta("tutor_terminar", "Termina la tutoría y resume qué domina y qué le falta: «terminemos de estudiar». Con tarjetas=true convierte los huecos en tarjetas.",
             {"tarjetas": P("boolean", "true solo si ya dijo que quiere tarjetas de los huecos")}, palabras=("tutor", "terminemos", "dejemos de estudiar", "ya no quiero estudiar", "huecos"))
async def tutor_terminar(ctx, tarjetas=False):
    t = _leer()
    if not t:
        return "No hay ninguna tutoría en marcha."
    _guardar({**t, "terminado": True})
    if normal(str(tarjetas)).strip() in ("true", "1", "si"):
        from .tarjetas import crear

        if not t["flojea"]:
            return f"En «{t['tema']}» no quedó ningún hueco anotado: no hacen falta tarjetas."
        try:
            r = await crear(mazo=t["tema"][:60], tema=_plano(f"{t['tema']}: {', '.join(t['flojea'])}", 200), cantidad=min(15, 2 * len(t["flojea"])))
        except ValueError as e:
            return str(e)
        return f"Hice {r['nuevas']} tarjeta{'s' if r['nuevas'] != 1 else ''} de lo que te falta, en el mazo «{r['mazo']['nombre']}»."
    partes = [f"Domina: {', '.join(t['domina'])}." if t["domina"] else "", f"Le falta: {', '.join(t['flojea'])}." if t["flojea"] else ""]
    resumen = " ".join(p for p in partes if p) or "No quedó nada anotado."
    ofrecer = " Pregúntale si quiere tarjetas de esos huecos; si dice que sí, llama otra vez a tutor_terminar con tarjetas=true." if t["flojea"] and extras.JARVIS else ""
    return f"Terminó la tutoría de «{t['tema']}». {resumen}{ofrecer}"
