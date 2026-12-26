"""La conversación por voz de principio a fin: lo llamas, preguntas, responde, lo interrumpes y te despides.
Sin micrófono, sonido, red ni ventanas a la vista. Ejecutar: python -m tests.test_manos_libres
"""
import json
import sys
import tempfile
import time
import tkinter as tk
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_conversacion as conv  # noqa: E402
import jarvis_oido as o  # noqa: E402
from tests.test_oido import NADA, NOMBRE, VOZ, Falso, oir  # noqa: E402


def main():
    carpeta = Path(tempfile.mkdtemp())
    for f in ("silero_vad.onnx", "melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"):
        (carpeta / f).touch()
    conv.OIDO = carpeta
    o.DetectorVoz, o.DetectorNombre = lambda _: Falso((1000, 2000)), lambda _: Falso((2000,))
    abierto = []  # cada vez que se abre o cierra el micrófono

    def abrir(mic):
        if not mic.abierto:
            mic.abierto = True
            abierto.append(True)
        return True

    def cerrar(mic):
        if mic.abierto:
            mic.abierto = False
            abierto.append(False)
    o.Microfono.abrir, o.Microfono.cerrar = abrir, cerrar

    sonando = {"si": False}
    puestos = {"si": True}
    conv.audifonos.puestos = lambda: puestos["si"]

    def mci(orden):
        if orden.startswith("play jarvis_voz"):
            sonando["si"] = True
        elif orden.startswith(("stop jarvis_voz", "close jarvis_voz")):
            sonando["si"] = False
        return 0
    conv._mci = mci

    class Winmm:
        @staticmethod
        def mciSendStringW(_orden, estado, _n, _h):
            estado.value = "playing" if sonando["si"] else "stopped"
    conv.winmm = Winmm
    conv.Conversacion._tono = lambda self, subir: tonos.append(subir)
    conv.Conversacion.conectar = lambda self: None
    dicho, enviados, escrito, tonos = [""], [], [], []

    def pedir(self, ruta, datos=None, **_):
        if ruta == "/api/stt":
            return json.dumps({"texto": dicho[0]}).encode()
        if ruta in ("/api/escribir", "/api/editar"):
            escrito.append((ruta, datos))
            return json.dumps({"ok": True, "nota": ""}).encode()
        if ruta.startswith("/api/tts"):
            return b"mp3 " + urllib.parse.unquote(ruta).encode()
        return b"[]" if ruta == "/api/historial" else b"{}"
    conv.Conversacion.pedir = pedir

    raiz = tk.Tk()
    raiz.withdraw()
    abierta = []
    c = conv.Conversacion(raiz, "http://127.0.0.1:9", lambda: abierta.append(1), lambda: None, 700, {"seguir": True})
    c.mandar = enviados.append

    def hasta(condicion, que, limite=5.0):
        fin = time.time() + limite
        while not condicion():
            assert time.time() < fin, f"{que}: estado={c.estado} oído={c.oido.modo} enviados={enviados}"
            raiz.update()
            time.sleep(0.01)

    def responde(texto):
        c.evento({"type": "token", "text": texto})
        c.evento({"type": "fin"})

    assert c.atender_nombre(True) and c.mic.abierto
    dicho[0] = "Jarvis, ¿qué tengo mañana?"
    oir(c.oido, (NOMBRE, 0.08), (VOZ, 1))
    hasta(lambda: c.estado == "escuchando", "al llamarlo escucha")
    oir(c.oido, (NADA, 1.3))
    hasta(lambda: enviados, "la orden llega sin tocar nada")
    assert enviados == [{"type": "mensaje", "texto": "qué tengo mañana?"}] and tonos == [True] and not abierta, "con audífonos no abre la ventana"
    responde("Tienes un examen de física a las diez.")
    hasta(lambda: c.oido.modo == "vigilando" and sonando["si"], "mientras habla, está pendiente de si lo interrumpes")
    print("✓ lo llamas, preguntas de corrido y responde")

    dicho[0] = "No, el lunes"
    oir(c.oido, (VOZ, 0.8))
    hasta(lambda: not sonando["si"] and c.estado == "escuchando", "al hablarle encima se calla y escucha")
    oir(c.oido, (NADA, 1.3))
    hasta(lambda: len(enviados) == 2, "lo que dijiste encima es la siguiente orden")
    assert enviados[1]["texto"] == "No, el lunes"
    responde("El lunes no tienes nada.")
    hasta(lambda: sonando["si"], "responde")
    sonando["si"] = False  # terminó de decirlo
    hasta(lambda: c.oido.modo == "grabando" and c.seguida, "tras responder sigue escuchando sin que lo llames")
    print("✓ se calla si le hablas encima y sigue la conversación solo")

    dicho[0] = "Gracias."
    oir(c.oido, (VOZ, 0.6), (NADA, 1.3))
    hasta(lambda: c.estado == "espera" and tonos[-1] is False, "al despedirte deja de escuchar")
    assert len(enviados) == 2 and c.oido.modo == "dormido" and c.mic.abierto, "vuelve a esperar su nombre"
    c.atender_nombre(False)
    assert not c.mic.abierto, "apagado, el micrófono queda cerrado"

    puestos["si"] = False
    c.alternar_mic()
    dicho[0] = "¿Qué hora es?"
    oir(c.oido, (VOZ, 1), (NADA, 1.3))
    hasta(lambda: len(enviados) == 3, "con el botón también termina solo")
    responde("Son las diez.")
    hasta(lambda: c.oido.modo == "grabando", "sin audífonos responde por escrito y también sigue")
    oir(c.oido, (NADA, 6.2))
    hasta(lambda: c.estado == "espera" and not c.mic.abierto, "si no dices nada, cierra el micrófono")
    c.enviar("hola")
    responde("Hola.")
    for _ in range(30):
        raiz.update()
        time.sleep(0.01)
    assert not c.mic.abierto, "si escribes, no abre el micrófono"
    print("✓ se despide, cierra el micrófono solo y al escribirle no lo abre")

    dicho[0] = "nos vemos mañana en el laboratorio"
    c.evento({"type": "dictar"})
    oir(c.oido, (VOZ, 1), (NADA, 3), (VOZ, 1))
    assert c.oido.modo == "grabando", "dictando no se cierra en las pausas"
    c.evento({"type": "dictar"})
    hasta(lambda: escrito and c.estado == "espera", "el dictado va al programa")
    c.evento({"type": "dictar", "para": "editar"})
    dicho[0] = "hazlo formal"
    oir(c.oido, (VOZ, 1), (NADA, 1.3))
    hasta(lambda: len(escrito) == 2 and c.estado == "espera", "la orden de cambiar lo seleccionado")
    assert escrito == [("/api/escribir", {"texto": "nos vemos mañana en el laboratorio"}), ("/api/editar", {"orden": "hazlo formal"})] and len(enviados) == 4
    c.evento({"type": "dictar", "para": "editar"})
    oir(c.oido, (NADA, 7.5))
    hasta(lambda: c.estado == "espera", "sin orden no cambia nada")
    assert not c.dictando and len(escrito) == 2 and not c.mic.abierto
    print("✓ dictar y cambiar texto van al programa, no a JARVIS")
    raiz.destroy()


if __name__ == "__main__":
    main()
