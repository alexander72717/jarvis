"""El oído de JARVIS en el PC: sabe cuándo empiezas y terminas de hablar, y si quieres, atiende a «Hey Jarvis».

Todo corre en este PC con modelos pequeños (openWakeWord y Silero, por onnxruntime): nada sale a internet hasta que terminas de
hablarle, y entonces solo va esa orden a transcribirse. Con «Hey Jarvis» apagado (así viene), el micrófono solo se abre cuando se pide.
Los modelos van en data/oido (scripts/descargar_oido.ps1); son para uso personal (CC BY-NC-SA), por eso no vienen en el repositorio.
"""
import io
import queue
import threading
import time
import traceback
import wave
from collections import deque
from pathlib import Path

import numpy as np

HZ, BLOQUE = 16000, 1280  # 80 ms
UMBRAL_NOMBRE = 0.5  # medido con voces latinas: ver tests/test_oido.py
VOZ, SILENCIO_FIN = 0.5, 1.1  # probabilidad de voz; segundos callado para darse por terminado
SIN_HABLAR = 7.0  # si no dices nada, se cierra solo
MAXIMO = 90.0
PREVIO = 6  # bloques de antes de la voz que también se guardan: la primera sílaba no se pierde


def _sesion(ruta: Path):
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = o.inter_op_num_threads = 1  # escuchando todo el día no puede gastar el procesador
    return ort.InferenceSession(str(ruta), o, providers=["CPUExecutionProvider"])


class DetectorVoz:
    """Probabilidad de que haya una persona hablando en cada bloque (Silero)."""
    def __init__(self, carpeta: Path):
        self.s = _sesion(carpeta / "silero_vad.onnx")
        self.reiniciar()

    def reiniciar(self):
        self.h = self.c = np.zeros((2, 1, 64), np.float32)

    def __call__(self, bloque: np.ndarray) -> float:
        x, mejor = bloque.astype(np.float32) / 32768, 0.0
        for i in range(0, len(x), 640):
            p, self.h, self.c = self.s.run(None, {"input": x[None, i:i + 640], "sr": np.array(HZ, np.int64), "h": self.h, "c": self.c})
            mejor = max(mejor, float(p[0, 0]))
        return mejor


class DetectorNombre:
    """Qué tanto se parece lo último que se oyó a «Hey Jarvis» (openWakeWord: espectro -> huella -> parecido)."""
    def __init__(self, carpeta: Path):
        self.mel = _sesion(carpeta / "melspectrogram.onnx")
        self.huella = _sesion(carpeta / "embedding_model.onnx")
        self.nombre = _sesion(carpeta / "hey_jarvis_v0.1.onnx")
        self.entrada = self.nombre.get_inputs()[0].name
        propio = carpeta / "oye_jarvis.npz"  # el que se entrenó con voces en español; el de fábrica solo conoce «Hey Jarvis» en inglés
        self.propio = dict(np.load(propio)) if propio.exists() else None
        self.antes = 0.0
        self.reiniciar()

    def reiniciar(self):
        self.audio = np.zeros(BLOQUE + 480, np.float32)
        self.espectro = np.ones((76, 32), np.float32)
        self.huellas = np.zeros((16, 96), np.float32)
        self.vistos, self.antes = 0, 0.0

    def __call__(self, bloque: np.ndarray) -> float:
        self.audio = np.concatenate([self.audio[-480:], bloque.astype(np.float32)])
        m = self.mel.run(None, {"input": self.audio[None]})[0].reshape(-1, 32) / 10 + 2
        self.espectro = np.concatenate([self.espectro, m])[-76:]
        h = self.huella.run(None, {"input_1": self.espectro[None, :, :, None]})[0].reshape(1, 96)
        self.huellas = np.concatenate([self.huellas[1:], h])
        self.vistos += 1
        if self.vistos < 16:  # todavía no ha oído lo suficiente para opinar
            return 0.0
        ingles = float(self.nombre.run(None, {self.entrada: self.huellas[None]})[0][0, 0])
        if self.propio is None:
            return ingles
        p = self.propio
        z = float((np.maximum((self.huellas.ravel() - p["m"]) / p["s"] @ p["a"] + p["b"], 0) @ p["c"] + p["d"])[0])
        ahora = 1 / (1 + float(np.exp(-np.clip(z - float(p["corte"]), -30, 30))))
        seguro, self.antes = min(ahora, self.antes), ahora  # dos bloques seguidos: un ruido suelto no lo despierta
        return max(ingles, seguro)


def a_wav(bloques) -> bytes:
    salida = io.BytesIO()
    with wave.open(salida, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(HZ)
        w.writeframes(np.concatenate(list(bloques)).astype(np.int16).tobytes() if bloques else b"")
    return salida.getvalue()


class Oido:
    """Máquina de estados que recibe bloques de audio (del micrófono o de una prueba) y avisa lo que pasa:

    «nombre»: dijo Hey Jarvis · («orden», wav): terminó de hablar · «nada»: se abrió y nadie habló · «interrumpe»: habló encima de JARVIS.
    """
    def __init__(self, carpeta: Path, avisar, siempre: bool = False):
        self.carpeta, self.avisar, self.siempre = Path(carpeta), avisar, siempre
        self.modo = "dormido"  # dormido (solo atiende al nombre) · grabando · vigilando (JARVIS habla: por si lo interrumpen)
        self.candado = threading.RLock()
        self.voz = self.nombre = None
        self.previos: deque = deque(maxlen=PREVIO)
        self.grabado: list = []
        self.hablado = self.callado = self.total = 0.0
        self.solo = True

    @staticmethod
    def disponible(carpeta: Path, nombre: bool = False) -> bool:
        faltan = ["silero_vad.onnx"] + (["melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"] if nombre else [])
        return all((Path(carpeta) / f).exists() for f in faltan)

    def grabar(self, espera: float = SIN_HABLAR, solo: bool = True):
        """Empieza a guardar lo que digas. solo: se cierra al dejar de hablar (si no, hasta que se le pida)."""
        with self.candado:
            self.voz = self.voz or DetectorVoz(self.carpeta)
            self.voz.reiniciar()
            self.grabado, self.hablado, self.callado, self.total = list(self.previos), 0.0, 0.0, 0.0
            self.espera, self.solo, self.modo = espera, solo, "grabando"

    def vigilar(self):
        with self.candado:
            self.voz = self.voz or DetectorVoz(self.carpeta)
            self.voz.reiniciar()
            self.previos.clear()
            self.hablado, self.modo = 0.0, "vigilando"

    def dormir(self):
        with self.candado:
            self.modo, self.grabado, self.hablado = "dormido", [], 0.0
            self.previos.clear()
            if self.nombre:
                self.nombre.reiniciar()

    def terminar(self) -> bytes:
        """Lo grabado hasta ahora (para el botón de parar)."""
        with self.candado:
            audio = a_wav(self.grabado) if self.grabado else b""
            self.dormir()
            return audio

    def oir(self, bloque: np.ndarray):
        with self.candado:
            aviso = self._oir(bloque)
        if aviso:
            self.avisar(aviso)

    def _oir(self, bloque):
        dura = len(bloque) / HZ
        if self.modo == "grabando":
            self.grabado.append(bloque)
            self.total += dura
            if self.voz(bloque) >= VOZ:
                self.hablado, self.callado = self.hablado + dura, 0.0
            else:
                self.callado += dura
            if not self.solo:
                return None
            if self.hablado < 0.2:
                if self.total >= self.espera:
                    self.dormir()
                    return "nada"
            elif self.callado >= SILENCIO_FIN or self.total >= MAXIMO:
                return "orden", self.terminar()
            return None
        if self.modo == "vigilando" or self.siempre:
            self.previos.append(bloque)
        if self.modo == "vigilando":
            if self.voz(bloque) >= 0.75:
                self.hablado += dura
            else:
                self.hablado = max(0.0, self.hablado - dura)
            if self.hablado >= 0.4:  # una tos o un golpe no lo callan
                self.grabar()
                return "interrumpe"
        elif self.siempre:
            self.nombre = self.nombre or DetectorNombre(self.carpeta)
            if self.nombre(bloque) >= UMBRAL_NOMBRE:
                self.nombre.reiniciar()
                self.grabar()  # aquí mismo: «Hey Jarvis, pon música» se dice de corrido
                return "nombre"
        return None


class Microfono:
    """Abre el micrófono de Windows solo mientras hace falta y le pasa el sonido al Oido en su propio hilo."""
    def __init__(self, oido: Oido):
        self.oido = oido
        self.abierto = False
        self.cola: queue.Queue = queue.Queue(maxsize=100)
        self.flujo = None
        self.candado = threading.Lock()
        threading.Thread(target=self._atender, daemon=True).start()

    @property
    def grabando(self) -> bool:
        return self.oido.modo == "grabando"

    def empezar(self, espera: float = SIN_HABLAR, solo: bool = True) -> bool:
        self.oido.grabar(espera, solo)
        if not self.ajustar():
            self.oido.dormir()
        return self.abierto

    def terminar(self) -> bytes:
        audio = self.oido.terminar()
        self.ajustar()
        return audio

    def _atender(self):
        while True:
            b = self.cola.get()
            try:
                self.oido.oir(b)
            except Exception:  # noqa: BLE001 - un bloque raro no puede dejar sordo a JARVIS
                traceback.print_exc()

    def _llega(self, datos, _n, _t, _estado):
        try:
            self.cola.put_nowait(np.frombuffer(datos, np.int16).copy())
        except queue.Full:
            pass

    def revisar(self):
        """Cada pocos segundos: si desenchufaron el micrófono, se vuelve a abrir con el que haya."""
        if self.oido.siempre and not (self.flujo and self.flujo.active):
            self.cerrar()
            self.ajustar()

    def ajustar(self) -> bool:
        """Abierto si hay algo que oír, cerrado si no. False si no se pudo abrir."""
        if self.oido.siempre or self.oido.modo != "dormido":
            return self.abrir()
        self.cerrar()
        return True

    def abrir(self) -> bool:
        with self.candado:
            if self.abierto:
                return True
            import sounddevice as sd

            for otra_vez in (False, True):
                try:
                    if otra_vez:  # PortAudio no se entera de lo que se conecta después: así vuelve a mirar qué micrófonos hay
                        if sd._initialized:
                            sd._terminate()
                        sd._initialize()
                    self.flujo = sd.RawInputStream(samplerate=HZ, blocksize=BLOQUE, channels=1, dtype="int16", callback=self._llega)
                    self.flujo.start()
                    self.abierto = True
                    break
                except Exception as e:  # noqa: BLE001 - sin micrófono, o Windows no da permiso
                    self.flujo = None
                    if otra_vez:
                        print(f"no pude abrir el micrófono: {e}")
            return self.abierto

    def cerrar(self):
        with self.candado:
            if self.flujo:
                try:
                    self.flujo.stop()
                    self.flujo.close()
                except Exception:  # noqa: BLE001
                    pass
            self.flujo, self.abierto = None, False
            while not self.cola.empty():
                try:
                    self.cola.get_nowait()
                except queue.Empty:
                    break
