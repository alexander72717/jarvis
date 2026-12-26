"""Pruebas del diario de uso del PC. Ejecutar: python -m tests.test_diario"""
import asyncio
import sqlite3
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from jarvis import config, enfoque
from jarvis.extras import diario as d
from jarvis.herramientas import HERRAMIENTAS, Contexto, relevantes

HOY = datetime(2026, 11, 18, 21, 0)  # miércoles


def usar(programa, desde: datetime, minutos, ruta="", quieto=0, completa=False):
    """Simula las miradas de cada 10 s. Devuelve cuántas contaron."""
    t = desde.timestamp()
    return sum(d.anotar({"programa": programa, "ruta": ruta, "quieto": quieto, "completa": completa}, t + 10 * i) for i in range(int(minutos * 6) + 1))


def main():
    d.RUTA = Path(tempfile.mkdtemp()) / "diario.db"
    corre = asyncio.run
    ctx = Contexto(router=None, memoria=None)
    assert "nada anotado" in d.contar(d.rango_de("hoy", HOY.date()), ahora=HOY)

    usar("kicad.exe", HOY.replace(hour=9, minute=50), 30)
    usar("Juego Raro.exe", HOY.replace(hour=15), 60, ruta=r"D:\SteamLibrary\steamapps\common\Raro\raro.exe")
    usar("bambu-studio.exe", HOY - timedelta(days=7, hours=2), 45)
    with sqlite3.connect(d.RUTA) as db:
        assert db.execute("SELECT COUNT(*) FROM tramos").fetchone()[0] == 3, "un tramo por rato, no una fila por mirada"
        columnas = {c[1] for t in ("tramos", "programas") for c in db.execute(f"PRAGMA table_info({t})")}
        assert columnas == {"id", "clave", "inicio", "fin", "nombre", "categoria", "manual"}, "ni títulos ni rutas"
        assert "SteamLibrary" not in "".join(db.iterdump())
    db.close()
    r = d.resumen(d._ts(HOY.date()), HOY.timestamp())
    assert round(r["categorias"]["proyectos"]) == 1800 and round(r["categorias"]["juegos"]) == 3600, r
    horas = {h["hora"]: round(sum(h["categorias"].values())) for h in d.por_horas(HOY.date())}
    assert horas == {9: 600, 10: 1200, 15: 3600}, horas
    print("✓ anota tramos sin títulos ni rutas, categoriza y reparte por horas")

    assert usar("chrome.exe", HOY, 1, quieto=200) == 0 and usar("chrome.exe", HOY, 1, quieto=200, completa=True) == 7
    assert usar("chrome.exe", HOY, 1, quieto=4 * 3600, completa=True) == 0 and usar("LockApp.exe", HOY, 1) == 0 and usar("", HOY, 1) == 0
    d.pausar(True)
    assert usar("chrome.exe", HOY, 1) == 0 and d.estado(HOY)["pausado"]
    d.pausar(False)
    antes = d.resumen(0, 9e9)["total"]
    usar("chrome.exe", HOY + timedelta(hours=8), 0)  # al volver de dormir no se cuenta la noche
    assert d.resumen(0, 9e9)["total"] == antes
    print("✓ no cuenta si nadie toca nada, en pausa, bloqueado ni dormido; a pantalla completa sí")

    assert "30 min de KiCad" in d.contar(d.rango_de("hoy", HOY.date()), "kicad", HOY)
    assert "1 h de juegos" in d.contar(d.rango_de("esta semana", HOY.date()), "juegos", HOY)
    assert "No he visto" in d.contar(d.rango_de("hoy", HOY.date()), "photoshop", HOY)
    assert "a esta altura llevabas 45 min" in d.contar(d.rango_de("semana", HOY.date()), ahora=HOY)
    assert d.dura(20) == "menos de 1 min" and d.dura(3600) == "1 h" and d.dura(3599) == "1 h"
    print("✓ responde por día, semana, programa y categoría, y compara con la semana pasada")

    casos = {"hoy": ("2026-11-18", "2026-11-19"), "ayer": ("2026-11-17", "2026-11-18"), "esta semana": ("2026-11-16", "2026-11-19"),
             "la otra semana": ("2026-11-09", "2026-11-16"), "noviembre": ("2026-11-01", "2026-12-01"), "diciembre": ("2025-12-01", "2026-01-01"),
             "el mes pasado": ("2026-10-01", "2026-11-01"), "2026-11-03": ("2026-11-03", "2026-11-04"), "el lunes": ("2026-11-16", "2026-11-17"),
             "hace dos semanas": ("2026-11-02", "2026-11-09"), "últimos 3 días": ("2026-11-16", "2026-11-19"), "5 de noviembre": ("2026-11-05", "2026-11-06"),
             "el fin de semana": ("2026-11-14", "2026-11-16"), "este mes": ("2026-11-01", "2026-11-19"), "": ("2026-11-18", "2026-11-19"),
             "2026-12": ("2026-12-01", "2027-01-01"), "antier": ("2026-11-16", "2026-11-17"),
             "del 1 al 15 de noviembre": ("2026-11-01", "2026-11-16"), "2026-11-01 a 2026-11-15": ("2026-11-01", "2026-11-16"),
             "2026-11-01/2026-11-15": ("2026-11-01", "2026-11-16"), "entre el 3 y el 10 de noviembre": ("2026-11-03", "2026-11-11"),
             "del 3 de octubre al 10 de noviembre de 2025": ("2025-10-03", "2025-11-11"), "del 15 de octubre al 20": ("2026-10-15", "2026-10-21"),
             "del 28 de diciembre al 3 de enero": ("2025-12-28", "2026-01-04"), "del 1 al 30 de noviembre": ("2026-11-01", "2026-12-01"),
             "desde el 10 de noviembre": ("2026-11-10", "2026-11-19"), "desde octubre": ("2026-10-01", "2026-11-19"),
             "del 3 de noviembre hasta ayer": ("2026-11-03", "2026-11-18"), "de septiembre a octubre": ("2026-09-01", "2026-11-01"),
             "la semana del 3 al 9 de noviembre": ("2026-11-03", "2026-11-10"), "los días 3 y 4 de noviembre": ("2026-11-03", "2026-11-05"),
             "3 de noviembre de 2025": ("2025-11-03", "2025-11-04"), "3 de noviembre del 2025": ("2025-11-03", "2025-11-04"),
             "el 3 de noviembre a las 5 de la tarde": ("2026-11-03", "2026-11-04")}
    for texto, (a, b) in casos.items():
        assert tuple(map(str, d.rango_de(texto, date(2026, 11, 18))[:2])) == (a, b), (texto, d.rango_de(texto, date(2026, 11, 18)))
    assert d.rango_de("2026-13-45") is None and d.rango_de("31 de febrero") is None and d.rango_de("cuando sea") is None and d.rango_de(None)
    for malo in ("del 15 al 1 de noviembre", "desde siempre", "hasta el 15 de noviembre", "del 30 de febrero al 3 de marzo", "desde", "hasta", "desde 2027-01-01"):
        assert d.rango_de(malo, HOY.date()) is None, malo  # mejor preguntar que quedarse con un solo día sin avisar
    assert d.rango_de("3 de noviembre de 2025", HOY.date())[2] == "el 3 de noviembre de 2025" and d.rango_de("3 de noviembre", HOY.date())[2] == "el 3 de noviembre"
    print("✓ entiende fechas dichas en simple")

    assert "Estudio y proyectos" in d.cambiar_categoria("juego raro", "proyectos") and d.resumen(0, 9e9)["categorias"].get("juegos") is None
    d.cambiar_categoria("Blender", "juegos")  # todavía no visto, y contra la regla: lo que dice él manda
    usar("blender.exe", HOY - timedelta(hours=1), 5)
    assert round(d.resumen(0, 9e9)["categorias"]["juegos"]) == 300
    assert "No cambié nada" in d.cambiar_categoria("blender", "cocina") and "No cambié nada" in d.cambiar_categoria("", "juegos")
    assert "No cambié nada" in corre(d.tiempo_ajustar(ctx)) and "No puse" in corre(d.tiempo_ajustar(ctx, categoria="juegos", maximo_horas="mucho"))
    assert corre(d.tiempo_ajustar(ctx, programa="Blender", categoria="proyectos", maximo_horas=0)).count(".") == 1
    d.cambiar_categoria("Blender", "juegos")
    assert d._categoria("chatgpt") is None and d._categoria("Navegador") == "navegar" and d._categoria(None) is None
    print("✓ cambia la categoría de un programa, aunque no lo haya visto")

    corre(d.tiempo_ajustar(ctx, categoria="juegos", maximo_horas="0,05"))
    assert "Meta puesta" in d.poner_meta("proyectos", "min", 9)
    aviso = d.aviso_de_meta(HOY)
    assert "5 min de juegos" in aviso and d.aviso_de_meta(HOY) is None, "uno solo al día"
    d.poner_meta("juegos", "max", 0)
    manana = HOY + timedelta(days=1)
    assert d.aviso_de_meta(manana.replace(hour=10)) is None and "Te faltan 9 h" in d.aviso_de_meta(manana)
    assert [m["categoria"] for m in d.metas(HOY)] == ["proyectos"]
    print("✓ las metas avisan una sola vez al día")

    avisos, vistos = [], []

    class J:
        async def avisar(self, texto):
            avisos.append(texto)

    async def un_rato():
        t = asyncio.create_task(d.tarea(J()))
        await asyncio.sleep(0.3)
        t.cancel()

    originales = d.mirar, d.CADA, d.aviso_de_meta, enfoque.activo, config.ES_WINDOWS
    d.mirar, d.CADA = lambda: vistos.append(1) or {"programa": "code.exe", "ruta": "", "quieto": 0, "completa": False}, 0.02
    d.aviso_de_meta, config.ES_WINDOWS = lambda _a: "ojo", True
    try:
        enfoque.activo = lambda: True
        corre(un_rato())
        assert vistos and not avisos, "en modo enfoque no interrumpe"
        enfoque.activo = lambda: False
        corre(un_rato())
        assert avisos and avisos[0] == "ojo"
    finally:
        d.mirar, d.CADA, d.aviso_de_meta, enfoque.activo, config.ES_WINDOWS = originales
    print("✓ el vigilante anota y avisa, menos en modo enfoque")

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(d.rutas)
    c = TestClient(app)
    assert "/static/pagina.css" in c.get("/tiempo").text and {"hoy", "horas", "semana", "metas"} <= c.get("/api/tiempo").json().keys()
    assert c.post("/api/tiempo", json={"accion": "pausar"}).json()["pausado"] is True
    assert c.post("/api/tiempo", json={"accion": "x"}).status_code == 400 and c.post("/api/tiempo", json=[1]).status_code == 422
    assert "Quité" in c.post("/api/tiempo", json={"accion": "meta", "categoria": "proyectos", "tipo": "min", "horas": "0"}).json()["texto"]
    assert HERRAMIENTAS["tiempo_borrar"]["peligrosa"] and HERRAMIENTAS["tiempo_ajustar"]["delicada"] and "Borré" in corre(d.tiempo_borrar(ctx))
    assert c.get("/api/tiempo").json()["pausado"], "borrar no reanuda lo que él pausó"
    assert c.post("/api/tiempo", json={"accion": "reanudar"}).json()["hoy"]["total"] == 0
    usar("viejo.exe", datetime.now() - timedelta(days=91), 5)
    usar("nuevo.exe", datetime.now() - timedelta(minutes=5), 1)
    quedan = d.resumen(0, 9e9)["programas"]
    assert [p["nombre"] for p in quedan] == ["Nuevo"], quedan  # lo de más de 90 días se borra
    assert "tiempo_pc" in relevantes("¿en qué se me fue el día?") and "tiempo_ajustar" in relevantes("Blender es de proyectos")
    assert "tiempo_pc" not in relevantes("pon música")
    print("✓ la página, borrar y la limpieza de lo viejo")

    if config.ES_WINDOWS:
        v = d.mirar()
        assert set(v) == {"programa", "ruta", "quieto", "completa"} and v["quieto"] >= 0
        print("✓ mira de verdad la ventana del frente (solo lee)")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
