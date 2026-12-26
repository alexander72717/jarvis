"""Guardar y borrar recuerdos de verdad, y un historial que las IAs no rechacen. Con una base de datos aparte y sin red.
Ejecutar: python -m tests.test_memoria
"""
import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from jarvis import agente as ag
from jarvis import herramientas as h
from jarvis import impresion3d, memoria, registro


def llamada(ident, nombre="clima", args="{}"):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": ident, "type": "function", "function": {"name": nombre, "arguments": args}}]}


class RouterFalso:
    """La primera vez dice «listo» sin hacer nada; cuando se le insiste, llama a la herramienta."""
    def __init__(self, nombre, args):
        self.nombre, self.args, self.vueltas = nombre, args, 0

    def __getattr__(self, _):
        return lambda *a, **k: False

    async def stream(self, mensajes, tools, nivel, vision=False):
        self.vueltas += 1
        base = {"type": "fin", "proveedor": "x", "modelo": "x", "segundos": 0, "tokens": 0, "llamadas": [], "texto": "Listo, hecho."}
        if self.vueltas == 2:
            assert "no llamaste" in mensajes[-1]["content"]
            base |= {"texto": "", "llamadas": [{"id": "1", "name": self.nombre, "args": json.dumps(self.args)}]}
        yield base


async def nada(*_):
    return True


def main():
    memoria.RUTA = Path(tempfile.mkdtemp()) / "prueba.db"
    registro.ARCHIVO = memoria.RUTA.with_name("acciones.jsonl")
    m = memoria.Memoria()
    ctx = SimpleNamespace(memoria=m, canal="web", sesion="web")

    m.recordar("El color favorito de Ana es el verde.")
    m.recordar("A Ana le encanta el color verde, es su favorito.")
    m.recordar("Ana vive en Quito.")
    r = asyncio.run(h.olvidar(ctx, tema="mi color favorito"))
    assert r.startswith("Olvidado (2)") and [x["texto"] for x in m.hechos()] == ["Ana vive en Quito."], r
    assert m.recordar("Ana tiene como color favorito el verde.", "aprendido") is None, "no lo vuelve a aprender solo"
    assert "No borré nada" in asyncio.run(h.olvidar(ctx, tema="mi equipo de fútbol")) and len(m.hechos()) == 1
    assert "Guardado" in asyncio.run(h.recordar(ctx, "El color favorito de Ana es el azul.")), "si él lo pide, sí se guarda"
    print("✓ olvidar borra todas las copias, no lo reaprende y dice la verdad si no encontró nada")

    r = asyncio.run(h.recordar(ctx, "El color favorito de Ana es el rojo."))
    viejo = next(x for x in m.hechos() if "azul" in x["texto"])
    assert f"#{viejo['id']}" in r, "avisa de lo que contradice"
    assert "Olvidado (1)" in asyncio.run(h.olvidar(ctx, ids=str(viejo["id"])))
    assert m.recordar("Ana vive en la ciudad de Quito.", "aprendido") is None, "lo ya sabido no se repite"
    print("✓ un dato nuevo avisa del viejo y lo aprendido no se duplica")

    s = "historial"
    for x in ({"role": "user", "content": "a"}, llamada("1"), {"role": "tool", "tool_call_id": "1", "content": "ok"},
              {"role": "tool", "tool_call_id": "huerfana", "content": "?"}, llamada("2"), {"role": "user", "content": "b"}):
        m.guardar_mensaje(s, x)
    hist = m.historial(s)
    assert [x["role"] for x in hist] == ["user", "assistant", "tool", "user"], hist
    print("✓ al historial no van llamadas sin respuesta ni respuestas sin llamada")

    async def sistema(*a, **k):
        return "Eres JARVIS."

    for texto, nombre, args in (("guarda que mi perro se llama Rex", "recordar", {"dato": "El perro de Ana se llama Rex."}),
                                ("bórralo, lo de mi perro", "olvidar", {"tema": "perro Rex"})):
        router = RouterFalso(nombre, args)
        a = ag.Agente(router, m)
        a.sistema = sistema
        asyncio.run(a.responder("web", texto, nada, nada))
        assert router.vueltas >= 3 and any("Rex" in x["texto"] for x in m.hechos()) == (nombre == "recordar")
    print("✓ si la IA dice «listo» sin haber guardado o borrado, se le exige hacerlo")

    enviados = []
    impresion3d._imprimir = lambda a: enviados.append(a) or "Enviado"
    impresion3d.ESTADO["plan"] = {"platos": [{"impresora": None}]}
    assert impresion3d._cola() == [] and not enviados
    impresion3d.ESTADO["plan"]["confirmado"] = True
    assert impresion3d._cola() and len(enviados) == 1
    print("✓ la cola 3D nunca manda un plan que solo se miró\n\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
