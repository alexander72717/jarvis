"""El visor de JARVIS: muestra dentro de la interfaz, sin abrir ningún navegador, lo que no es texto (los visuales que
dibuja JARVIS y los tableros de análisis), dentro de la misma ventana de la conversación.

Usa el motor web que ya trae Windows (WebView2) a través de pywebview: no es una ventana de Edge ni comparte nada con él.
Lo abre scripts/jarvis_conversacion.py como un proceso aparte (pywebview necesita su propio bucle): con --incrustado avisa
cuál es su ventana y la conversación la mete dentro de la suya, a la izquierda del chat. Se cierra al guardarse.
    pythonw jarvis_visor.py --url http://... | --archivo visual.html  --titulo T --x X --y Y --ancho W --alto H
(posición y tamaño en píxeles lógicos, a escala 100 %: pywebview los ajusta a la escala de la pantalla)
"""
import argparse
import ctypes
from pathlib import Path

import webview

RAIZ = Path(__file__).resolve().parent.parent
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 20, 33, 2
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x80, 0x40000
# la página no puede cerrar su propia ventana: «cerrar» (y Esc) le piden al visor que se cierre
CERRAR = """window.close = () => window.pywebview.api.cerrar();
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.pywebview.api.cerrar(); });"""


class Api:
    _ventana = None  # con «_»: pywebview no la expone a la página (si no, intenta leerla desde otro hilo y falla)

    def cerrar(self):
        self._ventana.destroy()


def sin_icono(ventana):
    """JARVIS no pone iconos en la barra de tareas. Por el estilo y no con ShowInTaskbar, que recrea la ventana y deja el visor en blanco."""
    u, hwnd = ctypes.windll.user32, ctypes.c_void_p(ventana.native.Handle.ToInt64())
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, u.GetWindowLongW(hwnd, GWL_EXSTYLE) & ~WS_EX_APPWINDOW | WS_EX_TOOLWINDOW)


def preparar(ventana, incrustado: bool):
    """Suelta: esquinas redondas y sombra del sistema, como la isla. Incrustada: dice cuál es su ventana."""
    ventana.events.shown.wait(15)  # pywebview llama a esto apenas arranca, antes de que la ventana exista
    try:
        hwnd = ventana.native.Handle.ToInt64()
    except AttributeError:
        return
    if incrustado:
        print(f"ventana {hwnd}", flush=True)
        return
    for atributo, valor in ((DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND), (DWMWA_USE_IMMERSIVE_DARK_MODE, 1)):
        v = ctypes.c_int(valor)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), atributo, ctypes.byref(v), 4)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--url")
    a.add_argument("--archivo")
    a.add_argument("--titulo", default="JARVIS")
    a.add_argument("--sin-foco", action="store_true", help="para pruebas: se muestra sin quitarle el foco a nadie")
    a.add_argument("--incrustado", action="store_true", help="avisa su ventana para que la conversación la meta dentro de la suya")
    for n in ("x", "y", "ancho", "alto"):
        a.add_argument(f"--{n}", type=int, required=True)
    args = a.parse_args()
    api = Api()
    destino = args.url or Path(args.archivo).resolve().as_uri()
    ventana = webview.create_window(args.titulo, destino, x=args.x, y=args.y, width=args.ancho, height=args.alto,
                                    frameless=True, on_top=not args.incrustado, easy_drag=False, background_color="#1f1f1f", js_api=api,
                                    focus=not args.sin_foco)
    api._ventana = ventana
    ventana.events.before_show += lambda: sin_icono(ventana)
    ventana.events.loaded += lambda: ventana.evaluate_js(CERRAR)
    webview.start(preparar, (ventana, args.incrustado), gui="edgechromium", private_mode=False,
                  storage_path=str(RAIZ / "data" / "visor"))  # su propio almacenamiento, aparte de cualquier navegador


if __name__ == "__main__":
    main()
