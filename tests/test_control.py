"""El control remoto desde el celular: la imagen no se congela y el PC no queda con el ratón hundido. No toca el ratón de verdad.
Ejecutar: python -m tests.test_control
"""
import asyncio
import json
import time

from fastapi.testclient import TestClient

from jarvis import control_remoto as c
from jarvis import servidor as s
from jarvis.agente import EN_EL_PC


class Pantalla:
    def __init__(self):
        self.vistos = []

    async def send_text(self, datos):
        self.vistos.append(json.loads(datos)["type"])


async def solo_celular():
    """Lo pedido desde el celular no abre nada en el PC, salvo que se diga."""
    pc, cel = Pantalla(), Pantalla()
    s.clientes.update((pc, cel))
    s.PANTALLAS.update({pc: "pc", cel: "celular"})
    try:
        await s.difundir({"type": "guardado_mostrar"}, "celular")
        assert (pc.vistos, cel.vistos) == ([], ["guardado_mostrar"])
        await s.difundir({"type": "guardado_mostrar"})
        assert pc.vistos == ["guardado_mostrar"]
    finally:
        for w in (pc, cel):
            s.clientes.discard(w)
            s.PANTALLAS.pop(w, None)
    assert EN_EL_PC.search("muéstrame la lista en el PC") and not EN_EL_PC.search("muéstrame la lista de compras")
    s.silencio.disponible = False
    assert TestClient(s.app).post("/api/silencio", json={"activar": True}).status_code in (401, 403), "sin pase no entra"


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
            w.close()  # se espera aquí dentro: al salir del «with», el cliente de prueba cancela al servidor
            for _ in range(250):
                if gestos[-1] == "subir":
                    break
                time.sleep(0.02)
        assert gestos == ["bajar", "subir"], gestos
    finally:
        c.capturar, c.accion, c.cursor, c.activo, s._ws_permitido = originales
    asyncio.run(solo_celular())
    print("✓ sigue en vivo tras quedarse quieta la pantalla, aguanta fallos y suelta el ratón si se corta")


if __name__ == "__main__":
    main()
