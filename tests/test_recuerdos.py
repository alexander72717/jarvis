"""Pruebas de buscar en las conversaciones, con una memoria temporal. Ejecutar: python -m tests.test_recuerdos"""
import asyncio
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from jarvis import memoria

memoria.RUTA = Path(tempfile.mkdtemp()) / "m.db"  # antes de crear nada: jamás la memoria real

from jarvis.extras import recuerdos as r  # noqa: E402
from jarvis.herramientas import HERRAMIENTAS, Contexto, relevantes  # noqa: E402


def main():
    m = memoria.Memoria()
    ahora = datetime.now()
    lunes = (ahora - timedelta(days=ahora.weekday())).replace(hour=12, minute=0)
    pasada = lunes - timedelta(days=4)

    def decir(rol, texto, cuando, sesion="web", **mas):
        m.guardar_mensaje(sesion, {"role": rol, "content": texto, **mas})
        m._q("UPDATE mensajes SET ts=? WHERE id=(SELECT MAX(id) FROM mensajes)", (cuando.timestamp(),), commit=True)

    esquema = m._q("SELECT sql FROM sqlite_master WHERE name='mensajes'").fetchone()[0]
    decir("user", "¿Qué motor le pongo al robót de sumo?", pasada)
    decir("assistant", "Para el robot te sirve un motor de 12 V con reductora. " + "relleno " * 100, pasada + timedelta(seconds=5))
    decir("tool", "robot secreto de una herramienta", pasada + timedelta(seconds=6), tool_call_id="x")
    decir("user", "Hazme el resumen diario del robot", pasada, sesion="tareas:1:2")
    decir("user", "El robot ya camina", lunes - timedelta(days=40), sesion="tg:5")
    decir("user", "Mi color favorito es el verde limón", pasada + timedelta(hours=1))
    decir("user", "Compré los imanes", datetime(ahora.year - 2, 3, 5, 12))
    decir("user", "¿De qué hablamos del robot la otra semana?", ahora)

    ctx = Contexto(router=None, memoria=m)
    pregunta = lambda *a: asyncio.run(r.buscar_conversaciones(ctx, *a))  # noqa: E731
    texto = pregunta("robot", "la otra semana")
    assert texto.count("\n") == 1 and "robót de sumo" in texto and "JARVIS: Para el robot" in texto and "secreto" not in texto and "resumen diario" not in texto, texto
    assert "…" in texto and len(texto) < 900
    assert "ya camina" in pregunta("robots") and "ya camina" in pregunta("", (lunes - timedelta(days=40)).strftime("%Y-%m-%d"))
    assert "¿De qué hablamos" not in pregunta("robot"), "la pregunta de ahora no es un recuerdo"
    assert "imanes" in pregunta("", f"5 de marzo de {ahora.year - 2}") and "imanes" in pregunta("", f"del 1 al 10 de marzo de {ahora.year - 2}")
    assert "imanes" not in pregunta("", "5 de marzo")
    print("✓ encuentra por tema y fecha, sin tildes ni mensajes de herramientas")

    assert "No encontré nada sobre «submarino»" in pregunta("submarino") and "No entendí la fecha" in pregunta("robot", "nunca jamás")
    assert "Dime de qué" in pregunta("", "") and "Dime de qué" in pregunta(None, None) and "No encontré" in pregunta('robot" OR * NEAR(', "hoy")
    print("✓ responde claro si no hay nada o no se entiende")

    assert "verde" in pregunta("color favorito")
    hecho = m.recordar("Su color favorito es el verde limón")
    m.olvidar(hecho)
    assert "No encontré" in pregunta("color favorito") and "limón" not in pregunta("", "la semana pasada")
    print("✓ no resucita lo que pidió olvidar")

    # borrar libera el id y el siguiente mensaje lo reutiliza: el índice no puede quedarse con el texto viejo
    ultimo = m._q("SELECT MAX(id) FROM mensajes").fetchone()[0]
    m.borrar_sesion("tg:5")
    m._q("DELETE FROM mensajes WHERE id=?", (ultimo,), commit=True)
    decir("user", "Hoy probé el submarino", pasada)
    assert m._q("SELECT MAX(id) FROM mensajes").fetchone()[0] == ultimo
    assert "ya camina" not in pregunta("robot") and "submarino" in pregunta("submarino")
    guardado = " ".join(f[0] for f in m._q("SELECT contenido FROM recuerdos_fts").fetchall())
    assert "camina" not in guardado and "¿De qué hablamos" not in guardado
    assert m._q("SELECT sql FROM sqlite_master WHERE name='mensajes'").fetchone()[0] == esquema and not m._q("SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchall()
    print("✓ lo borrado sale del índice y la tabla de mensajes no cambia")

    # escribir y buscar a la vez, como pasa de verdad
    errores = []

    def escribir():
        try:
            for i in range(60):
                m.guardar_mensaje("web", {"role": "user", "content": f"mensaje concurrente {i}"})
        except Exception as e:  # noqa: BLE001
            errores.append(e)
    hilos = [threading.Thread(target=escribir) for _ in range(3)]
    [h.start() for h in hilos]
    for _ in range(20):
        r.buscar(m, "concurrente", ahora=time.time() + 999)
    [h.join() for h in hilos]
    r.poner_al_dia(m)
    assert not errores and len(m._q("SELECT rowid FROM recuerdos_fts WHERE recuerdos_fts MATCH 'concurrente'").fetchall()) == 180
    with m.lock, m.db as db:
        db.executemany("INSERT INTO mensajes(sesion, rol, contenido, ts) VALUES('web','user',?,?)", ((f"charla vieja número {i} sobre planos", i) for i in range(20000)))
    t = time.time()
    r.buscar(m, "planos")
    primera, t = time.time() - t, time.time()
    assert len(r.buscar(m, "planos")) == r.MAXIMO and len(r.buscar(m, "", 0, 20000)) <= 2 * r.MAXIMO
    assert primera < 5 and time.time() - t < 2, (primera, time.time() - t)
    print(f"✓ aguanta escritura a la vez y 20.000 mensajes (la primera vez {primera:.1f} s, después {(time.time() - t) / 2:.2f} s)")

    class J:
        memoria = m

    async def un_rato():
        t = asyncio.create_task(r.tarea(J()))
        await asyncio.sleep(0.3)
        t.cancel()
    m.borrar_sesion("web")
    asyncio.run(un_rato())
    assert not m._q("SELECT rowid FROM recuerdos_fts").fetchall()
    assert HERRAMIENTAS["buscar_conversaciones"]["ajeno"] and "buscar_conversaciones" in relevantes("¿de qué hablamos del robot?")
    print("✓ el vigilante limpia solo lo borrado")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
