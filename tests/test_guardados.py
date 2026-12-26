"""Pruebas de las listas y los diagramas que quedan guardados.
Ejecutar: .venv\\Scripts\\python -m tests.test_guardados
"""
import asyncio
import tempfile
from pathlib import Path

from jarvis import analisis, config
from jarvis import guardados as g
from jarvis import herramientas as h
from jarvis.herramientas import Contexto


def main():
    base = Path(tempfile.mkdtemp())
    g.CARPETA, analisis.CARPETA, analisis.ACTIVO = base / "guardados", base / "tableros", base / "activo.json"
    eventos = []

    async def difundir(ev):
        eventos.append(ev)

    ctx = Contexto(router=None, memoria=None, canal="voz", difundir=difundir)
    corre = lambda c: asyncio.run(c)  # noqa: E731
    assert g.instruccion("hola") == "" and g.buscar(None) is None

    corre(g.lista_crear(ctx, "Compras", ["Leche", "Pan integral", "Huevos"]))
    assert eventos[-1]["type"] == "guardado_mostrar"
    r = corre(g.lista_crear(ctx, "compras", "leche, arroz"))
    assert "Ya existía" in r and [i["texto"] for i in g.buscar("la lista de compras")["items"]] == ["Leche", "Pan integral", "Huevos", "arroz"]
    print("✓ crea la lista, la muestra, y pedirla otra vez no la duplica")

    r = corre(g.lista_cambiar(ctx, None, marcar=["la leche", "pan"], quitar=["huevos"], agregar=["Café"]))
    items = {i["texto"]: i["hecho"] for i in g.buscar("compras")["items"]}
    assert items == {"Leche": True, "Pan integral": True, "arroz": False, "Café": False}, r
    r = corre(g.lista_cambiar(ctx, "compras", marcar=["aguacate"]))
    assert "No cambié nada" in r and "aguacate" in r, "lo que no está se dice, no se inventa"
    assert "No cambié nada" in corre(g.lista_cambiar(ctx, "maleta", agregar=["x"]))
    print("✓ marca, quita y agrega por el nombre que él diga, y reconoce lo que no encuentra")

    ident = g.buscar("compras")["id"]
    arroz = next(i["id"] for i in g.leer(ident)["items"] if i["texto"] == "arroz")
    g.editar(ident, {"accion": "marcar", "item": arroz, "hecho": True})
    assert "[x] arroz" in g.instruccion("¿qué me falta comprar?"), "lo marcado con el dedo lo sabe JARVIS"
    g.editar(ident, {"accion": "quitar_hechos"})
    assert [i["texto"] for i in g.leer(ident)["items"]] == ["Café"] and g.editar("noexiste", {}) is None
    print("✓ lo que se cambia a mano llega a las instrucciones de JARVIS")

    corre(h.HERRAMIENTAS["mostrar_visual"]["fn"](ctx, "Ciclo del agua", "<h1>Agua</h1><style>x{}</style><p>Evaporación</p><script>1</script>"))
    corre(h.HERRAMIENTAS["mostrar_visual"]["fn"](ctx, "Ciclo del agua con lluvia", "<p>Lluvia</p>", cambia="el diagrama del ciclo del agua"))
    assert len(g.todos("visual")) == 1 and g.texto_plano("<h1>A</h1><script>1</script>") == "A"
    assert "Lluvia" in g.instruccion("¿qué decía el diagrama del ciclo?") and "<p>Lluvia</p>" in corre(g.guardado_leer(ctx, "ciclo del agua"))
    v = g.buscar("ciclo")
    assert "Evaporación" in g.editar(v["id"], {"accion": "deshacer"})["html"], "se puede volver a la versión anterior"
    assert "Evaporación" in g.documento(v | {"html": "Evaporación"})
    print("✓ lo dibujado se guarda, se recuerda, se cambia sin duplicarse y se deshace")

    assert "No borré nada" in corre(g.guardado_borrar(ctx, "la lista")), "nunca borra «lo último» por adivinar"
    assert h.HERRAMIENTAS["guardado_borrar"]["peligrosa"] and "Borré" in corre(g.guardado_borrar(ctx, "compras"))
    assert not g.todos("lista") and not g.borrar("../../config")
    assert "app_celular" in h.relevantes("¿dónde descargo la app del celular?") and "lista_crear" in h.relevantes("hazme una lista de compras")
    print("✓ borrar pide el nombre y permiso; las herramientas aparecen cuando tocan")

    from fastapi.testclient import TestClient

    from jarvis import servidor

    original, servidor._es_local = servidor._es_local, lambda _r: True
    try:
        c = TestClient(servidor.app, base_url="http://127.0.0.1:8765")
        nueva = c.post("/api/guardados", json={"titulo": "Maleta"}).json()
        assert c.post(f"/api/guardados/{nueva['id']}", json={"accion": "agregar", "texto": "Cargador"}).json()["items"][0]["texto"] == "Cargador"
        assert {x["tipo"] for x in c.get("/api/guardados").json()} == {"lista", "visual"}
        dibujo = c.get(f"/api/guardados/{v['id']}/dibujo")
        assert "sandbox" in dibujo.headers["content-security-policy"] and "Evaporación" in dibujo.text
        assert c.get("/api/guardados/nada").status_code == 404 and c.get("/guardados").status_code == 200
        assert c.post(f"/api/guardados/{nueva['id']}", json={"accion": "borrar"}).json() == {"ok": True}
    finally:
        servidor._es_local = original
    print("✓ la página crea, edita y borra; el dibujo se sirve aislado")
    assert config.DATOS not in g.CARPETA.parents


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
