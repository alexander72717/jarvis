"""Pruebas del modo exposición, sin mandar ninguna tecla de verdad ni tocar las notificaciones. Ejecutar: python -m tests.test_expo"""
import asyncio
import time

from jarvis import control_remoto, enfoque
from jarvis.extras import expo as e
from jarvis.herramientas import Contexto, relevantes


def esperar(que, maximo=3):
    limite = time.time() + maximo
    while not que() and time.time() < limite:
        time.sleep(0.02)
    return que()


def main():
    teclas, despierto, estado = [], [], {}

    def empezar_enfoque(minutos):
        estado["hasta"] = time.time() + minutos * 60

    prendido = [False]
    control_remoto.accion, control_remoto.activo = teclas.append, lambda: prendido[0]
    e._despierto = despierto.append
    enfoque.empezar, enfoque.terminar = empezar_enfoque, lambda: bool(estado.clear()) or True
    enfoque._estado, enfoque.activo = lambda: dict(estado), lambda: estado.get("hasta", 0) > time.time()

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(e.rutas)
    c = TestClient(app)
    mandar = lambda accion, **mas: c.post("/api/expo", json={"accion": accion, **mas})  # noqa: E731

    assert c.get("/expo").status_code == 200 and c.get("/api/expo").json() == {"control": False, "activa": False}
    assert mandar("empezar").status_code == 409 and mandar("siguiente").status_code == 409 and not teclas and not e.SESION.activa()
    print("✓ con el control remoto apagado no sale ninguna tecla")

    prendido[0] = True
    for mala in ("win", "texto", "", None, ["siguiente"], {"t": "atajo"}):
        assert mandar(mala).status_code == 400, mala
    assert not teclas
    assert mandar("empezar", minutos="5").json()["activa"] and teclas == [{"t": "atajo", "v": "recargar"}]
    for accion in ("siguiente", "anterior", "negra"):
        assert mandar(accion, t="texto", v="format c:").status_code == 200
    assert teclas[1:] == [{"t": "tecla", "v": "derecha"}, {"t": "tecla", "v": "izquierda"}, {"t": "tecla", "v": "negra"}]
    # cada orden tiene que existir en el control remoto de verdad
    assert all(t["v"] in control_remoto.TECLAS if t["t"] == "tecla" else t["v"] in control_remoto.ATAJOS for t in e.TECLAS.values())
    assert control_remoto.ATAJOS["recargar"] == ("f5",) and mandar("latido").status_code == 200 and len(teclas) == 4
    print("✓ solo las cinco teclas de la lista, elegidas en el servidor")

    assert esperar(lambda: despierto and enfoque.activo()) and despierto[0] is True
    assert 64 * 60 < estado["hasta"] - time.time() <= 65 * 60
    mandar("terminar")
    assert esperar(lambda: not estado and despierto[-1] is False) and teclas[-1] == {"t": "tecla", "v": "esc"}
    print("✓ mientras dura el PC no se duerme ni avisa; al terminar todo vuelve")

    empezar_enfoque(30)
    suyo = dict(estado)
    mandar("empezar")
    mandar("terminar")
    assert esperar(lambda: not e.SESION.hilo.is_alive()) and estado == suyo, "su propio modo enfoque no se toca"
    estado.clear()

    normal, e.SIN_SENALES = e.SIN_SENALES, 0.3
    mandar("empezar")
    assert esperar(lambda: not e.SESION.activa()) and despierto[-1] is False and not estado, "sin latidos se vence solo"
    e.SIN_SENALES = normal
    assert mandar("latido", minutos=5).json()["activa"] and esperar(lambda: bool(estado)), "si el celular vuelve, sigue"
    prendido[0] = False
    assert mandar("terminar").status_code == 409 and esperar(lambda: not estado), "apagar el control a mitad también suelta el PC"
    prendido[0] = True

    def roto(_m):
        raise OSError("registro bloqueado")
    enfoque.empezar = roto
    assert mandar("empezar").status_code == 200 and mandar("siguiente").status_code == 200
    time.sleep(0.1)
    assert e.SESION.activa(), "sin poder silenciar, el PC sigue despierto"
    mandar("terminar")
    print("✓ se vence sin señales, se retoma y respeta el enfoque que ya tenía")

    eventos = []

    async def difundir(ev):
        eventos.append(ev)
    ctx = Contexto(router=None, memoria=None, difundir=difundir)
    assert "15 minutos" in asyncio.run(e.modo_exposicion(ctx, "15")) and eventos[0]["ruta"] == "/expo?minutos=15"
    prendido[0] = False
    assert "control remoto" in asyncio.run(e.modo_exposicion(ctx, "muchos")) and [e._minutos(x) for x in (None, 0, 999, "3.7", float("inf"))] == [10, 1, 180, 3, 10]
    assert "modo_exposicion" in relevantes("mañana tengo que exponer")
    print("✓ la herramienta abre la página y dice qué falta")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
