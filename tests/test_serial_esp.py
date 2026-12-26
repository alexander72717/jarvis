"""El monitor de placas con textos reales de fallos, sin abrir ningún puerto. Ejecutar: python -m tests.test_serial_esp"""
import asyncio
import hashlib
import tempfile
import time
from pathlib import Path

import serial
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import extras
from jarvis.extras import serial_esp as s

TMP = Path(tempfile.mkdtemp())
real = s.traducir
pedidos = []
s.traducir = lambda dirs, huella: pedidos.append((dirs, huella)) or ["leerBmp en firmware.ino:212", "loop en firmware.ino:80"]
CHOQUE = """Guru Meditation Error: Core  1 panic'ed (StoreProhibited). Exception was unhandled.
Core  1 register dump:
PC      : 0x42002a3c  PS      : 0x00060830  A0      : 0x8200312a  A1      : 0x3fcebe30
EXCVADDR: 0x00000000  LBEG    : 0x400556d5  LEND    : 0x400556e5  LCOUNT  : 0xffffffff
Backtrace: 0x42002a39:0x3fcebe30 0x42003127:0x3fcebe60 0x4200a8f5:0x3fcebe80
ELF file SHA256: 5f3a91c0b
Rebooting..."""
dichos = []
p = s.Placa(dichos.append)
for k, x in enumerate(CHOQUE.splitlines()):
    p.linea(x, 1000 + k / 100)


def espera(placa):
    """La línea del programa se busca en otro hilo."""
    fin = time.time() + 5
    while not any(f["donde"] or f["sin_donde"] for f in placa.fallos):
        assert time.time() < fin
        time.sleep(.01)


espera(p)
f = p.estado()["fallos"]
assert len(f) == 1 and f[0]["clave"] == "escritura" and f[0]["donde"][0] == "leerBmp en firmware.ino:212", f
assert pedidos == [(["0x42002a39", "0x42003127", "0x4200a8f5"], "5f3a91c0b")] and dichos == ["La placa: escribió en una dirección de memoria que no existe."]
for k, x in enumerate(CHOQUE.splitlines()):
    p.linea(x, 1010 + k / 100)
assert p.estado()["fallos"][0]["veces"] == 2 and len(dichos) == 1, "el mismo fallo no molesta dos veces seguidas"
assert not p.estado()["series"], "los registros del volcado no son datos para graficar"

casos = {"Brownout detector was triggered": "voltaje", "rst:0x8 (TG1WDT_SYS_RST),boot:0x8 (SPI_FAST_FLASH_BOOT)": "vigilante", "E (5230) task_wdt: Task watchdog got triggered.": "vigilante",
         "Guru Meditation Error: Core  0 panic'ed (Interrupt wdt timeout on CPU0).": "vigilante_int", "***ERROR*** A stack overflow in task loopTask has been detected.": "pila", "CORRUPT HEAP: Bad head at 0x3ffb": "memoria",
         "[E][Wire.cpp:513] requestFrom(): i2cWriteReadNonStop returned Error 263": "i2c", "E (123) i2c.master: I2C hardware NACK detected, error": "i2c", "[E][sd_diskio.cpp:806] sdcard_mount(): f_mount failed: (3)": "sd",
         "SD card initialization failed!": "sd", "[W][WiFiGeneric.cpp:1062] WiFi Reason: 201 - NO_AP_FOUND": "wifi", "Could not find a valid BMP280 sensor": None, "MPU6050 no encontrado": "sensor", "invalid header: 0xffffffff": "flash",
         "waiting for download": "descarga", "assert failed: xQueueSemaphoreTake queue.c:1549": "abort", "Guru Meditation Error: Core  1 panic'ed (Cache disabled but cached memory region accessed).": "cache",
         "Guru Meditation Error: Core  0 panic'ed (Load access fault)": None, "Todo bien": None,
         "SD ok, fallos: 0": None, "Tarjeta SD: 0 errores": None, "SD fail=0 ax=0.1": None, "heap_caps_get_free_size = 200000": None, "sensor IMU leidas: 10 failed: 0": None, "WiFi: Reason: 200 - BEACON_TIMEOUT": None,
         "i2c_errors=0": None, "Tarjeta SD, errores de lectura: 0": None, "SD fallos: 3": "sd", "SD init failed, err: 0": "sd", "sensor BMP failed: 0x76": "sensor", "tarjeta SD error 0.5": "sd", "WiFi Reason: 2 - AUTH_EXPIRED": "wifi",
         "MPU 0 failed": "sensor", "imu #0 failed": "sensor", "sensor: 3 ok, 0 failed": None, "i2c bus 0 error": "i2c", "SD con 0 errores": None,
         "assert failed: 0 == x": "abort", "heap_caps_malloc failed": "sin_memoria", "Temperatura: 25.3": None, "wifi conectado": None, "Grabando en la SD": None}
for texto, clave in casos.items():
    q = s.Placa()
    q.linea(texto, 5000)
    salio = [f["clave"] for f in q.fallos]
    assert salio == ([clave] if clave else []), (texto, salio)
q = s.Placa()
q.linea("SD fail=0 ax=0.1"), q.linea("SD fail=0 ax=0.2")
assert q.estado()["series"] == {"fail": [0, 0], "ax": [.1, .2]}, "lo que no es un fallo se grafica"
q = s.Placa()
for k in range(5):
    q.linea("ESP-ROM:esp32s3-20210327", 100 + k * 3)
    q.linea("rst:0x1 (POWERON),boot:0x8 (SPI_FAST_FLASH_BOOT)", 100.01 + k * 3)
assert [f["clave"] for f in q.fallos] == ["bucle"]
q = s.Placa()
for k in range(5):
    q.linea("ESP-ROM:esp32s3-20210327", 100 + k * 30)
assert not q.fallos, "reiniciarla a mano de vez en cuando no es un bucle"
print("✓ reconoce los fallos por su nombre, dice la línea y no confunde lo normal")

q = s.Placa()
for k in range(400):
    q.linea(f"\x1b[0;32mtemp: {20 + k / 100:.2f} C, alt={k}\x1b[0m")
q.linea("1.5, -2, 3e2"), q.linea("4,5,6"), q.linea("hora 12:30:05"), q.linea("\x00\x01")
e = q.estado()
assert len(e["series"]["temp"]) == 300 and e["series"]["alt"][-1] == 399 and e["series"]["valor 2"] == [-2, 5] and e["lineas"][0][2].startswith("temp") and len(q.estado(402)["lineas"]) == 1, e["series"].keys()
print("✓ separa los números para graficarlos")

# el programa exacto se busca por su huella: con otro no se adivina
s.traducir = real
elf = TMP / "a.elf"
elf.write_bytes(b"\x7fELF" + b"\0" * 14 + (94).to_bytes(2, "little") + b"programa")
huella = hashlib.sha256(elf.read_bytes()).hexdigest()
s._elfs = lambda: [elf]
assert s._el_mismo(huella[:9]) == elf and s._el_mismo("abcdef012") is None and s._el_mismo("") is None and s.traducir(["0x42002a39"], "abcdef012") == []
q = s.Placa()
for x in CHOQUE.splitlines():
    q.linea(x)
espera(q)
assert not q.fallos[0]["donde"] and "no está compilado el mismo programa" in q.fallos[0]["sin_donde"]
print("✓ si no es el mismo programa, lo dice en vez de adivinar")


class Falso:
    """Un puerto de mentira que se desconecta a la mitad."""
    abiertos, cerrados, fallar = [], 0, False

    def __init__(self, *_, **__):
        self.dtr = self.rts = None
        self.trozos = [b"hola\r\ntem", b"p: 5\nBrownout det", b"ector was triggered\n"]

    def open(self):
        if Falso.fallar:
            raise serial.SerialException("could not open port 'COM99': PermissionError(13, 'Acceso denegado.')")
        Falso.abiertos.append((self.port, self.dtr, self.rts))

    in_waiting = 0

    def read(self, _):
        if self.trozos:
            return self.trozos.pop(0)
        time.sleep(.02)
        if len(Falso.abiertos) == 1:
            raise serial.SerialException("se fue")
        return b""

    def close(self):
        Falso.cerrados += 1


serial.Serial = Falso
s.puertos = lambda: [{"puerto": "COM99", "nombre": "USB JTAG", "nativo": True}]
avisos = []


async def avisar(texto, forzar=False):
    avisos.append(texto)


async def main():
    extras.JARVIS = extras.Jarvis(None, None, avisar, None)
    assert "Mirando COM99" in await s.vigilar()
    fin = time.time() + 6
    while len(Falso.abiertos) < 2 or s.MONITOR.placa.n < 6:
        assert time.time() < fin, (Falso.abiertos, s.MONITOR.placa.n)
        await asyncio.sleep(.05)
    dice = s.contar()
    assert "voltaje cayó" in dice and "temp: 5" in dice and "Aliméntalos aparte" in dice and avisos == ["La placa: el voltaje cayó por debajo de lo mínimo."], (dice, avisos)
    assert Falso.abiertos[0] == ("COM99", True, False), "sin tocar la línea que reinicia la placa"
    assert "Solté COM99" in await s.soltar() and "No tenía" in await s.soltar()
    # con la línea del programa todavía buscándose, el puerto se cierra enseguida
    s.traducir, soltado = lambda *_: time.sleep(4) or [], Falso.cerrados
    await s.vigilar()
    for x in CHOQUE.splitlines():
        s.MONITOR.placa.linea(x)
    antes = time.time()
    assert "Solté COM99" in await s.soltar() and time.time() - antes < 2 and Falso.cerrados > soltado
    s.MONITOR = type("M", (), {"puerto": "COM99", "soltar": lambda _: None, "hilo": type("H", (), {"is_alive": lambda _: True})()})()
    assert "todavía no queda libre" in await s.soltar()
    Falso.fallar = True
    for args, motivo in ((("COM99",), "está ocupado"), (("COM3",), "¿Cuál?"), (("COM99", 1234), "velocidad")):
        try:
            await s.vigilar(*args)
            raise SystemExit("debía fallar")
        except ValueError as e:
            assert motivo in str(e), e
    s.puertos = lambda: []
    assert "No veo ninguna placa" in await s.placa_vigilar(None) and "No estoy mirando" in await s.placa_que_paso(None)
asyncio.run(main())
app = FastAPI()
app.include_router(s.rutas)
with TestClient(app) as c:
    assert c.get("/serial").status_code == 200 and c.get("/api/serial").json()["abierto"] == "" and c.post("/api/serial", json={"puerto": "COM1"}).status_code == 400
print("✓ abre, aguanta que la placa se reinicie, avisa y suelta el puerto")
