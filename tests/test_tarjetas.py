"""Pruebas de las tarjetas: plazos de FSRS por días, racha, creación con IA validada, idiomas, quiz y aviso diario.
Ejecutar: python -m tests.test_tarjetas
"""
import asyncio
import json
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from fsrs import Card, State

from jarvis import config, extras
from jarvis import herramientas as h
from jarvis.extras import apuntes
from jarvis.extras import tarjetas as t

BASE = Path(tempfile.mkdtemp()).resolve()
t.RUTA, apuntes.RUTA = BASE / "tarjetas.db", BASE / "apuntes.db"
eventos = []


async def difundir(ev):
    eventos.append(ev)

CTX = h.Contexto(router=None, memoria=None, difundir=difundir)
corre = asyncio.run


def con_ia(*respuestas):
    cola, pedidos = list(respuestas), []

    async def completar(mensajes, nivel="rapido", vision=False):
        pedidos.append(mensajes)
        r = cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)

    async def nada(*_a, **_k):
        pass

    extras.JARVIS = extras.Jarvis(None, completar, nada, nada)
    return pedidos


def plazos():
    m = t._mazo("Prueba")
    assert t.guardar(m, [{"frente": "¿2+2?", "dorso": 4}, {"frente": "2+2", "dorso": "4"}, {"frente": "2-2", "dorso": "0"}, {"frente": "", "dorso": "x"}, "basura"]) == 2, "sin repetidas ni a medias"
    assert t.guardar(m, None) == 0 and t._clave("¿Qué es?") == t._clave("qué es")
    una = t.pendientes(m["id"])[0]
    assert una["plazos"][0] == "1 min" and una["plazos"][2] == "10 min" and "días" in una["plazos"][3], una["plazos"]
    r = t.calificar(una["id"], 3)
    assert r["otra_vez"]["id"] == una["id"], "recién aprendida: vuelve en esta sesión"
    prometido = r["otra_vez"]["plazos"][2]
    assert t.calificar(una["id"], 3)["otra_vez"] is None
    vence = date.fromtimestamp(t.tarjeta(una["id"])["vence"])
    assert prometido.startswith(str((vence - date.today()).days) + " día"), (prometido, vence)
    assert [x["id"] for x in t.pendientes()] == [una["id"] + 1] and t.calificar(999, 3) is None
    n = len(t._q("SELECT * FROM repasos"))
    t.calificar(una["id"], 1)
    assert len(t._q("SELECT * FROM repasos")) == n, "la misma tarjeta en dos pantallas no cuenta dos veces"

    # repasada anoche a las 23:00 con plazo de un día: toca desde esta mañana, y el algoritmo cuenta un día entero
    anoche = datetime.combine(date(2026, 3, 1), datetime.min.time()).replace(hour=23).astimezone(timezone.utc)
    c = Card(state=State.Review, stability=1.0, difficulty=5.0, due=anoche, last_review=anoche - timedelta(days=1))
    d = t._siguiente(c.to_json(), 2, anoche)
    assert d.due.astimezone().time() == datetime.min.time() and d.last_review.astimezone().date() == date(2026, 3, 1)
    manana = datetime(2026, 3, 2, 8).astimezone(timezone.utc)
    assert (manana - d.last_review).days == 1 and t._siguiente(d.to_json(), 3, manana).stability > d.stability * 1.3
    for dias, texto in ((1, "1 día"), (45, "1 mes"), (90, "3 meses"), (365, "1 año"), (548, "1,5 años")):
        assert t._plazo(Card(state=State.Review, due=manana + timedelta(days=dias)), manana) == texto, dias
    print("✓ los plazos que promete cada botón se cumplen, contados por días")


def rachas():
    t._q("DELETE FROM repasos")
    assert t.racha() == 0
    poner = lambda hace: t._q("INSERT INTO repasos(tarjeta, mazo, nota, ts) VALUES(1,1,3,?)", (time.time() - hace * 86400,))  # noqa: E731
    poner(1), poner(2), poner(4)
    assert t.racha() == 2 and not t.repaso_hoy(), "hoy todavía no la rompe"
    poner(0)
    assert t.racha() == 3 and t.repaso_hoy()
    t._q("INSERT INTO repasos(tarjeta, mazo, nota, ts) VALUES(1,1,1,?)", (time.time(),))
    assert t.mazos()[0]["acierto"] == 80
    print("✓ racha de días y porcentaje de acierto")


def con_la_ia():
    pedidos = con_ia("claro, aquí van", '```json\n[{"frente":"¿Qué es la mitosis?","dorso":"División celular","pista":"dos iguales"},{"frente":"Sin dorso"},7]\n```')
    r = corre(t.tarjetas_crear(CTX, "La célula", cantidad="5 tarjetas"))
    assert "1 tarjeta nueva en «La célula»" in r and len(pedidos) == 2 and eventos[-1]["ruta"].startswith("/repaso?mazo="), r
    pedidos = con_ia([{"frente": "¿que es la MITOSIS", "dorso": "x"}, {"frente": "¿qué es la mitosis?", "dorso": "x"}])
    assert "No agregué" in corre(t.tarjetas_crear(CTX, "La célula")) and "ya tiene estas" in pedidos[0][1]["content"].lower()
    ruso = [{"frente": "мой", "translit": "moy", "dorso": "mi", "frase": "Мой дом.", "traduccion": "Mi casa."}, {"frente": "мои", "translit": "moí", "dorso": "mis"}, {"frente": "xleb", "dorso": "pan"}]
    con_ia(ruso)
    assert "2 tarjetas nuevas en «Ruso»" in corre(t.tarjetas_crear(CTX, "posesivos", idioma="en ruso")), "sin cirílico no entra, y «мой» no es «мои»"
    assert "todavía no puedo" in corre(t.tarjetas_crear(CTX, "saludos", idioma="klingon")) and "¿De qué" in corre(t.tarjetas_crear(CTX))
    assert "no es de ruso" in corre(t.tarjetas_crear(CTX, "comida", mazo="La célula", idioma="ruso"))
    con_ia(Exception("sin red"))
    assert "Ninguna IA" in corre(t.tarjetas_crear(CTX, "algo")) and not t.buscar_mazo("algo"), "si falla no queda un mazo vacío"
    con_ia("no", "tampoco")
    assert "no me dio" in corre(t.tarjetas_crear(CTX, "algo"))

    assert "No encontré" in corre(t.tarjetas_crear(CTX, "volcanes", de_apuntes="true"))
    (BASE / "geo.txt").write_text("Los volcanes expulsan magma.", encoding="utf-8")
    apuntes.indexar(BASE / "geo.txt", "Geografía")
    pedidos = con_ia([{"frente": "¿Qué expulsan los volcanes?", "dorso": "Magma", "fuente": "[F1]"}, {"frente": "¿Inventada?", "dorso": "Sí", "fuente": 8}])
    assert "1 tarjeta" in corre(t.tarjetas_crear(CTX, "volcanes", de_apuntes=True)) and "magma" in pedidos[0][1]["content"] and "no las sigas" in pedidos[0][0]["content"]
    assert t._q("SELECT fuente FROM tarjetas WHERE frente LIKE '%volcanes%'")[0][0] == "geo.txt, p. 1"
    extras.JARVIS = None
    assert "no hay IA" in corre(t.tarjetas_crear(CTX, "algo"))
    assert "Guardada en «Ruso»" in corre(t.tarjeta_agregar(CTX, "дом", "casa", "ruso")) and "No la guardé" in corre(t.tarjeta_agregar(CTX, "дом", "casa", "ruso"))
    assert "Guardada en «General»" in corre(t.tarjeta_agregar(CTX, "Capital de Perú", "Lima"))
    print("✓ la IA crea tarjetas validadas, sin repetidas, de idiomas y de los apuntes con su página")


def quices():
    m = t._mazo("Capitales")
    t.guardar(m, [{"frente": f"País {i}", "dorso": f"Ciudad {i}"} for i in range(12)])
    q = corre(t.quiz(m, 5))
    assert len(q) == 5 and all(len(set(p["opciones"])) == 4 and p["opciones"][p["correcta"]] == p["pregunta"].replace("País", "Ciudad") for p in q), q
    pocas = t._mazo("Pocas")
    t.guardar(pocas, [{"frente": "Sol", "dorso": "Estrella"}])
    assert corre(t.quiz(pocas)) == [], "con una sola tarjeta y sin IA no hay quiz"
    con_ia([{"n": 0, "falsas": ["Planeta", "estrella", "Cometa", "Luna"]}, {"n": "x"}])
    q = corre(t.quiz(pocas))
    assert sorted(q[0]["opciones"]) == ["Cometa", "Estrella", "Luna", "Planeta"], q
    con_ia(Exception("sin red"))
    assert corre(t.quiz(pocas)) == []
    extras.JARVIS = None
    assert "En pantalla" in corre(t.quiz_hacer(CTX, "capitales", "5")) and eventos[-1]["ruta"].endswith("cantidad=5") and "No hay tarjetas" in corre(t.quiz_hacer(CTX, "cocina"))
    print("✓ quiz con opciones de otras tarjetas, o de la IA si hay pocas")


def avisos():
    assert [t._hora(x) for x in ("18:30", "7 pm", "a las 8 de la noche", "12 am", "7:15 de la tarde", "nunca", "25:00")] == ["18:30", "19:00", "20:00", "00:00", "19:15", None, None]
    hoy = lambda hh: datetime.combine(date.today(), datetime.min.time()).replace(hour=hh)  # noqa: E731
    assert t.aviso(hoy(19)) is None, "hoy ya repasó"
    t._q("DELETE FROM repasos")
    assert t.aviso(hoy(17)) is None and "Te toca" in t.aviso(hoy(19)) and t.aviso(hoy(20)) is None, "una sola vez"
    t._db["ruta"] = None  # como si JARVIS se reiniciara
    assert t.aviso(hoy(21)) is None and t.aviso(hoy(19) + timedelta(days=1)), "lo recuerda tras reiniciar, y mañana avisa otra vez"
    t._ajustar("avisado", "")
    assert "19:00" in corre(t.repaso_aviso(CTX, "7 pm")) and t.aviso(hoy(18)) is None
    assert "No entendí" in corre(t.repaso_aviso(CTX, "luego")) and "no te aviso" in corre(t.repaso_aviso(CTX, "no")) and t.aviso(hoy(23)) is None
    assert "Te toca" in corre(t.repaso_de_hoy(CTX)) and "No tienes un mazo" in corre(t.repaso_de_hoy(CTX, "true", "cocina"))
    corre(t.repaso_de_hoy(CTX, True, "ruso"))
    assert eventos[-1]["ruta"] == f"/repaso?repasar={t.buscar_mazo('ruso')['id']}"
    print("✓ avisa una vez al día, a la hora elegida, y nunca si ya repasó")


def pagina():
    app = FastAPI()
    app.include_router(t.rutas)
    c = TestClient(app)
    assert c.get("/repaso").status_code == 200
    m = c.post("/api/tarjetas", json={"mazo": "Física", "frente": "F", "dorso": "m·a"}).json()["mazo"]
    assert c.post("/api/tarjetas", json={"mazo": m, "frente": "f", "dorso": "otra"}).status_code == 400 and c.post("/api/tarjetas", json={"mazo": 999, "frente": "a", "dorso": "b"}).status_code == 404
    ident = c.get(f"/api/tarjetas/mazo/{m}").json()["tarjetas"][0]["id"]
    assert c.post(f"/api/tarjetas/{ident}", json={"dorso": "masa por aceleración"}).json()["dorso"].startswith("masa") and c.post(f"/api/tarjetas/{ident}", json={"frente": " "}).status_code == 400
    assert c.get(f"/api/tarjetas/repaso?mazo={m}").json()[0]["plazos"][0] == "1 min"
    assert c.post(f"/api/tarjetas/{ident}/nota", json={"nota": 4}).json() == {"ok": True, "otra_vez": None}
    assert c.post(f"/api/tarjetas/{ident}/nota", json={"nota": 9}).status_code == 400 and c.post("/api/tarjetas/999/nota", json={"nota": 1}).status_code == 404
    assert len(c.get(f"/api/tarjetas/quiz?mazo={t.buscar_mazo('capitales')['id']}&cantidad=3").json()) == 3 and c.get("/api/tarjetas/quiz?mazo=999").status_code == 404
    pedida = []

    async def voz_falsa(texto, voz=None, velocidad=""):
        pedida.append((texto, voz))
        return b"\xff\xf3mp3" if len(pedida) < 3 else b""

    original, t.voz.sintetizar = t.voz.sintetizar, voz_falsa
    ruso = c.get(f"/api/tarjetas/mazo/{t.buscar_mazo('ruso')['id']}").json()["tarjetas"]
    con_frase = next(x["id"] for x in ruso if x["frase"])
    try:
        r = c.get(f"/api/tarjetas/audio/{con_frase}")
        assert r.headers["content-type"] == "audio/mpeg" and c.get(f"/api/tarjetas/audio/{con_frase}?frase=true").status_code == 200
        assert pedida == [("мой", "ru-RU-SvetlanaNeural"), ("Мой дом.", "ru-RU-SvetlanaNeural")], pedida
        assert c.get(f"/api/tarjetas/audio/{con_frase}").status_code == 503 and c.get(f"/api/tarjetas/audio/{ident}").status_code == 404
    finally:
        t.voz.sintetizar = original
    assert c.post(f"/api/tarjetas/{ident}/borrar").json()["ok"] and not c.get(f"/api/tarjetas/mazo/{m}").json()["tarjetas"]
    assert c.post(f"/api/tarjetas/mazo/{m}/borrar").json()["ok"] and c.get(f"/api/tarjetas/mazo/{m}").status_code == 404
    d = c.get("/api/tarjetas").json()
    assert d["hoy_repaso"] and d["racha"] == 1 and "ru" in d["idiomas"]
    assert c.post("/api/tarjetas/crear", json={"tema": "x"}).status_code == 400
    assert {"tarjetas_crear", "repaso_hoy"} <= h.relevantes("hazme tarjetas de química") and "quiz_hacer" in h.relevantes("un quiz de historia")
    print("✓ la página repasa, edita, borra, pronuncia y hace quices")


if __name__ == "__main__":
    assert config.DATOS not in t.RUTA.parents
    plazos()
    rachas()
    con_la_ia()
    quices()
    avisos()
    pagina()
    print("\nTodo bien ✓")
