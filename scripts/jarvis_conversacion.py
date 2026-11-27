"""La conversación con JARVIS en el PC: una ventana propia que se despliega bajo la isla (sin navegador).

Del mismo gris que la isla, con esquinas redondas y un borde fino. Muestra la charla mientras llega, habla con la voz de
JARVIS (Alonso; Piper si no hay internet, por /api/tts), escucha con el micrófono de Windows (MCI, sin instalar nada) y pide permiso para lo
peligroso. Siempre está conectada al núcleo, aunque esté guardada: así dice los avisos, los recordatorios y atiende
el dictado (Win+Shift+K) y la tecla rombo. Los visuales, tableros y el calendario se abren en tu navegador.
La abre scripts/jarvis_lateral.pyw (mismo proceso que la isla).
"""
import ctypes
import json
import math
import os
import queue
import re
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import urllib.request
import uuid
import webbrowser
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk

user32, winmm = ctypes.windll.user32, ctypes.windll.winmm
user32.GetParent.restype = ctypes.c_void_p
RAIZ = Path(__file__).resolve().parent.parent
CLAVE = "#010203"  # color que Windows vuelve transparente: deja ver las esquinas redondas
C = {"fondo": "#1f1f1f", "caja": "#2a2a2a", "borde": "#3a3a3a", "texto": "#ececec", "sub": "#9a9a9a", "tenue": "#5c5c5c",
     "tinte": "#9fb4cc", "usuario": "#a9bcd0", "menta": "#c4e8d4", "ambar": "#d9c7a4", "rojo": "#cf8a8a"}
ESTADOS = {"espera": (172, 178, 186), "escuchando": (196, 232, 212), "pensando": (214, 196, 162), "hablando": (180, 200, 226),
           "error": (206, 122, 122)}
ICONO = {"mic": "", "enviar": "", "nueva": "", "calendario": "", "voz": "", "mudo": "", "parar": ""}
FIN_FRASE = re.compile(r"(.+?[.!?…])\s+", re.S)  # con espacio después: «16:47» o «3.5» no cortan la frase


# ---------- micrófono de Windows (MCI): graba a un WAV sin instalar nada ----------
def _mci(orden: str) -> int:
    return winmm.mciSendStringW(orden, None, 0, None)


class Microfono:
    def __init__(self):
        self.grabando = False

    def empezar(self) -> bool:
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


class Conversacion:
    def __init__(self, raiz: tk.Tk, url: str, abrir, guardar, alto_max: int):
        self.url, self.abrir, self.guardar = url, abrir, guardar
        self.e = user32.GetDpiForSystem() / 96 if hasattr(user32, "GetDpiForSystem") else 1.0
        e = self.e
        # en pantallas bajas se encoge toda la ventana (no se recorta: la barra de escribir siempre se ve)
        self.W, self.H = round(440 * e), max(round(320 * e), min(round(620 * e), alto_max))
        self.entrada_q: queue.Queue = queue.Queue()
        self.salida_q: queue.Queue = queue.Queue()
        self.voz_q: queue.Queue = queue.Queue()
        self.estado = "espera"
        self.mudo = False
        self.texto_actual, self.ptr_voz, self.generando = "", 0, False
        self.hablando_hasta = 0.0
        self.pendiente = None  # permiso que espera respuesta
        self.mic = Microfono()
        self.dictando = False
        self.silencio = False
        self.t0 = time.time()

        v = self.v = tk.Toplevel(raiz)
        v.withdraw()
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
        self._icono(self.W - 104 * e, 26 * e, "nueva", self.nueva)
        self._icono(self.W - 70 * e, 26 * e, "calendario", lambda: webbrowser.open(self.url + "/calendario"))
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
        self.c.create_image(14 * e, y, image=self.caja_img, anchor="nw")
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
                self.evento(self.entrada_q.get_nowait())
        except queue.Empty:
            pass
        self.v.after(40, self.atender)

    def evento(self, ev: dict):
        tipo = ev.get("type")
        if tipo == "_transcrito":
            if not ev["texto"]:
                self.escribir("No te entendí.", "nota")
                self.poner("espera")
            elif ev["dictado"]:  # Win+Shift+K: se escribe donde esté el cursor, no se le pregunta a JARVIS
                threading.Thread(target=lambda: self._intentar("/api/escribir", {"texto": ev["texto"]}), daemon=True).start()
                self.poner("espera")
            else:
                self.enviar(ev["texto"])
        elif tipo == "_historial":
            for f in ev["filas"]:
                self.escribir(f["texto"], "usuario" if f["rol"] == "user" else "jarvis")
        elif tipo == "token":
            if not self.texto_actual:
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
            self.permiso.place(x=24 * self.e, y=self.H - 124 * self.e, width=self.W - 48 * self.e, height=44 * self.e)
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
            self.dictando = True
            self.empezar_mic()
        elif tipo == "tecla":
            if self.hablando_hasta > time.time() or not self.voz_q.empty():
                self.callar()
            else:
                self.alternar_mic()
        elif tipo == "calendario_mostrar":
            webbrowser.open(self.url + "/calendario?desde=" + urllib.parse.quote(ev.get("desde") or ""))
        elif tipo == "tablero_mostrar":
            webbrowser.open(self.url + "/tablero?id=" + urllib.parse.quote(ev.get("id", "")))
        elif tipo == "visual" and not ev.get("cerrar"):
            self.abrir_visual(ev)
            self.escribir(f"◈ {ev.get('titulo') or 'Visual'}: lo abrí en tu navegador", "nota")
        elif tipo == "control_aviso":  # alguien toma (o suelta) el control del PC desde el celular
            self.escribir(ev.get("texto", ""), "aviso")
            if ev.get("activo"):
                self.decir(ev.get("texto", ""))
                self.abrir()
        elif tipo == "modo":
            self.escribir(f"Modo {ev['nombre']} activado" if ev.get("nombre") else "Modo desactivado", "nota")
        elif tipo == "archivo":
            self.escribir(f"📎 {ev.get('nombre', 'archivo')}", "nota")

    def _cerrar_frase(self):
        resto = self.texto_actual[self.ptr_voz:].strip()
        if resto and "```" not in resto:
            self.decir(resto)
        self.texto_actual, self.ptr_voz = "", 0

    def escribir(self, texto: str, estilo: str):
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

    def abrir_visual(self, ev: dict):
        """Lo que JARVIS dibuja se abre en tu navegador, sin red ni acceso a nada (igual que antes en el lienzo)."""
        try:
            css = (RAIZ / "web" / "lienzo.css").read_text(encoding="utf-8")
        except OSError:
            css = ""
        dentro = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
                  "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; "
                  "script-src 'unsafe-inline'; img-src data: blob:; font-src data:\">"
                  f"<style>{css}</style></head><body><main class=\"lienzo-contenido\">{ev.get('html') or ''}</main></body></html>")
        # en un marco aislado (sin acceso a la página que lo abre ni a cambiar de dirección), como antes en el lienzo
        html = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
                f"<title>{escape(ev.get('titulo') or 'JARVIS')}</title><style>html,body{{margin:0;height:100%;background:#121212}}"
                "iframe{border:0;width:100%;height:100%}</style></head><body>"
                f'<iframe sandbox="allow-scripts" srcdoc="{escape(dentro, quote=True)}"></iframe></body></html>')
        for viejo in Path(tempfile.gettempdir()).glob("jarvis_visual_*.html"):
            if time.time() - viejo.stat().st_mtime > 3600:
                viejo.unlink(missing_ok=True)
        ruta = Path(tempfile.gettempdir()) / f"jarvis_visual_{uuid.uuid4().hex[:6]}.html"
        ruta.write_text(html, encoding="utf-8")
        webbrowser.open(ruta.as_uri())

    # ---------- escribir y hablarle ----------
    def enviar(self, texto: str | None = None):
        texto = (texto if texto is not None else self.entrada.get()).strip()
        if not texto or texto == "Escribe o habla…":
            return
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
        self.pendiente = None
        self.permiso.place_forget()

    def alternar_mic(self):
        if self.mic.grabando:
            self.terminar_mic()
        else:
            self.abrir()
            self.empezar_mic()

    def empezar_mic(self):
        self.callar()
        if not self.mic.empezar():
            self.escribir("No pude usar el micrófono.", "nota")
            self.dictando = False
            return
        self.poner("escuchando")
        self.c.itemconfigure(self.btn_mic, text=ICONO["parar"], fill=C["menta"])
        self._silenciar(True)
        self.v.after(20000, lambda: self.mic.grabando and self.terminar_mic())  # como mucho 20 s por orden

    def terminar_mic(self):
        audio = self.mic.terminar()
        self.c.itemconfigure(self.btn_mic, text=ICONO["mic"], fill=C["texto"])
        self.poner("pensando")
        dictado, self.dictando = self.dictando, False

        def transcribir():
            texto = ""
            try:
                frontera = uuid.uuid4().hex
                cuerpo = (f"--{frontera}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"voz.wav\"\r\n"
                          "Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{frontera}--\r\n".encode()
                texto = json.loads(self.pedir("/api/stt", crudo=cuerpo, tipo=f"multipart/form-data; boundary={frontera}")).get("texto", "")
            except (OSError, ValueError):
                pass
            self.entrada_q.put({"type": "_transcrito", "texto": texto.strip(), "dictado": dictado})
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
        except OSError:
            return b""

    def hablar_cola(self):
        """Pide cada frase a la voz y la dice con el reproductor de Windows (MP3 o WAV); la siguiente se pide
        mientras suena esta, para que no haya silencios entre frases."""
        listo: dict = {}

        def adelantar(texto):
            listo[texto] = self._audio(texto)

        while True:
            texto = self.voz_q.get()
            self.cortar = False
            fin = time.time() + 20
            while texto in listo and not listo[texto] and time.time() < fin:  # ya se estaba pidiendo: se espera
                time.sleep(0.05)
            audio = listo.pop(texto, None) or self._audio(texto)
            if not audio or self.cortar:
                continue
            ruta = Path(tempfile.gettempdir()) / f"jarvis_voz_{uuid.uuid4().hex[:6]}.{'wav' if audio[:4] == b'RIFF' else 'mp3'}"
            ruta.write_bytes(audio)
            self._silenciar(True)
            self.estado = "hablando"
            _mci("close jarvis_voz")
            _mci(f'open "{ruta}" type {"waveaudio" if audio[:4] == b"RIFF" else "mpegvideo"} alias jarvis_voz')
            _mci("play jarvis_voz")
            self.hablando_hasta = time.time() + 600
            estado = ctypes.create_unicode_buffer(32)
            while not self.cortar:
                try:  # la siguiente frase se prepara mientras suena esta (callar puede vaciar la cola en cualquier momento)
                    proxima = self.voz_q.queue[0] if not listo else None
                except IndexError:
                    proxima = None
                if proxima:
                    listo[proxima] = b""
                    threading.Thread(target=adelantar, args=(proxima,), daemon=True).start()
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
            if self.cortar:
                listo.clear()
            if self.voz_q.empty():
                self.estado = "pensando" if self.generando else "espera"
                self._silenciar(False)

    # ---------- ventana ----------
    def hwnd(self) -> int:
        return user32.GetParent(self.v.winfo_id()) or 0

    def visible(self) -> bool:
        return bool(self.v.winfo_viewable())

    def colocar(self, x: int, y: int, alto: int):
        self.v.geometry(f"{self.W}x{max(1, alto)}+{x}+{y}")

