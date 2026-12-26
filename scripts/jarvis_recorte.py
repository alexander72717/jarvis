"""Win+Shift+O: marca un rectángulo en la pantalla y su texto queda copiado. Se lee en este PC con el OCR de Windows."""
import ctypes
import threading
import tkinter as tk
import traceback

from PIL import Image, ImageEnhance, ImageGrab, ImageTk


def leer(img: Image.Image) -> str:
    """El texto en orden de lectura. La letra pequeña se amplía: el OCR de Windows falla por debajo de ~20 px de alto."""
    from jarvis import ocr

    escala = max(1.0, min(4.0, 2500 / max(img.size)))
    margen = Image.new("RGB", (img.width + 24, img.height + 24), img.convert("RGB").getpixel((0, 0)))  # pegado al borde no lo ve
    margen.paste(img, (12, 12))
    filas: list[list[dict]] = []
    for linea in sorted(ocr.leer(margen, escala), key=lambda r: r["caja"][1]):
        x0, y0, x1, y1 = linea["caja"]
        medio = (y0 + y1) / 2
        if filas and filas[-1][0]["caja"][1] <= medio <= filas[-1][0]["caja"][3]:  # trozos de un mismo renglón
            filas[-1].append(linea)
        else:
            filas.append([linea])
    return "\n".join("  ".join(p["texto"] for p in sorted(f, key=lambda r: r["caja"][0])) for f in filas).strip()


class Recorte:
    abierto = False

    def __init__(self, raiz: tk.Misc, listo):
        if Recorte.abierto:
            return
        Recorte.abierto = True
        self.listo = listo
        u = ctypes.windll.user32
        x, y, w, h = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # todas las pantallas juntas
        self.foto = ImageGrab.grab(all_screens=True)
        self.oscura = ImageTk.PhotoImage(ImageEnhance.Brightness(self.foto).enhance(0.55), master=raiz)
        self.clara = None
        self.v = tk.Toplevel(raiz)
        self.v.overrideredirect(True)
        self.v.attributes("-topmost", True)
        self.v.geometry(f"{w}x{h}+{x}+{y}")
        self.c = tk.Canvas(self.v, highlightthickness=0, cursor="crosshair")
        self.c.pack(fill="both", expand=True)
        self.c.create_image(0, 0, image=self.oscura, anchor="nw")
        self.c.create_text(u.GetSystemMetrics(0) // 2 - x, 40 - y, text="Marca el texto que quieres copiar · Esc para salir", fill="white", font=("Segoe UI", 13))
        self.desde = None
        self.c.bind("<ButtonPress-1>", lambda e: setattr(self, "desde", (e.x, e.y)))
        self.c.bind("<B1-Motion>", self.arrastrar)
        self.c.bind("<ButtonRelease-1>", self.soltar)
        self.c.bind("<Button-3>", lambda _e: self.cerrar())
        self.v.bind("<Escape>", lambda _e: self.cerrar())
        self.v.update_idletasks()
        self.v.focus_force()

    def cerrar(self):
        Recorte.abierto = False
        self.v.destroy()

    def _caja(self, e):
        (x0, y0), x1, y1 = self.desde, e.x, e.y
        return max(0, min(x0, x1)), max(0, min(y0, y1)), min(self.foto.width, max(x0, x1)), min(self.foto.height, max(y0, y1))

    def arrastrar(self, e):
        if not self.desde:
            return
        caja = self._caja(e)
        self.c.delete("marca")
        if caja[2] - caja[0] < 2 or caja[3] - caja[1] < 2:
            return
        self.clara = ImageTk.PhotoImage(self.foto.crop(caja), master=self.v)
        self.c.create_image(caja[0], caja[1], image=self.clara, anchor="nw", tags="marca")
        self.c.create_rectangle(*caja, outline="#a9bed4", width=2, tags="marca")

    def soltar(self, e):
        if not self.desde:
            return
        caja = self._caja(e)
        self.cerrar()
        if caja[2] - caja[0] < 8 or caja[3] - caja[1] < 8:
            return
        img = self.foto.crop(caja)

        def trabajar():
            texto = ""
            try:
                texto = leer(img)
                if texto:
                    from jarvis.escritorio import poner_portapapeles

                    poner_portapapeles(texto)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            self.listo(texto)
        threading.Thread(target=trabajar, daemon=True).start()
