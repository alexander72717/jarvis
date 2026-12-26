"""El oído del PC: cuándo empieza y termina una orden, el nombre, las interrupciones y la conversación seguida.
Sin micrófono ni modelos: los detectores son falsos. Ejecutar: python -m tests.test_oido
"""
import io
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_conversacion as conv  # noqa: E402
import jarvis_oido as o  # noqa: E402

VOZ, NADA, NOMBRE = (np.full(o.BLOQUE, v, np.int16) for v in (1000, 0, 2000))


class Falso:
    def __init__(self, bueno):
        self.bueno = bueno

    def __call__(self, b):
        return 1.0 if b[0] in self.bueno else 0.0

    def reiniciar(self):
        pass


def nuevo(siempre=False):
    avisos = []
    oido = o.Oido(Path("."), avisos.append, siempre)
    oido.voz, oido.nombre = Falso((1000, 2000)), Falso((2000,))
    return oido, avisos


def oir(oido, *partes):
    for bloque, segundos in partes:
        for _ in range(round(segundos * o.HZ / o.BLOQUE)):
            oido.oir(bloque)


def main():
    oido, avisos = nuevo()
    oir(oido, (NOMBRE, 1), (VOZ, 3))
    assert avisos == [] and oido.modo == "dormido", "apagado no atiende al nombre"
    oido.grabar()
    oir(oido, (NADA, 1), (VOZ, 2), (NADA, 0.6), (VOZ, 1))
    assert avisos == [], "una pausa corta para pensar no corta la orden"
    oir(oido, (NADA, 1.3))
    assert avisos[0][0] == "orden" and oido.modo == "dormido"
    with wave.open(io.BytesIO(avisos[0][1])) as w:
        dura = w.getnframes() / 16000
        assert w.getframerate() == 16000 and 5.5 < dura < 6, dura
    print("✓ deja de grabar solo cuando terminas de hablar, no en una pausa corta")

    oido, avisos = nuevo()
    oido.grabar(espera=3)
    oir(oido, (NADA, 2.8))
    assert avisos == []
    oir(oido, (NADA, 0.4), (VOZ, 2))
    assert avisos == ["nada"] and oido.modo == "dormido", "si nadie habla se cierra, y no vuelve a grabar"
    oido.grabar(solo=False)
    oir(oido, (VOZ, 2), (NADA, 5), (VOZ, 1))
    assert avisos == ["nada"] and len(oido.terminar()) > 7.5 * 32000, "el dictado espera a que se le diga"
    print("✓ si no dices nada se cierra; dictando espera a que tú termines")

    oido, avisos = nuevo(siempre=True)
    oir(oido, (VOZ, 5), (NADA, 1))
    assert avisos == [], "hablar no es llamarlo"
    oir(oido, (NOMBRE, 0.08), (VOZ, 1.5), (NADA, 1.3))
    assert avisos[0] == "nombre" and avisos[1][0] == "orden", "«Oye Jarvis, pon música» se dice de corrido"
    oir(oido, (NOMBRE, 0.5))
    assert avisos[2:] == ["nombre"], "una sola vez por llamada"
    print("✓ atiende a su nombre y a la orden dicha de corrido")

    oido, avisos = nuevo()
    oido.vigilar()
    oir(oido, (VOZ, 0.24), (NADA, 1), (VOZ, 0.24), (NADA, 1))
    assert avisos == [], "una tos no lo calla"
    oir(oido, (VOZ, 0.8), (NADA, 1.3))
    assert avisos[0] == "interrumpe" and avisos[1][0] == "orden"
    print("✓ hablarle encima lo calla y lo que dijiste cuenta como la orden")

    limpio = [conv.NOMBRE.sub("", t) for t in ("Oye Jarvis, ¿qué hora es?", "Hey, Yarvis. pon música", "Jarvis", "Abre el proyecto jarvis", "Oye, ¿llueve?")]
    assert limpio == ["qué hora es?", "pon música", "", "Abre el proyecto jarvis", "Oye, ¿llueve?"], limpio
    assert all(conv.DESPEDIDA.match(t) for t in ("Gracias.", "¡Gracias, Jarvis!", "No, gracias.", "Eso es todo.", "Cancela", "Subtítulos realizados por la comunidad de Amara.org"))
    assert not any(conv.DESPEDIDA.match(t) for t in ("Cancela la reunión de mañana", "Gracias, y ahora pon música", "Olvídalo todo sobre mi tarea"))
    print("✓ quita su nombre de la orden y entiende las despedidas")


if __name__ == "__main__":
    main()
