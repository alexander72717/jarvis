"""La conversación con JARVIS en el PC: una ventana propia que se despliega bajo la isla (sin navegador).

Del mismo gris que la isla, con esquinas redondas y un borde fino. Muestra la charla mientras llega, habla con la voz de
JARVIS (siempre la misma, por /api/tts, y solo si hay audífonos puestos: si no, responde por escrito), escucha con el micrófono de Windows (MCI, sin instalar nada) y pide permiso para lo
peligroso. Siempre está conectada al núcleo, aunque esté guardada: así dice los avisos, los recordatorios y atiende
el dictado (Win+Shift+K) y la tecla rombo. El calendario de la semana se ve aquí mismo, y los visuales y los tableros
también: la ventana se ensancha y el visor (scripts/jarvis_visor.py) aparece dentro, a la izquierda del chat.
Nada se abre en un navegador.
La abre scripts/jarvis_lateral.pyw (mismo proceso que la isla).
"""
import ctypes
import json
import math
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import subprocess
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk

user32, winmm, wtsapi32 = ctypes.windll.user32, ctypes.windll.winmm, ctypes.windll.wtsapi32
user32.GetParent.restype = ctypes.c_void_p
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from jarvis import audifonos  # noqa: E402

OIDO = RAIZ / "data" / "oido"

CLAVE = "#010203"  # color que Windows vuelve transparente: deja ver las esquinas redondas
C = {"fondo": "#1f1f1f", "caja": "#2a2a2a", "borde": "#3a3a3a", "texto": "#ececec", "sub": "#9a9a9a", "tenue": "#5c5c5c",
     "tinte": "#9fb4cc", "usuario": "#a9bcd0", "menta": "#c4e8d4", "ambar": "#d9c7a4", "rojo": "#cf8a8a"}
ESTADOS = {"espera": (172, 178, 186), "escuchando": (196, 232, 212), "pensando": (214, 196, 162), "hablando": (180, 200, 226),
           "error": (206, 122, 122)}
ICONO = {"mic": "", "enviar": "", "nueva": "", "guardados": "\ue8fd", "calendario": "", "voz": "", "mudo": "", "parar": ""}
FIN_FRASE = re.compile(r"(.+?[.!?…])\s+", re.S)  # con espacio después: «16:47» o «3.5» no cortan la frase


# ---------- micrófono de Windows (MCI): graba a un WAV sin instalar nada ----------
def _mci(orden: str) -> int:
    return winmm.mciSendStringW(orden, None, 0, None)


class Microfono:
    def __init__(self):
        self.grabando = False

    def empezar(self, espera: float = 0, solo: bool = False) -> bool:  # sin los modelos del oído no sabe cuándo terminas
        _mci("close jarvis_mic")
        if _mci("open new type waveaudio alias jarvis_mic"):
            return False
        # el formato completo: con solo bitspersample/samplespersec Windows dice que no puede grabar
        _mci("set jarvis_mic time format ms format tag pcm bitspersample 16 channels 1 samplespersec 16000 bytespersec 32000 alignment 2")
        self.grabando = _mci("record jarvis_mic") == 0
        return self.grabando

    def terminar(self) -> bytes:
        ruta = Path(tempfile.gettempdir()) / "jarvis_mic.wav"
        ruta.unlink(missing_ok=True)  # si esta vez no se guarda, no debe leerse la grabación anterior
        _mci("stop jarvis_mic")
        guardado = _mci(f'save jarvis_mic "{ruta}"') == 0
        _mci("close jarvis_mic")
        self.grabando = False
        try:
            return ruta.read_bytes() if guardado else b""
        except OSError:
            return b""
        finally:
            ruta.unlink(missing_ok=True)


def pantalla_bloqueada() -> bool:
    """Se le pregunta a Windows: con la pantalla de bloqueo a la vista, la ventana activa es la de LockApp y no 0."""
    datos, n, bloqueada = ctypes.POINTER(wintypes.DWORD)(), wintypes.DWORD(), False
    if wtsapi32.WTSQuerySessionInformationW(None, -1, 25, ctypes.byref(datos), ctypes.byref(n)):  # esta sesión, WTSSessionInfoEx
        bloqueada = datos[4] == 0  # SessionFlags: 0 bloqueada, 1 abierta
        wtsapi32.WTSFreeMemory(datos)
    return bloqueada or not user32.GetForegroundWindow()  # 0: donde se escribe la clave


def frases_completas(texto: str, desde: int) -> tuple[list[str], int]:
    """Las frases ya terminadas desde la posición dada: se dicen mientras el resto sigue llegando."""
    frases, pos = [], desde
    for m in FIN_FRASE.finditer(texto, desde):
        if "```" in m.group(1):
            continue
        frases.append(m.group(1).strip())
        pos = m.end()
    return [f for f in frases if f], pos


def se_puede_decir(texto: str) -> bool:
    """Solo frases con palabras: si una IA devuelve puntos sueltos o basura, no se lee en voz alta."""
    letras = sum(ch.isalpha() for ch in texto)
    return letras >= 2 and letras / max(1, len(texto.strip())) > 0.4


NOMBRE = re.compile(r"^\W*(?:(?:oye|hey|ey|jey|ok)\W+)?[jy][aá]rvis\b\W*", re.I)
DESPEDIDA = re.compile(r"^\W*(?:(?:muchas )?gracias(?:\W+(?:jarvis|eso es todo|nada m[aá]s))?|eso es todo|nada m[aá]s|no,? gracias|ya est[aá]|listo,? gracias"
                       r"|cancela(?:r)?|olv[ií]dalo|.*amara\.org.*)\W*$", re.I)  # lo último lo inventa Whisper cuando solo oye ruido


class Conversacion:
    def __init__(self, raiz: tk.Tk, url: str, abrir, guardar, alto_max: int, prefs: dict | None = None):
        self.url, self.abrir, self.guardar = url, abrir, guardar
        self.e = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
        e = self.e
        # en pantallas bajas se encoge toda la ventana (no se recorta: la barra de escribir siempre se ve)
        # CW: la columna del chat; dx: lo que se ensancha a su izquierda cuando el visor muestra algo
        self.CW, self.H = round(440 * e), max(round(320 * e), min(round(620 * e), alto_max))
        self.W, self.dx, self._fondos = self.CW, 0, {}
        self.entrada_q: queue.Queue = queue.Queue()
        self.salida_q: queue.Queue = queue.Queue()
        self.voz_q: queue.Queue = queue.Queue()
        self.estado = "espera"
        self.mudo = False
        self.texto_actual, self.ptr_voz, self.generando = "", 0, False
        self.hablando_hasta = 0.0
        self.pendiente = None  # permiso que espera respuesta
        self.prefs = prefs if prefs is not None else {}
        self.mic, self.oido = self._crear_mic()
        self.dictando = False
        self.por_voz = False  # el turno se pidió hablando: al terminar de responder se sigue escuchando un momento
        self.seguida = False
        self.silencio = False
        self.sin_audifonos = False  # ya se avisó que se responde por escrito
        self._tope = None
        self.visor = None
        self.t0 = time.time()

        v = self.v = tk.Toplevel(raiz)
        v.withdraw()
        v.attributes("-toolwindow", True)  # sin icono en la barra de tareas
        v.protocol("WM_DELETE_WINDOW", lambda: self.guardar())  # Alt+F4 la guarda: destruirla dejaría a JARVIS sin conversación
        v.overrideredirect(True)
        v.attributes("-topmost", True)
        v.configure(bg=CLAVE)
        v.attributes("-transparentcolor", CLAVE)
        self.c = tk.Canvas(v, width=self.W, height=self.H, bg=CLAVE, highlightthickness=0, bd=0)
        self.c.place(x=0, y=0)
        familias = set(tkfont.families(raiz))
        texto = next((f for f in ("Segoe UI Variable Text", "Segoe UI") if f in familias), "Segoe UI")
        iconos = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in familias), texto)
        self.f = tkfont.Font(family=texto, size=-round(15 * e))
        self.f_sub = tkfont.Font(family=texto, size=-round(12 * e))
        self.f_icono = tkfont.Font(family=iconos, size=-round(15 * e))
        self.f_boton = tkfont.Font(family=texto, size=-round(13 * e), weight="bold")

        self.fondo_img = self._redondeado(self.W, self.H, round(24 * e), C["fondo"], C["borde"])
        self.fondo_id = self.c.create_image(0, 0, image=self.fondo_img, anchor="nw")
        # barra de arriba: nueva conversación, calendario, voz
        self.btn_guardados = self._icono(self.W - 138 * e, 26 * e, "guardados", self.alternar_guardados)
        self.btn_nueva = self._icono(self.W - 104 * e, 26 * e, "nueva", self.nueva)
        self.btn_cal = self._icono(self.W - 70 * e, 26 * e, "calendario", self.alternar_calendario)
        self.btn_voz = self._icono(self.W - 36 * e, 26 * e, "voz", self.alternar_mudo)
        self.orbe_c = (self.W / 2, 74 * e)

        alto_texto = self.H - 128 * e - 74 * e
        self.t = tk.Text(v, bg=C["fondo"], fg=C["texto"], font=self.f, wrap="word", bd=0, highlightthickness=0,
                         padx=0, pady=0, cursor="arrow", insertwidth=0, spacing1=round(2 * e), spacing3=round(8 * e))
        self.t.place(x=24 * e, y=118 * e, width=self.W - 48 * e, height=alto_texto)
        self.t.tag_configure("usuario", foreground=C["usuario"], font=self.f_sub, spacing1=round(10 * e))
        self.t.tag_configure("jarvis", foreground=C["texto"])
        self.t.tag_configure("nota", foreground=C["tenue"], font=self.f_sub)
        self.t.tag_configure("aviso", foreground=C["tinte"])
        self.t.configure(state="disabled")
        self._armar_calendario()

        # permiso pendiente: dos botones sobre la barra de escribir
        self.permiso = tk.Frame(v, bg=C["fondo"])
        self.p_texto = tk.Label(self.permiso, bg=C["fondo"], fg=C["texto"], font=self.f_sub, anchor="w", justify="left",
                                wraplength=self.W - 220 * e)
        self.p_texto.pack(side="left", fill="x", expand=True)
        for texto_b, ok, color in (("No", False, C["caja"]), ("Sí, hazlo", True, C["tinte"])):
            b = tk.Label(self.permiso, text=texto_b, bg=color, fg="#111" if ok else C["texto"], font=self.f_boton,
                         padx=round(14 * e), pady=round(6 * e), cursor="hand2")
            b.pack(side="right", padx=round(4 * e))
            b.bind("<Button-1>", lambda _e, ok=ok: self.responder_permiso(ok))

        # barra de escribir: una píldora con el texto, el micrófono y enviar
        y = self.H - 74 * e
        self.caja_img = self._redondeado(round(self.W - 28 * e), round(56 * e), round(22 * e), C["caja"], None, fondo=C["fondo"])
        self.caja_id = self.c.create_image(14 * e, y, image=self.caja_img, anchor="nw")
        self.entrada = tk.Entry(v, bg=C["caja"], fg=C["texto"], insertbackground=C["texto"], font=self.f, bd=0,
                                highlightthickness=0, relief="flat")
        self.entrada.place(x=34 * e, y=y + 15 * e, width=self.W - 140 * e, height=26 * e)
        self.entrada.bind("<Return>", lambda _e: self.enviar())
        self.entrada.bind("<Escape>", lambda _e: self.guardar())
        self._sugerencia(True)
        self.entrada.bind("<FocusIn>", lambda _e: self._sugerencia(False))
        self.entrada.bind("<FocusOut>", lambda _e: self._sugerencia(True))
        self.btn_mic = self._icono(self.W - 84 * e, y + 28 * e, "mic", self.alternar_mic, color=C["texto"])
        self.btn_enviar = self._icono(self.W - 46 * e, y + 28 * e, "enviar", self.enviar, color=C["texto"])

        threading.Thread(target=self.conectar, daemon=True).start()
        threading.Thread(target=self.hablar_cola, daemon=True).start()
        self.cargar_historial()
        v.after(100, self.atender)
        v.after(60, self.animar)

    def _disponer(self):
        """Ubica todo para el ancho actual: el chat siempre es la columna de la derecha; a su izquierda, el visor."""
        e, dx = self.e, self.dx
        self.W = self.CW + dx
        self.c.configure(width=self.W, height=self.H)
        if self.W not in self._fondos:
            self._fondos[self.W] = self._redondeado(self.W, self.H, round(24 * e), C["fondo"], C["borde"])
        self.c.itemconfigure(self.fondo_id, image=self._fondos[self.W])
        for item, desde_derecha in ((self.btn_guardados, 138), (self.btn_nueva, 104), (self.btn_cal, 70), (self.btn_voz, 36)):
            self.c.coords(item, self.W - desde_derecha * e, 26 * e)
        self.orbe_c = (dx + self.CW / 2, 74 * e)
        y = self.H - 74 * e
        self.t.place(x=dx + 24 * e, y=118 * e, width=self.CW - 48 * e, height=self.H - 128 * e - 74 * e)
        self.c.coords(self.caja_id, dx + 14 * e, y)
        self.entrada.place(x=dx + 34 * e, y=y + 15 * e, width=self.CW - 140 * e, height=26 * e)
        self.c.coords(self.btn_mic, self.W - 84 * e, y + 28 * e)
        self.c.coords(self.btn_enviar, self.W - 46 * e, y + 28 * e)
        if self.cal_visible:
            self.cal.place(x=dx + 20 * e, y=52 * e, width=self.CW - 40 * e, height=self.H - 52 * e - 90 * e)
        if self.pendiente:
            self.permiso.place(x=dx + 24 * e, y=self.H - 124 * e, width=self.CW - 48 * e, height=44 * e)

    # ---------- dibujo ----------
    def _redondeado(self, w, h, r, relleno, borde, fondo=CLAVE):
        """Un rectángulo redondeado suave (se dibuja grande y se reduce: el borde no queda dentado)."""
        k = 3
        img = Image.new("RGB", (w * k, h * k), fondo)
        ImageDraw.Draw(img).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=relleno,
                                              outline=borde, width=k if borde else 0)
        return ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))

    def _icono(self, x, y, nombre, accion, color=None):
        i = self.c.create_text(x, y, text=ICONO[nombre], font=self.f_icono, fill=color or C["sub"])
        self.c.tag_bind(i, "<Button-1>", lambda _e: accion())
        self.c.tag_bind(i, "<Enter>", lambda _e: self.c.config(cursor="hand2"))
        self.c.tag_bind(i, "<Leave>", lambda _e: self.c.config(cursor=""))
        return i

    def _sugerencia(self, poner: bool):
        vacia = not self.entrada.get() or self.entrada.get() == "Escribe o habla…"
        if poner and vacia:
            self.entrada.delete(0, "end")
            self.entrada.insert(0, "Escribe o habla…")
            self.entrada.configure(fg=C["tenue"])
        elif not poner and self.entrada.get() == "Escribe o habla…":
            self.entrada.delete(0, "end")
            self.entrada.configure(fg=C["texto"])

    def animar(self):
        """El orbe: plateado, con un matiz según lo que hace, y late mientras escucha, piensa o habla."""
        c, e = self.c, self.e
        c.delete("orbe")
        if getattr(self, "cal_visible", False):  # con la semana abierta el orbe no se asoma detrás
            self.v.after(400, self.animar)
            return
        base = ESTADOS.get(self.estado, ESTADOS["espera"])
        t = time.time() - self.t0
        vivo = self.estado != "espera"
        pulso = (0.5 + 0.5 * math.sin(t * (7 if self.estado == "pensando" else 4))) if vivo else 0.5 + 0.5 * math.sin(t * 1.2)
        cx, cy = self.orbe_c
        r = (16 + (3 if vivo else 1) * pulso) * e
        for k, a in ((2.6, 0.06), (2.0, 0.1), (1.5, 0.16)):  # halo: anillos que se funden con el fondo
            color = "#%02x%02x%02x" % tuple(round(31 + (v - 31) * a * (0.7 + 0.6 * pulso)) for v in base)
            c.create_oval(cx - r * k, cy - r * k, cx + r * k, cy + r * k, fill=color, outline="", tags="orbe")
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#%02x%02x%02x" % base, outline="", tags="orbe")
        c.create_oval(cx - r * 0.45, cy - r * 0.6, cx + r * 0.05, cy - r * 0.15, fill="#f4f6f8", outline="", tags="orbe")
        c.tag_raise("orbe", self.fondo_id)  # encima del fondo, debajo de lo demás
        self.v.after(50 if vivo and self.v.winfo_viewable() else 400, self.animar)

    # ---------- calendario: la semana dentro de esta misma ventana ----------
    def _armar_calendario(self):
        e = self.e
        self.cal_visible, self.cal_desde, self.cal_datos = False, "", None
        self.cal_agregando, self.cal_serie = None, None  # día donde se escribe una tarea nueva / tarea repetida por quitar
        self.f_hecha = tkfont.Font(family=self.f_sub.actual("family"), size=self.f_sub.actual("size"), overstrike=1)
        self.f_dia = tkfont.Font(family=self.f.actual("family"), size=-round(20 * e), weight="bold")
        self.cal = tk.Frame(self.v, bg=C["fondo"])
        cab = tk.Frame(self.cal, bg=C["fondo"])
        cab.pack(fill="x", pady=(0, round(8 * e)))
        self.cal_titulo = tk.Label(cab, bg=C["fondo"], fg=C["texto"], font=self.f_boton, anchor="w")
        self.cal_titulo.pack(side="left", fill="x", expand=True)
        for texto, salto in (("›", 1), ("Hoy", 0), ("‹", -1)):
            b = tk.Label(cab, text=texto, bg=C["caja"], fg=C["texto"], font=self.f_sub, padx=round(10 * e), pady=round(3 * e), cursor="hand2")
            b.pack(side="right", padx=round(3 * e))
            b.bind("<Button-1>", lambda _e, k=salto: self.cal_saltar(k))
        self.cal_lienzo = tk.Canvas(self.cal, bg=C["fondo"], highlightthickness=0, bd=0)
        self.cal_lienzo.pack(fill="both", expand=True)
        self.cal_lista = tk.Frame(self.cal_lienzo, bg=C["fondo"])
        ventana = self.cal_lienzo.create_window(0, 0, window=self.cal_lista, anchor="nw")
        self.cal_lista.bind("<Configure>", lambda _e: self.cal_lienzo.configure(scrollregion=self.cal_lienzo.bbox("all")))
        self.cal_lienzo.bind("<Configure>", lambda ev: self.cal_lienzo.itemconfigure(ventana, width=ev.width))
        self.v.bind("<MouseWheel>", lambda ev: self.cal_visible and self.cal_lienzo.yview_scroll(-ev.delta // 120, "units"))

    def mostrar_calendario(self, desde: str = ""):
        e = self.e
        self.cal_desde, self.cal_visible, self.cal_agregando, self.cal_serie = desde, True, None, None
        self.cal.place(x=self.dx + 20 * e, y=52 * e, width=self.CW - 40 * e, height=self.H - 52 * e - 90 * e)
        self.c.itemconfigure(self.btn_cal, fill=C["tinte"])
        self.cal_cargar()
        self.v.after(5000, self._cal_al_dia)

    def ocultar_calendario(self):
        self.cal_visible = False
        self.cal.place_forget()
        self.c.itemconfigure(self.btn_cal, fill=C["sub"])

    def alternar_calendario(self):
        self.ocultar_calendario() if self.cal_visible else self.mostrar_calendario()

    def _cal_al_dia(self):
        """Lo que se anota por voz aparece solo; sin repintar mientras escribes una tarea o decides algo."""
        if not self.cal_visible:
            return
        if self.cal_agregando is None and self.cal_serie is None:
            self.cal_cargar()
        self.v.after(5000, self._cal_al_dia)

    def cal_cargar(self):
        def traer():
            try:
                datos = json.loads(self.pedir("/api/calendario?desde=" + urllib.parse.quote(self.cal_desde)))
            except (OSError, ValueError):
                return
            self.entrada_q.put({"type": "_calendario", "datos": datos})
        threading.Thread(target=traer, daemon=True).start()

    def cal_hacer(self, datos: dict):
        def mandar():
            self._intentar("/api/calendario", datos)
            self.cal_cargar()
        threading.Thread(target=mandar, daemon=True).start()

    def cal_saltar(self, semanas: int):
        if not semanas or not self.cal_datos:
            self.cal_desde = ""
        else:
            from datetime import date, timedelta

            self.cal_desde = (date.fromisoformat(self.cal_datos["desde"]) + timedelta(weeks=semanas)).isoformat()
        self.cal_agregando = self.cal_serie = None
        self.cal_cargar()

    def cal_pintar(self, datos: dict | None = None):
        if datos is not None:
            if datos == self.cal_datos:
                return
            self.cal_datos = datos
        d, e = self.cal_datos, self.e
        if not d:
            return
        self.cal_titulo.configure(text=d["titulo"][:1].upper() + d["titulo"][1:])
        for hijo in self.cal_lista.winfo_children():
            hijo.destroy()
        hoy = None
        for dia in d["dias"]:
            es_hoy = dia["fecha"] == d["hoy"]
            caja = tk.Frame(self.cal_lista, bg="#262626" if es_hoy else C["caja"], padx=round(12 * e), pady=round(8 * e),
                            highlightthickness=1, highlightbackground=C["tinte"] if es_hoy else C["caja"])
            caja.pack(fill="x", pady=round(3 * e))
            fondo = caja.cget("bg")
            cab = tk.Frame(caja, bg=fondo)
            cab.pack(fill="x")
            tk.Label(cab, text=dia["numero"], bg=fondo, fg=C["tinte"] if es_hoy else C["texto"], font=self.f_dia).pack(side="left")
            tk.Label(cab, text=dia["nombre"], bg=fondo, fg=C["sub"], font=self.f_sub).pack(side="left", padx=round(8 * e), pady=(round(5 * e), 0))
            mas = tk.Label(cab, text="+", bg=fondo, fg=C["sub"], font=self.f, cursor="hand2")
            mas.pack(side="right")
            mas.bind("<Button-1>", lambda _e, f=dia["fecha"]: self._cal_agregar_en(f))
            if self.cal_agregando == dia["fecha"]:
                self._cal_entrada(caja, dia["fecha"])
            for item in dia["items"]:
                self._cal_fila(caja, dia["fecha"], item)
            if not dia["items"] and self.cal_agregando != dia["fecha"]:
                tk.Label(caja, text="Libre", bg=fondo, fg=C["tenue"], font=self.f_sub, anchor="w").pack(fill="x")
            if es_hoy:
                hoy = caja
        if hoy is not None and self.cal_desde == "":  # la semana actual se abre mostrando hoy
            self.v.after(50, lambda: hoy.winfo_exists() and self.cal_lienzo.yview_moveto(hoy.winfo_y() / max(1, self.cal_lista.winfo_height())))

    def _cal_fila(self, caja, fecha: str, item: dict):
        e, fondo = self.e, caja.cget("bg")
        fila = tk.Frame(caja, bg=fondo)
        fila.pack(fill="x", pady=(round(4 * e), 0))
        if self.cal_serie == (fecha, item["id"]):  # algo que se repite: que se note si se quita un día o todos
            tk.Label(fila, text=f"¿Quitar «{item['texto']}»?", bg=fondo, fg=C["texto"], font=self.f_sub, anchor="w",
                     justify="left", wraplength=self.CW - 100 * e).pack(fill="x")
            botones = tk.Frame(fila, bg=fondo)
            botones.pack(fill="x", pady=(round(4 * e), 0))
            for texto, datos in (("Solo este día", {"accion": "quitar", "id": item["id"], "fecha": fecha}),
                                 ("Todos los días", {"accion": "quitar", "id": item["id"]}), ("Cancelar", None)):
                b = tk.Label(botones, text=texto, bg=C["fondo"], fg=C["texto"], font=self.f_sub, padx=round(8 * e),
                             pady=round(2 * e), cursor="hand2")
                b.pack(side="left", padx=(0, round(6 * e)))
                b.bind("<Button-1>", lambda _e, x=datos: self._cal_quitar_serie(x))
            return
        marca = tk.Label(fila, text="\ue73a" if item["hecha"] else "\ue739", bg=fondo, fg=C["tinte"] if item["hecha"] else C["sub"],
                         font=self.f_icono, cursor="hand2")
        marca.pack(side="left")
        marca.bind("<Button-1>", lambda _e: self.cal_hacer({"accion": "marcar", "id": item["id"], "fecha": fecha, "hecha": not item["hecha"]}))
        texto = (f"{item['hora']}  " if item["hora"] else "") + item["texto"] + ("  ↻" if item["repite"] else "")
        tk.Label(fila, text=texto, bg=fondo, fg=C["tenue"] if item["hecha"] else C["texto"], font=self.f_hecha if item["hecha"] else self.f_sub,
                 anchor="w", justify="left", wraplength=self.CW - 170 * e).pack(side="left", fill="x", expand=True, padx=round(6 * e))
        quitar = tk.Label(fila, text="×", bg=fondo, fg=C["tenue"], font=self.f_sub, cursor="hand2")
        quitar.pack(side="right")
        quitar.bind("<Button-1>", lambda _e: self._cal_quitar(fecha, item))

    def _cal_entrada(self, caja, fecha: str):
        e = self.e
        entrada = tk.Entry(caja, bg=C["fondo"], fg=C["texto"], insertbackground=C["texto"], font=self.f_sub, bd=0,
                           highlightthickness=1, highlightbackground=C["borde"], highlightcolor=C["tinte"], relief="flat")
        entrada.pack(fill="x", pady=(round(6 * e), round(2 * e)), ipady=round(4 * e))
        tk.Label(caja, text="Ej.: 15:00 dentista · Enter para guardar, Esc para cancelar", bg=caja.cget("bg"), fg=C["tenue"],
                 font=self.f_sub, anchor="w").pack(fill="x")
        entrada.bind("<Return>", lambda _e: self._cal_guardar(fecha, entrada.get()))
        entrada.bind("<Escape>", lambda _e: self._cal_agregar_en(None))
        self.v.after(30, entrada.focus_set)

    def _cal_agregar_en(self, fecha):
        self.cal_agregando = None if fecha == self.cal_agregando else fecha
        self.cal_pintar()

    def _cal_guardar(self, fecha: str, texto: str):
        m = re.match(r"\s*(\d{1,2}:\d{2})\s+(.+)", texto)  # «15:00 dentista»: con hora
        hora, tarea = (m[1], m[2]) if m else ("", texto)
        self.cal_agregando = None
        if tarea.strip():
            self.cal_hacer({"accion": "agregar", "texto": tarea.strip(), "fecha": fecha, "hora": hora, "repetir": ""})
        else:
            self.cal_pintar()

    def _cal_quitar(self, fecha: str, item: dict):
        if item["repite"]:
            self.cal_serie = (fecha, item["id"])
            self.cal_pintar()
        else:
            self.cal_hacer({"accion": "quitar", "id": item["id"]})

    def _cal_quitar_serie(self, datos):
        self.cal_serie = None
        if datos:
            self.cal_hacer(datos)
        else:
            self.cal_pintar()

    # ---------- conexión con el núcleo ----------
    def conectar(self):
        from websockets.sync.client import connect

        ws_url = self.url.replace("http", "ws") + "/ws?panel=lateral&dispositivo=pc"
        while True:
            try:
                with connect(ws_url, max_size=None, open_timeout=10) as ws:
                    self.ws = ws
                    self.entrada_q.put({"type": "_conectado"})
                    hilo = threading.Thread(target=self._enviar_cola, args=(ws,), daemon=True)
                    hilo.start()
                    for crudo in ws:
                        self.entrada_q.put(json.loads(crudo))
            except Exception:  # noqa: BLE001 - el núcleo se reinicia: se reintenta
                self.ws = None
            time.sleep(3)

    def _enviar_cola(self, ws):
        while getattr(self, "ws", None) is ws:
            try:
                m = self.salida_q.get(timeout=1)
            except queue.Empty:
                continue
            try:
                ws.send(json.dumps(m, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                self.salida_q.put(m)
                return

    def mandar(self, m: dict):
        self.salida_q.put(m)

    def pedir(self, ruta: str, datos: dict | None = None, crudo: bytes | None = None, tipo: str | None = None, espera: float = 30):
        cuerpo = crudo if crudo is not None else (json.dumps(datos).encode() if datos is not None else None)
        r = urllib.request.Request(self.url + ruta, data=cuerpo, method="POST" if cuerpo is not None else "GET",
                                   headers={"Content-Type": tipo or "application/json"} if cuerpo is not None else {})
        with urllib.request.urlopen(r, timeout=espera) as resp:
            return resp.read()

    def cargar_historial(self):
        def traer():
            try:
                filas = json.loads(self.pedir("/api/historial"))[-12:]
            except (OSError, ValueError):
                return
            self.entrada_q.put({"type": "_historial", "filas": filas})
        threading.Thread(target=traer, daemon=True).start()

    # ---------- lo que llega del núcleo ----------
    def atender(self):
        try:
            while True:
                ev = self.entrada_q.get_nowait()
                try:
                    self.evento(ev)
                except Exception:  # noqa: BLE001 - un evento que falla no puede dejar la conversación sorda
                    traceback.print_exc()
        except queue.Empty:
            pass
        self._seguir_escuchando()
        visor = getattr(self, "visor", None)
        try:
            if visor and visor.poll() is not None:  # lo cerraron con su ✕ (o Esc): la ventana vuelve a su tamaño
                self.cerrar_visor()
        finally:
            self.v.after(40, self.atender)

    def evento(self, ev: dict):
        tipo = ev.get("type")
        if tipo == "_conectado":  # el núcleo volvió: lo que estaba a medias ya no va a llegar
            self.generando, self.texto_actual, self.ptr_voz = False, "", 0
            self._quitar_permiso()
            if self.estado == "pensando":
                self.poner("espera")
        elif tipo == "_nota":
            self.escribir(ev["texto"], "nota")
        elif tipo == "reset":  # otra IA vuelve a empezar la respuesta: lo que iba a medias se borra
            self.callar()
            if self.texto_actual:
                self.t.configure(state="normal")
                self.t.delete("respuesta", "end-1c")
                self.t.configure(state="disabled")
            self.texto_actual, self.ptr_voz = "", 0
        elif tipo == "_oido":
            self._del_oido(ev["que"], ev.get("audio"))
        elif tipo == "_transcrito":
            if not ev["dictado"]:
                ev["texto"] = NOMBRE.sub("", ev["texto"])
            if not ev["dictado"] and (DESPEDIDA.match(ev["texto"]) or (ev.get("seguida") and not ev["texto"])):
                self.por_voz = False
                self.poner("espera")
                self._tono(False)
            elif not ev["texto"]:
                self.escribir("No te entendí.", "nota")
                self.poner("espera")
            elif ev["dictado"]:  # Win+Shift+K o E: va al programa donde estás, no se le pregunta a JARVIS
                threading.Thread(target=self._al_programa, args=(ev["dictado"], ev["texto"], ev["ventana"]), daemon=True).start()
            else:
                self.enviar(ev["texto"])
                self.por_voz = True
        elif tipo == "_escrito":
            self.poner("espera")
            if ev["nota"]:
                self.escribir(ev["nota"], "aviso")
                self.abrir()
        elif tipo == "recortar":
            import jarvis_recorte

            jarvis_recorte.Recorte(self.v.master, lambda texto: self.entrada_q.put({"type": "_recortado", "texto": texto}))
        elif tipo == "_recortado":
            self.escribir(f"Copiado: {ev['texto'][:600]}" if ev["texto"] else "Ahí no encontré texto.", "nota")
            self._tono(bool(ev["texto"]))
            if not ev["texto"]:
                self.abrir()
        elif tipo == "_historial":
            for f in ev["filas"]:
                self.escribir(f["texto"], "usuario" if f["rol"] == "user" else "jarvis")
        elif tipo == "token":
            if not self.texto_actual:
                self.t.mark_set("respuesta", "end-1c")
                self.t.mark_gravity("respuesta", "left")
                self.escribir("", "jarvis")
            self.texto_actual += ev.get("text", "")
            self.t.configure(state="normal")
            self.t.insert("end", ev.get("text", ""), "jarvis")
            self.t.configure(state="disabled")
            self.t.see("end")
            frases, self.ptr_voz = frases_completas(self.texto_actual, self.ptr_voz)
            for fr in frases:
                self.decir(fr)
        elif tipo == "herramienta" and ev.get("estado") == "inicio":
            self.poner("pensando")
            self.escribir(f"· {ev.get('nombre', '').replace('_', ' ')}", "nota")
            self._cerrar_frase()
        elif tipo == "fin":
            if ev.get("cancelado"):  # el final de lo que se interrumpió: ya se está atendiendo lo siguiente
                return
            self._quitar_permiso()
            self._cerrar_frase()
            self.generando = False
            if self.estado == "pensando":
                self.poner("espera")
        elif tipo == "pensando":
            self.poner("pensando")
        elif tipo == "error":
            self.escribir(ev.get("texto", "Algo falló."), "nota")
            self.generando = False
            self.poner("espera")
        elif tipo == "confirmar":
            self.pendiente = ev["id"]
            args = ", ".join(f"{k}: {str(v)[:60]}" for k, v in (ev.get("args") or {}).items())
            self.p_texto.configure(text=f"¿Lo autorizas? {ev.get('nombre', '').replace('_', ' ')}" + (f" ({args})" if args else ""))
            self.permiso.place(x=self.dx + 24 * self.e, y=self.H - 124 * self.e, width=self.CW - 48 * self.e, height=44 * self.e)
            self.abrir()
        elif tipo in ("anuncio", "recordatorio", "explicacion"):
            self.escribir(ev.get("texto", ""), "aviso" if tipo == "recordatorio" else "jarvis")
            self.decir(ev.get("texto", ""))
            if tipo == "explicacion":
                self.poner("espera")
        elif tipo == "explicando":
            self.poner("pensando")
        elif tipo == "externo" and ev.get("texto"):
            self.escribir(("📱 " if ev.get("dispositivo") == "celular" else "") + ev["texto"], "usuario" if ev.get("rol") == "user" else "jarvis")
        elif tipo == "dictar":
            if self.mic.grabando and self.dictando:  # la segunda vez termina y escribe
                self.terminar_mic()
            else:
                if self.mic.grabando:  # escuchaba para conversar: eso se descarta, la tecla pide dictar
                    self.mic.terminar()
                self.dictando = ev.get("para") or "escribir"
                self.empezar_mic(solo=self.dictando == "editar")  # una orden corta se cierra sola; el dictado, cuando tú digas
        elif tipo == "tecla":
            if self.hablando_hasta > time.time() or not self.voz_q.empty():
                self.callar()
            else:
                self.alternar_mic()
        elif tipo == "calendario_mostrar":  # «muéstrame la semana»: aquí mismo, no en otra página
            self.abrir()
            self.mostrar_calendario(ev.get("desde") or "")
        elif tipo == "_calendario":
            if self.cal_visible:
                self.cal_pintar(ev["datos"])
        elif tipo == "tablero_mostrar":
            url = self.url + "/tablero?id=" + urllib.parse.quote(ev.get("id", ""))
            self.abrir()
            self.abrir_visor(ev.get("titulo") or "Análisis", url=url)
            self._enlace(f"◈ {ev.get('titulo') or 'Análisis'} · ver", lambda: self.abrir_visor(ev.get("titulo") or "Análisis", url=url))
        elif tipo == "visual" and ev.get("cerrar"):
            self.cerrar_visor()
        elif tipo == "pagina_mostrar" and re.match(r"/(?!/)", ev.get("ruta", "")):  # solo páginas propias de JARVIS
            self.abrir()
            self.abrir_visor(ev["titulo"], self.url + ev["ruta"])
            self._enlace(f"◈ {ev['titulo']} · ver", lambda: self.abrir_visor(ev["titulo"], self.url + ev["ruta"]))
        elif tipo == "guardado_mostrar":
            self.abrir()
            self.abrir_guardado(ev["id"], ev["titulo"])
            self._enlace(f"◈ {ev['titulo']} · ver", lambda: self.abrir_guardado(ev["id"], ev["titulo"]))
        elif tipo == "qr_celular":
            self.abrir()
            self.mostrar_qr()
        elif tipo == "_visor":
            self._incrustar(ev["hwnd"], ev["proceso"])
        elif tipo == "_soltados":
            self._soltados(ev)
        elif tipo == "_qr":
            if ev.get("error"):
                self.escribir(ev["error"], "nota")
            else:
                self.qr_img = tk.PhotoImage(data=ev["png"])  # se guarda: sin referencia, tk borra la imagen
                self.escribir("Esta es la app para el celular: escanéalo con la cámara (con Tailscale encendido) y toca «Instalar». Vale 15 minutos.", "aviso")
                self.t.configure(state="normal")
                self.t.insert("end", "\n")
                self.t.image_create("end", image=self.qr_img, padx=round(8 * self.e), pady=round(6 * self.e))
                self.t.configure(state="disabled")
                self.t.see("end")
        elif tipo == "control_aviso":  # alguien toma (o suelta) el control del PC desde el celular
            self.escribir(ev.get("texto", ""), "nota")  # sin voz ni abrir la ventana: el PC no se inmuta
        elif tipo == "modo":
            self.escribir(f"Modo {ev['nombre']} activado" if ev.get("nombre") else "Modo desactivado", "nota")
        elif tipo == "archivo":
            self._enlace(f"📎 {ev.get('nombre', 'archivo')} · guardar en Descargas", lambda: self.guardar_archivo(ev))

    def guardar_archivo(self, ev: dict):
        """Lo deja en Descargas y lo señala en el Explorador (sin abrirlo: puede venir de cualquiera)."""
        def bajar():
            try:
                nombre = Path(ev["nombre"]).name
                carpeta = Path.home() / "Downloads"
                destino, n = carpeta / nombre, 1
                while destino.exists():
                    destino, n = carpeta / f"{Path(nombre).stem} ({n}){Path(nombre).suffix}", n + 1
                with urllib.request.urlopen(self.url + ev["url"], timeout=60) as r, open(destino, "wb") as f:
                    shutil.copyfileobj(r, f)
                subprocess.Popen(f'explorer /select,"{destino}"')
            except (OSError, KeyError, ValueError) as e:
                self.entrada_q.put({"type": "_nota", "texto": f"No pude guardar el archivo: {e}"})
        threading.Thread(target=bajar, daemon=True).start()

    def _cerrar_frase(self):
        resto = self.texto_actual[self.ptr_voz:].strip()
        if resto and "```" not in resto:
            self.decir(resto)
        self.texto_actual, self.ptr_voz = "", 0

    def escribir(self, texto: str, estilo: str | tuple):
        self.t.configure(state="normal")
        if self.t.index("end-1c") != "1.0":
            self.t.insert("end", "\n")
        self.t.insert("end", texto, estilo)
        self.t.configure(state="disabled")
        self.t.see("end")

    def poner(self, estado: str):
        self.estado = estado

    def nueva(self):
        self._intentar("/api/nueva_conversacion", {})  # antes de seguir: un mensaje nuevo no debe borrarse con lo viejo
        self.t.configure(state="normal")
        self.t.delete("1.0", "end")
        self.t.configure(state="disabled")

    # ---------- el visor: visuales y tableros al lado de la conversación, sin navegador ----------
    def abrir_visor(self, titulo: str, url: str):
        """Lo que no es texto (visuales, tableros) se ve aquí mismo: la ventana se ensancha y a la izquierda del chat
        aparece el visor (el motor web de Windows, incrustado en esta ventana)."""
        self.cerrar_visor(encoger=False)
        e = self.e
        ancho = max(round(360 * e), min(round(780 * e), user32.GetSystemMetrics(0) - self.CW - round(40 * e)))
        self.cambiar_ancho(ancho)
        self.marco_visor = tk.Frame(self.v, bg=C["fondo"])
        self.marco_visor.place(x=14 * e, y=14 * e, width=ancho - 14 * e, height=self.H - 28 * e)
        self.v.update_idletasks()
        w, h = self.marco_visor.winfo_width(), self.marco_visor.winfo_height()
        # nace fuera de la pantalla y en cuanto avisa cuál es su ventana, se mete en el marco
        orden = [str(RAIZ / ".venv" / "Scripts" / "pythonw.exe"), str(RAIZ / "scripts" / "jarvis_visor.py"), "--titulo", titulo,
                 "--incrustado", "--x", "-6000", "--y", "0", "--ancho", str(round(w / e)), "--alto", str(round(h / e))]
        orden += ["--url", url]
        self.visor = subprocess.Popen(orden, cwd=RAIZ, creationflags=0x08000000, stdout=subprocess.PIPE, text=True)
        visor = self.visor

        def esperar_ventana():
            for linea in visor.stdout:
                if linea.startswith("ventana "):
                    self.entrada_q.put({"type": "_visor", "hwnd": int(linea.split()[1]), "proceso": visor})
                    return
        threading.Thread(target=esperar_ventana, daemon=True).start()

    def _incrustar(self, hwnd: int, proceso):
        if proceso is not getattr(self, "visor", None) or not getattr(self, "marco_visor", None):
            return  # ya se cerró o se abrió otro
        marco = self.marco_visor.winfo_id()
        estilo = user32.GetWindowLongW(hwnd, -16)
        user32.SetWindowLongW(hwnd, -16, (estilo & ~0x80C40000) | 0x40000000)  # sin marco ni «popup»: hija de esta ventana
        user32.SetParent(hwnd, marco)
        self._visor_hwnd = hwnd
        self._ajustar_visor()
        user32.ShowWindow(hwnd, 5)

    def _ajustar_visor(self, _e=None):
        hwnd = getattr(self, "_visor_hwnd", 0)
        if hwnd and getattr(self, "marco_visor", None):
            w, h = self.marco_visor.winfo_width(), self.marco_visor.winfo_height()
            user32.MoveWindow(hwnd, 0, 0, w, h, True)
            r = round(32 * self.e)  # esquinas redondas, como la ventana que lo contiene
            user32.SetWindowRgn(hwnd, ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r), True)

    def alternar_guardados(self):
        if self.visor and self.visor.poll() is None:
            self.cerrar_visor()
        else:
            self.abrir_guardado()

    def cerrar_visor(self, encoger: bool = True):
        visor = getattr(self, "visor", None)
        if visor and visor.poll() is None:
            visor.terminate()
        self.visor, self._visor_hwnd = None, 0
        if getattr(self, "marco_visor", None):
            self.marco_visor.destroy()
            self.marco_visor = None
        if encoger and self.dx:
            self.cambiar_ancho(0)

    def cambiar_ancho(self, dx: int):
        """Se ensancha (o vuelve a su tamaño) hacia los dos lados, siempre centrada bajo la isla."""
        centro = self.v.winfo_rootx() + self.W // 2 if self.v.winfo_viewable() else user32.GetSystemMetrics(0) // 2
        y = self.v.winfo_rooty()
        self.dx = dx
        self._disponer()
        if self.v.winfo_viewable():
            self.v.geometry(f"{self.W}x{self.v.winfo_height()}+{centro - self.W // 2}+{y}")

    def pids_visor(self) -> set[int]:
        """El visor y sus hijos: el pythonw del entorno arranca el Python de verdad como un proceso aparte."""
        visor = getattr(self, "visor", None)
        if not visor or visor.poll() is not None:
            return set()
        import psutil

        try:
            return {visor.pid} | {h.pid for h in psutil.Process(visor.pid).children(recursive=True)}
        except psutil.Error:
            return {visor.pid}

    def _enlace(self, texto: str, accion):
        """Una línea en la charla que vuelve a abrir lo que se mostró."""
        etiqueta = f"enlace{uuid.uuid4().hex[:6]}"
        self.t.tag_configure(etiqueta, foreground=C["tinte"], underline=False)
        self.t.tag_bind(etiqueta, "<Button-1>", lambda _e: accion())
        self.t.tag_bind(etiqueta, "<Enter>", lambda _e: self.t.config(cursor="hand2"))
        self.t.tag_bind(etiqueta, "<Leave>", lambda _e: self.t.config(cursor="arrow"))
        self.escribir(texto, ("nota", etiqueta))

    def soltados(self, rutas: list[str], accion: str = ""):
        """Archivos que se soltaron en la isla: primero pregunta qué hacer; después lo hace."""
        self.ocultar_calendario()
        if accion:
            self.escribir("Un momento…", "nota")

        def traer():
            try:
                d = json.loads(self.pedir("/api/soltados", {"rutas": rutas, "accion": accion}, espera=240))
            except urllib.error.HTTPError as e:
                try:
                    d = {"texto": json.loads(e.read())["error"]}
                except (ValueError, KeyError):
                    d = {"texto": "No pude con ese archivo."}
            except (OSError, ValueError):
                d = {"texto": "JARVIS no respondió: inténtalo otra vez."}
            self.entrada_q.put({"type": "_soltados", "rutas": rutas, **d})
        threading.Thread(target=traer, daemon=True).start()

    def _soltados(self, ev: dict):
        if "opciones" in ev:
            if not ev["opciones"]:
                return self.escribir(f"{ev['nombre']}: con eso no sé qué hacer.", "nota")
            self.escribir(f"{ev['nombre']}. ¿Qué hago?", "aviso")
            for o in ev["opciones"]:
                self._enlace(f"   {o['texto']}", lambda a=o["accion"]: self.soltados(ev["rutas"], a))
            return
        self.escribir(ev["texto"], "aviso")
        if ev.get("copiar"):
            self.v.clipboard_clear()
            self.v.clipboard_append(ev["copiar"])
        if ev.get("abrir"):
            self._enlace("   Abrirlo", lambda: os.startfile(ev["abrir"]))
        if p := ev.get("pagina"):
            self._enlace("   Verlo", lambda: self.abrir_visor(p["titulo"], self.url + p["ruta"]))

    def mostrar_qr(self):
        """Clic derecho en la isla → Conectar el celular: el QR aparece aquí mismo."""
        def traer():
            try:
                d = json.loads(self.pedir("/api/qr_celular"))
            except (OSError, ValueError) as e:
                d = {"error": f"No pude generar el código: {e}"}
            self.entrada_q.put({"type": "_qr", **d})
        self.ocultar_calendario()
        threading.Thread(target=traer, daemon=True).start()

    def abrir_guardado(self, ident: str = "", titulo: str = "Guardados"):
        """Una lista o un dibujo guardado (sin id, todos)."""
        self.abrir_visor(titulo, self.url + "/guardados?id=" + urllib.parse.quote(ident))

    # ---------- escribir y hablarle ----------
    def enviar(self, texto: str | None = None):
        texto = (texto if texto is not None else self.entrada.get()).strip()
        if not texto or texto == "Escribe o habla…":
            return
        self.ocultar_calendario()  # al hablarle, vuelve la conversación
        self.por_voz = False
        self.entrada.delete(0, "end")
        self.callar()
        self.escribir(texto, "usuario")
        self.texto_actual, self.ptr_voz, self.generando = "", 0, True
        self.poner("pensando")
        self.mandar({"type": "mensaje", "texto": texto})

    def responder_permiso(self, ok: bool):
        if self.pendiente:
            self.mandar({"type": "confirmar", "id": self.pendiente, "ok": ok})
            self.escribir("Autorizado." if ok else "No autorizado.", "nota")
        self._quitar_permiso()

    def _quitar_permiso(self):
        self.pendiente = None
        self.permiso.place_forget()

    def alternar_mic(self):
        if self.mic.grabando:
            self.terminar_mic()
        else:
            self.abrir()
            self.empezar_mic()

    def _al_programa(self, para: str, texto: str, ventana: int = 0):
        nota = ""
        try:
            nota = json.loads(self.pedir(*(("/api/editar", {"orden": texto}) if para == "editar" else ("/api/escribir", {"texto": texto, "ventana": ventana})), espera=60)).get("nota", "")
        except (OSError, ValueError):
            nota = "No pude escribirlo. Lo que dijiste: " + texto
        self.entrada_q.put({"type": "_escrito", "nota": nota})

    def _crear_mic(self):
        """El oído propio (sabe cuándo terminas de hablar) si están sus modelos; si no, la grabadora de Windows de siempre."""
        try:
            import jarvis_oido

            if jarvis_oido.Oido.disponible(OIDO):
                oido = jarvis_oido.Oido(OIDO, self._avisar_oido)
                mic = jarvis_oido.Microfono(oido)
                return mic, oido
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        return Microfono(), None

    def _avisar_oido(self, aviso):
        que, audio = aviso if isinstance(aviso, tuple) else (aviso, None)
        self.entrada_q.put({"type": "_oido", "que": que, "audio": audio})

    def atender_nombre(self, si: bool) -> bool:
        """Prende o apaga «Hey Jarvis». False si no se puede (faltan los modelos o el micrófono)."""
        from jarvis_oido import Oido

        if not self.oido or (si and not Oido.disponible(OIDO, nombre=True)):
            return False
        self.oido.siempre = si
        return self.mic.ajustar() or not si

    def _del_oido(self, que: str, audio: bytes | None):
        if que in ("orden", "nada") and self.mic.grabando:  # era de la grabación anterior: en ese instante se pulsó la tecla de dictar
            return
        if que in ("nombre", "interrumpe"):
            if pantalla_bloqueada():  # no atiende a cualquiera
                self.mic.terminar()
                return
            if self.generando:
                self.mandar({"type": "detener"})
                self.generando = False
            self.callar()
            self._oyendo()
            self._tono(True)
            if not audifonos.puestos():  # va a responder por escrito: que se vea
                self.abrir()
        elif que == "orden":
            self._transcribir(audio)
        elif que == "nada":
            self.seguida = self.por_voz = self.dictando = False
            self._dejar_de_oir()
            self.poner("espera")
            self._silenciar(False)
        self.mic.ajustar()

    def _seguir_escuchando(self):
        """Tras responder a algo dicho de viva voz, escucha unos segundos más: se conversa sin repetir «Hey Jarvis» ni tocar nada."""
        if self.por_voz and self.oido and not self.generando and not self.voz_q.unfinished_tasks and not self.mic.grabando \
                and self.estado == "espera" and not self.pendiente:
            self.por_voz = False
            if self.prefs.get("seguir", True):
                if pantalla_bloqueada():
                    self._silenciar(False)  # la música esperaba a que siguiera escuchando
                    return
                self.empezar_mic(espera=6)
                self.seguida = True

    def _tono(self, subir: bool):
        """Dos notas cortas: te escucho / cierro. Solo en los audífonos, como la voz."""
        if self.mudo or not audifonos.puestos():
            return
        import wave
        import winsound

        ruta = Path(tempfile.gettempdir()) / f"jarvis_tono_{'si' if subir else 'no'}.wav"
        if not ruta.exists():
            notas, hz = ((660, 880) if subir else (660, 494)), 22050
            muestras = bytearray()
            for f in notas:
                n = round(hz * 0.075)
                for i in range(n):
                    muestras += round(5200 * math.sin(math.pi * i / n) * math.sin(2 * math.pi * f * i / hz)).to_bytes(2, "little", signed=True)
            with wave.open(str(ruta), "wb") as w:
                w.setparams((1, 2, hz, 0, "NONE", ""))
                w.writeframes(bytes(muestras))
        winsound.PlaySound(str(ruta), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def _oyendo(self):
        self.poner("escuchando")
        self.c.itemconfigure(self.btn_mic, text=ICONO["parar"], fill=C["menta"])
        self._silenciar(True)

    def _dejar_de_oir(self):
        self.c.itemconfigure(self.btn_mic, text=ICONO["mic"], fill=C["texto"])

    def empezar_mic(self, espera: float = 7, solo: bool = True):
        self.callar()
        self.seguida = False
        if not self.mic.empezar(espera, solo):
            self.escribir("No pude usar el micrófono.", "nota")
            self.dictando = False
            self._dejar_de_oir()
            self.poner("espera")
            self._silenciar(False)  # si no, la música que esperaba se quedaba en pausa
            return
        self._oyendo()
        if self._tope:  # el de la grabación anterior cortaría esta
            self.v.after_cancel(self._tope)
        # el oído se cierra solo cuando terminas; el dictado y la grabadora de Windows, al tocar otra vez o pasado este rato
        self._tope = self.v.after(20000 if not self.oido else 120000, lambda: self.mic.grabando and self.terminar_mic())

    def terminar_mic(self):
        self._transcribir(self.mic.terminar())

    def _transcribir(self, audio: bytes):
        self._dejar_de_oir()
        self.poner("pensando")
        dictado, self.dictando = self.dictando, False
        seguida, self.seguida = self.seguida, False
        ventana, dueno = user32.GetForegroundWindow(), wintypes.DWORD()
        user32.GetWindowThreadProcessId(ventana, ctypes.byref(dueno))
        if dueno.value == os.getpid():  # paró con el botón de JARVIS: el programa es el que tenga delante después
            ventana = 0

        def transcribir():
            texto = ""
            try:
                frontera = uuid.uuid4().hex
                cuerpo = (f"--{frontera}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"voz.wav\"\r\n"
                          "Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{frontera}--\r\n".encode()
                texto = json.loads(self.pedir("/api/stt", crudo=cuerpo, tipo=f"multipart/form-data; boundary={frontera}")).get("texto", "")
            except (OSError, ValueError):
                pass
            self.entrada_q.put({"type": "_transcrito", "texto": texto.strip(), "dictado": dictado, "seguida": seguida, "ventana": ventana})
        threading.Thread(target=transcribir, daemon=True).start()
        self._silenciar(False)

    def _silenciar(self, si: bool):
        """Mientras JARVIS habla o escucha, la música se pausa (y la isla lo muestra)."""
        if si == self.silencio:
            return
        self.silencio = si
        threading.Thread(target=lambda: self._intentar("/api/silencio", {"activar": si, "navegador": "pythonw.exe"}), daemon=True).start()

    def _intentar(self, ruta, datos):
        try:
            self.pedir(ruta, datos, espera=10)
        except OSError:
            pass

    # ---------- voz ----------
    def decir(self, texto: str):
        if not self.mudo and se_puede_decir(texto):
            self.voz_q.put(texto)

    def callar(self):
        while not self.voz_q.empty():
            try:
                self.voz_q.get_nowait()
                self.voz_q.task_done()
            except queue.Empty:
                break
        self.hablando_hasta = 0.0
        self.cortar = True  # lo apaga el hilo de la voz: el reproductor de Windows es de quien lo abrió

    def alternar_mudo(self):
        self.mudo = not self.mudo
        if self.mudo:
            self.callar()
        self.c.itemconfigure(self.btn_voz, text=ICONO["mudo" if self.mudo else "voz"])

    def _audio(self, texto: str) -> bytes:
        try:
            return self.pedir("/api/tts?" + urllib.parse.urlencode({"texto": texto, "velocidad": "+5%"}), espera=60)
        except Exception:  # noqa: BLE001 - sin voz se lee en pantalla
            return b""

    def hablar_cola(self):
        """Pide cada frase a la voz y la dice con el reproductor de Windows (MP3 o WAV); la siguiente se pide
        mientras suena esta, para que no haya silencios entre frases."""
        listo: dict = {}

        def adelantar(texto):
            listo[texto] = self._audio(texto)

        def una(texto):
            if not audifonos.puestos():
                if not self.sin_audifonos:
                    self.sin_audifonos = True
                    self.entrada_q.put({"type": "_nota", "texto": "Sin audífonos conectados: te respondo por escrito."})
                return
            self.sin_audifonos = False
            fin = time.time() + 20
            while texto in listo and not listo[texto] and time.time() < fin:  # ya se estaba pidiendo: se espera
                time.sleep(0.05)
            audio = listo.pop(texto, None) or self._audio(texto)
            if not audio or self.cortar:
                return
            ruta = Path(tempfile.gettempdir()) / f"jarvis_voz_{uuid.uuid4().hex[:6]}.{'wav' if audio[:4] == b'RIFF' else 'mp3'}"
            ruta.write_bytes(audio)
            self._silenciar(True)
            self.estado = "hablando"
            _mci("close jarvis_voz")
            error = _mci(f'open "{ruta}" type {"waveaudio" if audio[:4] == b"RIFF" else "mpegvideo"} alias jarvis_voz') or _mci("play jarvis_voz")
            if error:
                print(f"no pude reproducir la voz (MCI {error})", file=sys.stderr)
            self.hablando_hasta = time.time() + 600
            if self.oido and (self.por_voz or self.oido.siempre) and self.oido.modo == "dormido":  # háblale encima y se calla
                self.oido.vigilar()
                self.mic.ajustar()
            revisado = avisado = time.time()
            estado = ctypes.create_unicode_buffer(32)
            while not self.cortar:
                try:  # la siguiente frase se prepara mientras suena esta (callar puede vaciar la cola en cualquier momento)
                    proxima = self.voz_q.queue[0] if not listo else None
                except IndexError:
                    proxima = None
                if proxima:
                    listo[proxima] = b""
                    threading.Thread(target=adelantar, args=(proxima,), daemon=True).start()
                if time.time() - revisado > 0.4:  # se quitó los audífonos: que no siga por los parlantes
                    revisado = time.time()
                    if not audifonos.puestos():
                        break
                if time.time() - avisado > 20:  # sin este pulso el núcleo cree que se colgó y devuelve la música
                    avisado = time.time()
                    threading.Thread(target=self._intentar, args=("/api/silencio", {"activar": True, "navegador": "pythonw.exe"}), daemon=True).start()
                winmm.mciSendStringW("status jarvis_voz mode", estado, 32, None)
                if estado.value not in ("playing", "seeking"):
                    break
                time.sleep(0.05)
            _mci("stop jarvis_voz")
            _mci("close jarvis_voz")
            self.hablando_hasta = 0.0
            try:
                ruta.unlink()
            except OSError:
                pass

        while True:
            texto = self.voz_q.get()
            self.cortar = False
            try:
                una(texto)
            except Exception:  # noqa: BLE001 - una frase que falla no puede dejar a JARVIS mudo hasta reiniciar
                traceback.print_exc()
            self.hablando_hasta = 0.0
            if self.oido and self.oido.modo == "vigilando" and self.voz_q.empty():
                self.oido.dormir()
                self.mic.ajustar()
            if self.cortar:
                listo.clear()
            if self.voz_q.empty() and not self.mic.grabando:  # escuchando, la música sigue en pausa
                self.estado = "pensando" if self.generando else "espera"
                if not (self.por_voz and self.oido and self.prefs.get("seguir", True)):  # si va a seguir escuchando, la música espera
                    self._silenciar(False)
            self.voz_q.task_done()

    # ---------- ventana ----------
    def hwnd(self) -> int:
        return user32.GetParent(self.v.winfo_id()) or 0

    def visible(self) -> bool:
        return bool(self.v.winfo_viewable())

    def colocar(self, x: int, y: int, alto: int):
        self.v.geometry(f"{self.W}x{max(1, alto)}+{x}+{y}")

