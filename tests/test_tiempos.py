"""Temporizadores, pomodoro y cronómetro: cuentan, se pausan, sobreviven a un reinicio y se ven en la isla.
Ejecutar: python -m tests.test_tiempos
"""
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis.extras import tiempos as t

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import jarvis_isla as dibujo  # noqa: E402

t.ARCHIVO = Path(tempfile.mkdtemp()) / "tiempos.json"


def usar(**k):
    return asyncio.run(t.temporizador(None, **k))


def main():
    assert usar(accion="iniciar", minutos=10, nombre="la pasta") == "Listo: 10 minutos para la pasta."
    assert "minutos" in usar(accion="iniciar") and "minutos" in usar(accion="iniciar", minutos=99999), "sin duración o absurda no arranca"
    assert "no entendí" in usar(accion="iniciar", minutos="diez").lower()
    pasta = t.lista()[0]
    usar(accion="sumar", minutos="5", nombre="pasta")
    assert 890 < t.queda(pasta) <= 900
    assert "en pausa" in usar(accion="pausar")
    time.sleep(0.05)
    quieto = t.queda(pasta)
    t._lista = None  # se reinició JARVIS
    pasta = t.lista()[0]
    assert t.queda(pasta) == quieto and pasta["nombre"] == "la pasta"
    usar(accion="seguir")
    assert t.vencer(time.time() + 800) == [] and t.vencer(time.time() + 900) == ["Terminó el tiempo de la pasta."] and not t.lista()
    print("✓ cuenta atrás: pausa, suma y sobrevive a un reinicio")

    usar(accion="iniciar", minutos=1)
    assert t.vencer(time.time() + 7200)[0].startswith("El tiempo terminó hace 1 hora"), "con el PC apagado, se dice que ya pasó"
    usar(accion="iniciar", tipo="pomodoro", nombre="física", rondas=2)
    ahora = time.time() + 1500
    assert t.vencer(ahora) == ["Ronda 1 de 2 lista. Descansa 5 minutos."] and t.para_isla()["fase"] == "descanso"
    assert t.vencer(ahora + 300) == ["Se acabó el descanso: ronda 2 de 2 de física."]
    assert "2 rondas" in t.vencer(ahora + 1800)[0] and not t.lista()
    print("✓ pomodoro: pasa solo de estudio a descanso y termina")

    api = FastAPI()
    api.include_router(t.rutas)
    c = TestClient(api)
    c.post("/api/tiempos", json={"tipo": "cronometro"})
    n = c.post("/api/tiempos", json={"minutos": 0.5, "nombre": "huevo"}).json()["id"]
    assert c.post("/api/tiempos", json={"minutos": -3}).status_code == 400 and c.post("/api/tiempos", json={"tipo": "x"}).status_code == 400
    assert c.post("/api/tiempos/999", json={"accion": "pausar"}).status_code == 404 and c.post(f"/api/tiempos/{n}", json={"accion": "explotar"}).status_code == 404
    assert c.get("/tiempos").status_code == 200 and len(c.get("/api/tiempos").json()["tiempos"]) == 2
    v = json.loads(json.dumps(t.para_isla()))
    assert v["nombre"] == "huevo" and v["mas"] == 1, "la isla muestra el que termina antes"
    d = {"tiempo": v, "musica": {"titulo": "Numb", "artista": "", "sonando": True}}
    assert dibujo.contenido(d, v["fin"] - 9.5) == {"tipo": "tiempo", "texto": "0:10  huevo"}
    assert dibujo.contenido({**d, "jarvis": "escuchando"}, 0)["texto"] == "Te escucho…"
    assert dibujo.reloj({**v, "fin": 5000}, 0) == "1:23:20" and dibujo.reloj({**v, "tipo": "cronometro", "inicio": 0}, 61.9) == "1:01"
    c.post(f"/api/tiempos/{n}", json={"accion": "cancelar"})
    assert "Cronómetro: lleva" in usar(accion="ver") and usar(accion="cancelar") == "Cancelado: Cronómetro." and usar(accion="ver").startswith("No hay")
    print("✓ página y la isla: el anillo muestra el que termina antes")

    usar(accion="iniciar", minutos=10, nombre="pasta")
    usar(accion="iniciar", tipo="cronometro")
    usar(accion="sumar", minutos=5)
    assert t.queda(t.lista()[0]) > 890, "sin decir cuál, es la cuenta atrás"
    assert "No encontré ese" in usar(accion="cancelar", tipo="pomodoro") and len(t.lista()) == 2
    assert usar(accion="cancelar", tipo="cronometro") == "Cancelado: Cronómetro." and [x["nombre"] for x in t.lista()] == ["pasta"]
    usar(accion="iniciar", tipo="cronometro")
    assert usar(accion="cancelar", tipo="cuenta") == "Cancelado: Temporizador «pasta»." and [x["tipo"] for x in t.lista()] == ["cronometro"]
    usar(accion="cancelar")
    usar(accion="iniciar", minutos=10, nombre="pasta")
    usar(accion="pausar")
    usar(accion="iniciar", minutos=20, nombre="horno")
    assert usar(accion="saltar") != "Siguiente fase.", "sin pomodoro no hay fase que saltar"
    assert "«pasta»" in usar(accion="seguir") and not t.lista()[0]["pausado"], "sigue el que está en pausa"
    usar(accion="iniciar", tipo="pomodoro")
    assert usar(accion="saltar") == "Siguiente fase." and t.vencer()[0].startswith("Ronda 1")
    t.lista().clear()
    usar(accion="iniciar", minutos=10, nombre="pasta")
    usar(accion="pausar")
    usar(accion="iniciar", tipo="cronometro")
    assert "«pasta»: faltan 15 minutos" in usar(accion="sumar", minutos=5), "al cronómetro no se le suma"
    t.lista().clear()
    print("✓ con varios a la vez, toca el que se pidió y dice cuál fue")

    usar(accion="iniciar", minutos=1, nombre="huevo")
    reemplazar = t.os.replace

    def ocupado(*_a):
        raise PermissionError("abierto en otro programa")
    t.os.replace = ocupado
    t.log.disabled = True
    try:
        assert t.vencer(time.time() + 61) == ["Terminó el tiempo de huevo."], "suena aunque no se pueda guardar"
        assert usar(accion="iniciar", tipo="cronometro") == "Cronómetro en marcha." and "Cancelado" in usar(accion="cancelar") and not t.lista()
    finally:
        t.os.replace, t.log.disabled = reemplazar, False
    print("✓ la alarma suena aunque el archivo esté ocupado")


if __name__ == "__main__":
    main()
