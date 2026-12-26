"""El inventario de componentes. Ejecutar: python -m tests.test_inventario"""
import asyncio
import io
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from jarvis import extras, guardados
from jarvis.extras import inventario as inv

TMP = Path(tempfile.mkdtemp())
inv.RUTA = TMP / "i.db"
corre, uso = asyncio.run, SimpleNamespace(difundir=None)
hechas = []
guardados.crear_lista = lambda titulo, items: (hechas.append((titulo, items)) or {}, True)


async def _nada(*_):
    pass
guardados.mostrar = _nada

di = lambda *a, **k: corre(inv.inventario_cambiar(uso, *a, **k))  # noqa: E731
assert "vacío" in corre(inv.inventario_buscar(uso))
assert "4, en caja 2" in di("agregar", "servos MG996R", 4, "caja 2")
assert "Servo MG996R" not in str(inv.todas()) and "6, en caja 2" in di("agregar", "servo mg996r", 2), "de lo mismo, suma y no repite"
di("agregar", "Tornillos M3x10", 50, "caja 1"), di("agregar", "Tornillos M3x12", 20, "caja 1"), di("agregar", "ESP32-S3", 2), di("agregar", "Resistencia 10k", 30, "cajón de arriba")
assert corre(inv.inventario_buscar(uso, "servos")).startswith("servos MG996R: 6") and "M3x12" not in corre(inv.inventario_buscar(uso, "tornillo m3x10"))
assert corre(inv.inventario_buscar(uso, "caja 1")).count("Tornillos") == 2 and "no hay «lipo»" in corre(inv.inventario_buscar(uso, "lipo"))
assert "¿Cuál?" in di("gastar", "tornillos", 5) and "45, en caja 1" in di("gastar", "tornillos m3x10", 5)
assert "solo hay 6" in di("gastar", "servo", 10) and "5, en caja 2" in di("gastar", "servo") and "en estante" in di("mover", "esp32", lugar="estante")
assert ": 7" in di("dejar_en", "servo", 7) and "No cambié nada" in di("dejar_en", "servo") and "No cambié nada" in di("dejar_en", "servo", -3) and "No cambié nada" in di("agregar", "  ")
# solo cuenta el nombre: ni el lugar, ni la nota, ni una palabra de más adelante
inv.agregar("arandelas", 30, "caja de drones", "para el chasis"), inv.agregar("cable para lipo", 3)
for cual in ("drones", "chasis"):
    assert all("no está en el inventario" in di(a, cual, 1, "caja 5") for a in ("gastar", "mover", "dejar_en")), cual
assert "pero sí «cable para lipo»" in di("gastar", "lipo") and "falta el nombre" in di("gastar", "los")
assert [p["cantidad"] for p in inv.todas() if p["nombre"] in ("arandelas", "cable para lipo")] == [30, 3] and ": 2" in di("gastar", "cable")
[inv.quitar(p["id"]) for p in inv.todas() if p["nombre"] in ("arandelas", "cable para lipo")]
print("✓ agrega, suma, gasta, mueve y pregunta cuál si hay varios")

assert inv.leer_lista("3 servos MG996R, 1 ESP32 y 20 tornillos M3x10; cable x2, protoboard, 10 mm de tubo") == \
    [(3, "servos MG996R"), (1, "ESP32"), (20, "tornillos M3x10"), (2, "cable"), (1, "protoboard"), (1, "10 mm de tubo")]
texto = corre(inv.inventario_falta(uso, "9 servos, 1 esp32, 2 drivers L298N, 60 tornillos m3", True))
assert "7 servos MG996R" in texto and "2 servos, 2 drivers L298N" in texto and "45 Tornillos M3x10 en caja 1 + 15 Tornillos M3x12" in texto and "tornillos" not in texto.split("Le falta")[1], texto
assert hechas == [("Compras del taller", ["2 servos", "2 drivers L298N"])]
assert "No le falta nada" in corre(inv.inventario_falta(uso, "1 esp32"))
assert "Le falta: 1 resistencia 220" in corre(inv.inventario_falta(uso, "resistencia 220")), "10k y 220 no son lo mismo"
di("agregar", "tornillos M4x10", 2, "caja de servos MG90"), di("agregar", "cable USB para ESP32-C3"), di("agregar", "broca"), inv.cambiar(inv.buscar("broca")[0]["id"], nota="para el multímetro")
texto = corre(inv.inventario_falta(uso, "2 servos MG90, 1 ESP32-C3, 1 multímetro"))
assert texto.startswith("No tiene nada de eso") and "Le falta: 2 servos MG90, 1 ESP32-C3, 1 multímetro." in texto and texto.endswith("no lo conté: cable USB para ESP32-C3."), texto
for varios, uno in (("cables dupont", "cable dupont"), ("leds rojos", "led rojo"), ("jumpers hembra", "jumper hembra"), ("motores paso", "motor paso"), ("pines", "pin"), ("condensadores 2,2uF", "condensador 2.2uF")):
    di("agregar", varios, 40, "caja 9")
    assert ": 45, en caja 9" in di("agregar", uno, 5), uno
for lista, espera in (("10 resistencias de 4,7k", [(10, "resistencias de 4,7k")]), ("3 tornillos M3x10,2 tuercas", [(3, "tornillos M3x10"), (2, "tuercas")]), ("2 condensadores 2,2 uF,1 ESP32,2 leds", [(2, "condensadores 2,2 uF"), (1, "ESP32"), (2, "leds")]),
                      ("1,5 metros de cable, 3 resistencias 4,7, 1 pin", [(1.5, "cable"), (3, "resistencias 4,7"), (1, "pin")])):
    assert inv.leer_lista(lista) == espera, inv.leer_lista(lista)
print("✓ compara un proyecto con lo que hay y anota lo que falta")

assert "No borré nada" in corre(inv.inventario_quitar(uso, "tornillos")) and "Borré Resistencia 10k" in corre(inv.inventario_quitar(uso, "resistencias 10k"))
app = FastAPI()
app.include_router(inv.rutas)
visto = {}


async def ve(mensajes, nivel="", vision=False):
    visto.update(vision=vision)
    return 'Claro: [{"nombre": "Motor N20", "cantidad": 3}, {"nombre": "Pinzas", "cantidad": "varias"}, "x", {"nombre": ""}]'
extras.JARVIS = extras.Jarvis(None, ve, _nada, _nada)
with TestClient(app) as c:
    b = io.BytesIO()
    Image.new("RGB", (3000, 2000)).save(b, "PNG")
    assert c.post("/api/inventario/foto", files={"foto": ("a.png", b.getvalue())}).json() == [{"nombre": "Motor N20", "cantidad": 3}, {"nombre": "Pinzas", "cantidad": 1}] and visto["vision"]
    assert not inv.buscar("motor n20"), "la foto solo propone"
    assert c.post("/api/inventario/foto", files={"foto": ("a.png", b"no soy foto")}).status_code == 400
    assert c.post("/api/inventario", json={"piezas": [{"nombre": "Motor N20", "cantidad": 3}, {"nombre": "Pinzas", "cantidad": -1}]}).status_code == 400 and not inv.buscar("motor n20")
    ident = c.post("/api/inventario", json={"piezas": [{"nombre": "Motor N20", "cantidad": "3", "lugar": "caja 3"}]}).json()[0]["id"]
    assert c.post(f"/api/inventario/{ident}", json={"cantidad": 2, "minimo": 1}).json()["cantidad"] == 2 and "Quedan pocos" in di("gastar", "motor n20")
    assert c.post(f"/api/inventario/{ident}", json={"cantidad": "muchos"}).status_code == 400 and c.post("/api/inventario/999", json={"cantidad": 1}).status_code == 404
    assert c.post("/api/inventario/falta", json={"necesita": "1 servo, 1 lipo"}).json() == {"tiene": ["1 servos MG996R en caja 2"], "falta": ["1 lipo"], "parecido": []}
    assert c.post(f"/api/inventario/{ident}", json={"quitar": True}).json()["ok"] and c.get("/inventario").status_code == 200
print("✓ la página, la foto y los datos malos")
