"""La calculadora de taller, contra resultados conocidos. Ejecutar: python -m tests.test_taller"""
import asyncio
import math

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis.extras import taller as t
from jarvis.herramientas import relevantes


def cerca(a, b):
    assert math.isclose(a, b, rel_tol=1e-6), (a, b)


for texto, u, espera in (("4k7", "ohm", 4700), ("2R2", "ohm", 2.2), ("10k", "ohm", 1e4), ("1M", "ohm", 1e6), ("1MΩ", "ohm", 1e6), ("10 kohm", "ohm", 1e4), ("100n", "uF", 1e-7), ("100nF", "uF", 1e-7),
                         ("0,1", "uF", 1e-7), ("2,2uF", "uF", 2.2e-6), ("4n7", "uF", 4.7e-9), ("20", "mA", .02), ("20mA", "mA", .02), ("0.5A", "mA", .5), ("2000", "mAh", 2), ("2Ah", "mAh", 2),
                         ("1/4in", "mm", 6.35), ('1/2"', "mm", 12.7), ("5cm", "mm", 50), ("1m", "mm", 1000), ("2kg", "g", 2000), ("80%", "%", 80), ("77F", "°C", 25), ("500", "us", 5e-4),
                         ("1500us", "us", 1.5e-3), ("90min", "h", 5400), ("12 V", "V", 12), ("3kgcm", "kgcm", .2941995)):
    cerca(t.valor(texto, u), espera)
for malo, u in (("10V", "mA"), ("hola", "V"), ("", "V"), ("5 patos", "V"), ("1e999", "V"), ("10k", "mm")):
    try:
        t.valor(malo, u)
        raise SystemExit(f"debía fallar: {malo} {u}")
    except ValueError:
        pass
print("✓ entiende 4k7, 100n, 1/4in, 20mA… y rechaza lo que no cuadra")


def da(clave, **datos):
    r = t.calcular(clave, datos)
    return " | ".join([r["resultado"], *r["detalles"], r["aviso"]])


for salida, trozos in (
    (da("ohm", v="12", r="470"), ("25.53 mA", "306.4 mW")), (da("ohm", p="100W", r="4"), ("20 V", "5 A")),
    (da("divisor", vin="5", r1="10k", r2="20k"), ("3.333 V",)), (da("led", vin="5", vf="2", i="15"), ("200 Ω", "15 mA", "1/4 W")),
    (da("led", vin="5", vf="3.2", i="20"), ("91 Ω",)), (da("led", vin="12", vf="2", i="1A"), ("10 Ω", "20 W o más")),
    (da("resistencias", lista="10k 10k"), ("Paralelo 5 kΩ", "Serie 20 kΩ")), (da("rc", r="10k", c="100nF"), ("159.2 Hz", "1 ms")),
    (da("pista", i="1"), ("0.3 mm", "11.8 mil")), (da("pista", i="1", capa="interna"), ("0.781 mm",)),
    (da("colores", dato="amarillo violeta rojo oro"), ("4.7 kΩ ± 5",)), (da("colores", dato="café negro negro rojo marrón"), ("10 kΩ ± 1",)), (da("colores", dato="rojo rojo oro oro"), ("2.2 Ω",)),
    (da("colores", dato="4k7"), ("amarillo · violeta · rojo · oro",)), (da("colores", dato="1M"), ("cafe · negro · verde",)), (da("colores", dato="0.47"), ("amarillo · violeta · plata",)),
    (da("regulador", vin="12", vout="5", i="300mA"), ("2.1 W", "disipador")), (da("bateria", capacidad="2000", consumo="150"), ("10.7 h",)), (da("bateria", capacidad="2000", consumo="1"), ("66.7 días",)),
    (da("lipo", celdas="3", capacidad="1300", c="75"), ("97.5 A", "12.6 V", "14.43 Wh")),
    (da("engranajes", z1="12", z2="48", rpm="300", torque="2", modulo="1"), ("4:1", "75 rpm", "7.6 kg·cm", "30 mm", "14 y 50 mm")),
    (da("poleas", d1="20", d2="60", rpm="3000", ejes="120"), ("1000 rpm", "3.142 m/s", "369 mm")),
    (da("rotor", kv="1000", v="11.1", reduccion="1", diametro="100", masa="100", forma="disco"), ("84.45 J", "11100 rpm", "58.12 m/s")),
    (da("servo", peso="200", brazo="80"), ("3.2 kg·cm", "1.6 kg·cm")), (da("pulso", angulo="90"), ("1500 µs", "7.5 %", "307 de 4096")),
    (da("fresa", diametro="3.175"), ("10000 rpm", "762 mm/min")), (da("impresion", gramos="100", precio="75000", horas="10", watts="100", kwh="900"), ("$ 8.400", "Filamento $ 7.500, luz $ 900")),
    (da("cable", awg="22", i="3", largo="1"), ("0.644 mm", "0.326 mm²", "317.8 mV")), (da("cable", awg="30", i="3"), ("más grueso",)),
    (da("convertir", valor="3/8in", a="mm"), ("9.525 mm",)), (da("convertir", valor="100 °C", a="F"), ("212 °F",)), (da("convertir", valor="0C", a="K"), ("273.15 K",)), (da("convertir", valor="30 psi", a="bar"), ("2.06843 bar",)),
    (da("convertir", valor="4.7kohm", a="ohm"), ("4700 Ω",)),
):
    for trozo in trozos:
        assert trozo in salida, (trozo, salida)
r = t.calcular("divisor_para", {"vin": "5", "vout": "3.3"})
assert abs(float(r["detalles"][0].split()[1]) - 3.3) < .02, r
for clave, datos, motivo in (("led", {"vin": "3", "vf": "3.2"}, "no alcanza"), ("divisor", {"vin": "5"}, "falta r1 (arriba)"), ("ohm", {"v": "5"}, "exactamente dos"), ("colores", {"dato": "oro rojo rojo"}, "al revés"),
                             ("engranajes", {"z1": "0", "z2": "10"}, "mayor que cero"), ("nada", {}, "no conozco"), ("convertir", {"valor": "5V", "a": "mm"}, "no se puede"), ("pista", {"i": "1", "capa": "x"}, "puede ser"),
                             ("poleas", {"d1": "0", "d2": "1", "rpm": "1"}, "mayor que cero"), ("bateria", {"capacidad": "1", "consumo": "0"}, "mayor que cero"), ("cable", {"awg": "1e9"}, "de 0 a 40")):
    try:
        t.calcular(clave, datos)
        raise SystemExit(f"debía fallar: {clave} {datos}")
    except ValueError as e:
        assert motivo in str(e), (motivo, str(e))
print(f"✓ {len(t.CALCULOS)} cálculos dan lo que dicen los libros y explican lo que falta")

assert t._de_texto("vin=5V, r1=10k; c=2,2uF") == {"vin": "5V", "r1": "10k", "c": "2,2uF"} and t._de_texto('{"vin": "5", "r1": "1k"}'.replace('"', "")) == {"vin": "5", "r1": "1k"}
assert "3.333 V" in asyncio.run(t.taller_calcular(None, "divisor", "vin=5V, r1=10k, r2=20k")) and "falta" in asyncio.run(t.taller_calcular(None, "divisor", ""))
dice = lambda c, d: asyncio.run(t.taller_calcular(None, c, d))  # noqa: E731
bien = dice("rotor", "kv=1000, voltaje=11.1V, peso=200g, longitud=15cm")
assert "253.3 J" in bien, bien  # con los nombres que se inventa la IA
assert "1.37 mm" in dice("pista", "corriente=3A, aumento_temp=10C, grosor=1oz/ft2") and "4:1" in dice("engranajes", "z1=12 dientes, z2=48 dientes")
assert "sin unidad" in dice("rotor", "kv=1000, v=11.1V, masa=0.2, diametro=15cm") and "no conozco el dato «fuerza»" in dice("rotor", "fuerza=3N") and "diametro (Diámetro o largo, mm)" in dice("rotor", "kv=1000")
# el punto de miles: solo donde tres decimales no tienen sentido
for clave, datos, trozo in (("bateria", "capacidad=2.200mAh, consumo=150mA", "11.7 h"), ("bateria", "capacidad=2.200Ah, consumo=150mA", "11.7 h"), ("lipo", "celdas=3S, capacidad=1.300 mAh, c=75C", "97.5 A"),
                            ("rotor", "kv=1.000, v=11.1V, masa=200g, diametro=15cm", "11100 rpm"), ("impresion", "gramos=85g, precio=75.000", "$ 6.375"), ("impresion", "gramos=1kg, precio=1.075.000 pesos", "1.075.000"),
                            ("fresa", "diametro=3.175mm, tope=10.000rpm", "10000 rpm, avance 762"), ("impresion", "gramos=1kg, precio=0.125", "Filamento $ 0")):
    assert trozo in dice(clave, datos), (datos, dice(clave, datos))
assert "11.7 h" in da("bateria", capacidad="2.200", consumo="150") and "$ 6.375" in da("impresion", gramos="85", precio="75.000")
for clave, datos in (("impresion", "gramos=85g, precio=75 mil"), ("impresion", "gramos=85g, precio=75k"), ("rotor", "kv=1000, v=11.1V, masa=200g, diametro=15cm, reduccion=1:3"),
                     ("rotor", "kv=1000, v=11.1V, masa=200g, diametro=15cm, reduccion=1 a 3"),
                     # un nombre que apunta a dos datos, o a otro, no se adivina
                     ("pista", "i=3A, temperatura_ambiente=25°C"), ("engranajes", "dientes=12, z2=48, rpm_salida=300rpm"), ("engranajes", "dientes=12, dientes_salida=48"), ("divisor", "voltaje_salida=3V, r1=10k, r2=20k"),
                     ("servo", "peso_brazo=20g, brazo=80mm"), ("impresion", "gramos=85g, precio_energia=900")):
    assert dice(clave, datos).startswith("No lo calculé"), (datos, dice(clave, datos))
for datos in ("dientes_salida=48, dientes_motor=12, rpm_motor=300rpm", "dientes_motor=12, dientes_salida=48, rpm=300rpm"):
    assert "4:1" in dice("engranajes", datos) and "75 rpm" in dice("engranajes", datos), dice("engranajes", datos)
assert "disipador" in dice("regulador", "voltaje_salida=5V, voltaje_entrada=12V, corriente=300mA, temperatura_ambiente=25°C") and "91 Ω" in dice("led", "fuente=5V, voltaje_led=3.2V, corriente_led=20mA")
assert "$ 8.400" in dice("impresion", "peso=100g, precio_kilo=75000, tiempo_impresion=10h, consumo=100W, precio_kwh=900")
for frase in ("qué resistencia le pongo a un led", "cuánto dura una batería de 2000 mah", "convierte 3 pulgadas a mm"):
    assert "taller_calcular" in str(relevantes(frase)), frase
for frase, si in (("¿qué ancho de pista necesito para 3 amperios?", 1), ("un motor de 1000 kv y una barra de 200 g, ¿cuánta energía tiene?", 1), ("pon música", 0), ("guardé 4 servos en la caja 2", 0),
                  ("¿cuánto es 5/16 de pulgada en milímetros?", 1), ("¿qué es un led?", 0)):
    assert bool(t.exige(frase)) == bool(si), frase
app = FastAPI()
app.include_router(t.rutas)
with TestClient(app) as c:
    lista = c.get("/api/taller").json()
    assert len(lista) == len(t.CALCULOS) and c.get("/taller").status_code == 200
    for calculo in lista:  # los ejemplos que muestra la página tienen que funcionar
        r = c.post(f"/api/taller/{calculo['clave']}", json={f["nombre"]: f["ejemplo"] for f in calculo["campos"]})
        assert r.status_code == 200, (calculo["clave"], r.text)
    assert c.post("/api/taller/led", json={"vin": "x"}).status_code == 400
print("✓ la herramienta, las frases y los ejemplos de la página")
