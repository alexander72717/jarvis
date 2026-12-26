"""Dictado pulido, cambiar lo seleccionado, vocabulario y copiar texto de la pantalla. No toca el teclado ni el portapapeles.
Ejecutar: python -m tests.test_pluma
"""
import asyncio
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from jarvis import escritorio, herramientas, pluma

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_recorte  # noqa: E402

pluma.ARCHIVO = Path(tempfile.mkdtemp()) / "vocabulario.json"


def ia(respuesta):
    async def completar(mensajes, *_):
        completar.pidio = mensajes
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta
    return completar


def main():
    corre = asyncio.run
    assert corre(pluma.herramienta_vocabulario(None, "aprender", "KiCad, Onshape,  ,Betaflight")).startswith("Aprendido")
    corre(pluma.herramienta_vocabulario(None, "aprender", "KICAD"))
    assert pluma.vocabulario() == ["Onshape", "Betaflight", "KICAD"] and pluma.pista() == "Jarvis, Onshape, Betaflight, KICAD"
    assert corre(pluma.herramienta_vocabulario(None, "quitar", "kicad")) == "Quitado." and "No tenía" in corre(pluma.herramienta_vocabulario(None, "quitar", "x"))
    assert herramientas.atajo("Aprende la palabra Betaflight.") == ("vocabulario", {"accion": "aprender", "palabras": "Betaflight"})
    assert herramientas.atajo("aprende que me gusta el rock") is None and herramientas.atajo("Saca las analíticas")[0] == "saca_analiticas"
    print("✓ aprende y olvida palabras sin repetirlas")

    dicho = "eh nos vemos mañana a las tres no a las cuatro en el laboratorio"
    bien = ia("«Nos vemos mañana a las cuatro en el laboratorio.»")
    assert corre(pluma.pulir(dicho, bien)) == "Nos vemos mañana a las cuatro en el laboratorio." and "Onshape" in bien.pidio[0]["content"]
    assert corre(pluma.pulir("abre el diseño en on shape por favor", ia("Abre el diseño en Onshape, por favor."))).startswith("Abre el diseño en Onshape")
    pregunta = "cuál es la capital de francia y cuántos habitantes tiene"
    assert corre(pluma.pulir(pregunta, ia("La capital de Francia es París, con unos dos millones de habitantes."))) == pregunta, "corregir no es responder"
    for malo in (OSError("sin red"), "", "Listo."):
        assert corre(pluma.pulir(dicho, ia(malo))) == dicho, "si la IA falla, queda lo que dijiste"
    assert "\n" not in corre(pluma.pulir(dicho, ia("Nos vemos mañana\na las cuatro en el laboratorio.")))
    print("✓ el dictado se corrige sin inventar, y sin IA queda como lo dijiste")

    from jarvis import control_remoto

    escrito, copiado, frente = [], [], [7]
    control_remoto.escribir, escritorio.poner_portapapeles, pluma._ventana = escrito.append, copiado.append, lambda: frente[0]
    assert corre(pluma.dictar(dicho, bien)) == "" and escrito == ["Nos vemos mañana a las cuatro en el laboratorio."]

    async def lenta(*_):
        frente[0] = 8  # mientras la IA pule, cambia de programa
        return "Nos vemos mañana a las cuatro en el laboratorio."
    assert "copiado" in corre(pluma.dictar(dicho, lenta)) and len(escrito) == 1 and copiado == escrito, "no escribe en otra ventana"
    escrito.clear()
    assert "copiado" in corre(pluma.dictar(dicho, bien, 7)) and not escrito, "cambió de ventana mientras se transcribía"
    print("✓ el dictado solo cae donde estaba el cursor")

    pegado, copiado = [], []
    pluma.pegar, escritorio.poner_portapapeles = pegado.append, copiado.append
    pluma._ventana = lambda: 7
    poner = lambda texto, ventana=7: pluma.PENDIENTE.update(ventana=ventana, texto=texto, cuando=time.time())  # noqa: E731
    poner("hola profe ahi le mando la tarea\n")
    formal = ia("```\nBuenas tardes, profesor: le envío la tarea.\n```")
    assert corre(pluma.cambiar("hazlo formal", formal)) == "" and pegado == ["Buenas tardes, profesor: le envío la tarea.\n"]
    assert "hazlo formal" in formal.pidio[1]["content"] and "hola profe" in formal.pidio[1]["content"]
    assert "Win+Shift+E" in corre(pluma.cambiar("hazlo formal", formal)), "lo ya usado no se vuelve a pegar"
    for texto, orden in ((None, "hazlo más corto"), ("", "hazlo más corto"), ("", "traduce este párrafo")):
        poner(texto)
        assert "No pude copiar" in corre(pluma.cambiar(orden, formal)) and len(pegado) == 1, "no inventa un texto encima del tuyo"
    for orden in ("escribe un correo para el profe y hazlo formal", "redáctame una nota corta y tradúcelo al inglés"):
        assert not pluma.SOBRE_ALGO.search(orden), "sin nada seleccionado, redactar algo nuevo sigue funcionando"
    assert pluma.SOBRE_ALGO.search("haz un resumen de este texto") and pluma.SOBRE_ALGO.search("hazlo un poco más corto")
    poner("texto", ventana=99)
    assert "copiado" in corre(pluma.cambiar("x", ia("nuevo"))) and copiado == ["nuevo"] and len(pegado) == 1, "si cambiaste de ventana no escribe ahí"
    poner("texto")
    assert "quedó igual" in corre(pluma.cambiar("x", ia(OSError()))) and len(pegado) == 1
    poner("")
    assert corre(pluma.cambiar("escribe un saludo", ia('"Hola a todos"'))) == "" and pegado[-1] == "Hola a todos"
    poner("a" * 20000)
    assert "Es mucho texto" in corre(pluma.cambiar("x", ia("b")))
    print("✓ cambia lo seleccionado en su sitio, y nunca escribe en otra ventana")

    img = Image.new("RGB", (560, 90), "white")
    d, letra = ImageDraw.Draw(img), ImageFont.truetype("arial.ttf", 15)
    d.text((2, 8), "Resistencia de 220 ohmios", font=letra, fill="black")
    d.text((330, 9), "Cajon 2", font=letra, fill="black")
    d.text((2, 48), "Motor sin escobillas 1800 KV", font=letra, fill="black")
    texto = jarvis_recorte.leer(img)
    assert texto.splitlines()[0].startswith("Resistencia de 220 ohmios") and "2" in texto.splitlines()[0][25:] and "1800 KV" in texto.splitlines()[1], texto
    assert jarvis_recorte.leer(Image.new("RGB", (100, 40), "gray")) == ""
    print("✓ copia el texto de un recorte de pantalla, renglón por renglón")


if __name__ == "__main__":
    main()
