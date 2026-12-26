"""Monitor serial para ESP32 y Arduino que entiende los fallos: avisa en la isla, dice qué pasó y, si es un ESP32, en qué línea del programa.

Nunca abre un puerto por su cuenta y solo lee: no manda nada a la placa. Abrir el puerto puede reiniciarla.
"""
import asyncio
import hashlib
import logging
import os
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from .. import config, extras
from ..herramientas import P, herramienta

log = logging.getLogger("jarvis.serial")
BAUDIOS = (115200, 9600, 57600, 74880, 230400, 460800, 921600)
REPETIR = 60  # el mismo fallo no se avisa otra vez en este rato

# (clave, cómo se ve, qué es, qué revisar)
FALLOS = [(c, re.compile(p, re.I), q, r) for c, p, q, r in (
    ("lectura", r"LoadProhibited", "leyó una dirección de memoria que no existe", "Casi siempre es un puntero nulo o un objeto que no se inició: mira que cada begin() haya funcionado antes de usarlo."),
    ("escritura", r"StoreProhibited", "escribió en una dirección de memoria que no existe", "Un puntero nulo o ya liberado, o un arreglo que se salió de su tamaño."),
    ("division", r"IntegerDivideByZero", "dividió un entero por cero", "Comprueba el divisor antes de dividir."),
    ("instruccion", r"IllegalInstruction|InstrFetchProhibited|InstructionFetchError", "saltó a un sitio que no es código", "Memoria pisada: arreglos fuera de rango, o una función sin «return» que debía devolver algo."),
    ("alineacion", r"LoadStoreAlignment|LoadStoreError", "leyó memoria mal alineada", "Suele ser un puntero convertido a otro tipo: usa memcpy."),
    ("cache", r"Cache disabled but cached memory region accessed", "una interrupción usó código que estaba en la flash", "Pon IRAM_ATTR a la función de la interrupción y no uses Serial ni memoria dinámica dentro."),
    ("pila", r"Stack canary|stack overflow|Stack smashing", "una tarea se quedó sin pila", "Sube el tamaño de pila de esa tarea en xTaskCreate, o saca los arreglos grandes de la función."),
    ("memoria", r"CORRUPT HEAP|assert failed: (?:multi_heap|tlsf|block_)", "la memoria dinámica está dañada", "Alguien escribió más allá de su arreglo, o liberó dos veces lo mismo."),
    ("sin_memoria", r"out of memory|malloc failed|failed to alloc|not enough memory|std::bad_alloc", "se quedó sin memoria", "Baja el tamaño de los búferes o usa PSRAM si la placa tiene."),
    ("vigilante_int", r"Interrupt w(?:atch)?d(?:og|t)", "una interrupción tardó demasiado", "Haz lo mínimo en la interrupción: cambia una variable y sal."),
    ("vigilante", r"task_wdt|Task watchdog|(?:TG\d+|RTC|SW_CPU)?W?DT(?:_SYS)?_(?:CPU_)?RESET|TG\dWDT", "el programa se quedó pegado y el vigilante lo reinició", "Busca un bucle que no termina o una espera larga; dentro de los bucles pon delay(1)."),
    ("voltaje", r"Brownout detector", "el voltaje cayó por debajo de lo mínimo", "Es la alimentación: cable o puerto USB flojo, o motores y WiFi en la misma fuente. Aliméntalos aparte y pon un condensador."),
    ("abort", r"abort\(\) was called|assert failed|Assertion .* failed", "el programa se detuvo a propósito porque algo no cuadró", "El mensaje de justo antes dice qué comprobación falló."),
    ("flash", r"flash read err|invalid header: 0x|No bootable app|image at .* has invalid magic", "no encuentra un programa válido en la memoria", "Vuelve a cargar el programa con el tamaño de flash y la partición correctos."),
    ("descarga", r"waiting for download|DOWNLOAD\(USB/UART|boot:.*DOWNLOAD", "arrancó en modo de carga y no corre el programa", "Suelta BOOT (GPIO0) y presiona RESET. Si pasa siempre, algo conectado a GPIO0 lo está bajando."),
    ("i2c", r"i2c.*(?:error|timeout|nack|fail)|\bWire\b.*(?:error|fail)|requestFrom\(\).*returned", "el bus I2C no responde", "Revisa SDA, SCL y la tierra, que haya resistencias a 3,3 V y que la dirección sea la correcta."),
    ("sd", r"sdCommand|f_mount failed|(?:SD|tarjeta|card)\b.*(?:fail|error|fall|no se pudo)|no SD card", "la tarjeta SD no responde", "Mira el cable CS, que esté en FAT32 y que reciba buen voltaje; prueba con otra tarjeta."),
    ("wifi", r"wifi.*(?:NO_AP_FOUND|AUTH_FAIL|AUTH_EXPIRE|4WAY_HANDSHAKE_TIMEOUT|Reason: ?(?:2|15|201|202)\b)", "no pudo entrar al WiFi", "Revisa nombre y clave, y que la red sea de 2,4 GHz."),
    ("sensor", r"(?:mpu|bmp|bme|imu|sensor|gyro|baro)\w*\W.*(?:not found|no encontrad|not detected|no detectad|failed|could not find|no responde)", "un sensor no contesta", "Revisa su alimentación, sus cables y su dirección."),
)]
# un contador en cero («SD fail=0», «0 errores», «errores de lectura: 0») es que todo va bien; solo se quita donde el patrón es así de general
CUENTAN = ("i2c", "sd", "sensor")
EN_CERO = re.compile(r"\b\w*(?:fall|fail|err|timeout|nack)\w*\s*[:=]?\s*0+\b(?!\.\d)|\b(?:fall[oa]s|errores|errors|failures|fails)(?:\s+\w+){1,2}\s*[:=]\s*0+\b(?!\.\d)|\b(?:no|sin|cero)\s+(?:fall|fail|err)\w*"
                     r"|\b0\s+(?:fall[oa]s|errores|errors|failures|fails)\b|(?<![a-z#][ #-])(?<!#)\b0\s+(?:fall|fail|err)\w*", re.I)  # en «MPU 0 failed» el 0 es cuál sensor
ARRANQUE = re.compile(r"^(?:ets \w+ +\d+ \d{4}|ESP-ROM:|rst:0x)")
VOLCADO = re.compile(r"^(?:Backtrace:|MEPC\s*:|Core\s+\d register dump|PC\s+:)")
NUMERO = r"[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?"


# ---------- de dirección a línea del programa ----------
def _elfs() -> list[Path]:
    """Los programas compilados en este PC con Arduino o PlatformIO, del más nuevo al más viejo."""
    casa, hallados = Path.home(), []
    local = Path(os.getenv("LOCALAPPDATA") or casa / "AppData/Local")
    for raiz, patron in ((local / "arduino/sketches", "*/*.elf"), (local / "Temp", "arduino*/*.elf"), (local / "Temp/arduino/sketches", "*/*.elf")):
        hallados += raiz.glob(patron)
    fin = time.monotonic() + 4
    for raiz in (casa / "Desktop", casa / "Documents"):
        for carpeta, sub, _ in os.walk(raiz):
            if ".pio" in sub:
                hallados += Path(carpeta, ".pio/build").glob("*/firmware.elf")
            sub[:] = [s for s in sub if s.lower() not in ("node_modules", ".venv", "venv", ".git", ".pio", "libraries")]
            if time.monotonic() > fin:
                break
    return sorted((e for e in hallados if e.is_file()), key=lambda e: -e.stat().st_mtime)


def _el_mismo(huella: str) -> Path | None:
    """El programa exacto que tiene la placa: el ESP32 imprime el comienzo del SHA-256 de su .elf al fallar."""
    for elf in _elfs()[:80] if len(huella) >= 7 else []:
        try:
            with open(elf, "rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest().startswith(huella.lower()):
                    return elf
        except OSError:
            pass
    return None


def _traductor(elf: Path) -> Path | None:
    with open(elf, "rb") as f:
        maquina = int.from_bytes(f.read(20)[18:20], "little")
    familia = {94: "xtensa", 243: "riscv32"}.get(maquina)
    if not familia:
        return None
    casa, local = Path.home(), Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
    for raiz in (local / "Arduino15/packages/esp32/tools", casa / ".arduino15/packages/esp32/tools", casa / ".platformio/packages"):
        for patron in ("*/*/bin", "*/bin"):  # sin recorrerlo entero: son decenas de miles de archivos
            if exe := next(raiz.glob(f"{patron}/{familia}-*addr2line*"), None):
                return exe
    return None


def traducir(direcciones: list[str], huella: str) -> list[str]:
    """«leerBmp en firmware.ino:212» por cada paso, del más reciente al más viejo. [] si no se puede saber con certeza."""
    try:
        elf = _el_mismo(huella)
        exe = elf and _traductor(elf)
        if not exe:
            return []
        dice = subprocess.run([str(exe), "-pfC", "-e", str(elf), *direcciones[:24]], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError) as e:
        log.info("sin traducir el fallo: %s", e)
        return []
    pasos = []
    for linea in dice.splitlines():
        if m := re.match(r"(.+?) at (.+?):(\d+)(?: \(.*\))?\s*$", linea.strip()):
            pasos.append(f"{m[1].split('(')[0]} en {re.split(r'[\\/]', m[2])[-1]}:{m[3]}")
    return pasos


# ---------- lo que dice la placa ----------
class Placa:
    """Las líneas de una placa: las guarda, reconoce los fallos y separa los números que se pueden graficar."""
    def __init__(self, avisar=None):
        self.avisar, self.candado = avisar, threading.Lock()
        self.lineas, self.fallos, self.arranques = deque(maxlen=4000), deque(maxlen=60), deque(maxlen=6)
        self.series: dict[str, deque] = {}
        self.n, self.choque, self.avisados = 0, None, {}
        self.traducidos, self.uno = {}, threading.Lock()

    def linea(self, texto: str, ahora: float | None = None):
        ahora = ahora or time.time()
        texto = "".join(c for c in re.sub(r"\x1b\[[0-9;]*m", "", texto) if c.isprintable() or c == "\t")[:500].rstrip()
        if not texto:
            return
        with self.candado:
            self.n += 1
            self.lineas.append((self.n, ahora, texto))
        if ARRANQUE.match(texto) and not (self.arranques and ahora - self.arranques[-1] < 1):  # cada arranque trae varias de estas
            self.arranques.append(ahora)
            self.cerrar_choque()
            if len([a for a in self.arranques if ahora - a < 30]) >= 4:
                self.falla("bucle", "se está reiniciando una y otra vez", "Mira el primer fallo de la lista: los demás suelen ser consecuencia. Si no hay ninguno, sospecha de la alimentación.", texto, ahora)
        if self.choque:
            self._volcado(texto)
            if VOLCADO.match(texto) or re.match(r"^(?:[A-Z]+\d*\s*:|0x[0-9a-f]+:|\|<-)", texto):
                return
        sin_ceros = EN_CERO.sub("", texto)
        for clave, patron, que, revisar in FALLOS:
            if patron.search(sin_ceros if clave in CUENTAN else texto):
                f = self.falla(clave, que, revisar, texto, ahora)
                if re.search(r"Guru Meditation|abort\(\)|assert failed|Stack canary|CORRUPT HEAP", texto):
                    self.cerrar_choque()
                    self.choque = {"fallo": f, "dirs": [], "huella": "", "desde": ahora}
                return
        self._numeros(texto)

    def falla(self, clave, que, revisar, texto, ahora) -> dict:
        ya = next((f for f in self.fallos if f["clave"] == clave), None)
        if ya:
            ya.update(veces=ya["veces"] + 1, ultima=ahora)
        else:
            ya = {"clave": clave, "que": que, "revisar": revisar, "texto": texto, "veces": 1, "primera": ahora, "ultima": ahora, "donde": [], "sin_donde": ""}
            self.fallos.append(ya)
        if ahora - self.avisados.get(clave, 0) > REPETIR:
            self.avisados[clave] = ahora
            if self.avisar:
                self.avisar(f"La placa: {que}.")
        return ya

    def _volcado(self, texto: str):
        c = self.choque
        if texto.startswith("Backtrace:"):
            c["dirs"] = re.findall(r"(0x[0-9a-f]{8}):0x[0-9a-f]{8}", texto, re.I)
        elif m := re.match(r"MEPC\s*:\s*(0x[0-9a-f]{8})\s+RA\s*:\s*(0x[0-9a-f]{8})", texto, re.I):  # los C3 y C6 no traen la lista
            c["dirs"] = [m[1], m[2]]
        elif m := re.search(r"ELF file SHA256:\s*([0-9a-f]+)", texto, re.I):
            c["huella"] = m[1]
        elif "Rebooting" in texto:
            self.cerrar_choque()

    def cerrar_choque(self):
        c, self.choque = self.choque, None
        if not c or not c["dirs"]:
            return
        # aparte: buscar el programa y traducir puede tardar, y mientras tanto el puerto no se leería ni se soltaría
        threading.Thread(target=self._ubicar, args=(c["fallo"], c["dirs"], c["huella"]), daemon=True).start()

    def _ubicar(self, fallo: dict, dirs: list[str], huella: str):
        with self.uno:  # si se reinicia una y otra vez por lo mismo, se busca una sola vez
            clave = (huella, *dirs)
            if clave not in self.traducidos:
                self.traducidos[clave] = traducir(dirs, huella)
            donde = self.traducidos[clave]
        if not donde:
            fallo["sin_donde"] = "No sé la línea: en este PC no está compilado el mismo programa que tiene la placa." if huella else "No sé la línea: la placa no dijo qué programa tiene."
        fallo["donde"] = donde[:8]

    def _numeros(self, texto: str):
        pares = re.findall(rf"([A-Za-z_]\w{{0,23}})\s*[:=]\s*({NUMERO})(?![\w.:])", texto)
        if not pares and re.fullmatch(rf"\s*{NUMERO}(?:\s*[,;\t ]\s*{NUMERO}){{0,11}}\s*", texto):
            pares = [(f"valor {i}", x) for i, x in enumerate(re.findall(NUMERO, texto), 1)]
        with self.candado:
            for nombre, x in pares[:12]:
                if nombre in self.series or len(self.series) < 12:
                    self.series.setdefault(nombre, deque(maxlen=300)).append(float(x))

    def estado(self, desde: int = 0) -> dict:
        with self.candado:
            return {"n": self.n, "lineas": [(n, t, x) for n, t, x in self.lineas if n > desde][-1500:], "series": {k: list(v) for k, v in self.series.items() if len(v) > 1},
                    "fallos": [dict(f) for f in self.fallos]}


class Monitor:
    """Un puerto abierto. Si la placa se desconecta un momento (al reiniciarse por USB), espera a que vuelva."""
    def __init__(self, puerto: str, baudios: int, avisar=None):
        self.puerto, self.baudios, self.placa = puerto, baudios, Placa(avisar)
        self.fin, self.error = threading.Event(), ""
        self.serie = self._abrir()  # el primer intento falla aquí, para poder decir por qué
        self.hilo = threading.Thread(target=self._leer, daemon=True)
        self.hilo.start()

    def _abrir(self):
        import serial

        s = serial.Serial(None, self.baudios, timeout=.3)
        s.port = self.puerto
        nativo = any(p["puerto"] == self.puerto and p["nativo"] for p in puertos())
        s.dtr, s.rts = nativo, False  # RTS solo reiniciaría la placa; el USB del S3 y del C3 no habla sin DTR
        s.open()
        return s

    def _leer(self):
        import serial

        resto = b""
        while not self.fin.is_set():
            try:
                llega = self.serie.read(self.serie.in_waiting or 1)
            except (serial.SerialException, OSError):
                self.serie.close()
                self.error = "se desconectó: espero a que vuelva"
                while not self.fin.wait(1):
                    try:
                        self.serie = self._abrir()
                        self.error = ""
                        break
                    except (serial.SerialException, OSError):
                        continue
                continue
            try:
                *lineas, resto = (resto + llega).split(b"\n")
                for x in lineas:
                    self.placa.linea(x.decode("utf-8", "replace"))
                if len(resto) > 4000:  # basura sin saltos de línea: velocidad equivocada
                    self.placa.linea(resto.decode("utf-8", "replace"))
                    resto = b""
                if not llega and self.placa.choque and time.time() - self.placa.choque["desde"] > 3:
                    self.placa.cerrar_choque()
            except Exception:  # noqa: BLE001 - una línea rara no puede dejar mudo el monitor
                log.exception("línea del puerto serial")
        self.serie.close()

    def soltar(self):
        self.fin.set()
        self.hilo.join(3)


MONITOR: Monitor | None = None


def puertos() -> list[dict]:
    """Los de verdad primero; los de Bluetooth que inventa Windows no salen."""
    from serial.tools import list_ports

    return sorted(({"puerto": p.device, "nombre": re.sub(r"\s*\(COM\d+\)", "", p.description or ""), "nativo": p.vid == 0x303A} for p in list_ports.comports() if p.vid is not None),
                  key=lambda p: (not p["nativo"], p["puerto"]))


async def vigilar(puerto: str = "", baudios: int = 115200) -> str:
    global MONITOR
    hay = await asyncio.to_thread(puertos)
    if not hay:
        raise ValueError("No veo ninguna placa conectada por USB. Revisa que el cable sea de datos.")
    p = next((x["puerto"] for x in hay if x["puerto"].lower() == str(puerto).strip().lower()), None)
    if not p:
        if puerto or len(hay) > 1:
            raise ValueError("¿Cuál? " + "; ".join(f"{x['puerto']} ({x['nombre']})" for x in hay))
        p = hay[0]["puerto"]
    if int(baudios) not in BAUDIOS:
        raise ValueError(f"Esa velocidad no la manejo. Son {', '.join(map(str, BAUDIOS))}.")
    await soltar()
    ciclo = asyncio.get_running_loop()

    def avisa(texto):
        if extras.JARVIS:
            asyncio.run_coroutine_threadsafe(extras.JARVIS.avisar(texto), ciclo)
    try:
        MONITOR = await asyncio.to_thread(Monitor, p, int(baudios), avisa)
    except OSError as e:  # SerialException también lo es
        ocupado = isinstance(e, PermissionError) or "PermissionError" in str(e) or "denegado" in str(e).lower()
        raise ValueError(f"{p} está ocupado: cierra el monitor serial de Arduino o el programa que lo tenga." if ocupado else f"No pude abrir {p}.") from e
    return f"Mirando {p} a {baudios}. Te aviso si falla algo. Para cargarle otro programa, dime antes que suelte el puerto."


async def soltar() -> str:
    global MONITOR
    m, MONITOR = MONITOR, None
    if not m:
        return "No tenía ningún puerto abierto."
    await asyncio.to_thread(m.soltar)
    if m.hilo.is_alive():
        return f"Estoy cerrando {m.puerto}, pero todavía no queda libre: espera unos segundos antes de cargarle el programa."
    return f"Solté {m.puerto}: ya puedes cargarle el programa."


def contar() -> str:
    if not MONITOR:
        return "No estoy mirando ninguna placa. Dile que diga «vigila la placa»."
    e = MONITOR.placa.estado()
    partes = [f"{MONITOR.puerto} {MONITOR.error}." if MONITOR.error else f"{MONITOR.puerto} a {MONITOR.baudios}, {e['n']} líneas."]
    for f in e["fallos"]:
        partes.append(f"FALLO ({f['veces']} {'vez' if f['veces'] == 1 else 'veces'}): {f['que']}. " + (f"Pasó en: {' ← '.join(f['donde'][:5])}. " if f["donde"] else f"{f['sin_donde']} " if f["sin_donde"] else "") + f"Revisar: {f['revisar']} Línea: «{f['texto'][:160]}»")
    if not e["fallos"]:
        partes.append("Sin fallos reconocidos.")
    if not e["n"]:
        partes.append("La placa no ha dicho nada: revisa que el programa use Serial.begin, la velocidad, o en un S3/C3 que «USB CDC On Boot» esté activado.")
    return "\n".join(partes + ["Últimas líneas:"] + [x[:160] for _, _, x in e["lineas"][-12:]]) if e["n"] else "\n".join(partes)


# ---------- herramientas ----------
PALABRAS = ("serial", "puerto", "placa", "esp32", "esp 32", "arduino", "microcontrolador", "se reinicia", "guru", "firmware")


@herramienta("placa_vigilar", "Abre el puerto serial de una placa (ESP32, Arduino) para ver qué dice y avisar si falla: «vigila la placa», «mira el puerto serial». Solo si lo pide: puede reiniciarla.",
             {"puerto": P("string", "COM8…; vacío si solo hay una"), "baudios": P("integer", "115200 si no dice")}, solo_pc=True, delicada=True, palabras=PALABRAS)
async def placa_vigilar(ctx, puerto="", baudios=115200):
    try:
        dicho = await vigilar(puerto or "", int(baudios or 115200))
    except ValueError as e:
        return str(e)
    await extras.mostrar_pagina(ctx, PAGINA["titulo"], PAGINA["ruta"])
    return dicho


@herramienta("placa_que_paso", "Qué dice la placa que se está vigilando y por qué falló, con la línea del programa si se sabe: «¿por qué se reinicia?», «¿qué dice la placa?».",
             ajeno=True, solo_pc=True, palabras=PALABRAS)
async def placa_que_paso(ctx):
    return await asyncio.to_thread(contar)


@herramienta("placa_soltar", "Cierra el puerto serial para poder cargar un programa: «suelta el puerto», «deja de mirar la placa».", solo_pc=True, palabras=PALABRAS + ("suelta",))
async def placa_soltar(ctx):
    return await soltar()


# ---------- página ----------
PAGINA = {"titulo": "Placas", "ruta": "/serial", "icono": "🔌", "que": "Monitor serial que explica por qué falla tu ESP32 y en qué línea.",
          "frases": ["Vigila la placa", "¿Por qué se reinicia el ESP32?", "Suelta el puerto"]}
rutas = APIRouter()


@rutas.get("/serial")
async def pagina():
    return FileResponse(config.WEB / "serial.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/serial")
async def api_estado(desde: int = 0):
    if not MONITOR:
        return {"abierto": "", "puertos": await asyncio.to_thread(puertos), "baudios": BAUDIOS}
    return {"abierto": MONITOR.puerto, "velocidad": MONITOR.baudios, "error": MONITOR.error, **await asyncio.to_thread(MONITOR.placa.estado, desde)}


@rutas.post("/api/serial")
async def api_accion(datos: dict):
    if datos.get("accion") == "soltar":
        return {"texto": await soltar()}
    try:
        return {"texto": await vigilar(str(datos.get("puerto") or ""), int(datos.get("baudios") or 115200))}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, 400)
