"""La isla de JARVIS: lo único de JARVIS que se ve en el PC. Una cápsula gris arriba al centro de la pantalla, con el
aspecto de Windows 11 (esquinas y sombra del sistema, tu tema claro u oscuro). Muestra lo que vale la pena ver de un
vistazo: lo que suena, lo próximo de tu día, los avisos y cuando JARVIS te escucha; sin nada de eso, queda en reposo
como una cápsula pequeña. Si el ratón solo pasa por encima, se vuelve casi transparente y los clics llegan a lo que hay debajo; si se queda
quieto encima medio segundo, crece con más detalle y controles, y un clic despliega la conversación.

Se aparta en juegos o presentaciones a pantalla completa.
La abre scripts/jarvis_lateral.pyw (mismo proceso). Los datos salen de /api/isla.
"""
import base64
import colorsys
import ctypes
import io
import json
import math
import threading
import time
import traceback
import tkinter as tk
import tkinter.font as tkfont
import urllib.request
import winreg
from collections import Counter
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageTk

user32, dwmapi, shell32 = ctypes.windll.user32, ctypes.windll.dwmapi, ctypes.windll.shell32
user32.GetParent.restype = wintypes.HWND
GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT = -20, 0x80000, 0x20
QUIETO = 0.5  # segundos con el ratón quieto encima para que la isla se pueda usar
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 20, 33, 2
ICONO = {"anterior": "", "siguiente": "", "reproducir": "", "pausa": "",
         "aviso": "", "agenda": "", "musica": ""}  # Segoe Fluent Icons (Windows 11) / MDL2 Assets


def _registro(ruta: str, nombre: str, defecto):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta) as k:
            return winreg.QueryValueEx(k, nombre)[0]
    except OSError:
        return defecto


def paleta() -> dict:
    """Los grises de los menús flotantes de Windows 11, en tu tema (sin color: todo JARVIS va en grises)."""
    claro = _registro(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 0) == 1
    if claro:
        return {"claro": True, "fondo": "#f3f3f3", "texto": "#1c1c1c", "sub": "#6b6b6b", "boton": "#e4e4e4", "acento": "#7a7a7a", "tinte": "#5d7590"}
    # tinte: un azul grisáceo apenas visible, para que los grises no se vean muertos
    return {"claro": False, "fondo": "#1f1f1f", "texto": "#f2f2f2", "sub": "#9a9a9a", "boton": "#2e2e2e", "acento": "#c9c9c9", "tinte": "#9fb4cc"}


def tinte_de(img, claro: bool = False) -> str | None:
    """El color con más vida de la portada, suavizado para que acompañe sin gritar. None si la portada es gris."""
    votos = Counter()
    for r, g, b in img.convert("RGB").resize((24, 24)).getdata():
        h, l, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if sat > 0.25 and 0.15 < l < 0.9:
            votos[round(h * 24) % 24] += sat
    if not votos or sum(votos.values()) < 8:  # unos pocos píxeles de color no hacen una portada de color
        return None
    r, g, b = colorsys.hls_to_rgb(votos.most_common(1)[0][0] / 24, 0.42 if claro else 0.68, 0.42)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def mezcla(a: str, b: str, k: float) -> str:
    """El color a con un k de b (para teñir apenas un fondo)."""
    ca, cb = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * k) for x, y in zip(ca, cb))


def pantalla_ocupada() -> bool:
    """Un juego, un video o una presentación a pantalla completa: la isla se aparta."""
    estado = ctypes.c_int(0)
    return shell32.SHQueryUserNotificationState(ctypes.byref(estado)) == 0 and estado.value in (2, 3, 4)


def area_trabajo() -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom


def faltan(ts: float, ahora: float) -> str:
    m = round((ts - ahora) / 60)
    if m <= 0:
        return "ahora"
    return f"en {m} min" if m < 60 else f"en {m // 60} h {m % 60:02d}" if m % 60 else f"en {m // 60} h"


def reloj(t: dict, ahora: float) -> str:
    """Lo que falta (o lo que lleva el cronómetro), calculado aquí: cuenta segundo a segundo sin preguntarle a nadie."""
    sube = t["tipo"] == "cronometro"
    s = t["resto"] if t["pausado"] else (ahora - t["inicio"] if sube else t["fin"] - ahora)
    s = max(0, math.floor(s) if sube else math.ceil(s))
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def contenido(d: dict, ahora: float) -> dict:
    """Qué muestra la isla, por prioridad: aviso, JARVIS escuchando, un tiempo corriendo, música, lo que viene en menos de una hora."""
    agenda = (d.get("agenda") or {}).get("proxima")
    if d.get("aviso"):
        return {"tipo": "aviso", "texto": d["aviso"]}
    if d.get("jarvis"):
        return {"tipo": "jarvis", "texto": {"escuchando": "Te escucho…", "pensando": "Pensando…"}.get(d["jarvis"], "JARVIS")}
    if d.get("tiempo"):
        t = d["tiempo"]
        nombre = "Descanso" if t["fase"] == "descanso" else t["nombre"] or ("Estudio" if t["fase"] else "")
        return {"tipo": "tiempo", "texto": reloj(t, ahora) + (f"  {nombre}" if nombre else "")}
    if d.get("musica"):
        m = d["musica"]
        return {"tipo": "musica", "texto": m["titulo"] + (f" · {m['artista']}" if m["artista"] else "")}
    if agenda and agenda["cuando"] - ahora <= 3600:
        hora = time.strftime("%H:%M", time.localtime(agenda["cuando"]))
        return {"tipo": "agenda", "texto": f"{hora}  {agenda['texto']} · {faltan(agenda['cuando'], ahora)}"}
    return {"tipo": "reposo", "texto": ""}  # nada que contar: una cápsula pequeña, siempre a mano


def recibir_archivos(raiz: tk.Tk, donde, soltar, encima=lambda _si: None):
    """Soltar archivos sobre «donde». Sin la librería todo sigue igual y solo falta esto."""
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD

        if not hasattr(raiz, "TkdndVersion"):
            TkinterDnD._require(raiz)
        donde.drop_target_register(DND_FILES)
    except Exception:
        traceback.print_exc()
        return

    def cambia(si, e):
        encima(si)
        return e.action

    def cae(e):
        encima(False)
        rutas = list(donde.tk.splitlist(e.data))
        if rutas:  # fuera del arrastre: si no, el Explorador se queda esperando
            donde.after(10, lambda: soltar(rutas))
        return "copy"
    donde.dnd_bind("<<DropEnter>>", lambda e: cambia(True, e))
    donde.dnd_bind("<<DropLeave>>", lambda e: cambia(False, e))
    donde.dnd_bind("<<Drop>>", cae)


class Isla:
    def __init__(self, raiz: tk.Tk, url: str, alternar, menu, soltar=None):
        self.url, self.alternar, self.soltando, self.recibe = url, alternar, False, False
        self.datos: dict = {}
        self.voz = lambda: (None, False)  # (qué hace JARVIS ahora mismo, si atiende a su nombre): lo sabe la conversación
        self.atiende = False
        self.vista = None
        self.expandida = False
        self.oculta = True
        self.portada_clave, self.portada_chica, self.portada_grande = None, None, None
        self.p = paleta()
        self.e = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
        self.w = self.h = 0.0

        self.v = tk.Toplevel(raiz)
        self.v.withdraw()
        self.v.attributes("-toolwindow", True)  # sin icono en la barra de tareas: al cambiar la transparencia, Tk le quita la marca si no
        self.v.protocol("WM_DELETE_WINDOW", lambda: None)  # Alt+F4 no la destruye: se sale por su menú
        self.v.overrideredirect(True)
        self.v.attributes("-topmost", True)
        self.c = tk.Canvas(self.v, highlightthickness=0, bd=0, cursor="hand2")
        self.c.pack(fill="both", expand=True)
        familias = set(tkfont.families(raiz))
        texto = next((f for f in ("Segoe UI Variable Text", "Segoe UI") if f in familias), "Segoe UI")
        self.f_texto = tkfont.Font(family=texto, size=-round(13 * self.e))
        self.f_titulo = tkfont.Font(family=texto, size=-round(14 * self.e), weight="bold")
        self.f_sub = tkfont.Font(family=texto, size=-round(12 * self.e))
        iconos = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in familias), texto)
        self.f_icono = tkfont.Font(family=iconos, size=-round(14 * self.e))
        self.f_boton = tkfont.Font(family=iconos, size=-round(16 * self.e))
        self.apartada, self.alfa, self._raton, self._quieto_desde = False, 1.0, None, 0.0
        self.v.after(500, self.vigilar_raton)
        self.c.bind("<Button-1>", self.clic)
        self.c.bind("<Button-3>", menu)
        if soltar:
            recibir_archivos(raiz, self.c, soltar, lambda encima: setattr(self, "soltando", encima))
        self._sistema = False
        threading.Thread(target=self.consultar, daemon=True).start()
        self.v.after(500, self.latir)

    # ---------- datos (en otro hilo: la pantalla nunca espera a la red) ----------
    def consultar(self):
        while True:
            try:
                with urllib.request.urlopen(self.url + "/api/isla", timeout=4) as r:
                    self.datos = json.loads(r.read().decode("utf-8"))
            except (OSError, ValueError):
                self.datos = {}
            time.sleep(1.5)

    def musica(self, accion: str):
        self.mandar("/api/isla/musica", {"accion": accion})

    def mandar(self, ruta: str, datos: dict):
        def mandar():
            try:
                pedido = urllib.request.Request(self.url + ruta, data=json.dumps(datos).encode(),
                                                headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(pedido, timeout=4).close()
            except OSError:
                pass
        threading.Thread(target=mandar, daemon=True).start()

    # ---------- ventana con el aspecto del sistema ----------
    def preparar_sistema(self):
        """Esquinas redondeadas y sombra de Windows 11 (no se dibujan a mano: son las del sistema)."""
        hwnd = user32.GetParent(self.v.winfo_id())
        valor = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(valor), 4)
        oscuro = ctypes.c_int(0 if self.p["claro"] else 1)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(oscuro), 4)
        self._sistema = True

    def portadas(self):
        m = self.datos.get("musica") or {}
        clave = (m.get("titulo"), m.get("artista"), bool(m.get("portada")))
        if clave == self.portada_clave:
            return
        self.portada_clave, self.portada_chica, self.portada_grande, self.tinte = clave, None, None, None
        if not m.get("portada"):
            return
        try:
            img = Image.open(io.BytesIO(base64.b64decode(m["portada"]))).convert("RGB")
        except (OSError, ValueError):
            return
        lado = min(img.size)
        img = img.crop(((img.width - lado) // 2, (img.height - lado) // 2, (img.width + lado) // 2, (img.height + lado) // 2))
        self.portada_chica = self._redonda(img, round(22 * self.e), round(5 * self.e))
        self.portada_grande = self._redonda(img, round(64 * self.e), round(8 * self.e))
        self.tinte = tinte_de(img, self.p["claro"])  # la isla se tiñe apenas con el color de cada canción

    def _redonda(self, img, n, radio):
        escala = 3  # se dibuja grande y se reduce: el borde queda suave
        mascara = Image.new("L", (n * escala, n * escala), 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, n * escala - 1, n * escala - 1), radio * escala, fill=255)
        fondo = Image.new("RGB", (n, n), self.p["fondo"])
        fondo.paste(img.resize((n, n), Image.LANCZOS), (0, 0), mascara.resize((n, n), Image.LANCZOS))
        return ImageTk.PhotoImage(fondo)

    # ---------- comportamiento ----------
    def vigilar_raton(self):
        try:
            self._vigilar_raton()
        except Exception:
            traceback.print_exc()
        self.v.after(30, self.vigilar_raton)

    def _vigilar_raton(self):
        """Que no estorbe: si el ratón solo pasa por encima, la isla se vuelve casi transparente y deja pasar los clics a
        lo que hay debajo; si se queda quieto encima un momento, vuelve, crece y se puede usar. Arrastrando algo, al
        quedarse quieto vuelve sin crecer: así se le pueden soltar archivos."""
        x, y = self.v.winfo_pointerxy()
        m = round(6 * self.e)
        dentro = not self.oculta and self.v.winfo_rootx() - m <= x < self.v.winfo_rootx() + self.v.winfo_width() + m \
            and self.v.winfo_rooty() - m <= y < self.v.winfo_rooty() + self.v.winfo_height() + m
        ahora = time.time()
        if self._raton is None or abs(x - self._raton[0]) + abs(y - self._raton[1]) > 3 * self.e:
            self._raton, self._quieto_desde = (x, y), ahora
        if not dentro:
            self.expandida = self.recibe = apartar = False
        elif self.expandida:
            apartar = False
        else:
            boton = any(user32.GetAsyncKeyState(b) & 0x8000 for b in (1, 2))  # haciendo clic o arrastrando debajo
            quieto = ahora - self._quieto_desde >= QUIETO and bool(self.vista)
            self.expandida = quieto and not boton
            self.recibe = boton and (quieto or self.recibe)  # ya de vuelta, no se aparta mientras siga arrastrando encima
            apartar = not quieto and not self.recibe
        self.apartada = apartar
        meta = 0.12 if apartar else 1.0
        if self.alfa != meta:
            self.alfa = meta if abs(meta - self.alfa) < 0.05 else self.alfa + (meta - self.alfa) * 0.4
            self.v.attributes("-alpha", self.alfa)
        # después de la transparencia y mirando cómo quedó: Tk reescribe el estilo al cambiarla y se llevaba esta marca
        hwnd = self.hwnd()
        estilo = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if bool(estilo & WS_EX_TRANSPARENT) != apartar:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, estilo | WS_EX_LAYERED | WS_EX_TRANSPARENT if apartar else estilo & ~WS_EX_TRANSPARENT)

    def clic(self, e):
        tocado = self.c.find_withtag("current")
        etiquetas = self.c.gettags(tocado[0]) if tocado else ()
        for accion in ("anterior", "pausa", "siguiente"):
            if accion in etiquetas:
                self.musica(accion)
                return
        t = self.datos.get("tiempo")
        for accion in ("t_pausa", "t_sumar", "t_cancelar"):
            if accion in etiquetas and t:
                hacer = {"t_pausa": "seguir" if t["pausado"] else "pausar", "t_sumar": "sumar", "t_cancelar": "cancelar"}[accion]
                self.mandar(f"/api/tiempos/{t['id']}", {"accion": hacer})
                return
        self.alternar()

    def color(self) -> str:
        return getattr(self, "tinte", None) or self.p["tinte"]

    def hwnd(self) -> int:
        return user32.GetParent(self.v.winfo_id())

    def encima(self):
        self.v.lift()
        self.v.attributes("-topmost", True)

    def tamano(self) -> tuple[float, float]:
        e = self.e
        if not self.expandida and self.vista["tipo"] == "reposo":
            return 56 * e, 36 * e
        if not self.expandida:
            ancho = min(self.f_texto.measure(self.vista["texto"]), round(300 * e))
            return 14 * e + 22 * e + 10 * e + ancho + (28 * e if self.vista["tipo"] in ("musica", "jarvis") else 0) + (22 if self.atiende else 14) * e, 36 * e
        alto = 98 * e if self.datos.get("musica") else 70 * e
        if self.datos.get("musica") and self._linea_agenda():
            alto += 24 * e
        if self.datos.get("tiempo"):
            alto += 44 * e
        return 400 * e, alto

    def _linea_agenda(self) -> str | None:
        a = self.datos.get("agenda") or {}
        p = a.get("proxima")
        if p:
            return f"{time.strftime('%H:%M', time.localtime(p['cuando']))}  {p['texto']} · {faltan(p['cuando'], time.time())}"
        if a.get("pendientes"):
            n = a["pendientes"]
            return f"{n} pendiente{'s' if n > 1 else ''} hoy: {a.get('primera') or ''}"
        return None

    def latir(self):
        """Cada fotograma: decide qué mostrar, se anima hacia su tamaño y se dibuja. Un error (datos raros mientras el
        núcleo arranca, una portada rota) se anota y la isla sigue: si no, se quedaba escondida para siempre."""
        try:
            demora = self._latir()
        except Exception:
            traceback.print_exc()
            demora = 1000
        self.v.after(demora, self.latir)

    def _latir(self) -> int:
        ahora = time.time()
        estado, self.atiende = self.voz()
        self.vista = None if pantalla_ocupada() else ({"tipo": "aviso", "texto": "Suéltalo aquí"} if self.soltando
                                                     else contenido({**self.datos, "jarvis": estado or self.datos.get("jarvis")}, ahora))
        if not self.vista:
            self.expandida = False
            if not self.oculta:
                self.v.withdraw()
                self.oculta, self.w, self.h = True, 0.0, 0.0
            return 400
        self.portadas()
        meta_w, meta_h = self.tamano()
        if self.oculta:
            self.w, self.h = meta_w * 0.6, meta_h
            self.v.deiconify()
            self.oculta = False
            if not self._sistema:
                self.v.update_idletasks()
                self.preparar_sistema()
        self.w += (meta_w - self.w) * 0.3
        self.h += (meta_h - self.h) * 0.3
        if abs(meta_w - self.w) < 0.5 and abs(meta_h - self.h) < 0.5:
            self.w, self.h = meta_w, meta_h
        izq, arriba, der, _ = area_trabajo()
        w, h = round(self.w), round(self.h)
        lugar = f"{w}x{h}+{(izq + der - w) // 2}+{arriba + round(8 * self.e)}"
        if lugar != getattr(self, "_lugar", None):  # mover la ventana en cada fotograma gasta: solo si cambió
            self.v.geometry(lugar)
            self._lugar = lugar
        self.dibujar(w, h, ahora)
        if ahora - getattr(self, "_encima", 0) > 1:
            self.v.attributes("-topmost", True)
            self._encima = ahora
        quieto = (w, h) == (round(meta_w), round(meta_h))
        animado = self.vista["tipo"] in ("jarvis",) or (self.vista["tipo"] == "musica" and (self.datos.get("musica") or {}).get("sonando"))
        return 16 if not quieto else (90 if animado else 300)

    # ---------- dibujo ----------
    def dibujar(self, w: int, h: int, ahora: float):
        c, p, e = self.c, self.p, self.e
        m = self.datos.get("musica") or {}
        firma = (w, h, self.expandida, self.vista["tipo"], self.vista["texto"], m.get("sonando"), self.portada_clave,
                 self._linea_agenda(), self.datos.get("aviso"), self.atiende, reloj(self.datos["tiempo"], ahora) if self.datos.get("tiempo") else None)
        if firma == getattr(self, "_firma", None) and self.vista["tipo"] != "jarvis":
            self._mover_barras(ahora)  # nada más cambió: solo se mueve el ecualizador
            return
        self._firma = firma
        c.delete("all")
        self._barras_en = (0, 0, False)
        c.configure(bg=p["fondo"])
        self.v.configure(bg=p["fondo"])
        if self.expandida and h > 50 * e:
            return self.dibujar_grande(w, h, ahora)
        cy = h / 2
        x = 14 * e
        tipo = self.vista["tipo"]
        if tipo == "reposo":
            self._orbe(w / 2, cy, 0)  # quieta: en reposo no gasta nada
            return self._punto(w, cy)
        if tipo == "musica" and self.portada_chica:
            c.create_image(x, cy, image=self.portada_chica, anchor="w")
        elif tipo == "jarvis":
            self._orbe(x + 11 * e, cy, ahora)
        elif tipo == "tiempo":
            self._anillo(x + 11 * e, cy, 9 * e, self.datos["tiempo"], ahora)
        else:
            icono = {"aviso": "aviso", "agenda": "agenda", "musica": "musica"}[tipo]
            c.create_text(x + 11 * e, cy, text=ICONO[icono], font=self.f_icono, fill=p["tinte"] if tipo != "aviso" else p["texto"])
        x += 32 * e
        w -= 8 * e if self.atiende else 0
        espacio = w - x - 14 * e - (28 * e if tipo in ("musica", "jarvis") else 0)
        c.create_text(x, cy, text=self._cortar(self.vista["texto"], self.f_texto, espacio), font=self.f_texto, fill=p["texto"], anchor="w")
        if tipo == "musica":
            self._barras(w - 14 * e - 16 * e, cy, (self.datos.get("musica") or {}).get("sonando"), ahora)
        elif tipo == "jarvis":
            self._barras(w - 14 * e - 16 * e, cy, True, ahora, p["tinte"])
        self._punto(w + 8 * e, cy)

    def _punto(self, w, cy):
        """Micrófono atendiendo a «Oye Jarvis»: siempre a la vista que está abierto."""
        if self.atiende:
            r, e = 2.5 * self.e, self.e
            self.c.create_oval(w - 8 * e - r, cy - r, w - 8 * e + r, cy + r, fill="#e0a45c", outline="")

    def _anillo(self, cx, cy, r, t, ahora):
        """Cuánto queda, como un anillo que se vacía."""
        c, e = self.c, self.e
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=self.p["boton"], width=3 * e)
        resto = t["resto"] if t["pausado"] else t["fin"] - ahora
        parte = 1 if t["tipo"] == "cronometro" else max(0.0, min(1.0, resto / max(1, t["dura"])))
        if parte > 0:
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=min(359.9, 360 * parte), style="arc", width=3 * e,
                         outline=self.p["sub"] if t["pausado"] else self.color())

    def _fila_tiempo(self, w, y, ahora):
        t, c, p, e = self.datos["tiempo"], self.c, self.p, self.e
        self._anillo(32 * e, y, 11 * e, t, ahora)
        c.create_text(54 * e, y, text=reloj(t, ahora), font=self.f_titulo, fill=p["texto"], anchor="w")
        que = {"estudio": f"Estudio {t['ronda']} de {t['rondas']}", "descanso": "Descanso"}.get(t["fase"], "")
        detalle = " · ".join(x for x in (t["nombre"], que, f"y {t['mas']} más" if t["mas"] else "") if x)
        x = 54 * e + self.f_titulo.measure("00:00:00" if t["dura"] >= 3600 else "00:00") + 12 * e
        c.create_text(x, y, text=self._cortar(detalle, self.f_sub, w - x - 128 * e), font=self.f_sub, fill=p["sub"], anchor="w")
        for i, (accion, texto, fuente) in enumerate((("t_pausa", ICONO["reproducir" if t["pausado"] else "pausa"], self.f_icono),
                                                    ("t_sumar", "+1", self.f_sub), ("t_cancelar", "✕", self.f_sub))):
            if accion == "t_sumar" and t["tipo"] == "cronometro":
                continue
            bx = w - 104 * e + i * 36 * e
            c.create_oval(bx - 14 * e, y - 14 * e, bx + 14 * e, y + 14 * e, fill=p["boton"], outline="", tags=(accion,))
            c.create_text(bx, y, text=texto, font=fuente, fill=p["texto"], tags=(accion,))

    def dibujar_grande(self, w: int, h: int, ahora: float):
        c, p, e = self.c, self.p, self.e
        m = self.datos.get("musica")
        y_extra = 0
        if m:
            x = 14 * e
            if self.portada_grande:
                c.create_image(x, 14 * e, image=self.portada_grande, anchor="nw")
            else:
                c.create_rectangle(x, 14 * e, x + 64 * e, 78 * e, fill=p["boton"], outline="")
                c.create_text(x + 32 * e, 46 * e, text=ICONO["musica"], font=self.f_boton, fill=p["acento"])
            tx = x + 64 * e + 14 * e
            ancho = w - tx - 14 * e
            c.create_text(tx, 18 * e, text=self._cortar(m["titulo"], self.f_titulo, ancho), font=self.f_titulo, fill=p["texto"], anchor="nw")
            sub = " · ".join(t for t in (m["artista"], m["app"]) if t)
            c.create_text(tx, 40 * e, text=self._cortar(sub, self.f_sub, ancho), font=self.f_sub, fill=p["sub"], anchor="nw")
            # controles como los de Windows: anterior, reproducir/pausar, siguiente
            y = 74 * e
            for i, (accion, icono) in enumerate((("anterior", "anterior"), ("pausa", "pausa" if m["sonando"] else "reproducir"),
                                                ("siguiente", "siguiente"))):
                bx = tx + 14 * e + i * 40 * e
                c.create_oval(bx - 15 * e, y - 15 * e, bx + 15 * e, y + 15 * e, fill=mezcla(p["boton"], self.color(), 0.22) if accion == "pausa" else p["fondo"],
                              outline="", tags=(accion,))
                c.create_text(bx, y, text=ICONO[icono], font=self.f_boton, fill=p["texto"], tags=(accion,))
            if m["sonando"]:
                self._barras(w - 14 * e - 16 * e, y, True, ahora)
            y_extra = 98 * e
        linea = self._linea_agenda()
        aviso = self.datos.get("aviso")
        if self.datos.get("tiempo"):
            self._fila_tiempo(w, h - 26 * e, ahora)
        if not m:  # sin música: el día en grande
            titulo = "Aviso de JARVIS" if aviso else ("JARVIS" if self.datos.get("jarvis") else "Tu día")
            c.create_text(18 * e, 22 * e, text=titulo, font=self.f_titulo, fill=p["texto"], anchor="w")
            cuerpo = aviso or linea or "Nada pendiente. Toca para hablar conmigo."
            c.create_text(18 * e, 46 * e, text=self._cortar(cuerpo, self.f_sub, w - 36 * e), font=self.f_sub, fill=p["sub"], anchor="w")
        elif linea:
            c.create_line(14 * e, y_extra, w - 14 * e, y_extra, fill=p["boton"])
            c.create_text(18 * e, y_extra + 12 * e, text=ICONO["agenda"], font=self.f_icono, fill=p["tinte"])
            c.create_text(36 * e, y_extra + 12 * e, text=self._cortar(linea, self.f_sub, w - 54 * e), font=self.f_sub, fill=p["sub"], anchor="w")

    def _barras(self, x, cy, vivas, ahora, tinte=None):
        """El ecualizador de lo que suena: se mueve mientras suena, quieto en pausa."""
        e = self.e
        for i in range(3):
            alto = (4 + 9 * abs(math.sin(ahora * (5 + i * 1.7) + i * 1.3))) * e if vivas else 4 * e
            bx = x + i * 6 * e
            self.c.create_rectangle(bx, cy - alto / 2, bx + 3 * e, cy + alto / 2, fill=tinte or self.color(), outline="",
                                    tags=("barra", f"barra{i}"))
        self._barras_en = (x, cy, vivas)

    def _mover_barras(self, ahora):
        x, cy, vivas = getattr(self, "_barras_en", (0, 0, False))
        if not vivas:
            return
        e = self.e
        for i in range(3):
            alto = (4 + 9 * abs(math.sin(ahora * (5 + i * 1.7) + i * 1.3))) * e
            bx = x + i * 6 * e
            self.c.coords(f"barra{i}", bx, cy - alto / 2, bx + 3 * e, cy + alto / 2)

    def _orbe(self, cx, cy, ahora):
        e = self.e
        r = (7 + 1.5 * math.sin(ahora * 4)) * e
        self.c.create_oval(cx - r - 3 * e, cy - r - 3 * e, cx + r + 3 * e, cy + r + 3 * e, outline=self.p["boton"], width=2 * e)
        self.c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.p["tinte"], outline="")

    @staticmethod
    def _cortar(texto: str, fuente, ancho: float) -> str:
        if fuente.measure(texto) <= ancho:
            return texto
        while texto and fuente.measure(texto + "…") > ancho:
            texto = texto[:-1]
        return texto.rstrip() + "…"
