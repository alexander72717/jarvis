"""Calculadora de taller: electrónica, baterías, mecánica, CNC e impresión. Las cuentas las hace este archivo, no la IA.

Los valores se escriben como en un plano: 4k7, 100n, 2,2uF, 1/4in, 20mA. Un número solo toma la unidad que dice el campo.
"""
import asyncio
import math
import re

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from .. import config, extras
from ..herramientas import P, herramienta
from ..memoria import normal

E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
PREFIJOS = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
CON_PREFIJO = {"ohm": "resistencia", "V": "voltaje", "A": "corriente", "F": "capacitancia", "H": "inductancia", "W": "potencia", "Hz": "frecuencia",
               "Ah": "carga", "Wh": "energía", "s": "tiempo", "N": "fuerza", "J": "trabajo", "Pa": "presión"}
FIJAS = {  # unidad: (magnitud, cuánto vale en la base)
    "mm": ("longitud", 1), "cm": ("longitud", 10), "m": ("longitud", 1000), "in": ("longitud", 25.4), "ft": ("longitud", 304.8), "mil": ("longitud", .0254),
    "g": ("masa", 1), "kg": ("masa", 1000), "lb": ("masa", 453.59237), "oz": ("masa", 28.349523125),
    "Nm": ("torque", 1), "kgcm": ("torque", .0980665), "lbft": ("torque", 1.3558179483), "ozin": ("torque", .00706155),
    "min": ("tiempo", 60), "h": ("tiempo", 3600), "bar": ("presión", 1e5), "psi": ("presión", 6894.757293), "atm": ("presión", 101325),
    "m/s": ("velocidad", 1), "km/h": ("velocidad", 1 / 3.6), "mph": ("velocidad", .44704), "ft/s": ("velocidad", .3048),
    "rpm": ("giro", 1), "rad/s": ("giro", 30 / math.pi), "kgf": ("fuerza", 9.80665), "lbf": ("fuerza", 4.4482216153), "hp": ("potencia", 745.699872),
    "°C": ("temperatura", 1), "°F": ("temperatura", 1), "K": ("temperatura", 1), "%": ("porcentaje", 1), "": ("número", 1), "us": ("tiempo", 1e-6),
}
OTROS_NOMBRES = {"Ω": "ohm", "ohms": "ohm", "ohmios": "ohm", "r": "ohm", '"': "in", "pulgada": "in", "pulgadas": "in", "pie": "ft", "pies": "ft", "mils": "mil",
                 "gr": "g", "gramos": "g", "hr": "h", "horas": "h", "c": "°C", "f": "°F", "ºc": "°C", "ºf": "°F", "kg-cm": "kgcm", "kg·cm": "kgcm", "kg*cm": "kgcm",
                 "n·m": "Nm", "n*m": "Nm", "lb-ft": "lbft", "lbf·ft": "lbft", "oz-in": "ozin", "kph": "km/h", "metros": "m", "°": "", "s": "s"}


def unidad(u: str) -> tuple[str, float, str] | None:
    """(magnitud, factor a la base, nombre) de una unidad como «kΩ», «mAh» o «in». None si no existe."""
    u = u.strip().replace("µ", "u").replace("μ", "u").replace("Ω", "ohm").replace("Ω", "ohm")
    u = OTROS_NOMBRES.get(u) or OTROS_NOMBRES.get(u.lower()) or u
    if u in FIJAS:
        return *FIJAS[u], u
    for largo in (0, 1):  # sin prefijo y con prefijo
        if len(u) > largo and u[:largo] in PREFIJOS and (base := next((b for b in CON_PREFIJO if b.lower() == u[largo:].lower()), None)):
            return CON_PREFIJO[base], PREFIJOS[u[:largo]], u[:largo] + base
    return next(((*FIJAS[f], f) for f in FIJAS if f and f.lower() == u.lower()), None)


def valor(texto, suya: str = "") -> float:
    """El número en la unidad base de la magnitud de `suya`: valor("4k7", "ohm") = 4700, valor("20", "mA") = 0.02, valor("1/4in", "mm") = 6.35."""
    magnitud, factor, _ = unidad(suya)
    t = str(texto).strip().replace("−", "-")
    if ":" in t:
        raise ValueError(f"«{texto}» son dos números y ahí va uno: 3:1 es 3, y 1:4 es 0.25")
    m = re.fullmatch(r"([+-]?\d+(?:[.,]\d+)?(?:e[+-]?\d+)?)(?:\s*/\s*(\d+))?\s*([^\d\s].*)?", t, re.I)
    partido = re.fullmatch(r"(\d+)([pnumkKMGRr])(\d+)\s*(?:ohm|Ω|F|H)?", t)  # 4k7, 2R2, 4n7
    if partido:
        n = float(f"{partido[1]}.{partido[3]}") * (1 if partido[2] in "Rr" else PREFIJOS[partido[2]])
        resto = ""
    elif m:
        n, resto = float(m[1].replace(",", ".")) / float(m[2] or 1), (m[3] or "").strip()
        if not resto:
            return _finito(n * factor)
        base = next((b for b, mag in CON_PREFIJO.items() if mag == magnitud), None)
        if resto in PREFIJOS and base and resto:  # «100n» en un campo de capacitancia
            return _finito(n * PREFIJOS[resto])
        otra = unidad(resto)
        if not otra or otra[0] != magnitud:
            raise ValueError(f"no entiendo «{texto}»: ahí va {magnitud}, por ejemplo en {suya or 'números'}")
        if magnitud == "temperatura" and otra[2] != "°C":
            return n - 273.15 if otra[2] == "K" else (n - 32) / 1.8
        n *= otra[1]
    else:
        raise ValueError(f"no entiendo el número «{texto}»")
    return _finito(n)


MILES = {"mAh", "rpm", "us", "kv", "precio", "kwh"}  # unidades y datos donde tres decimales no tienen sentido: ahí «2.200» es dos mil doscientos


def _sin_miles(texto) -> str:
    """«75.000» -> «75000». Con otra unidad («2.200 Ah») el punto sí es decimal."""
    return re.sub(r"^\s*[1-9]\d{0,2}(?:[.,]\d{3})+(?=\s*(?:mah|rpm|[uµμ]s)?\s*$)", lambda m: re.sub("[.,]", "", m[0]), str(texto), flags=re.I)


def _finito(n: float) -> float:
    if not math.isfinite(n):
        raise ValueError("ese número no se puede usar")
    return n


def n(x: float, cifras: int = 4) -> str:
    """Sin notación científica en lo normal: 0.3, 4700, 12.35."""
    s = f"{x:.{cifras}g}"
    return f"{x:.0f}" if "e+" in s and abs(x) < 1e7 else s


def si(x: float, u: str) -> str:
    """4700, «Ω» -> «4.7 kΩ»."""
    if not x:
        return f"0 {u}"
    for prefijo, f in (("G", 1e9), ("M", 1e6), ("k", 1e3), ("", 1), ("m", 1e-3), ("µ", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if abs(x) >= f * .99999:
            break
    return f"{n(x / f)} {prefijo}{u}"


def comercial(ohmios: float, subir: bool = False) -> float:
    """La resistencia E24 más cercana (o la siguiente hacia arriba)."""
    decada = 10 ** math.floor(math.log10(ohmios))
    opciones = [round(e * d, 12) for d in (decada / 10, decada, decada * 10) for e in E24]
    return min(o for o in opciones if o >= ohmios * .999999) if subir else min(opciones, key=lambda o: abs(math.log(o / ohmios)))


def positivos(**datos):
    for nombre, v in datos.items():
        if v <= 0:
            raise ValueError(f"«{nombre}» tiene que ser mayor que cero")


# ---------- las cuentas ----------
# Cada una recibe sus datos en la unidad base (voltios, amperios, ohmios, mm, gramos…) y devuelve (resultado, detalles, aviso)
CALCULOS: dict[str, dict] = {}


def calculo(clave: str, titulo: str, grupo: str, *campos: tuple):
    """campos: (nombre, etiqueta, unidad, ejemplo[, por defecto]) — con «por defecto» el campo es opcional; una tupla de opciones en la unidad es un menú."""
    def registra(fn):
        CALCULOS[clave] = {"titulo": titulo, "grupo": grupo, "campos": campos, "fn": fn}
        return fn
    return registra


@calculo("ohm", "Ley de Ohm", "Electrónica", ("v", "Voltaje", "V", "12", None), ("i", "Corriente", "A", "", None), ("r", "Resistencia", "ohm", "470", None), ("p", "Potencia", "W", "", None))
def _ohm(v, i, r, p):
    if sum(x is not None for x in (v, i, r, p)) != 2:
        raise ValueError("dame exactamente dos de los cuatro: voltaje, corriente, resistencia o potencia")
    positivos(**{k: x for k, x in dict(voltaje=v, corriente=i, resistencia=r, potencia=p).items() if x is not None})
    if v is None:
        v = i * r if i and r else p / i if i else math.sqrt(p * r)
    if i is None:
        i = v / r if r else p / v
    r, p = v / i, v * i
    return f"{si(v, 'V')} · {si(i, 'A')} · {si(r, 'Ω')} · {si(p, 'W')}", ["V = I·R, P = V·I", f"Usa una resistencia de al menos {si(p * 2, 'W')} para que no se caliente"], ""


@calculo("divisor", "Divisor de voltaje", "Electrónica", ("vin", "Entrada", "V", "5"), ("r1", "R1 (arriba)", "ohm", "10k"), ("r2", "R2 (abajo)", "ohm", "20k"))
def _divisor(vin, r1, r2):
    positivos(R1=r1, R2=r2)
    return f"Salida {n(vin * r2 / (r1 + r2))} V", ["Vout = Vin · R2 / (R1 + R2)", f"Gasta {si(vin / (r1 + r2), 'A')}"], \
        "Es para señales, no para alimentar algo: lo que conectes en la salida baja el voltaje."


@calculo("divisor_para", "Qué resistencias para un divisor", "Electrónica", ("vin", "Entrada", "V", "5"), ("vout", "Salida que quiero", "V", "3.3"))
def _divisor_para(vin, vout):
    if not 0 < vout < vin:
        raise ValueError("la salida tiene que ser menor que la entrada")
    valores = [e * d for d in (1e3, 1e4) for e in E24]
    mejores = sorted((round(abs(vin * b / (a + b) - vout), 6), abs(a + b - 2e4), a, b) for a in valores for b in valores)
    _, _, a, b = mejores[0]
    return f"R1 = {si(a, 'Ω')}, R2 = {si(b, 'Ω')}", [f"Da {n(vin * b / (a + b))} V", "R1 va a la entrada y R2 a tierra"], "Con 5% de tolerancia puede variar un poco: mídelo antes de conectarlo a un pin."


@calculo("led", "Resistencia para LED", "Electrónica", ("vin", "Fuente", "V", "5"), ("vf", "Caída del LED (rojo 2, azul o blanco 3.2)", "V", "2"), ("i", "Corriente", "mA", "15", "15"),
         ("cuantos", "LED en serie", "", "1", "1"))
def _led(vin, vf, i, cuantos):
    positivos(corriente=i, caída=vf, LED=cuantos)
    sobra = vin - vf * int(cuantos)
    if sobra <= 0:
        raise ValueError(f"la fuente no alcanza: {int(cuantos)} LED piden {n(vf * int(cuantos))} V")
    r = comercial(sobra / i, subir=True)
    p = sobra ** 2 / r
    return f"{si(r, 'Ω')}", [f"Pasan {si(sobra / r, 'A')}", f"Disipa {si(p, 'W')}: " + ("basta una de 1/4 W" if p < .125 else f"usa una de {n(max(.5, math.ceil(p * 4) / 2))} W o más"), "R = (Vin − Vled) / I"], ""


@calculo("resistencias", "Resistencias en serie y paralelo", "Electrónica", ("lista", "Resistencias, separadas por espacio", "texto", "10k 10k 4k7"))
def _resistencias(lista):
    rs = [valor(x, "ohm") for x in re.split(r"[\s;+]+", lista.strip()) if x]
    if len(rs) < 2:
        raise ValueError("escribe al menos dos, separadas por espacio")
    positivos(**{f"R{k}": x for k, x in enumerate(rs, 1)})
    return f"Paralelo {si(1 / sum(1 / x for x in rs), 'Ω')} · Serie {si(sum(rs), 'Ω')}", [f"{len(rs)} resistencias"], ""


@calculo("rc", "Filtro y tiempo RC", "Electrónica", ("r", "Resistencia", "ohm", "10k"), ("c", "Condensador", "uF", "100nF"))
def _rc(r, c):
    positivos(resistencia=r, condensador=c)
    return f"Corte en {si(1 / (2 * math.pi * r * c), 'Hz')}", [f"τ = {si(r * c, 's')} (63 % de la carga)", f"Carga casi completa en {si(5 * r * c, 's')}", "f = 1 / (2π·R·C)"], ""


@calculo("pista", "Ancho de pista en PCB", "Electrónica", ("i", "Corriente", "A", "2"), ("sube", "Cuánto puede calentarse", "°C", "10", "10"), ("cobre", "Cobre (onzas)", "", "1", "1"),
         ("capa", "Capa", ("externa", "interna"), "externa", "externa"))
def _pista(i, sube, cobre, capa):
    positivos(corriente=i, calentamiento=sube, cobre=cobre)
    area = (i / ((.048 if capa == "externa" else .024) * sube ** .44)) ** (1 / .725)  # mil²
    ancho = area / (cobre * 1.378) * .0254
    return f"{n(ancho, 3)} mm", [f"{n(ancho / .0254, 3)} mil, capa {capa}, {n(cobre)} oz, +{n(sube)} °C", "IPC-2221: I = k·ΔT^0.44·A^0.725"], \
        "La fórmula deja de servir por encima de unos 35 A: usa barras o estaño encima." if i > 35 else ""


COLORES = ("negro", "cafe", "rojo", "naranja", "amarillo", "verde", "azul", "violeta", "gris", "blanco")
TOLERANCIAS = {"cafe": "1", "rojo": "2", "verde": "0.5", "azul": "0.25", "violeta": "0.1", "oro": "5", "plata": "10"}


@calculo("colores", "Colores de resistencias", "Electrónica", ("dato", "Los colores, o el valor", "texto", "amarillo violeta rojo oro"))
def _colores(dato):
    otros = {"marron": "cafe", "morado": "violeta", "purpura": "violeta", "dorado": "oro", "plateado": "plata"}
    bandas = [otros.get(b, b) for b in re.findall(r"[a-z]+", normal(dato))]
    if any(b in COLORES for b in bandas):
        if not 3 <= len(bandas) <= 5 or any(b not in (*COLORES, "oro", "plata") for b in bandas):
            raise ValueError("escribe de 3 a 5 colores separados por espacio")
        cifras = 3 if len(bandas) == 5 else 2
        if any(b not in COLORES for b in bandas[:cifras]):
            raise ValueError("el oro y la plata van al final: léela al revés")
        multiplicador = {"oro": -1, "plata": -2}.get(bandas[cifras], COLORES.index(bandas[cifras]) if bandas[cifras] in COLORES else 0)
        ohmios = int("".join(str(COLORES.index(b)) for b in bandas[:cifras])) * 10.0 ** multiplicador
        tolerancia = TOLERANCIAS.get(bandas[cifras + 1]) if len(bandas) > cifras + 1 else "20"
        if not tolerancia:
            raise ValueError("ese color no es una tolerancia: léela al revés")
        return f"{si(ohmios, 'Ω')} ± {tolerancia} %", [" · ".join(bandas)], ""
    ohmios = valor(dato, "ohm")
    positivos(resistencia=ohmios)
    m = math.floor(math.log10(ohmios) + 1e-9) - 1
    dos = round(ohmios / 10 ** m)
    if not -2 <= m <= 9 or abs(dos * 10.0 ** m - ohmios) > ohmios * .001:
        raise ValueError("con cuatro bandas solo hay dos cifras: prueba con un valor comercial")
    return " · ".join([*(COLORES[int(c)] for c in str(dos)), {-1: "oro", -2: "plata"}.get(m) or COLORES[m], "oro"]), [f"{si(ohmios, 'Ω')} ± 5 %"], ""


@calculo("regulador", "Calor de un regulador lineal", "Electrónica", ("vin", "Entrada", "V", "12"), ("vout", "Salida", "V", "5"), ("i", "Corriente", "A", "300mA"),
         ("rja", "°C por vatio (TO-220 65, SOT-223 90)", "", "65", "65"), ("ambiente", "Ambiente", "°C", "25", "25"))
def _regulador(vin, vout, i, rja, ambiente):
    if vin <= vout:
        raise ValueError("la entrada tiene que ser mayor que la salida")
    positivos(corriente=i, resistencia=rja)
    p = (vin - vout) * i
    t = ambiente + p * rja
    return f"Se calienta hasta {n(t, 3)} °C", [f"Bota {si(p, 'W')} en calor", f"Aprovecha el {n(100 * vout / vin, 3)} % de la energía"], \
        "Pasa de 125 °C: necesita disipador, o mejor un regulador conmutado (buck)." if t > 125 else ""


@calculo("bateria", "Cuánto dura una batería", "Baterías", ("capacidad", "Capacidad", "mAh", "2000"), ("consumo", "Consumo", "mA", "150"), ("util", "Carga que se usa", "%", "80", "80"))
def _bateria(capacidad, consumo, util):
    positivos(capacidad=capacidad, consumo=consumo, porcentaje=util)
    horas = capacidad * min(util, 100) / 100 / consumo
    return (f"{n(horas, 3)} h" if horas >= 1 else f"{n(horas * 60, 3)} min") + (f" ({n(horas / 24, 3)} días)" if horas > 48 else ""), \
        [f"{si(capacidad, 'Ah')} a {si(consumo, 'A')}, usando el {n(min(util, 100))} %"], ""


@calculo("lipo", "Batería LiPo", "Baterías", ("celdas", "Celdas (S)", "", "3"), ("capacidad", "Capacidad", "mAh", "1300"), ("c", "Descarga (C)", "", "75"))
def _lipo(celdas, capacidad, c):
    positivos(celdas=celdas, capacidad=capacidad, C=c)
    s = int(celdas)
    return f"Hasta {n(capacidad * c)} A seguidos", [f"Llena {n(s * 4.2)} V · normal {n(s * 3.7)} V · párala en {n(s * 3.5)} V", f"Energía {n(s * 3.7 * capacidad)} Wh",
                                                    f"Cárgala a {n(capacidad)} A (1C) · guárdala a {n(s * 3.8)} V"], "Los C que dicen las etiquetas suelen ser optimistas: cuenta con la mitad."


@calculo("engranajes", "Engranajes", "Mecánica", ("z1", "Dientes del motor", "", "12"), ("z2", "Dientes de la salida", "", "48"), ("rpm", "RPM del motor", "rpm", "300", None),
         ("torque", "Torque del motor", "kgcm", "2", None), ("modulo", "Módulo", "mm", "1", None))
def _engranajes(z1, z2, rpm, torque, modulo):
    positivos(dientes=z1, **{"dientes de salida": z2})
    r = z2 / z1
    detalles = [f"Sale a {n(rpm / r)} rpm"] if rpm else []
    if torque:
        detalles.append(f"Torque {n(torque * r * .95 / .0980665)} kg·cm ({n(torque * r * .95)} N·m), contando 5 % de roce")
    if modulo:
        detalles.append(f"Ejes a {n(modulo * (z1 + z2) / 2)} mm · diámetros {n(modulo * (z1 + 2))} y {n(modulo * (z2 + 2))} mm por fuera")
    return f"Relación {n(r)}:1", detalles or ["Más lento y con más fuerza" if r > 1 else "Más rápido y con menos fuerza"], ""


@calculo("poleas", "Poleas y correa", "Mecánica", ("d1", "Polea del motor", "mm", "20"), ("d2", "Polea de salida", "mm", "60"), ("rpm", "RPM del motor", "rpm", "3000"),
         ("ejes", "Distancia entre ejes", "mm", "120", None))
def _poleas(d1, d2, rpm, ejes):
    positivos(polea=d1, salida=d2, rpm=rpm)
    detalles = [f"La correa va a {n(math.pi * d1 / 1000 * rpm / 60)} m/s"]
    if ejes:
        if ejes <= (d1 + d2) / 2:
            raise ValueError("con esa distancia las poleas se tocan")
        detalles.append(f"Correa de {n(2 * ejes + math.pi * (d1 + d2) / 2 + (d2 - d1) ** 2 / (4 * ejes))} mm")
    return f"Sale a {n(rpm * d1 / d2)} rpm", detalles, ""


@calculo("rotor", "Arma giratoria (robot de combate)", "Mecánica", ("kv", "KV del motor", "", "1000"), ("v", "Batería", "V", "11.1"), ("reduccion", "Reducción (motor:arma)", "", "2", "1"),
         ("diametro", "Diámetro o largo", "mm", "150"), ("masa", "Masa", "g", "250"), ("forma", "Forma", ("disco", "barra", "anillo"), "barra", "barra"))
def _rotor(kv, v, reduccion, diametro, masa, forma):
    positivos(KV=kv, voltaje=v, reducción=reduccion, diámetro=diametro, masa=masa)
    rpm, r, m = kv * v / reduccion, diametro / 2000, masa / 1000
    inercia = m * r * r * {"disco": .5, "barra": 1 / 3, "anillo": 1}[forma]
    w = rpm * math.pi / 30
    return f"{n(inercia * w * w / 2)} J a {n(rpm)} rpm", [f"Punta a {n(w * r)} m/s ({n(w * r * 3.6)} km/h)", f"Inercia {n(inercia * 1e6)} kg·mm²"], \
        "Es sin carga: en la práctica llega al 70-80 %. Pruébala siempre dentro de una caja cerrada y con la batería fuera al tocarla."


@calculo("servo", "Qué servo necesito", "Mecánica", ("peso", "Peso que levanta", "g", "200"), ("brazo", "Largo del brazo", "mm", "80"))
def _servo(peso, brazo):
    positivos(peso=peso, brazo=brazo)
    t = peso / 1000 * brazo / 10
    return f"{n(t * 2)} kg·cm o más", [f"Justo para sostenerlo: {n(t)} kg·cm ({n(t * .0980665)} N·m)", "El doble deja margen para moverlo"], ""


@calculo("pulso", "Ángulo y pulso de servo", "Mecánica", ("angulo", "Ángulo", "", "90"), ("minimo", "Pulso en 0°", "us", "500", "500"), ("maximo", "Pulso en el tope", "us", "2500", "2500"),
         ("recorrido", "Recorrido", "", "180", "180"))
def _pulso(angulo, minimo, maximo, recorrido):
    positivos(recorrido=recorrido, pulso=minimo)
    if maximo <= minimo or not 0 <= angulo <= recorrido:
        raise ValueError("el ángulo tiene que estar dentro del recorrido y el pulso máximo ser mayor que el mínimo")
    us = (minimo + angulo / recorrido * (maximo - minimo)) * 1e6
    return f"{us:.0f} µs", [f"Ciclo útil {n(us / 200, 3)} % a 50 Hz", f"{us / 20000 * 4096:.0f} de 4096 (PCA9685) · {us / 20000 * 65536:.0f} de 65536 (ESP32, 16 bits)"], ""


@calculo("fresa", "Velocidades para la CNC", "Fabricación", ("diametro", "Diámetro de la fresa", "mm", "3.175"), ("filos", "Filos", "", "2", "2"),
         ("material", "Material", ("madera", "mdf", "acrílico", "aluminio", "pcb"), "madera", "madera"), ("tope", "RPM máximas del husillo", "rpm", "10000", "10000"))
def _fresa(diametro, filos, material, tope):
    positivos(diámetro=diametro, filos=filos, rpm=tope)
    corte, viruta, bajada = {"madera": (300, .012, .5), "mdf": (300, .014, .5), "acrílico": (200, .012, .3), "aluminio": (120, .005, .1), "pcb": (150, .005, .05)}[material]
    rpm = min(tope, corte * 1000 / (math.pi * diametro))
    avance = rpm * int(filos) * viruta * diametro
    return f"{rpm:.0f} rpm, avance {avance:.0f} mm/min", [f"Baja {n(bajada * diametro, 2)} mm por pasada", f"Viruta {n(viruta * diametro, 2)} mm por filo"], \
        "Es para arrancar en una CNC pequeña: escucha el corte y sube de a poco. Sujeta bien la pieza y usa gafas."


@calculo("impresion", "Costo de una impresión 3D", "Fabricación", ("gramos", "Filamento", "g", "85"), ("precio", "Precio del kilo", "", "75000", "75000"), ("horas", "Duración", "h", "4", "0"),
         ("watts", "Consumo de la impresora", "W", "120", "120"), ("kwh", "Precio del kWh", "", "900", "900"))
def _impresion(gramos, precio, horas, watts, kwh):
    material, luz = gramos / 1000 * precio, horas / 3600 * watts / 1000 * kwh
    return f"$ {material + luz:,.0f}".replace(",", "."), [f"Filamento $ {material:,.0f}, luz $ {luz:,.0f}".replace(",", ".").replace(". luz", ", luz"), "No cuenta fallos ni desgaste"], ""


@calculo("cable", "Grosor de cable (AWG)", "Electrónica", ("awg", "Calibre AWG", "", "22"), ("i", "Corriente", "A", "3", None), ("largo", "Largo (ida)", "m", "1", None))
def _cable(awg, i, largo):
    if not 0 <= awg <= 40:
        raise ValueError("el calibre va de 0 a 40")
    d = .127 * 92 ** ((36 - awg) / 39)
    area = math.pi * d * d / 4
    detalles = [f"{n(area, 3)} mm² · {n(17.24 / area, 3)} Ω por km"]
    aviso = ""
    if i and largo:
        cae = 2 * largo / 1000 * .01724 / area * i  # ida y vuelta
        detalles.append(f"Con {si(i, 'A')} se pierden {si(cae, 'V')} en el camino")
    if i and i / area > 10:
        aviso = f"Son {n(i / area, 2)} A por mm²: se va a calentar, usa uno más grueso (número menor)."
    return f"{n(d, 3)} mm de cobre", detalles, aviso


@calculo("convertir", "Convertir unidades", "Unidades", ("valor", "Valor con su unidad", "texto", "3/8in"), ("a", "A qué unidad", "texto", "mm"))
def _convertir(valor_, a):
    m = re.fullmatch(r"\s*([+-]?[\d.,/ ]+(?:e[+-]?\d+)?)\s*(\S.*?)\s*", valor_, re.I)
    de, destino = unidad(m[2]) if m else None, unidad(a)
    if not de or not destino:
        raise ValueError("no conozco esa unidad" if m else "escribe el valor con su unidad, como 25mm")
    if de[0] != destino[0]:
        raise ValueError(f"no se puede pasar de {de[0]} a {destino[0]}")
    x = valor(m[1].strip(), "" if de[0] == "temperatura" else de[2])
    if de[0] == "temperatura":
        c = {"°C": x, "K": x - 273.15, "°F": (x - 32) / 1.8}[de[2]]
        final = {"°C": c, "K": c + 273.15, "°F": c * 1.8 + 32}[destino[2]]
    else:
        final = x / destino[1]
    return f"{n(final, 6)} {destino[2].replace('ohm', 'Ω')}", [f"{valor_.strip()} de {de[0]}"], ""


def calcular(clave: str, datos: dict) -> dict:
    """{resultado, detalles, aviso}. ValueError con el motivo dicho para una persona."""
    c = CALCULOS.get(str(clave)) or next((c for k, c in CALCULOS.items() if normal(str(clave)) in (normal(k), normal(c["titulo"]))), None)
    if not c:
        raise ValueError("no conozco ese cálculo. Hay: " + ", ".join(CALCULOS))
    listos, faltan = [], []
    for nombre, etiqueta, u, _, *defecto in c["campos"]:
        dado = datos.get(nombre)
        if dado is None or not str(dado).strip():
            if not defecto:
                faltan.append(etiqueta.lower())
                continue
            dado = defecto[0]
        if dado is None:
            listos.append(None)
        elif isinstance(u, tuple):
            opcion = next((o for o in u if normal(o) == normal(str(dado)).strip()), None)
            if not opcion:
                raise ValueError(f"{etiqueta.lower()} puede ser {', '.join(u)}")
            listos.append(opcion)
        else:
            listos.append(str(dado) if u == "texto" else valor(_sin_miles(dado) if u in MILES or nombre in MILES else dado, u))
    if faltan:
        raise ValueError("falta " + ", ".join(faltan))
    try:
        resultado, detalles, aviso = c["fn"](*listos)
    except (ZeroDivisionError, OverflowError) as e:
        raise ValueError("con esos números no se puede calcular") from e
    return {"titulo": c["titulo"], "resultado": resultado, "detalles": detalles, "aviso": aviso}


def _de_texto(datos) -> dict:
    """«r1=10k, r2=4,7k; vin=5V» o un objeto."""
    if isinstance(datos, dict):
        return datos
    trozos = re.split(r"(?:^|[,;\n])\s*(\w+)\s*[=:]\s*", str(datos or "").strip("{} "))
    return {k: v.strip().strip("\"'") for k, v in zip(trozos[1::2], trozos[2::2])}


SINONIMOS = {"voltaje": "v vin vout vf", "bateria": "v vin capacidad", "fuente": "vin v", "entrada": "vin", "salida": "vout z2 d2", "corriente": "i consumo", "amperaje": "i", "resistencia": "r", "potencia": "p watts",
             "peso": "masa peso gramos", "longitud": "diametro largo brazo", "largo": "diametro largo brazo", "condensador": "c", "capacitor": "c", "tiempo": "horas", "led": "vf i cuantos",
             "calibre": "awg", "unidad": "a", "colores": "dato", "bandas": "dato", "resistencias": "lista", "cantidad": "cuantos", "delta": "sube", "aumento": "sube", "grosor": "cobre", "espesor": "cobre"}


def _cual(k: str, campos: dict, dados: dict) -> str | None:
    """A qué dato se refiere «dientes_salida». Todas sus palabras conocidas tienen que coincidir en uno solo: adivinar cambia el resultado sin que se note."""
    posibles = set(campos)
    entendida = False
    for palabra in re.split(r"[\W_]+", k):
        suyos = {c for c in (palabra, *SINONIMOS.get(palabra, "").split()) if c in campos}
        if len(palabra) > 2 and palabra not in ("del", "que", "con", "por"):
            suyos |= {c for c, f in campos.items() if any(e.startswith(palabra[:7]) for e in re.findall(r"\w+", normal(re.sub(r"\(.*?\)", "", f[1]))))}
        if suyos or palabra in SINONIMOS:
            posibles, entendida = posibles & suyos, True
    libres = [c for c in posibles if c not in dados]
    return libres[0] if entendida and len(libres) == 1 else None


def ordenar(clave: str, datos: dict) -> dict:
    """Los datos como los manda la IA, con los nombres del cálculo. ValueError si algo sobra o viene sin unidad: mejor preguntar que calcular con 0.2 g."""
    campos = {f[0]: f for f in CALCULOS[clave]["campos"]}
    listos = {normal(k): v for k, v in datos.items() if normal(k) in campos}
    for k, v in datos.items():
        k = normal(k)
        if k in campos:
            continue
        suyo = _cual(k, campos, listos)
        if not suyo:
            raise ValueError(f"no conozco el dato «{k}». {_pide(clave)}")
        listos[suyo] = v
    for k, v in listos.items():
        u = campos[k][2]
        if u == "" and (solo := re.match(r"\s*\d+(?:[.,]\d+)*(?![\d.,/]|\s*(?:(?i:mil|millon)\w*|[kKM])\b|\s*(?::|a\s*\d))", str(v))):  # «1oz/ft²» de cobre, «48 dientes», «3S»; no «75 mil» ni «1:3»
            listos[k] = solo[0]
        if not isinstance(u, tuple) and u not in ("", "%", "°C", "texto") and re.fullmatch(r"\s*[\d.,/]+\s*", str(v)):
            raise ValueError(f"«{k}={v}» viene sin unidad: ponla, por ejemplo {k}={v}{u}")
    return listos


def _pide(clave: str) -> str:
    return "Usa " + ", ".join(f"{f[0]}{'?' if len(f) > 4 else ''} ({f[1]}" + (f": {'/'.join(f[2])}" if isinstance(f[2], tuple) else f", {f[2]}" if f[2] not in ("", "texto") else "") + ")" for f in CALCULOS[clave]["campos"])


@herramienta("taller_calcular", "Cuentas exactas de electrónica, baterías, mecánica, CNC e impresión 3D. Úsala siempre en vez de calcular tú. Cálculos y sus datos (los que llevan ? son opcionales): "
             + "; ".join(f"{k}({', '.join(campo[0] + ('?' if len(campo) > 4 else '') for campo in c['campos'])})" for k, c in CALCULOS.items()),
             {"calculo": P("string", "Cuál", enum=list(CALCULOS)), "datos": P("string", "Como «vin=5V, r1=10k, r2=4k7», con sus unidades"),
              "mostrar": P("boolean", "true si quiere la calculadora en pantalla")}, ["calculo"],
             palabras=("resistencia", "divisor", "voltaje", "corriente", "led", "ohm", "condensador", "capacitor", "filtro", "pista", "pcb", "regulador", "bateria", "lipo", "mah",
                       "engranaje", "dientes", "polea", "correa", "torque", "rpm", "servo", "pulso", "rotor", "arma", "fresa", "cnc", "avance", "filamento", "impresion", "awg", "cable",
                       "convierte", "convertir", "equivale", "pulgada", "milimetro", " kv", "energia", "julio", "cuantos mm", "psi", "calculadora", "colores"))
async def taller_calcular(ctx, calculo, datos="", mostrar=False):
    if str(mostrar).lower() == "true":
        await extras.mostrar_pagina(ctx, PAGINA["titulo"], f"/taller#{calculo if calculo in CALCULOS else ''}")
        if not datos:
            return "Le abrí la calculadora."
    try:
        if calculo not in CALCULOS:
            raise ValueError("no conozco ese cálculo. Hay: " + ", ".join(CALCULOS))
        r = await asyncio.to_thread(lambda: calcular(calculo, ordenar(calculo, _de_texto(datos))))
    except ValueError as e:
        falta = f" {_pide(calculo)}" if str(e).startswith("falta") else ""
        return f"No lo calculé: {e}.{falta} Corrige los datos y vuelve a llamar a esta herramienta; no lo calcules por tu cuenta."
    return ". ".join([f"{r['titulo']}: {r['resultado']}", *r["detalles"], *([f"Ojo: {r['aviso']}"] if r["aviso"] else [])])


CUENTA = re.compile(r"\b(ohm|voltio|amperio|miliamperio|resistencias?|led|divisor|condensador|capacitor|pista|regulador|bateria|lipo|mah|engranaje|dientes|polea|correa|torque|rpm|kv|servo|"
                    r"pulso|rotor|barra|fresa|awg|calibre|pulgadas?|milimetros?|psi|julios?|filamento)")
PREGUNTA = re.compile(r"\b(que|cuant[oa]s?|cual|calcula\w*|convierte\w*|equivalen?|a como)\b")


def exige(texto: str) -> str:
    """Una cuenta con números no se contesta de memoria: una IA dijo 0.25 mm de pista para 3 A, y son 1.37."""
    t = normal(texto)
    return "taller_calcular" if CUENTA.search(t) and PREGUNTA.search(t) and re.search(r"\d", t) else ""


def instruccion() -> str:
    return "\nToda cuenta de electrónica, baterías, mecánica, CNC o unidades sale de taller_calcular: no la hagas de memoria."


PAGINA = {"titulo": "Taller", "ruta": "/taller", "icono": "🧮", "que": "Calculadora de electrónica, baterías, engranajes, CNC e impresión.",
          "frases": ["¿Qué resistencia le pongo a un LED azul con 5 voltios?", "¿Qué ancho de pista necesito para 3 amperios?", "¿Cuánto dura una batería de 2000 mAh a 150 mA?"]}
rutas = APIRouter()


@rutas.get("/taller")
async def pagina():
    return FileResponse(config.WEB / "taller.html", headers={"Cache-Control": "no-cache"})


@rutas.get("/api/taller")
async def api_calculos():
    return [{"clave": k, "titulo": c["titulo"], "grupo": c["grupo"], "campos": [
        {"nombre": f[0], "etiqueta": f[1], "unidad": "" if isinstance(f[2], tuple) or f[2] == "texto" else f[2].replace("ohm", "Ω").replace("us", "µs").replace("uF", "µF").replace("kgcm", "kg·cm"),
         "opciones": f[2] if isinstance(f[2], tuple) else [], "texto": f[2] == "texto", "ejemplo": f[3], "opcional": len(f) > 4} for f in c["campos"]]} for k, c in CALCULOS.items()]


@rutas.post("/api/taller/{clave}")
async def api_calcular(clave: str, datos: dict):
    try:
        return await asyncio.to_thread(calcular, clave, datos)
    except ValueError as e:
        return JSONResponse({"error": str(e)[:1].upper() + str(e)[1:] + "."}, 400)
