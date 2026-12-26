"""JARVIS en el PC es solo la isla de arriba al centro (scripts/jarvis_isla.py): muestra lo que importa y, al tocarla,
la conversación (scripts/jarvis_conversacion.py) se despliega debajo de ella. Se guarda sola cuando trabajas en otra cosa.
Todo es de JARVIS y de este PC: sin navegador. Clic en la isla: abrir/guardar · clic derecho: dejarla abierta o salir.
La tecla rombo también la abre (y escucha). Se arranca con JARVIS-lateral.bat (o con Windows, con scripts/instalar_inicio.ps1).
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
from ctypes import wintypes
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PREFS = RAIZ / "data" / "lateral.json"

user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas en píxeles reales, iguales a las de Windows
except (AttributeError, OSError):
    user32.SetProcessDPIAware()
ESCALA = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
DEBAJO_ISLA = round((8 + 36 + 8) * ESCALA)  # la conversación empieza justo debajo de la isla


def puerto() -> int:
    env = RAIZ / ".env"
    for linea in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        if linea.startswith("JARVIS_PUERTO=") and linea.split("=", 1)[1].strip():
            return int(linea.split("=", 1)[1])
    return 8765


URL = f"http://127.0.0.1:{puerto()}"


def nucleo_vivo() -> bool:
    try:
        urllib.request.urlopen(URL + "/api/ping", timeout=1.5)
        return True
    except OSError:
        return False


def arrancar_nucleo():
    if nucleo_vivo():
        return
    py = RAIZ / ".venv" / "Scripts" / "pythonw.exe"
    subprocess.Popen([str(py), "-m", "jarvis"], cwd=RAIZ, creationflags=0x08000000)  # sin consola
    for _ in range(60):
        time.sleep(1)
        if nucleo_vivo():
            return


def cuidar_nucleo():
    """Si el núcleo se cae, la isla y la conversación se quedan esperando: lo vuelve a arrancar (el mutex evita dos)."""
    while True:
        time.sleep(15)
        if not nucleo_vivo():
            time.sleep(3)  # un reinicio a propósito tarda unos segundos: no pisarlo
            if not nucleo_vivo():
                arrancar_nucleo()


def area_trabajo() -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA: pantalla sin la barra de tareas
    return r.left, r.top, r.right, r.bottom


def suave(t: float) -> float:
    return 1 - (1 - t) ** 3  # ease-out cúbico


def proceso(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def dar_foco(hwnd: int):
    """Windows no deja que cualquiera robe el foco: se une un momento a la ventana que lo tiene y se lo pasa."""
    actual = user32.GetForegroundWindow()
    hilo_actual = user32.GetWindowThreadProcessId(actual, None) if actual else 0
    propio = ctypes.windll.kernel32.GetCurrentThreadId()
    unido = hilo_actual and hilo_actual != propio and user32.AttachThreadInput(propio, hilo_actual, True)
    user32.keybd_event(0x12, 0, 0, 0)  # un Alt «fantasma» también ayuda a que Windows ceda el foco
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)
    if unido:
        user32.AttachThreadInput(propio, hilo_actual, False)


class Lateral:
    def __init__(self):
        self.prefs = {"fijo": False, "oido": False, "seguir": True}
        try:
            self.prefs.update(json.loads(PREFS.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.abierto = False
        self.fuera_desde = None
        self.mostrado = 0.0
        self.tuvo_foco = False
        self.abrir_pedido = False

        self.raiz = tk.Tk()
        self.raiz.withdraw()  # en pantalla solo está la isla
        from jarvis_conversacion import Conversacion
        from jarvis_isla import Isla, recibir_archivos

        self.isla = Isla(self.raiz, URL, self.alternar, self.menu, lambda rutas: (self.mostrar(), self.conv.soltados(rutas)))
        _, arriba, _, abajo = area_trabajo()
        self.conv = Conversacion(self.raiz, URL, self.mostrar, self.esconder, abajo - arriba - DEBAJO_ISLA - 16, self.prefs)
        recibir_archivos(self.raiz, self.conv.v, self.conv.soltados)  # y sobre la conversación, si está abierta
        self.isla.voz = lambda: (None if self.conv.estado == "espera" else self.conv.estado, bool(self.conv.oido and self.conv.oido.siempre and self.conv.mic.abierto))
        if self.prefs["oido"]:
            self.conv.atender_nombre(True)
        self.raiz.after(5000, self.cuidar_oido)
        self.raiz.after(400, self.vigilar)
        threading.Thread(target=cuidar_nucleo, daemon=True).start()
        threading.Thread(target=self.consultar, daemon=True).start()

    def menu(self, e):
        m = tk.Menu(self.raiz, tearoff=0, bd=0, font=("Segoe UI", 10))
        m.add_command(label=("✓  " if self.prefs["fijo"] else "     ") + "Dejar la conversación abierta", command=lambda: self.alternar_pref("fijo"))
        m.add_command(label=("✓  " if self.prefs["oido"] else "     ") + "Atender a «Oye Jarvis»", command=self.alternar_oido)
        m.add_command(label=("✓  " if self.prefs["seguir"] else "     ") + "Seguir escuchando tras responder", command=lambda: self.alternar_pref("seguir"))
        m.add_command(label="     Listas y diagramas guardados", command=lambda: (self.mostrar(), self.conv.abrir_guardado()))
        m.add_command(label="     Todo lo que sabe hacer", command=lambda: (self.mostrar(), self.conv.abrir_visor("Todo lo que sabe hacer", URL + "/mas")))
        m.add_command(label="     App para el celular (QR)", command=lambda: (self.mostrar(), self.conv.mostrar_qr()))
        m.add_separator()
        m.add_command(label="     Salir de JARVIS", command=self.salir)
        m.tk_popup(e.x_root, e.y_root)

    def cuidar_oido(self):
        if self.conv.oido:
            self.conv.mic.revisar()
        self.raiz.after(5000, self.cuidar_oido)

    def alternar_oido(self):
        si = not self.prefs["oido"]
        if not self.conv.atender_nombre(si):
            self.conv.atender_nombre(False)  # si no, cuidar_oido abriría el micrófono más tarde con la opción apagada
            self.mostrar()
            self.conv.escribir("No pude: faltan los modelos (scripts\\descargar_oido.ps1) o el micrófono.", "nota")
            si = False
        elif si:
            self.mostrar()
            self.conv.escribir("Ya te escucho: di «Oye Jarvis» cuando quieras. Se decide en este PC, nada sale a internet hasta que me llamas. "
                               "Se apaga en este mismo menú.", "aviso")
        self.alternar_pref("oido", si)

    def alternar_pref(self, cual: str, valor: bool | None = None):
        self.prefs[cual] = not self.prefs[cual] if valor is None else valor
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            PREFS.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            pass

    def lugar(self) -> tuple[int, int, int]:
        izq, arriba, der, abajo = area_trabajo()
        y = arriba + DEBAJO_ISLA
        return (izq + der - self.conv.W) // 2, y, min(self.conv.H, abajo - y - 16)

    def desenrollar(self, desde: float, hasta: float, dur: float):
        """La conversación crece hacia abajo desde la isla (o se recoge hacia ella)."""
        x, y, alto = self.lugar()
        t0 = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - t0) / dur)
            self.conv.colocar(x, y, round(alto * (desde + (hasta - desde) * suave(t))))
            self.raiz.update_idletasks()
            if t >= 1:
                break
            time.sleep(0.008)

    def mostrar(self):
        if self.abierto:
            return
        x, y, _ = self.lugar()
        self.conv.colocar(x, y, 1)
        self.conv.v.deiconify()
        self.conv.v.attributes("-topmost", True)
        self.abierto = True
        self.isla.encima()
        self.desenrollar(0.0, 1.0, 0.26)
        dar_foco(self.conv.hwnd())
        self.conv.entrada.focus_set()
        self.fuera_desde, self.mostrado, self.tuvo_foco = None, time.time(), False

    def esconder(self):
        if self.abierto:
            self.conv.cerrar_visor()  # lo que se mostraba al lado se guarda con ella
            self.desenrollar(1.0, 0.0, 0.18)
            self.conv.v.withdraw()  # sigue conectada: JARVIS puede terminar de hablar y decir los avisos
        self.abierto = False

    def alternar(self):
        self.esconder() if self.abierto else self.mostrar()

    def consultar(self):
        """En su propio hilo (con el núcleo ocupado, esperar la respuesta congelaba la ventana): avisa que la conversación está
        viva, porque el núcleo cuenta con ella para la tecla rombo, y se entera de si piden abrirla."""
        visto = None
        while True:
            try:
                with urllib.request.urlopen(URL + "/api/lateral", timeout=2) as r:
                    abrir = int(json.loads(r.read()).get("abrir", 0) or 0)
                if visto is not None and abrir > visto:  # al arrancar no se abre por pedidos viejos; si el núcleo reinicia, cuenta de cero
                    self.abrir_pedido = True
                visto = abrir
            except (OSError, ValueError):
                pass
            time.sleep(0.25)

    def vigilar(self):
        """Se guarda sola cuando trabajas en otra ventana, salvo que esté fijada."""
        try:
            if self.abrir_pedido:
                self.abrir_pedido = False
                self.mostrar()
            if self.abierto and not self.prefs["fijo"] and time.time() - self.mostrado > 1.0:
                activa = user32.GetForegroundWindow()
                # la isla, la conversación, su menú o el visor que muestra algo a su lado
                propia = bool(activa) and proceso(activa) in {os.getpid()} | self.conv.pids_visor()
                if propia:
                    self.tuvo_foco = True
                # solo se guarda si llegó a tener el foco y lo perdió: si Windows no se lo dio, no la cierra por eso
                if propia or not activa or not self.tuvo_foco:
                    self.fuera_desde = None
                elif self.fuera_desde is None:
                    self.fuera_desde = time.time()
                elif time.time() - self.fuera_desde > 0.6:
                    self.esconder()
        finally:
            self.raiz.after(250, self.vigilar)

    def salir(self):
        self.raiz.destroy()

    def correr(self, abrir: bool):
        if abrir:
            self.raiz.after(300, self.mostrar)
        self.raiz.mainloop()


if __name__ == "__main__":
    # una sola isla aunque abran el acceso directo dos veces
    ctypes.windll.kernel32.CreateMutexW(None, False, "JARVIS.Lateral")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        sys.exit(0)
    if sys.stderr is None:  # pythonw no tiene consola: sin esto un error se pierde sin rastro
        sys.stderr = open(RAIZ / "data" / "lateral.log", "a", encoding="utf-8", buffering=1)
        tk.Tk.report_callback_exception = lambda self, *e: __import__("traceback").print_exception(*e)
    if not nucleo_vivo():  # al iniciar Windows no hay nadie que lo arranque
        arrancar_nucleo()
    Lateral().correr(abrir="--cerrado" not in sys.argv)
