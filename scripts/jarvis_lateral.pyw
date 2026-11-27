"""JARVIS en el PC es solo la isla de arriba al centro (scripts/jarvis_isla.py): muestra lo que importa y, al tocarla,
la conversación se despliega debajo de ella. Se vuelve a guardar cuando trabajas en otra cosa.

La conversación es la interfaz web en modo lateral (?lateral=1) abierta como app de Edge, sin marco y con esquinas
redondeadas: así conserva la voz neuronal de Edge y el micrófono. Se despliega desde la isla recortando la ventana.
Clic en la isla: abrir/guardar · clic derecho: fijar abierta o salir. La tecla rombo también la abre.
Se arranca con JARVIS-lateral.bat (o con Windows, con scripts/instalar_inicio.ps1).
"""
import ctypes
import json
import os
import subprocess
import sys
import time
import tkinter as tk
import urllib.request
from ctypes import wintypes
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PREFS = RAIZ / "data" / "lateral.json"
TITULO = "JARVIS lateral"  # document.title del modo lateral en web/app.js
ANCHO_PANEL, ALTO_PANEL = 440, 660
RADIO = 24   # esquinas de la conversación: bien redondas (el borde lo dibuja la página, ver estilo.css)

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
# sin esto, HWND_TOPMOST (-1) y los estilos viajan como enteros de 32 bits y Windows los rechaza
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetParent.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]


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
gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
gdi32.CreateRectRgn.restype = wintypes.HANDLE
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas en píxeles reales, iguales a las de Windows
except (AttributeError, OSError):
    user32.SetProcessDPIAware()
ESCALA = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
DEBAJO_ISLA = round((8 + 36 + 8) * ESCALA)  # la conversación empieza justo debajo de la isla

SW_HIDE, SW_SHOWNA, SW_RESTORE = 0, 8, 9
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x20, 0x40
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU, WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0xC00000, 0x40000, 0x80000, 0x20000, 0x10000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000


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


def ruta_edge() -> str | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").exists():
            return str(Path(base) / "Microsoft/Edge/Application/msedge.exe")
    return None


def buscar_panel() -> int:
    """La ventana de la conversación (app de Edge con el título del modo lateral), aunque esté escondida.
    Si quedaron varias (p. ej. tras reiniciar Edge), se queda con una y cierra las demás."""
    encontrada = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def una(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        clase = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, clase, 64)
        if buf.value == TITULO and clase.value.startswith("Chrome_WidgetWin"):
            encontrada.append(hwnd)
        return True

    user32.EnumWindows(una, 0)
    for sobra in encontrada[1:]:
        user32.PostMessageW(sobra, 0x0010, 0, 0)  # WM_CLOSE
    return encontrada[0] if encontrada else 0


def area_trabajo() -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA: pantalla sin la barra de tareas
    return r.left, r.top, r.right, r.bottom


def suave(t: float) -> float:
    return 1 - (1 - t) ** 3  # ease-out cúbico


class Lateral:
    def __init__(self):
        self.prefs = {"fijo": False}
        try:
            self.prefs.update(json.loads(PREFS.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.abierto = False
        self.hwnd = 0
        self.fuera_desde = None
        self.mostrado = 0.0
        self.ancho_lienzo = 0  # ancho extra (px) mientras JARVIS muestra algo en el lienzo
        self.reintento = time.time()

        self.raiz = tk.Tk()
        self.raiz.withdraw()  # en pantalla solo está la isla
        from jarvis_isla import Isla

        self.isla = Isla(self.raiz, URL, self.alternar, self.menu)
        self.raiz.after(400, self.vigilar)

    def menu(self, e):
        m = tk.Menu(self.raiz, tearoff=0, bd=0, font=("Segoe UI", 10))
        m.add_command(label=("✓  " if self.prefs["fijo"] else "     ") + "Dejar la conversación abierta", command=self.alternar_fijo)
        m.add_separator()
        m.add_command(label="     Salir de JARVIS", command=self.salir)
        m.tk_popup(e.x_root, e.y_root)

    def alternar_fijo(self):
        self.prefs["fijo"] = not self.prefs["fijo"]
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            PREFS.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            pass

    # ---------- la conversación, debajo de la isla ----------
    def rect_panel(self) -> tuple[int, int, int, int]:
        izq, arriba, der, abajo = area_trabajo()
        y = arriba + DEBAJO_ISLA
        alto = min(round(ALTO_PANEL * ESCALA), abajo - y - 16)
        # con el lienzo abierto crece hacia los dos lados, siempre centrada bajo la isla
        ancho = min(round(ANCHO_PANEL * ESCALA) + self.ancho_lienzo, der - izq - 32)
        return (izq + der - ancho) // 2, y, ancho, alto

    def preparar_ventana(self, hwnd: int):
        """Sin marco ni botón en la barra de tareas (Edge a veces devuelve el marco)."""
        est = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
        nuevo = est & ~(WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        ex_nuevo = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if nuevo != est or ex_nuevo != ex:
            user32.SetWindowLongPtrW(hwnd, GWL_STYLE, nuevo)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex_nuevo)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED | 0x4)
        for _ in range(30):  # recién abierta, la página tarda un momento en contar cuánto mide el marco de Edge
            if hasattr(self, "_marco"):
                break
            time.sleep(0.1)
            self.marco()

    def recortar(self, w: int, h: int):
        """Solo se ve la parte de arriba de la ventana, de alto h: así parece que se desenrolla desde la isla."""
        m = getattr(self, "_marco", {"arriba": 0, "lados": 0, "abajo": 0})
        user32.SetWindowRgn(self.hwnd, gdi32.CreateRoundRectRgn(m["lados"], m["arriba"], m["lados"] + w + 1, m["arriba"] + max(1, h) + 1,
                                                                 round(RADIO * ESCALA) * 2, round(RADIO * ESCALA) * 2), True)

    def sin_recorte(self) -> bool:
        """Edge a veces quita el recorte al tomar el foco: entonces asoma su barra de título y las esquinas salen cuadradas."""
        rgn = gdi32.CreateRectRgn(0, 0, 0, 0)
        try:
            return user32.GetWindowRgn(self.hwnd, rgn) == 0  # ERROR: la ventana no tiene recorte
        finally:
            gdi32.DeleteObject(rgn)

    def asegurar_panel(self) -> int:
        self.hwnd = self.hwnd if self.hwnd and user32.IsWindow(self.hwnd) else buscar_panel()
        if self.hwnd:
            return self.hwnd
        edge = ruta_edge()
        if not edge:
            import webbrowser

            webbrowser.open(URL)
            return 0
        arrancar_nucleo()
        x, y, w, h = self.rect_panel()
        # perfil propio: la conversación es otro Edge, aparte del navegador de siempre
        perfil = RAIZ / "data" / "edge_lateral"
        subprocess.Popen([edge, f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
                          f"--app={URL}/?lateral=1&lado=derecha", f"--window-size={w},{h}",
                          f"--window-position={x},{-h - 100}", "--autoplay-policy=no-user-gesture-required"])
        for _ in range(80):
            time.sleep(0.25)
            self.hwnd = buscar_panel()
            if self.hwnd:
                user32.ShowWindow(self.hwnd, SW_HIDE)  # que no aparezca de golpe: se despliega desde la isla
                time.sleep(0.6)  # la interfaz termina de arrancar mientras tanto
                break
        return self.hwnd

    def marco(self) -> dict:
        """Lo que mide la barra de título que Edge dibuja dentro de la ventana (lo cuenta la propia página)."""
        try:
            m = json.loads(urllib.request.urlopen(URL + "/api/lateral", timeout=1).read())
            self._estado = m  # incluye «abrir»: la tecla rombo pide mostrar la conversación
            if m.get("arriba") is not None:
                self._marco = m
        except (OSError, ValueError):
            pass
        return getattr(self, "_marco", {"arriba": 0, "lados": 0, "abajo": 0})

    def mover_panel_a(self, x, y, w, h, extra=0):
        # la ventana real es más grande: la barra de título queda por encima, fuera de la región visible
        m = getattr(self, "_marco", {"arriba": 0, "lados": 0, "abajo": 0})
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, int(x) - m["lados"], int(y) - m["arriba"],
                            int(w) + 2 * m["lados"], int(h) + m["arriba"] + m["abajo"], SWP_NOACTIVATE | extra)

    def desenrollar(self, desde: float, hasta: float, w: int, h: int, dur: float):
        t0 = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - t0) / dur)
            self.recortar(w, round(h * (desde + (hasta - desde) * suave(t))))
            if t >= 1:
                break
            time.sleep(0.008)

    def cambiar_ancho(self, nuevo: int):
        """El lienzo se abrió o se cerró: la ventana se ensancha (o encoge) hacia los dos lados."""
        x0, y, w0, h = self.rect_panel()
        self.ancho_lienzo = nuevo
        x1, _, w1, _ = self.rect_panel()
        if not self.abierto:
            return
        t0 = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - t0) / 0.3)
            k = suave(t)
            w = int(w0 + (w1 - w0) * k)
            self.mover_panel_a(x0 + (x1 - x0) * k, y, w, h)
            self.recortar(w, h)
            if t >= 1:
                break
            time.sleep(0.01)

    def mostrar(self):
        hwnd = self.asegurar_panel()
        if not hwnd:
            return
        x, y, w, h = self.rect_panel()
        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):  # Edge recuerda «maximizada» en su perfil
            user32.ShowWindow(hwnd, SW_RESTORE)
        self.preparar_ventana(hwnd)
        self.recortar(w, 1)
        self.mover_panel_a(x, y, w, h, extra=SWP_SHOWWINDOW)
        user32.ShowWindow(hwnd, SW_SHOWNA)
        self.abierto = True
        self.isla.encima()  # la isla queda por encima de la conversación
        self.desenrollar(0.0, 1.0, w, h, 0.28)
        dar_foco(hwnd)
        self.recortar(w, h)  # al tomar el foco Edge puede haberlo quitado
        self.fuera_desde = None
        self.mostrado = time.time()
        self.tuvo_foco = False

    def esconder(self):
        if self.hwnd and user32.IsWindow(self.hwnd) and user32.IsWindowVisible(self.hwnd):
            _, _, w, h = self.rect_panel()
            self.desenrollar(1.0, 0.0, w, h, 0.2)
            user32.ShowWindow(self.hwnd, SW_HIDE)  # sigue vivo: JARVIS puede terminar de hablar
        self.abierto = False

    def alternar(self):
        self.esconder() if self.abierto else self.mostrar()

    def vigilar(self):
        """Se guarda sola cuando trabajas en otra ventana, salvo que esté fijada."""
        try:
            # ¿JARVIS abrió o cerró el lienzo? (la página lo avisa al núcleo)
            pedido = int(self.marco().get("lienzo", 0) or 0)
            if pedido != self.ancho_lienzo:
                abrir = pedido > 0 and not self.abierto and self.hwnd and user32.IsWindow(self.hwnd)
                self.cambiar_ancho(pedido)
                if abrir:
                    self.mostrar()  # quiere enseñar algo: la conversación sale sola
            # tecla rombo: el núcleo sube «abrir» y la conversación se despliega
            abrir_pedido = int(getattr(self, "_estado", {}).get("abrir", 0) or 0)
            if not hasattr(self, "abrir_visto"):
                self.abrir_visto = abrir_pedido  # al arrancar no se abre por pedidos viejos
            elif abrir_pedido != self.abrir_visto:
                self.abrir_visto = abrir_pedido
                if not self.abierto:
                    self.mostrar()
            if self.abierto:
                if not (self.hwnd and user32.IsWindow(self.hwnd)) or not user32.IsWindowVisible(self.hwnd):
                    self.abierto = False  # la cerraron (Alt+F4)
                elif self.sin_recorte():
                    _, _, w, h = self.rect_panel()
                    self.recortar(w, h)
                elif user32.IsZoomed(self.hwnd):
                    # maximizada (Win+↑): Edge encoge su contenido y no cabe
                    user32.ShowWindow(self.hwnd, SW_RESTORE)
                    x, y, w, h = self.rect_panel()
                    self.preparar_ventana(self.hwnd)
                    self.mover_panel_a(x, y, w, h)
                    self.recortar(w, h)
                elif not self.prefs["fijo"] and time.time() - self.mostrado > 1.5:  # al abrir, Edge a veces pasa el foco a otra ventana suya un instante
                    activa = user32.GetForegroundWindow()
                    # Edge a veces pasa el foco a otra ventana interna suya: cuenta como la conversación
                    propia = activa in (self.hwnd, self.isla.hwnd()) or (activa and proceso(activa) == proceso(self.hwnd))
                    if activa == self.hwnd:
                        self.tuvo_foco = True
                    # solo se guarda si llegó a tener el foco y lo perdió: si Windows no se lo dio, no la cierra por eso
                    if propia or not activa or not getattr(self, "tuvo_foco", False):
                        self.fuera_desde = None
                    elif self.fuera_desde is None:
                        self.fuera_desde = time.time()
                    elif time.time() - self.fuera_desde > 0.6:
                        self.esconder()
            # si la conversación murió (cerraron Edge, se reinició…), se vuelve a crear escondida: así JARVIS
            # siempre tiene dónde mostrar el lienzo
            if not (self.hwnd and user32.IsWindow(self.hwnd)) and time.time() - self.reintento > 10:
                self.reintento = time.time()
                self.abierto = False
                if nucleo_vivo():
                    self.asegurar_panel()
        finally:
            self.raiz.after(250, self.vigilar)

    def salir(self):
        if self.hwnd and user32.IsWindow(self.hwnd):
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE: que no quede una ventana invisible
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
    if not nucleo_vivo():  # al iniciar Windows no hay nadie que lo arranque
        arrancar_nucleo()
    Lateral().correr(abrir="--cerrado" not in sys.argv)
