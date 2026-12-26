"""Grabar la clase: trozos, transcripción, apuntes, tareas y qué pasa si no hay internet. Sin micrófono ni IA real.
Ejecutar: python -m tests.test_clase
"""
import asyncio
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import sounddevice
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import calendario, config, extras, herramientas
from jarvis.extras import apuntes, clase, tiempos

TMP = Path(tempfile.mkdtemp())
clase.CARPETA, tiempos.ARCHIVO, calendario.ARCHIVO, clase.TROZO = TMP / "clases", TMP / "t.json", TMP / "c.json", 4
for nombre in ("ARCHIVO", "RUTA", "BASE"):
    if hasattr(apuntes, nombre):
        setattr(apuntes, nombre, TMP / "apuntes.db")
APUNTES = {"titulo": "Leyes de Newton", "resumen": "Se vio la segunda ley.", "puntos": ["F = m·a", " "], "preguntas": ["¿Qué es la inercia?"],
           "tareas": [{"texto": "Ejercicios 1 al 5", "fecha": "2026-03-10"}, {"texto": "Leer", "fecha": "el viernes"}, "basura", {"texto": ""}]}
avisos, oidos, flujos = [], [], []
red = {"stt": True, "ia": True}
malos = set()  # audios que el servicio rechaza siempre


async def transcribir(audio, nombre, pista=""):
    if not red["stt"] or nombre in malos:
        raise OSError("sin red")
    oidos.append((nombre, pista))
    return f"parte {nombre.rsplit('_', 1)[1][0]}"


async def completar(mensajes, *_):
    if not red["ia"]:
        raise OSError("sin red")
    completar.pidio = mensajes
    completar.veces += 1
    if completar.dice:
        return completar.dice(mensajes[1]["content"])
    return "Claro:\n```json\n" + json.dumps(APUNTES) + "\n```"


completar.veces, completar.dice = 0, None


async def avisar(texto, forzar=False):
    avisos.append(texto)


def tono(segundos, fuerza=3000):
    return (np.sin(np.arange(int(clase.HZ * segundos)) / 5) * fuerza).astype(np.int16)


class Flujo:
    def __init__(self, callback, **_):
        self.callback, self.abierto = callback, True

    def start(self):
        pass

    def stop(self):
        self.abierto = False

    close = stop

    def suena(self, x):
        for i in range(0, len(x), clase.HZ // 4):
            self.callback(x[i:i + clase.HZ // 4].tobytes(), 0, None, None)


async def main():
    extras.JARVIS = extras.Jarvis(None, completar, avisar, None, transcribir)
    sounddevice._terminate = sounddevice._initialize = lambda: None
    sounddevice.RawInputStream = lambda **k: flujos.append(Flujo(**k)) or flujos[-1]
    uso = SimpleNamespace(difundir=None)
    assert "No estoy grabando" in await clase.clase_grabar(uso, "terminar")
    assert "Grabando la clase de física" in await clase.clase_grabar(uso, "empezar", "física")
    assert "Ya estoy" in await clase.clase_grabar(uso, "empezar") and tiempos.lista()[0]["nombre"] == "● Grabando física"
    g = clase._grabador
    flujos[0].suena(np.concatenate([tono(3), tono(0.25, 5), tono(1.5)]))
    ruta = g.soltar()
    with wave.open(str(ruta)) as w:
        assert w.getnframes() / clase.HZ == 3, "corta en la pausa, no a mitad de palabra"
    assert g.soltar() is None, "lo que sobra espera a completar otro trozo"
    assert await clase._a_texto(g.ident, 0, ruta) and not ruta.exists(), "con el texto listo, el audio se borra"
    assert "Clase de física" in oidos[0][1]
    assert "dejé de grabar" in await clase.clase_grabar(uso, "terminar") and not flujos[0].abierto and not tiempos.lista()
    await asyncio.gather(*clase._tareas)
    c = clase.leer(g.ident)
    assert c["estado"] == "lista" and clase.transcripcion(c) == "parte 0 parte 1" and "parte 0 parte 1" in completar.pidio[1]["content"]
    assert c["apuntes"]["puntos"] == ["F = m·a"] and [(t["texto"], t["fecha"]) for t in c["apuntes"]["tareas"]] == [("Ejercicios 1 al 5", "2026-03-10"), ("Leer", "")]
    assert avisos == ["Tus apuntes de física están listos, con 2 tareas."] and not list(clase.CARPETA.glob("*_*"))
    assert "Ejercicios 1 al 5" in await clase.clases_ver(uso, "física") and "No tengo" in await clase.clases_ver(uso, "química")
    assert any("segunda ley" in t["texto"] for t in apuntes.buscar("segunda ley", "física")), "se le puede preguntar en «Mis apuntes»"
    print("✓ graba, transcribe por trozos, borra el audio y deja apuntes y tareas")

    red.update(stt=False)
    await clase.empezar_pc("química")
    flujos[1].suena(tono(2))
    ident = clase._grabador.ident
    await clase.terminar_pc()
    await asyncio.gather(*clase._tareas)
    assert clase.leer(ident)["estado"] == "pendiente" and list(clase.CARPETA.glob(f"{ident}_*.wav")), "sin internet, el audio no se pierde"
    red.update(stt=True, ia=False)
    await clase.terminar(ident)
    assert clase.leer(ident)["estado"] == "pendiente" and clase.transcripcion(clase.leer(ident))
    red.update(ia=True)
    await clase.terminar(ident)
    assert clase.leer(ident)["estado"] == "lista"
    await clase.empezar_pc()
    flujos[2].suena(tono(3, 20))
    mudo = clase._grabador.ident
    await clase.terminar_pc()
    await asyncio.gather(*clase._tareas)
    assert clase.leer(mudo)["estado"] == "vacia" and "no se oyó" in avisos[-1]
    print("✓ sin internet o sin IA lo guarda y lo reintenta; el silencio no se vuelve texto inventado")

    vigila = asyncio.create_task(clase.tarea(extras.JARVIS))
    await clase.empezar_pc("arte")
    tiempos.cambiar(tiempos.lista()[0], "cancelar")
    fin = time.time() + 5
    while clase._grabador and time.time() < fin:
        await asyncio.sleep(0.05)
    assert not clase._grabador and not flujos[3].abierto, "quitarla de la isla también deja de grabar"
    vigila.cancel()
    await terminadas()
    print("✓ quitarla de la isla apaga el micrófono")


# El script de la página en Node, con un micrófono y un servidor de mentira: caido = lo que responde (0 sin red), y la pista se puede cortar
PAGINA = r"""
const nodos = {}, nodo = () => ({ style: {}, append() {}, replaceChildren() {}, setAttribute() {}, textContent: "", value: "", hidden: false, disabled: false });
const document = { querySelector: (s) => (nodos[s] = nodos[s] || nodo()), createElement: nodo, addEventListener() {}, hidden: true };
const location = { search: "", hash: "" }, window = { addEventListener() {}, MediaRecorder: 1 };
let sinLista = false, caido = 200, tercas = 0, subidos = [], fin = 0, pistas = [], abiertos = 0;
const navigator = { mediaDevices: { getUserMedia: async () => { const p = { readyState: "live", muted: false, stop() { p.readyState = "ended"; } }; pistas.push(p); return { getTracks: () => [p] }; } }, wakeLock: { request: async () => ({ release() {} }) } };
window.AudioContext = class { createAnalyser() { return { getByteTimeDomainData() {} }; } createMediaStreamSource() { return { connect() {} }; } close() {} };
class MediaRecorder {
  static isTypeSupported() { return true; }
  constructor(f) { this.f = f; this.state = "inactive"; }
  start() { if (this.f.getTracks()[0].readyState === "ended") throw new Error("NotSupportedError"); this.state = "recording"; abiertos++; MediaRecorder.vivo = this; }
  stop() { if (this.state === "inactive") return; this.state = "inactive"; setTimeout(() => { this.ondataavailable({ data: new Blob(["x"], { type: "audio/webm" }) }); this.onstop(); }, MediaRecorder.tarda || 0); }
}
const fetch = async (ruta) => {
  const m = /audio\/(\d+)$/.exec(ruta), termina = ruta.endsWith("/terminar");
  if (m || termina) { if (!caido) throw new TypeError("sin red"); if (caido !== 200) return { ok: false, status: caido, json: async () => { throw 1; } }; }
  if (sinLista && ruta === "/api/clases") throw new TypeError("sin red");
  if (m) subidos.push(+m[1]);
  if (termina && tercas-- > 0) return { ok: false, status: 502, json: async () => ({}) };
  if (termina) fin++;
  return { ok: true, status: 200, json: async () => (ruta === "/api/clases" ? Object.assign([], { id: "c" }) : {}) };
};
const dormir = (ms) => new Promise((r) => setTimeout(r, ms)), igual = (a, b, que) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.error(que, a, b); process.exit(1); } };
//SCRIPT
(async () => {
  for (const estado of [502, 401, 0]) {
    caido = estado; subidos = []; fin = 0;
    await empezar(); await dormir(250);
    igual(g.cola.length > 1 && /esperando/.test(nodos["#subida"].textContent), true, "no guarda los trozos con " + estado);
    caido = 200; await dormir(150); caido = estado; tercas = 2; const n = g.n; terminar(); await dormir(100); igual(fin, 0, "se rindió al terminar"); caido = 200; await dormir(700);
    igual([subidos, fin, g], [[...Array(n).keys()], 1, null], "perdió audio con " + estado);
  }
  caido = 409; await empezar(); await dormir(120); igual(g.cola.length <= 1, true, "insiste con lo que ya no se acepta"); caido = 200; await terminar();
  subidos = []; fin = 0; await empezar(); await dormir(20); const antes = pistas.length;
  pistas.at(-1).stop(); MediaRecorder.vivo.stop(); await dormir(60);
  igual([pistas.length, g.cortado, MediaRecorder.vivo.state], [antes + 1, false, "recording"], "no volvió a abrir el micrófono");
  pistas.at(-1).muted = true; await dormir(200); igual(/silencio/.test(nodos["#corte"].textContent), true, "no avisa del silencio");
  const oye = navigator.mediaDevices.getUserMedia; navigator.mediaDevices.getUserMedia = async () => { throw 1; };
  pistas.at(-1).stop(); MediaRecorder.vivo.stop(); await dormir(200); igual(/Se cortó/.test(nodos["#corte"].textContent), true, "no avisa del corte");
  await terminar(); igual([fin, g], [1, null], "Terminar quedó pegado"); navigator.mediaDevices.getUserMedia = oye;
  subidos = []; await empezar(); await dormir(10); MediaRecorder.tarda = 900; const ultimo = g.n; await terminar(); igual(subidos.length >= ultimo, true, "perdió el último trozo");
  await dormir(20); sinLista = true; await cargar(); igual(/Sin conexión/.test(nodos["#error"].textContent), true, "no avisa que no hay conexión");
  sinLista = false; await cargar(); igual(nodos["#error"].textContent, "", "sigue diciendo que no hay conexión");
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
"""


def pagina_del_celular():
    if not shutil.which("node"):
        return print("- sin Node no se prueba la página que graba")
    guion = (config.RAIZ / "web" / "clases.html").read_text(encoding="utf-8").split("<script>")[1].split("</script>")[0]
    guion = guion.replace('"use strict";', "").replace("TROZO = 120000", "TROZO = 50").replace("espera(3000)", "espera(15)").replace("espera(400)", "espera(5)")
    archivo = TMP / "pagina.js"
    archivo.write_text(PAGINA.replace("//SCRIPT", guion), encoding="utf-8")
    r = subprocess.run(["node", str(archivo)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    print("✓ el celular no bota audio si JARVIS se cae, y si se corta el micrófono avisa, lo reabre y deja terminar")


async def espera(cumple, segundos=8):
    fin = time.time() + segundos
    while not cumple():
        assert time.time() < fin, "no pasó a tiempo"
        await asyncio.sleep(0.02)


def con_texto(materia, origen="celular", **mas):
    c = {**clase.nueva(materia, origen), "textos": {"0": "hola"}, **mas}
    clase._guardar(c)
    return c["id"]


async def terminadas():
    while clase._tareas:
        await asyncio.gather(*clase._tareas)
        await asyncio.sleep(0)  # si ya habían terminado, gather no suelta el turno y nunca salen de la lista: se quedaba girando aquí


async def vueltas():
    """Un rato de tarea(): al arrancar revisa las clases."""
    v = asyncio.create_task(clase.tarea(extras.JARVIS))
    await asyncio.sleep(0.05)
    await terminadas()
    v.cancel()
    await asyncio.gather(v, return_exceptions=True)


async def cortes():
    flujos.clear()
    clase.TROZO = 120
    await clase.empezar_pc("cálculo")
    ident, viejo = clase._grabador.ident, clase._grabador
    flujos[0].suena(tono(25))
    assert viejo.soltar() is None and list(clase.CARPETA.glob(f"{ident}_0.parcial")), "lo que va en memoria se vuelca cada 10 s"
    clase._grabador = tiempos._lista = None  # se reinició JARVIS
    await vueltas()
    g = clase._grabador
    assert g and g is not viejo and (g.ident, g.n) == (ident, 1) and len(flujos) == 2 and len(tiempos.lista()) == 1, "sigue grabando la misma clase"
    with wave.open(str(clase.CARPETA / f"{ident}_0.wav")) as w:
        assert w.getnframes() == 25 * clase.HZ
    flujos[1].suena(tono(2))
    await vueltas()
    assert (clase.CARPETA / f"{ident}_1.wav").exists(), "al cerrarse JARVIS, lo que queda en memoria va a disco"

    g.oido -= 10  # el micrófono dejó de entregar audio
    v = asyncio.create_task(clase.tarea(extras.JARVIS))
    await espera(lambda: len(flujos) == 3)
    assert clase._grabador is g and g.ident == ident, "se vuelve a abrir sin perder la numeración"
    g.oido, g.probado = time.time() - 700, time.time() - 701  # el PC estuvo suspendido: primero se intenta abrir
    await espera(lambda: len(flujos) == 4)
    assert clase._grabador is g, "al despertar el PC no se da la clase por terminada sin probar el micrófono"
    g.probado = time.time() - 60
    await espera(lambda: not clase._grabador)
    await espera(lambda: any("Se cortó el micrófono" in a for a in avisos))
    v.cancel()
    await terminadas()
    assert clase.leer(ident)["estado"] == "lista" and clase.transcripcion(clase.leer(ident)) == "parte 0 parte 1" and not tiempos.lista()

    await clase.empezar_pc("cálculo")
    ident = clase._grabador.ident
    clase._guardar({**clase.leer(ident), "inicio": time.time() - 5 * 3600, "textos": {"0": "hola"}})
    clase._grabador = None
    await vueltas()
    assert not clase._grabador and not tiempos.lista() and clase.leer(ident)["estado"] == "lista" and any("cuando JARVIS se cerró" in a for a in avisos)

    await clase.empezar_pc("dibujo")
    g, soltar = clase._grabador, clase._grabador.soltar
    g.soltar = lambda todo=False: time.sleep(0.2) or soltar(todo)
    flujos[-1].suena(tono(1))
    t = asyncio.create_task(clase.terminar_pc())
    await asyncio.sleep(0.05)
    t.cancel()  # JARVIS se cierra justo mientras termina
    await asyncio.gather(t, return_exceptions=True)
    assert not tiempos.lista(), "no deja en la isla un «Grabando» que ya no graba"
    await espera(lambda: (clase.CARPETA / f"{g.ident}_0.wav").exists())
    await vueltas()
    assert clase.leer(g.ident)["estado"] == "lista"

    leyendo = True

    def lector():  # la página pidiendo la lista mientras tanto
        while leyendo:
            clase.leer(g.ident)
    hilo = threading.Thread(target=lector)
    hilo.start()
    try:
        for n in range(200):
            clase._cambiar(g.ident, fin=n)
            assert clase.leer(g.ident)["fin"] == n, "un cambio no se pierde porque otro la esté leyendo"
    finally:
        leyendo = False
        hilo.join()
    with open(clase.CARPETA / f"{g.ident}.json", "rb") as f:  # el respaldo o el antivirus
        threading.Timer(0.2, f.close).start()
        clase._cambiar(g.ident, fin=5)
    assert clase.leer(g.ident)["fin"] == 5
    clase.TROZO = 4
    print("✓ si JARVIS se reinicia sigue grabando la misma clase, y si el micrófono se cae lo reabre o avisa")


async def reintentos():
    malo = con_texto("griego")
    (clase.CARPETA / f"{malo}_1.webm").write_bytes(b"x")
    malos.add(f"{malo}_1.webm")
    otra = con_texto("latín", estado="pendiente")
    antes, veces = len(avisos), completar.veces
    red["stt"] = False
    for _ in range(7):
        await clase.terminar(malo)
    assert not clase.leer(malo).get("ilegibles"), "sin red no se culpa al audio"
    red["stt"] = True
    for _ in range(4):
        await clase.terminar(malo)
    assert clase.leer(malo)["estado"] == "pendiente" and len(avisos) == antes + 1 and completar.veces == veces + 1, "ni repite el aviso ni gasta IA"
    assert clase.leer(malo)["proximo"] > time.time() + 3600, "cada vez espera más"
    await vueltas()
    assert clase.leer(otra)["estado"] == "lista", "una que no sale no tapa a las demás"
    await clase.terminar(malo)
    c = clase.leer(malo)
    assert c["estado"] == "lista" and (clase.CARPETA / f"{malo}_1.webm").exists() and "No pude entender 1 parte" in clase._publica(c)["nota"], "se cierra sin borrar el audio"

    largo = con_texto("historia", textos={"0": "a" * 14000, "1": "b" * 5000})
    mala = lambda texto: "no sé" if "bbbb" in texto else json.dumps(APUNTES)  # noqa: E731
    completar.dice = mala
    await clase.terminar(largo)
    assert clase.leer(largo)["estado"] == "pendiente", "un pedazo sin resumir no se calla"
    veces = completar.veces
    await clase.terminar(largo)
    assert completar.veces == veces + 2, "lo que ya salió no se vuelve a pedir"
    await clase.terminar(largo)
    assert clase.leer(largo)["estado"] == "lista" and "parte 2 de 2" in clase._publica(clase.leer(largo))["nota"]
    completar.dice = None
    assert clase._objeto(r'{"puntos": ["$\sum x$ y $\frac{a}{b}$", "c\\d", "e\nf"]}') == {"puntos": [r"$\sum x$ y $\frac{a}{b}$", "c\\d", "e\nf"]}

    assert clase._objeto(r'{"puntos": ["$\frac{a}{b}$ y $\times$"]}') == {"puntos": [r"$\frac{a}{b}$ y $\times$"]}, "una fórmula sola tampoco se daña"

    borrada = con_texto("geografía")
    suelta = asyncio.Event()

    async def lenta(*_):
        await suelta.wait()
        return json.dumps(APUNTES)
    extras.JARVIS.completar = lenta
    t = asyncio.create_task(clase.terminar(borrada))
    await asyncio.sleep(0.05)
    await clase.borrar(borrada)
    suelta.set()
    await t
    extras.JARVIS.completar = completar
    assert not list(clase.CARPETA.glob(f"{borrada}*")) and "geografía" not in str(avisos), "borrada es borrada"

    ids = [con_texto("orden", inicio=time.time() + n, estado="lista") for n in range(8)]
    assert [c["id"] for c in clase.todas()][:8] == ids[::-1], "la más reciente primero"
    print("✓ reintenta sin repetir avisos ni gastar IA, no calla lo que falta, y lo borrado no vuelve")


def celular_cortado():
    api = FastAPI()
    api.include_router(clase.rutas)
    with TestClient(api) as c:
        sube = lambda i, n: c.post(f"/api/clases/{i}/audio/{n}", files={"audio": ("t.webm", b"x", "audio/webm")}).status_code  # noqa: E731
        viva, sola = con_texto("viva", inicio=time.time() - 1800, ultimo=time.time() - 60), con_texto("sola", inicio=time.time() - 1800)
        c.portal.call(vueltas)
        assert clase.leer(viva)["estado"] == "grabando", "reiniciar JARVIS no le cierra la clase al celular"
        assert clase.leer(sola)["estado"] == "lista", "si el celular se fue, los apuntes salen solos"
        assert sube(sola, 1) == 200 and clase.leer(sola)["estado"] == "grabando", "vuelve con trozos en cola: se reciben"
        c.portal.call(terminadas)
        c.post(f"/api/clases/{sola}/terminar", json={})
        c.portal.call(terminadas)
        assert clase.transcripcion(clase.leer(sola)) == "hola parte 1" and clase.leer(sola)["estado"] == "lista" and sube(sola, 2) == 409
        c.post(f"/api/clases/{viva}/terminar", json={"abierta": True})
        c.portal.call(terminadas)
        assert clase.leer(viva)["estado"] == "lista" and sube(viva, 1) == 200, "sacar los apuntes desde otro sitio no deja fuera la cola del celular"
        c.portal.call(terminadas)

        ident = con_texto("arte", estado="lista", apuntes={**clase._validos(APUNTES)})
        agenda = lambda **d: c.post(f"/api/clases/{ident}/agendar", json=d)  # noqa: E731
        assert agenda(tarea=1).status_code == 400 and not clase.leer(ident)["apuntes"]["tareas"][1]["agendada"], "sin fecha, la pide"
        assert "9 de marzo" in agenda(tarea=1, fecha="2026-03-09").json()["texto"]
        agregar, calendario.agregar = calendario.agregar, lambda *_: "Ya hay 400 cosas en el calendario; quita alguna primero."
        assert agenda(tarea=0).status_code == 409 and not clase.leer(ident)["apuntes"]["tareas"][0]["agendada"], "si no cupo, no dice que sí"
        calendario.agregar = agregar
        clase._guardar({**clase.leer(ident), "textos": {"0": "otra cosa"}})
        c.portal.call(clase.terminar, ident)
        assert [t["agendada"] for t in clase.leer(ident)["apuntes"]["tareas"]] == [True, False], "rehacer los apuntes no olvida lo anotado"
    print("✓ el celular que se corta puede volver, y el calendario dice la verdad")


def paginas():
    api = FastAPI()
    api.include_router(clase.rutas)
    with TestClient(api) as c:
        ident = c.post("/api/clases", json={"materia": "historia"}).json()["id"]
        buf = io.BytesIO(b"\x1aE\xdf\xa3 audio webm")
        assert c.post(f"/api/clases/{ident}/audio/0", files={"audio": ("t.webm", buf, "audio/webm")}).status_code == 200
        assert c.post(f"/api/clases/{ident}/audio/1", files={"audio": ("t.webm", b"", "audio/webm")}).status_code == 413
        assert c.post(f"/api/clases/{ident}/terminar", json={}).status_code == 200
        fin = time.time() + 5
        while c.get(f"/api/clases/{ident}").json()["estado"] != "lista":
            assert time.time() < fin, c.get(f"/api/clases/{ident}").json()
            time.sleep(0.05)
        assert c.post(f"/api/clases/{ident}/audio/2", files={"audio": ("t.webm", b"x", "audio/webm")}).status_code == 409, "terminada no recibe más audio"
        assert c.get(f"/api/clases/{ident}").json()["transcripcion"] == "parte 0"
        for _ in range(2):
            c.post(f"/api/clases/{ident}/agendar", json={"tarea": 0})
        assert len([i for i in json.loads(calendario.ARCHIVO.read_text(encoding="utf-8")) if "Ejercicios" in str(i)]) == 1, "no se anota dos veces"
        assert c.post(f"/api/clases/{ident}/agendar", json={"tarea": 40}).status_code == 404
        assert c.get("/api/clases/..%2f..%2fsecreto").status_code == 404 and c.post("/api/clases/nada/borrar").status_code == 404
        assert c.get("/clases").status_code == 200
        c.post(f"/api/clases/{ident}/borrar", json={})
        assert not list(clase.CARPETA.glob(f"{ident}*"))
    print("✓ desde el celular: sube los trozos, agenda una sola vez y se puede borrar")


if __name__ == "__main__":
    assert herramientas.HERRAMIENTAS["clase_grabar"]["delicada"]
    terminate = sounddevice._terminate
    try:
        asyncio.run(main())
        asyncio.run(cortes())
    finally:
        sounddevice._terminate = terminate  # al salir, sounddevice lo llama hasta que cierre de verdad
    asyncio.run(reintentos())
    celular_cortado()
    pagina_del_celular()
    paginas()
