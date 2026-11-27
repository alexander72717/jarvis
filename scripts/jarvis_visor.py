"""El visor de JARVIS: muestra dentro de la interfaz, sin abrir ningún navegador, lo que no es texto (los visuales que
dibuja JARVIS y los tableros de análisis). Es una ventana sin marco, redonda como la conversación, pegada a su lado.

Usa el motor web que ya trae Windows (WebView2) a través de pywebview: no es una ventana de Edge ni comparte nada con él.
Lo abre scripts/jarvis_conversacion.py como un proceso aparte (pywebview necesita su propio bucle) y lo cierra al guardarse.
    pythonw jarvis_visor.py --url http://... | --archivo visual.html  --titulo T --x X --y Y --ancho W --alto H
(posición y tamaño en píxeles lógicos, a escala 100 %: pywebview los ajusta a la escala de la pantalla)
"""
import argparse
import ctypes
from pathlib import Path

import webview

RAIZ = Path(__file__).resolve().parent.parent
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 20, 33, 2
# la página no puede cerrar su propia ventana: «cerrar» (y Esc) le piden al visor que se cierre
CERRAR = """window.close = () => window.pywebview.api.cerrar();
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.pywebview.api.cerrar(); });"""


class Api:
    _ventana = None  # con «_»: pywebview no la expone a la página (si no, intenta leerla desde otro hilo y falla)

    def cerrar(self):
        self._ventana.destroy()


def redondear(ventana):
    """Esquinas redondas y sombra del sistema, como la isla."""
    try:
        hwnd = ventana.native.Handle.ToInt64()
    except AttributeError:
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
    for n in ("x", "y", "ancho", "alto"):
        a.add_argument(f"--{n}", type=int, required=True)
    args = a.parse_args()
    api = Api()
    destino = args.url or Path(args.archivo).resolve().as_uri()
    ventana = webview.create_window(args.titulo, destino, x=args.x, y=args.y, width=args.ancho, height=args.alto,
                                    frameless=True, on_top=True, easy_drag=False, background_color="#1f1f1f", js_api=api,
                                    focus=not args.sin_foco)
    api._ventana = ventana
    ventana.events.loaded += lambda: ventana.evaluate_js(CERRAR)
    webview.start(redondear, ventana, gui="edgechromium", private_mode=False,
                  storage_path=str(RAIZ / "data" / "visor"))  # su propio almacenamiento, aparte de cualquier navegador


if __name__ == "__main__":
    main()
