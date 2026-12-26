"""¿Hay audífonos puestos? JARVIS solo habla en el PC si lo que diga va a sonar en unos audífonos, no en los parlantes.

Windows sabe qué es cada salida de audio («form factor»): se mira la que está en uso, porque por ahí sonará la voz. Con los
audífonos conectados pero el sonido puesto en los parlantes, la respuesta es no.
"""
import sys
import threading

FACTOR = "{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},0"  # PKEY_AudioEndpoint_FormFactor
AUDIFONOS = {3, 5}  # Headphones y Headset (los parlantes son 1 y los televisores por HDMI, 9)


_hilo = threading.local()


def _salida_en_uso() -> str | None:
    """El identificador de la salida predeterminada, p. ej. «{94b19ef1-…}». None si no hay ninguna."""
    import comtypes
    from pycaw.pycaw import AudioUtilities

    if not getattr(_hilo, "listo", False):  # se consulta varias veces por segundo al hablar: una vez por hilo basta
        comtypes.CoInitialize()
        _hilo.listo = True
    try:
        return AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 1).GetId().rsplit(".", 1)[-1]
    except comtypes.COMError:
        return None


def _factor(salida: str) -> int | None:
    import winreg

    ruta = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{salida}\Properties"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ruta) as k:
            return winreg.QueryValueEx(k, FACTOR)[0]
    except OSError:
        return None


def puestos() -> bool:
    if sys.platform != "win32":
        return True
    salida = _salida_en_uso()
    return bool(salida) and _factor(salida) in AUDIFONOS
