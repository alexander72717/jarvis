"""Pruebas de la voz y de cómo la conversación corta las frases para decirlas mientras llegan (sin sonido ni red).
Ejecutar: python -m tests.test_voz
"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

from jarvis import audifonos, voz

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_conversacion as conv  # noqa: E402


def main():
    assert voz.velocidad_a_escala("+0%") == 1.0 and voz.velocidad_a_escala("+25%") == 0.8 and voz.velocidad_a_escala("raro") == 1.0
    assert voz.tipo_de_audio(b"RIFF....WAVE") == "audio/wav" and voz.tipo_de_audio(b"\xff\xf3mp3") == "audio/mpeg"
    assert voz.es_de_microsoft("es-US-AlonsoNeural") and not voz.es_de_microsoft("es_MX-ald-medium") and not voz.es_de_microsoft(None)
    assert voz.limpiar("Mira **esto** en https://www.ejemplo.com/a?b=1 ```codigo```") == "Mira esto en ejemplo.com"
    print("✓ la voz: velocidad, formato del audio y qué voz es de Microsoft")

    pedidas = []

    async def microsoft(texto, nombre, velocidad):
        pedidas.append(nombre)
        if len(pedidas) < 2 or texto == "Sin red.":
            raise OSError("sin red")
        return b"\xff\xf3mp3"

    async def sin_esperar(_):
        pass

    def piper(*_):
        raise AssertionError("nunca habla con otra voz")

    voz._microsoft, voz._piper, voz.locales = microsoft, piper, lambda: ["es_MX-ald-medium"]
    voz.asyncio = SimpleNamespace(wait_for=asyncio.wait_for, to_thread=asyncio.to_thread, sleep=sin_esperar)
    assert asyncio.run(voz.sintetizar("Hola.", "es-US-AlonsoNeural")) == b"\xff\xf3mp3" and len(pedidas) == 2
    assert asyncio.run(voz.sintetizar("Sin red.", "es-US-AlonsoNeural")) == b"" and set(pedidas) == {"es-US-AlonsoNeural"}
    print("✓ siempre la misma voz: si falla reintenta, y sin internet calla en vez de hablar con otra")

    for factor, esperado in ((3, True), (5, True), (1, False), (9, False), (None, False)):
        audifonos._salida_en_uso, audifonos._factor = lambda: "{x}", lambda _, f=factor: f
        assert audifonos.puestos() is (esperado or sys.platform != "win32")
    print("✓ solo habla si la salida en uso son audífonos (ni parlantes ni televisor)")

    frases, pos = conv.frases_completas("Son las 16:47, Ana. Hoy es vier", 0)
    assert frases == ["Son las 16:47, Ana."], "la hora no corta la frase"
    frases, pos = conv.frases_completas("Son las 16:47, Ana. Hoy es viernes. ", pos)
    assert frases == ["Hoy es viernes."]
    assert conv.frases_completas("Cuesta 3.5 dólares", 0)[0] == [], "sin espacio después del punto no es fin de frase"
    print("✓ dice cada frase apenas termina, sin cortar horas ni decimales")
    assert conv.se_puede_decir("Hoy es viernes.") and conv.se_puede_decir("Sí.")
    assert not conv.se_puede_decir("……………") and not conv.se_puede_decir("**  **……") and not conv.se_puede_decir("---...")
    print("✓ no lee en voz alta puntos sueltos ni basura")
    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
