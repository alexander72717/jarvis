"""Pruebas de la impresión 3D que no necesitan Bambu Studio: piezas, unidades, visor, ajustes y colores.
Ejecutar: .venv\\Scripts\\python -m tests.test_impresion3d
"""
import asyncio
import json
import struct
import tempfile
from array import array
from pathlib import Path

from jarvis import impresion3d as i, laminado, modelos3d as m


def cubo(x0, lado, alto) -> list[float]:
    v = [(x0, 0, 0), (x0 + lado, 0, 0), (x0 + lado, lado, 0), (x0, lado, 0),
         (x0, 0, alto), (x0 + lado, 0, alto), (x0 + lado, lado, alto), (x0, lado, alto)]
    caras = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [c for t in caras for k in t for c in v[k]]


def solo_si_lo_pide():
    """«Dame el resumen de hoy» abrió Bambu Studio con el cubito de prueba, porque horas antes JARVIS había dicho «imprimir piezas en 3D»."""
    from jarvis import agente, analisis, herramientas as h, memoria, registro

    carpeta = Path(tempfile.mkdtemp())
    i.TRABAJOS, i.REGISTRO_TRABAJOS = carpeta, carpeta / "trabajos.json"  # sin impresiones en curso y sin tocar las reales
    registro.ARCHIVO, analisis.ACTIVO = carpeta / "acciones.jsonl", carpeta / "activo.json"
    dijo = lambda rol, texto: {"rol": rol, "texto": texto}  # noqa: E731
    presume = dijo("assistant", "Puedo diseñar e imprimir piezas en 3D. ¿Qué tiene en mente?")
    for texto, antes in (("dame el resumen del día de hoy", [dijo("user", "qué puedes hacer"), presume]), ("qué tengo pendiente", [presume]),
                         ("dame el resumen de hoy", [dijo("user", "imprime la tapa")]), ("¿cómo va el día?", []), ("impresionante", []), ("resume las piezas clave del informe", []),
                         ("Haz mi resumen de la mañana. No toques las impresoras 3D ni Bambu Studio. Solo lo que importe", []), ("no abras bambu", [])):
        assert not h.pidio_bambu(texto, antes), texto
    for texto, antes in (("¿cómo va la impresión?", []), ("resumen de las impresoras", []), ("abre el soporte en Bambu", []), ("imprímelo", []),
                         ("en rojo", [dijo("user", "imprime la tapa"), dijo("assistant", "¿De qué color?")]), ("sí, dale", [presume]),
                         ("no imprimas la tapa, imprime la base", []), ("mira si se acabó el filamento", [])):
        assert h.pidio_bambu(texto, antes), texto
    i._guardar_trabajos([{"impresora": "Taller"}])
    assert h.pidio_bambu("¿cómo va?", []), "con una impresión en curso se refiere a eso"
    assert not h.pidio_bambu("dame el resumen, pero no abras Bambu", []), "un «no» suyo manda siempre"
    i._guardar_trabajos([])

    ofrecidas, abiertas = [], []

    class RouterFalso:  # una IA que siempre quiere mirar las impresoras, se le ofrezca o no
        def __init__(self):
            self.pasos = [("", [("estado_impresoras_3d", {}), ("imprimir_3d", {})]), ("Listo.", [])]

        def hay_local(self):
            return False

        def cuotas_bajas(self):
            return False

        async def stream(self, _mensajes, esquemas=None, *_a, **k):
            ofrecidas.append({e["function"]["name"] for e in (esquemas or k.get("herramientas") or [])})
            texto, ll = self.pasos.pop(0)
            yield {"type": "fin", "texto": texto, "proveedor": "x", "modelo": "x", "segundos": 0, "tokens": 0,
                   "llamadas": [{"id": f"i{n}", "name": nombre, "args": json.dumps(a)} for n, (nombre, a) in enumerate(ll)]}

    async def estado(_ctx):
        abiertas.append("estado")
        return "Taller: libre"

    async def confirmar(nombre, _args):
        abiertas.append("permiso " + nombre)
        return False

    async def emit(_ev):
        pass

    def turno(mensaje):
        abiertas.clear(), ofrecidas.clear()
        asyncio.run(agente.Agente(RouterFalso(), mem).responder("web", mensaje, emit, confirmar))
        return list(abiertas)

    memoria.RUTA = carpeta / "m.db"
    mem = memoria.Memoria()
    original, h.HERRAMIENTAS["estado_impresoras_3d"]["fn"] = h.HERRAMIENTAS["estado_impresoras_3d"]["fn"], estado
    try:
        for rol, t in (("user", "qué puedes hacer"), ("assistant", presume["texto"])):
            mem.guardar_mensaje("web", {"role": rol, "content": t})
        assert turno("dame el resumen del día de hoy") == [], "ni abre Bambu ni pide permiso para imprimir"
        assert ofrecidas[0] and not ofrecidas[0] & h.ABREN_BAMBU, "tampoco se le ofrecen a la IA"
        assert turno("¿cómo va la impresión?") == ["estado", "permiso imprimir_3d"] and "estado_impresoras_3d" in ofrecidas[0]
    finally:
        h.HERRAMIENTAS["estado_impresoras_3d"]["fn"] = original
    print("✓ Bambu Studio solo se abre si el usuario habla de imprimir")


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        # dos cubos sueltos en un mismo STL = dos piezas, como «Dividir en objetos» de Bambu
        stl = d / "dos.stl"
        m.guardar_stl(array("f", cubo(0, 20, 10) + cubo(40, 10, 5)), stl)
        mo = m.cargar(stl)
        assert len(mo.piezas) == 2 and len(mo.grupos) == 1, mo.resumen()
        assert [round(x) for x in mo.piezas[0].medidas()] == [20, 20, 10]
        print("✓ un STL con dos cuerpos se separa en dos piezas")

        # en metros se pasa a milímetros
        metros = d / "metros.stl"
        m.guardar_stl(array("f", [c / 1000 for c in cubo(0, 20, 10)]), metros)
        mo_m = m.cargar(metros)
        assert round(mo_m.piezas[0].medidas()[0]) == 20 and "metros" in mo_m.avisos[0]
        print("✓ los modelos en metros se pasan a milímetros")

        # el GLB del visor es válido y trae los ids y nombres de cada pieza
        glb = d / "visor.glb"
        m.guardar_glb(mo, glb)
        datos = glb.read_bytes()
        magia, version, largo = struct.unpack_from("<III", datos)
        assert magia == 0x46546C67 and version == 2 and largo == len(datos)
        n_json = struct.unpack_from("<I", datos, 12)[0]
        doc = json.loads(datos[20:20 + n_json])
        extras = [n["extras"] for n in doc["nodes"] if "mesh" in n]
        assert [e["id"] for e in extras] == ["p0", "p1"] and all(e["nombre"] for e in extras)
        print("✓ el visor recibe un GLB válido con las piezas")

        # elegir piezas y copias
        assert [(p.id, n) for p, n in i._unidades(mo, "todas", 3)] == [("p0", 3), ("p1", 3)]
        assert [(p.id, n) for p, n in i._unidades(mo, "p1:4", 2)] == [("p1", 8)]
        assert [(p.id, n) for p, n in i._unidades(mo, "g0", 1)] == [("p0", 1), ("p1", 1)]
        try:
            i._unidades(mo, "no existe", 1)
            raise AssertionError("debió fallar")
        except ValueError:
            pass
        print("✓ piezas por id, grupo o nombre, con copias")

        # girar con una matriz 3MF (90° alrededor de Z)
        girado = m.girar(array("f", [10, 0, 0] * 3), [0, 1, 0, -1, 0, 0, 0, 0, 1])
        assert [round(x) for x in girado[:3]] == [0, 10, 0]
        print("✓ el giro de orientación se aplica a la malla")

    # ajustes de impresión
    a = laminado.ajustes("resistente", paredes=3, relleno="20%", soportes="arbol", borde="no")
    assert a["wall_loops"] == "3" and a["sparse_infill_density"] == "20%" and a["support_type"] == "tree(auto)" and a["brim_type"] == "no_brim"
    assert laminado.ajustes("basico") == {}
    assert laminado.ajustes(soportes="no")["enable_support"] == "0"
    for malo in ({"paredes": 0}, {"relleno": 150}, {"altura_capa": 0.5}, {"perfil": "turbo"}, {"soportes": "quizas"}):
        try:
            laminado.ajustes(**malo)
            raise AssertionError(f"debió rechazar {malo}")
        except ValueError:
            pass
    print("✓ ajustes de paredes, relleno y soportes, con rangos validados")

    assert i.color_pedido("rojo")[0] == "rojo" and i.color_pedido("Azul Claro")[0] == "azul claro"
    assert i.color_pedido("marrón")[0] == "café" and i.color_pedido("#ff0000")[0] == "rojo" and i.color_pedido("transparente") is None
    assert i.nombre_color((250, 250, 250)) == "blanco" and i.nombre_color((255, 100, 20)) == "naranja"
    assert i._modelo_de("Taller – X1 Carbon") == "X1 Carbon" and i._modelo_de("Casa – A1") == "A1"
    print("✓ colores y modelo de impresora")

    # el OCR confunde guiones y letras: la clave de cada impresora es la primera palabra normalizada
    assert i._clave("Taller — A1") == i._clave("Taller – A1") == i._clave("Taller - A1(Fuera de lí...") == "taller"
    # la bobina externa solo si no hay otra casilla con ese color (puede estar configurada sin filamento)
    imp = {"ams": [{"casilla": "Externo", "color": "negro", "rgb": (20, 20, 20)}, {"casilla": "A2", "color": "negro", "rgb": (30, 30, 30)}]}
    assert i._casilla_para(imp, i.color_pedido("negro"))["casilla"] == "A2"
    assert i._casilla_para({"ams": imp["ams"][:1]}, i.color_pedido("negro"))["casilla"] == "Externo"
    print("✓ nombres leídos por OCR y preferencia del AMS sobre la bobina externa")
    solo_si_lo_pide()
    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
