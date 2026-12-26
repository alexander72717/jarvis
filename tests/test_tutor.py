"""Pruebas del modo tutor: instrucciones mientras está activo, aciertos y huecos, caducidad y tarjetas de los huecos.
Ejecutar: python -m tests.test_tutor
"""
import asyncio
import json
import tempfile
import time
from pathlib import Path

from jarvis import config, extras
from jarvis import herramientas as h
from jarvis.extras import apuntes, tarjetas
from jarvis.extras import tutor as t

BASE = Path(tempfile.mkdtemp())
t.ARCHIVO, tarjetas.RUTA, apuntes.RUTA = BASE / "tutor.json", BASE / "tarjetas.db", BASE / "apuntes.db"
CTX = h.Contexto(router=None, memoria=None)
corre = asyncio.run


def main():
    assert config.DATOS not in t.ARCHIVO.parents and t.instruccion() == "" and "No hay" in corre(t.tutor_terminar(CTX)) and "No hay" in corre(t.tutor_anotar(CTX, "x", "domina"))
    assert "¿Qué tema" in corre(t.tutor_empezar(CTX, "  ")) and t.activo() is None
    corre(t.tutor_empezar(CTX, "Leyes de Newton", "cualquiera"))
    assert "NUNCA des la respuesta" in t.instruccion() and "Leyes de Newton" in t.instruccion() and len(t.instruccion()) < 1100
    corre(t.tutor_empezar(CTX, "Leyes de Newton", "Feynman"))
    assert "Él te lo explica" in t.instruccion() and "NUNCA des" not in t.instruccion()
    print("✓ guía con preguntas o escucha la explicación, según el modo")

    corre(t.tutor_anotar(CTX, "inercia", "hueco"))
    corre(t.tutor_anotar(CTX, "fuerza neta", "hueco"))
    corre(t.tutor_anotar(CTX, "Inercia", "domina"))
    assert (t.activo()["domina"], t.activo()["flojea"]) == (["Inercia"], ["fuerza neta"]) and "Flojea en: fuerza neta" in t.instruccion()
    r = corre(t.tutor_terminar(CTX))
    assert "Domina: Inercia. Le falta: fuerza neta." in r and "tarjetas=true" not in r and t.instruccion() == "", r
    assert "flojeaba en: fuerza neta" in corre(t.tutor_empezar(CTX, "leyes de newton")), "otro día retoma lo que faltaba"
    assert t.activo()["domina"] == ["Inercia"]
    print("✓ lleva la cuenta de lo que domina y lo que falta, y la retoma otro día")

    async def completar(mensajes, *_a, **_k):
        assert "fuerza neta" in mensajes[1]["content"]
        return json.dumps([{"frente": "¿Qué es la fuerza neta?", "dorso": "La suma de las fuerzas"}])

    extras.JARVIS = extras.Jarvis(None, completar, None, None)
    assert "tarjetas=true" in corre(t.tutor_terminar(CTX))
    assert "Hice 1 tarjeta de" in corre(t.tutor_terminar(CTX, "true")) and tarjetas.buscar_mazo("leyes de newton")["total"] == 1
    extras.JARVIS = None
    assert "no hay IA" in corre(t.tutor_terminar(CTX, True))
    corre(t.tutor_empezar(CTX, "Otro tema"))
    assert "ningún hueco" in corre(t.tutor_terminar(CTX, True))
    print("✓ ofrece convertir los huecos en tarjetas y lo hace")

    corre(t.tutor_empezar(CTX, "Óptica"))
    t._guardar({**t._leer(), "usado": time.time() - t.CADUCA - 1})
    assert t.activo() is None and t.instruccion() == "" and "Óptica" in corre(t.tutor_terminar(CTX)), "se apagó solo, pero aún se puede pedir el resumen"
    t.ARCHIVO.write_text("{dañado", encoding="utf-8")
    assert t.instruccion() == ""
    assert "tutor_empezar" in h.relevantes("ayúdame a estudiar óptica sin darme la respuesta") and t.HERRAMIENTAS_TUTOR <= set(h.HERRAMIENTAS)
    print("✓ se apaga solo a las dos horas y un archivo dañado no rompe nada")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
