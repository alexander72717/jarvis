"""Pruebas de la isla: qué muestra y en qué orden, sin abrir ventanas ni tocar la música.
Ejecutar: python -m tests.test_isla
"""
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from jarvis import calendario, isla

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_isla as dibujo  # noqa: E402


class MemoriaFalsa:
    def __init__(self, recordatorios):
        self._r = recordatorios

    def recordatorios(self):
        return self._r


def arrastrar():
    """Fuera de la pantalla y con un ratón de mentira: no toca nada del usuario."""
    import tkinter as tk

    class Quieta(dibujo.Isla):
        consultar = latir = vigilar_raton = lambda self: None

    class Usuario32:
        boton = True

        def __getattr__(self, nombre):
            return (lambda _b: 0x8000 if self.boton else 0) if nombre == "GetAsyncKeyState" else getattr(real, nombre)
    real, falso, raton, cayo = dibujo.user32, Usuario32(), [-2980, 310], []
    raiz = tk.Tk()
    raiz.withdraw()
    s = Quieta(raiz, "http://x", None, None, cayo.append)
    s.vista, s.oculta = dibujo.contenido({}, 0), False
    s.v.geometry("56x36+-3000+300")
    s.v.deiconify()
    raiz.update()
    s.v.winfo_pointerxy = lambda: tuple(raton)
    dibujo.user32 = falso

    def pasa(segundos):
        fin = time.time() + segundos
        while time.time() < fin:
            s._vigilar_raton()
            raiz.update()
            time.sleep(0.02)
        return bool(real.GetWindowLongW(s.hwnd(), dibujo.GWL_EXSTYLE) & dibujo.WS_EX_TRANSPARENT), s.expandida
    try:
        assert pasa(0.2) == (True, False), "arrastrando de paso, no estorba"
        assert pasa(0.6) == (False, False), "quieto encima: recibe, sin crecer"
        raton[0] += 9
        assert pasa(0.1) == (False, False), "y no se aparta por moverse encima"
        x, y, lista = s.c.winfo_rootx() + 20, s.c.winfo_rooty() + 10, raiz.tk.call("list", "C:/con espacio ñ.txt", "C:/otro {raro}.pdf")
        raiz.tk.call("tkdnd::olednd::HandleDragEnter", s.c._w, ("CF_HDROP",), ("copy", "move"), (), x, y, ("CF_HDROP",), lista)
        assert s.soltando
        raiz.tk.call("tkdnd::olednd::HandleDrop", s.c._w, (), x, y, "CF_HDROP", lista)
        pasa(0.1)
        assert [r.replace("\\", "/") for r in cayo[0]] == ["C:/con espacio ñ.txt", "C:/otro {raro}.pdf"] and not s.soltando, cayo
        falso.boton = False
        assert pasa(0.6) == (False, True), "sin arrastrar, crece como siempre"
        raton[0] = -100
        assert pasa(0.1) == (False, False)
        falso.boton, raton[0] = True, -2980
        assert pasa(0.1) == (True, False), "la próxima vez vuelve a apartarse"
    finally:
        dibujo.user32 = real
        raiz.destroy()


def main():
    calendario.ARCHIVO = Path(tempfile.mkdtemp()) / "calendario.json"
    hoy = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    ahora = hoy.timestamp()
    calendario.agregar("Dentista", hoy.date().isoformat(), "11:30", hoy=hoy.date())
    calendario.agregar("Comprar filamento", hoy.date().isoformat(), hoy=hoy.date())
    a = isla.agenda(MemoriaFalsa([{"texto": "Tomar agua", "vence": ahora + 600}]), ahora)
    assert a["proxima"]["texto"] == "Tomar agua" and a["pendientes"] == 2, a
    a = isla.agenda(MemoriaFalsa([]), ahora)
    assert a["proxima"]["texto"] == "Dentista" and a["proxima"]["tipo"] == "tarea"
    assert isla.agenda(MemoriaFalsa([{"texto": "Lejos", "vence": ahora + 5 * 3600}]), ahora + 4 * 3600)["proxima"]["texto"] == "Lejos"
    print("✓ lo próximo: recordatorios y tareas con hora de las próximas 3 horas, y cuántas quedan hoy")

    isla.AVISOS.clear()
    isla.avisar("Claude terminó   la tarea")
    assert isla.aviso_reciente() == "Claude terminó la tarea" and isla.aviso_reciente(time.time() + 60) is None
    print("✓ un aviso se ve unos segundos")

    assert dibujo.contenido({}, ahora)["tipo"] == "reposo", "sin nada relevante queda en reposo, siempre a mano"
    musica = {"titulo": "Numb", "artista": "Linkin Park", "sonando": True}
    assert dibujo.contenido({"musica": musica}, ahora)["texto"] == "Numb · Linkin Park"
    assert dibujo.contenido({"musica": musica, "jarvis": True}, ahora)["tipo"] == "jarvis", "mientras JARVIS habla o escucha, va primero"
    assert dibujo.contenido({"musica": musica, "jarvis": True, "aviso": "x"}, ahora)["tipo"] == "aviso"
    cerca = {"agenda": {"proxima": {"texto": "Dentista", "cuando": ahora + 25 * 60}}}
    assert dibujo.contenido(cerca, ahora)["texto"].endswith("Dentista · en 25 min")
    assert dibujo.contenido({"agenda": {"proxima": {"texto": "x", "cuando": ahora + 2 * 3600}}}, ahora)["tipo"] == "reposo", "lo lejano solo al crecer"
    assert dibujo.faltan(ahora + 3900, ahora) == "en 1 h 05" and dibujo.faltan(ahora - 5, ahora) == "ahora"
    print("✓ prioridad: aviso, JARVIS escuchando, música y lo que viene en menos de una hora")

    from PIL import Image

    gris = Image.new("RGB", (40, 40), (120, 120, 120))
    rojo = Image.new("RGB", (40, 40), (200, 30, 30))
    assert dibujo.tinte_de(gris) is None, "una portada gris no tiñe nada"
    r, g, b = (int(dibujo.tinte_de(rojo)[i:i + 2], 16) for i in (1, 3, 5))
    assert r > g + 40 and r > b + 40 and min(r, g, b) > 90, "toma el color de la portada, pero suave"
    assert dibujo.mezcla("#000000", "#ffffff", 0.5) == "#808080"
    print("✓ la isla se tiñe apenas con el color de cada portada")
    arrastrar()
    print("✓ se le pueden soltar archivos sin que estorbe al pasar")
    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
