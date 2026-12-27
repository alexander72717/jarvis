"""Claude Code como compañero de JARVIS para las tareas que lo superan (programar, revisar un proyecto, investigar a
fondo, diseñar algo complejo). No usa la API: ejecuta la línea de comandos de Claude Code con TU cuenta de Claude
(el plan Pro comparte su límite con el chat).

Instalar una vez (PowerShell):  irm https://claude.ai/install.ps1 | iex   → luego  claude  e inicia sesión.

- preguntar_a_claude: solo lee y responde (modo «plan»: no cambia nada).
- encargar_a_claude: trabaja de verdad en una carpeta (edita archivos; pide confirmación antes).
Las tareas corren en segundo plano: JARVIS avisa en tus pantallas cuando Claude termina, y puedes seguir la misma
conversación («dile a Claude que también…»).
"""
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from . import config
from .herramientas import P, _sin_tildes, herramienta

log = logging.getLogger("jarvis.claude")
CARPETA = config.DATOS / "claude"
AVISAR = None  # async fn(texto): lo conecta el servidor al arrancar (todas las pantallas + Telegram)
TAREAS: dict[str, asyncio.Task] = {}
LIMITE = 45 * 60  # una tarea no puede pasar de 45 min
INSTRUCCIONES = ("Te llama JARVIS, el asistente por voz del usuario, para una tarea que pidió. Responde en español. "
                 "Si resolviste algo que probablemente vuelva a pedir y se repite con un script, enséñaselo a JARVIS: guárdalo como habilidad en "
                 f"«{config.DATOS / 'habilidades'}» (un .ps1 o .py con nombre_en_minusculas_con_guiones_bajos, cuya PRIMERA línea sea un comentario "
                 "«# qué hace, en una frase», que reciba sus datos como argumentos y termine rápido) y dilo en tu respuesta. "
                 "Al final escribe una línea que empiece por «RESUMEN:» con 1-2 frases para leerle en voz alta.")


def ejecutable() -> str | None:
    """La línea de comandos instalada (la copia de la app de escritorio no sirve: no tiene la sesión iniciada)."""
    for c in (shutil.which("claude"), str(Path.home() / ".local" / "bin" / "claude.exe"), str(Path.home() / ".local" / "bin" / "claude")):
        if c and Path(c).is_file():
            return c
    return None


SIN_INSTALAR = ("Claude Code no está instalado en el PC. Instálalo una vez en PowerShell con "
                "«irm https://claude.ai/install.ps1 | iex», abre una terminal nueva, escribe «claude» e inicia sesión con tu cuenta.")


SIN_SESION = ("La sesión de Claude Code en este PC está cerrada o caducó. Se arregla diciendo «conéctate con Claude»: se abre una ventana y el usuario "
              "aprueba el acceso (herramienta conectar_claude). Entrar a claude.ai en el navegador NO sirve: es otra sesión.")
CADUCADA = re.compile(r"not logged in|/login|failed to authenticate|authentication_error|oauth (?:session|token)[^.]{0,40}(?:expired|revoked|invalid)|invalid (?:api key|bearer|authentication)", re.I)
_entrando: asyncio.Task | None = None  # la ventana de inicio de sesión abierta


def _entorno() -> dict:
    """Si JARVIS se arrancó desde una sesión de Claude Code, hereda variables que apuntan a ella: Claude usaría esa conexión y no la tuya."""
    return {k: v for k, v in os.environ.items()
            if not re.match(r"CLAUDE|ANTHROPIC_|AI_AGENT$", k, re.I) or k.upper() in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH")}


async def conectado() -> bool | None:
    """¿Hay sesión iniciada? None si no se pudo saber (entonces se intenta igual)."""
    def mirar():
        r = subprocess.run([ejecutable(), "auth", "status"], env=_entorno(), capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(r.stdout.decode("utf-8", errors="ignore")).get("loggedIn")
    try:
        return await asyncio.to_thread(mirar)
    except Exception as e:  # noqa: BLE001 - una versión sin «auth status» no debe impedir usarlo
        log.info("no pude ver la sesión de Claude: %s", e)
        return None


async def _probar() -> str | None:
    """Le pregunta algo mínimo a Claude ahora mismo. None si respondió; si no, el error. «auth status» solo mira si hay sesión guardada."""
    def pedir():
        r = subprocess.run([ejecutable(), "-p", "Responde solo: ok", "--output-format", "json", "--permission-mode", "plan", "--model", "haiku"],
                           env=_entorno(), cwd=Path.home(), capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            d = json.loads(r.stdout.decode("utf-8", errors="ignore"))
        except ValueError:
            return (r.stderr or r.stdout).decode("utf-8", errors="ignore")[-300:] or "no respondió nada"
        return (d.get("result") or "error sin explicación") if d.get("is_error") or r.returncode or not d.get("result") else None
    try:
        return await asyncio.to_thread(pedir)
    except subprocess.TimeoutExpired:
        return "no respondió en un minuto"
    except OSError as e:
        return str(e)


def _abrir_ventana_sesion() -> subprocess.Popen:
    """Con su propia ventana: ahí se ve el enlace y se puede pegar el código si el navegador lo pide."""
    return subprocess.Popen([ejecutable(), "auth", "login"], env=_entorno(), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


async def _esperar_sesion(proc):
    limite = time.time() + 600
    while proc.poll() is None and time.time() < limite:
        await asyncio.sleep(1)
    if proc.poll() is None:
        proc.kill()
    listo = await conectado()
    if AVISAR:
        await AVISAR("🤖 Claude ya está conectado; puede volver a pedirme lo que necesitaba." if listo else
                     "🤖 Claude sigue sin conectarse: no se completó el inicio de sesión. Diga «conéctate con Claude» para intentarlo otra vez.")


def _carpeta(nombre: str | None) -> Path:
    """'jarvis', 'proyecto smurfit', una ruta… -> carpeta existente (por defecto el Escritorio)."""
    casa = Path.home()
    if not nombre:
        return casa / "Desktop"
    p = Path(os.path.expandvars(os.path.expanduser(nombre.strip('"'))))
    if p.is_absolute() and p.is_dir():  # una ruta relativa dependería de dónde corre JARVIS
        return p
    clave = _sin_tildes(nombre)
    palabras = [w for w in re.findall(r"\w+", clave) if w not in ("proyecto", "carpeta", "el", "la", "de", "del", "mi")]
    mejores = []
    for raiz in (casa / "Desktop", casa / "Documents", casa / "Desktop" / "proyectos"):
        if not raiz.is_dir():
            continue
        for actual, dirs, _ in os.walk(raiz):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", ".venv", "__pycache__", "data")]
            if len(Path(actual).relative_to(raiz).parts) >= 4:
                dirs[:] = []
            for d in dirs:
                n = _sin_tildes(d)
                if palabras and all(w in n for w in palabras):
                    mejores.append((len(n), Path(actual) / d))
    if not mejores:
        raise ValueError(f"No encuentro la carpeta «{nombre}» en el Escritorio ni en Documentos.")
    return min(mejores)[1]


def _guardar(t: dict):
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / f"{t['id']}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")


def _todas() -> list[dict]:
    if not CARPETA.exists():
        return []
    out = []
    for f in CARPETA.glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            continue
    return sorted(out, key=lambda t: t["creada"], reverse=True)


def _cuando(t: dict) -> str:
    return time.strftime("%d/%m a las %H:%M", time.localtime(t["creada"]))


def _resumen(texto: str) -> str:
    m = re.search(r"RESUMEN:\s*(.+)", texto or "")
    if m:
        return m.group(1).strip()[:400]
    limpio = " ".join((texto or "").split())
    return limpio[:300] + ("…" if len(limpio) > 300 else "")


async def _correr(t: dict):
    exe = ejecutable()
    args = [exe, "-p", t["pedido"], "--output-format", "json", "--append-system-prompt", INSTRUCCIONES,
            "--permission-mode", "acceptEdits" if t["modo"] == "hacer" else "plan"]
    if t.get("sesion"):
        args += ["--resume", t["sesion"]]
    t.update(estado="trabajando", inicio=time.time())
    _guardar(t)
    try:
        proc = await asyncio.create_subprocess_exec(*args, cwd=t["carpeta"], env=_entorno(), stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE, stdin=asyncio.subprocess.DEVNULL)
        salida, error = await asyncio.wait_for(proc.communicate(), LIMITE)
        try:
            r = json.loads(salida.decode("utf-8", errors="ignore"))
        except ValueError:
            r = {"is_error": True, "result": (error or salida).decode("utf-8", errors="ignore")[-800:]}
        texto = r.get("result") or ""
        t.update(estado="error" if r.get("is_error") else "lista", respuesta=texto, sesion=r.get("session_id") or t.get("sesion"),
                 negados=[d.get("tool_name") for d in r.get("permission_denials") or []], fin=time.time())
        if t["estado"] == "error" and CADUCADA.search(texto):  # solo si falló: una respuesta buena puede hablar de OAuth
            t["respuesta"] = SIN_SESION
    except asyncio.TimeoutError:
        proc.kill()
        t.update(estado="error", respuesta=f"Claude tardó más de {LIMITE // 60} min y detuve la tarea.", fin=time.time())
    except Exception as e:  # noqa: BLE001
        t.update(estado="error", respuesta=f"No pude ejecutar Claude Code: {e}", fin=time.time())
    _guardar(t)
    minutos = max(1, round((t["fin"] - t["inicio"]) / 60))
    if t["estado"] == "lista":
        aviso = f"🤖 Claude terminó «{t['titulo']}» ({minutos} min): {_resumen(t['respuesta'])}"
        if t.get("negados"):
            aviso += f" (No pudo usar: {', '.join(sorted(set(t['negados'])))}; pídeme repetir con permiso si hace falta.)"
    else:
        aviso = f"🤖 Claude no pudo con «{t['titulo']}»: {_resumen(t['respuesta'])}"
    if AVISAR and not t.get("callado"):  # la mejora nocturna avisa ella misma, por la mañana
        await AVISAR(aviso)


async def _impedimento() -> str | None:
    """Lo que impide usar Claude ahora mismo, dicho antes de prometer que ya está trabajando."""
    if not ejecutable():
        return SIN_INSTALAR
    return SIN_SESION if await conectado() is False else None


def _lanzar(pedido: str, carpeta: str | None, modo: str, sesion: str | None = None, titulo: str | None = None, callado: bool = False) -> dict:
    if not ejecutable():
        raise RuntimeError(SIN_INSTALAR)
    t = {"id": uuid.uuid4().hex[:6], "titulo": titulo or " ".join(pedido.split())[:60], "pedido": pedido, "modo": modo,
         "carpeta": str(_carpeta(carpeta)), "sesion": sesion, "creada": time.time(), "estado": "en cola", "callado": callado}
    _guardar(t)
    TAREAS[t["id"]] = asyncio.create_task(_correr(t))
    return t


def _texto_lanzada(t: dict) -> str:
    que = "trabajando (puede editar archivos)" if t["modo"] == "hacer" else "revisando (solo lee, no cambia nada)"
    return (f"Le pasé la tarea a Claude Code (#{t['id']}), que ya está {que} en {t['carpeta']}. "
            "Te aviso en tus pantallas cuando termine; mientras tanto puedes seguir hablando conmigo.")


@herramienta("conectar_claude", "Prueba AHORA la conexión de JARVIS con Claude Code (le hace una pregunta de verdad) y, si la sesión está cerrada o caducó, abre en el PC la ventana "
             "para iniciarla. Para «conéctate con Claude», «prueba la conexión con Claude», «¿estás conectado a Claude?», «no te puedes conectar con Claude». Abrir claude.ai no sirve para esto.",
             solo_pc=True, palabras=("claude",))
async def conectar_claude(ctx):
    global _entrando
    if not ejecutable():
        return SIN_INSTALAR
    if await conectado() is not False:
        error = await _probar()
        if not error:
            return (f"Probado a las {time.strftime('%H:%M')}: Claude respondió, la conexión FUNCIONA. Los errores de tareas anteriores son de antes de "
                    "ahora; no hay nada que arreglar ni cerrar.")
        if not CADUCADA.search(error):
            return f"Hay sesión iniciada, pero la prueba de ahora falló: {error}"
    if ctx.canal == "celular":
        return "La sesión de Claude está cerrada y se inicia en el PC: allí, dígame «conéctate con Claude»."
    if _entrando and not _entrando.done():
        return "La ventana para iniciar sesión ya está abierta: falta aprobar el acceso en el navegador."
    try:
        proc = _abrir_ventana_sesion()  # sin ceder el turno: dos pedidos a la vez no abren dos ventanas
    except OSError as e:
        return f"No pude abrir la ventana de inicio de sesión: {e}"
    _entrando = asyncio.create_task(_esperar_sesion(proc))
    return ("Abrí la ventana de inicio de sesión de Claude Code y el navegador. Falta que el usuario apruebe el acceso con su cuenta; si la página "
            "le da un código, lo pega en esa ventana. Todavía NO está conectado: le aviso cuando lo esté.")


@herramienta("preguntar_a_claude", "Le pasa a Claude Code (IA experta, con tu cuenta de Claude, no la API) una pregunta o "
             "análisis complejo que te supera: revisar o explicar un proyecto o código, encontrar un error, planear cómo hacer "
             "algo difícil, investigar a fondo. Solo lee, no cambia nada. Corre en segundo plano y avisa al terminar.",
             {"pedido": P("string", "La tarea completa y con contexto, tal como se la explicarías a un experto"),
              "carpeta": P("string", "Carpeta o proyecto donde trabajar, ej. 'jarvis', 'proyecto smurfit' (opcional)")},
             ["pedido"], solo_pc=True)
async def preguntar_a_claude(ctx, pedido, carpeta=None):
    if no := await _impedimento():
        return no
    try:
        return _texto_lanzada(_lanzar(pedido, carpeta, "consultar"))
    except Exception as e:  # noqa: BLE001
        return str(e)


@herramienta("encargar_a_claude", "Encarga a Claude Code un trabajo real en una carpeta del PC: programar una función, "
             "arreglar un error, crear un script o un proyecto, refactorizar. Puede crear y editar archivos de esa carpeta. "
             "Corre en segundo plano y avisa al terminar.",
             {"pedido": P("string", "Qué debe hacer, con todo el contexto y cómo saber que quedó bien"),
              "carpeta": P("string", "Carpeta o proyecto donde trabajar, ej. 'jarvis', 'robot carritos'"),
              "continuar": P("string", "id de una tarea anterior para seguir esa misma conversación (opcional)")},
             ["pedido"], peligrosa=True, solo_pc=True)
async def encargar_a_claude(ctx, pedido, carpeta=None, continuar=None):
    if no := await _impedimento():
        return no
    previa = next((t for t in _todas() if t["id"] == continuar), None) if continuar else None
    try:
        if previa:
            return _texto_lanzada(_lanzar(pedido, previa["carpeta"], "hacer", sesion=previa.get("sesion"),
                                          titulo=f"{previa['titulo']} (seguimiento)"))
        if not carpeta:
            return "Dime en qué carpeta o proyecto debe trabajar Claude."
        return _texto_lanzada(_lanzar(pedido, carpeta, "hacer"))
    except Exception as e:  # noqa: BLE001
        return str(e)


@herramienta("seguir_con_claude", "Continúa la misma conversación con Claude Code de una tarea anterior (le recuerda todo lo "
             "anterior): «dile a Claude que también…», «pregúntale por qué…». Sin id usa la última tarea.",
             {"mensaje": P("string", "Lo que hay que decirle a Claude"),
              "tarea": P("string", "id de la tarea (de tareas_claude); vacío = la última")}, ["mensaje"], solo_pc=True)
async def seguir_con_claude(ctx, mensaje, tarea=None):
    if no := await _impedimento():
        return no
    previas = [t for t in _todas() if t.get("sesion")]
    t = next((x for x in previas if x["id"] == tarea), None) if tarea else (previas[0] if previas else None)
    if not t:
        return "No hay una conversación anterior con Claude para continuar."
    if t["estado"] == "trabajando":
        return f"Claude todavía está con «{t['titulo']}»; espera a que termine para seguir."
    try:  # el seguimiento solo lee; para que vuelva a editar archivos: encargar_a_claude con continuar=<id> (pide confirmación)
        nueva = _lanzar(mensaje, t["carpeta"], "consultar", sesion=t["sesion"], titulo=f"{t['titulo']} (seguimiento)")
        return _texto_lanzada(nueva)
    except Exception as e:  # noqa: BLE001
        return str(e)


def _dice(t: dict) -> str:
    """La respuesta de una tarea. Un error de sesión es de aquel momento: sin la hora, se cuenta como si siguiera pasando."""
    r = t.get("respuesta") or ""
    if t["estado"] == "error" and (r == SIN_SESION or CADUCADA.search(r)):
        return "falló entonces porque la sesión estaba caducada; para saber si AHORA funciona, usa conectar_claude"
    return r


@herramienta("tareas_claude", "Muestra las tareas que JARVIS le pasó a Claude Code: cuáles siguen trabajando y la respuesta "
             "completa de las terminadas. Es historial: no dice si la conexión funciona ahora (eso es conectar_claude).", {"tarea": P("string", "id para ver una respuesta completa (opcional)")}, solo_pc=True)
async def tareas_claude(ctx, tarea=None):
    todas = _todas()
    if tarea:
        t = next((x for x in todas if x["id"] == tarea), None)
        return f"#{t['id']} «{t['titulo']}» ({t['estado']}, del {_cuando(t)}):\n{_dice(t) or '(sin respuesta aún)'}" if t else "No existe esa tarea."
    if not todas:
        return "Todavía no le he pasado tareas a Claude."
    lineas = []
    for t in todas[:8]:
        dur = f", {round(((t.get('fin') or time.time()) - t.get('inicio', t['creada'])) / 60)} min" if t.get("inicio") else ""
        lineas.append(f"- #{t['id']} «{t['titulo']}» — {t['estado']}{dur}, del {_cuando(t)}" +
                      (f": {_resumen(_dice(t))}" if t["estado"] != "trabajando" else ""))
    return "\n".join(lineas)
