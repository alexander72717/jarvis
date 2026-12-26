"""El control remoto desde el celular: la imagen no se congela y el PC no queda con el ratón hundido. No toca el ratón de verdad.
Ejecutar: python -m tests.test_control
"""
import time

from fastapi.testclient import TestClient

from jarvis import control_remoto as c
from jarvis import servidor as s


def main():
    pantalla, gestos = {"n": 0, "falla": False}, []

    def capturar(calidad=55, nitidez="normal"):
        if pantalla["falla"]:
            pantalla["falla"] = False
            raise OSError("screen grab failed")
        return b"cuadro%d" % pantalla["n"], str(pantalla["n"])

    def accion(m):
        if m["t"] == "malo":
            raise ValueError("gesto raro")
        gestos.append(m["t"])
        pantalla["n"] += 1

    originales = c.capturar, c.accion, c.cursor, c.activo, s._ws_permitido
    c.capturar, c.accion, c.cursor, c.activo, s._ws_permitido = capturar, accion, lambda: (0.5, 0.5), lambda: True, lambda _ws: True
    try:
        cliente = TestClient(s.app)
        with cliente.websocket_connect("/ws/control") as w:
            def cuadro():
                assert w.receive_json()["t"] == "cursor"
                return w.receive_bytes()

            w.send_json({"t": "cuadro"})
            assert cuadro() == b"cuadro0"
            w.send_json({"t": "cuadro"})
            time.sleep(2.5)  # la pantalla del PC quieta: antes aquí se congelaba para siempre
            pantalla["falla"] = True  # y Windows no deja capturar una vez
            w.send_json({"t": "malo"})
            w.send_json({"t": "bajar"})
            assert cuadro() == b"cuadro1"
        for _ in range(50):
            if gestos[-1] == "subir":
                break
            time.sleep(0.02)
        assert gestos == ["bajar", "subir"], gestos
    finally:
        c.capturar, c.accion, c.cursor, c.activo, s._ws_permitido = originales
    print("✓ sigue en vivo tras quedarse quieta la pantalla, aguanta fallos y suelta el ratón si se corta")


if __name__ == "__main__":
    main()
