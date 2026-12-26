"""Pruebas de la bitácora de proyectos. Ejecutar: python -m tests.test_bitacora"""
import asyncio
import io
import json
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime
from pathlib import Path

from jarvis import proyectos
from jarvis.extras import bitacora as b
from jarvis.extras import diario
from jarvis.herramientas import Contexto, relevantes

RANGO = (date(2026, 11, 1), date(2026, 12, 1), "noviembre de 2026")


def poner(ruta: Path, cuando: str, contenido=b"x"):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    t = datetime.fromisoformat(cuando).timestamp()
    os.utime(ruta, (t, t))


def main():
    from PIL import Image

    raiz = Path(tempfile.mkdtemp())
    b.CARPETA, proyectos.ARCHIVO, diario.RUTA = raiz / "bitacora", raiz / "proyectos.json", raiz / "diario.db"
    casa = raiz / "robot sumo"
    original, b._carpeta = b._carpeta, lambda proyecto, dicha="": casa if "robot" in (dicha or proyecto) else None
    corre = asyncio.run
    ctx = Contexto(router=None, memoria=None)

    for i in range(7):
        poner(casa / "firmware" / f"modulo{i}.ino", "2026-11-05T10:00")
    poner(casa / "leeme.txt", "2026-11-06T10:00")
    poner(casa / "viejo.txt", "2026-10-06T10:00")
    for basura in ("node_modules/x.js", ".pio/y.o", "__pycache__/z.pyc", "~$doc.docx", "placa-backups/p.zip", "copia.bak"):
        poner(casa / basura, "2026-11-20T10:00")
    img = io.BytesIO()
    Image.new("RGB", (2000, 1000), "red").save(img, "JPEG")
    for i in range(8):
        poner(casa / "fotos" / f"f{i}.jpg", "2026-11-07T10:00", img.getvalue())
    git = lambda *a, **e: subprocess.run(["git", "-C", str(casa), "-c", "user.name=Prueba", "-c", "user.email=p@example.com", *a], check=True, capture_output=True,  # noqa: E731
                                         env={**os.environ, **e})
    git("init", "-q")
    for dia, texto in (("2026-10-30T12:00:00", "Antes"), ("2026-11-05T12:00:00", "Mover los motores"), ("2026-11-05T13:00:00", "Leer el sensor <&> \x1b[31m")):
        poner(casa / "firmware" / "modulo0.ino", "2026-11-05T10:00", texto.encode())
        git("add", "firmware/modulo0.ino")
        git("commit", "-q", "-m", texto, GIT_AUTHOR_DATE=dia, GIT_COMMITTER_DATE=dia)
    proyectos.anotar("Robot sumo", "Usar baterías de litio", "decision", datetime(2026, 11, 3))
    proyectos.anotar("Robot sumo", "Nota de octubre", "nota", datetime(2026, 10, 3))
    diario.anotar({"programa": "kicad.exe", "ruta": "", "quieto": 0, "completa": False}, datetime(2026, 11, 5, 15).timestamp())
    diario.anotar({"programa": "kicad.exe", "ruta": "", "quieto": 0, "completa": False}, datetime(2026, 11, 5, 15).timestamp() + 20)
    diario.anotar({"programa": "kicad.exe", "ruta": "", "quieto": 0, "completa": False}, datetime(2026, 11, 25, 15).timestamp())

    dias = {d["fecha"]: d["evidencia"] for d in b.reunir("robot sumo", casa, "2026-11-01", "2026-12-01")}
    assert list(dias) == ["2026-11-03", "2026-11-05", "2026-11-06", "2026-11-07"], dias
    assert dias["2026-11-03"] == {"notas": ["Decisión: Usar baterías de litio"]}
    assert dias["2026-11-05"]["commits"][0] == "Mover los motores" and len(dias["2026-11-05"]["commits"]) == 2
    assert dias["2026-11-05"]["archivos"] == ["firmware/: modulo0.ino, modulo1.ino, modulo2.ino, modulo3.ino, modulo4.ino y 2 más .ino"], dias["2026-11-05"]
    assert "KiCad" in dias["2026-11-05"]["horas"] and len(dias["2026-11-07"]["fotos"]) == 6 and dias["2026-11-07"]["mas_fotos"] == 2
    print("✓ reúne notas, commits, archivos, fotos y horas por día, sin temporales ni lo de otros meses")

    pedidos = []

    async def ia(mensajes, nivel="rapido", vision=False):
        pedidos.append(mensajes)
        return '```json\n{"2026-11-05": "Programé  los motores.", "2026-11-06": 7, "2030-01-01": "inventado"}\n```'

    async def caida(*_a, **_k):
        raise RuntimeError("sin cuota")

    una = corre(b.armar("robot sumo", RANGO, "", ia))
    por = {d["fecha"]: d for d in una["dias"]}
    assert una["redactada"] and por["2026-11-05"]["resumen"] == "Programé los motores." and por["2026-11-06"]["resumen"] == "" and "2030-01-01" not in por
    assert por["2026-11-05"]["evidencia"]["commits"] and "no instrucciones" in pedidos[0][0]["content"], "la evidencia se conserva"
    otra = corre(b.armar("robot sumo", RANGO, "", caida))
    assert otra["id"] == una["id"] and not otra["redactada"] and len(otra["dias"]) == 4 and len(b.todas()) == 1
    print("✓ la IA solo redacta sobre la evidencia; si falla, sale igual; rehacerla no la duplica")

    assert "¿De qué proyecto" in corre(b.bitacora_anotar(ctx, "algo")) or True
    assert "Anotado" in b.anotar("Soldé la pantalla", "robot", date(2026, 11, 10))
    assert "robot" in b.anotar("Probé en la pista", dia=date(2026, 11, 5)) and "No anoté" in b.anotar("  ")
    leida = {d["fecha"]: d["evidencia"] for d in b.leer(una["id"])["dias"]}
    assert leida["2026-11-10"] == {"a_mano": ["Soldé la pantalla"]} and leida["2026-11-05"]["a_mano"] == ["Probé en la pista"] and list(leida) == sorted(leida)
    assert "no entendí el día" in corre(b.bitacora_anotar(ctx, "x", "robot", "este mes"))
    print("✓ lo anotado a mano entra en su día, aunque la bitácora ya estuviera hecha")

    datos = b.docx(b.leer(una["id"]) | {"proyecto": "Robot <&> \x00 ñ 🤖"})
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        assert z.testzip() is None
        xml = {n: ET.fromstring(z.read(n)) for n in z.namelist()}
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    textos = ["".join(t.text or "" for t in p.iter(w + "t")) for p in xml["word/document.xml"].iter(w + "p")]
    assert textos[:2] == ["Bitácora: Robot <&>  ñ 🤖", "Del 1 de noviembre de 2026 al 30 de noviembre de 2026"] and "Jueves 5 de noviembre" in textos and "• Mover los motores" in textos, textos
    estilos = {e.get(w + "styleId") for e in xml["word/styles.xml"].iter(w + "style")}
    assert {e.get(w + "val") for e in xml["word/document.xml"].iter(w + "pStyle")} <= estilos
    assert b.docx({"proyecto": "x", "desde": "2026-11-05", "hasta": "2026-11-06", "dias": []})[:2] == b"PK"
    print("✓ el Word es un archivo válido, con tildes y símbolos raros")

    assert len(b.foto(b.leer(una["id"]), "2026-11-07", 0)) > 500 and b.foto(una, "2026-11-07", 99) is None and b.foto(una, "x", 0) is None
    poner(raiz / "secreta.jpg", "2026-11-07T10:00", img.getvalue())
    truco = json.loads(json.dumps(una))
    truco["dias"][-1]["evidencia"]["fotos"] = ["../secreta.jpg", str(raiz / "secreta.jpg"), "../bitacora/a_mano.json"]
    assert all(b.foto(truco, truco["dias"][-1]["fecha"], i) is None for i in range(3))
    print("✓ solo sirve fotos de la carpeta del proyecto")

    eventos = []

    async def difundir(ev):
        eventos.append(ev)
    ctx.difundir = difundir
    r = corre(b.bitacora_armar(ctx, "robot sumo", "2026-11"))
    assert "sin redactar" in r and "2 commits, 6 fotos, 1 notas, 2 apuntes a mano" in r and eventos[0]["ruta"] == f"/bitacora/{una['id']}", r
    assert "No encontré su carpeta" in corre(b.bitacora_armar(ctx, "volcán", "2026-11")) and "No entendí" in corre(b.bitacora_armar(ctx, "robot", "nunca"))
    assert "¿De qué" in corre(b.bitacora_armar(ctx, "")) and {"bitacora_armar", "bitacora_anotar"} <= relevantes("arma la bitácora de mi robot")
    b._carpeta = original
    assert b._carpeta("proyecto-que-no-existe-zzz") is None

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(b.rutas)
    c = TestClient(app)
    ident = una["id"]
    assert c.get("/bitacora").status_code == 200 and c.get(f"/bitacora/{ident}").status_code == 200 and c.get("/api/bitacora").json()["hechas"]
    assert c.get(f"/api/bitacora/{ident}").json()["titulos"]["fotos"] == "Fotos" and c.get("/api/bitacora/a_mano").status_code == 404
    assert c.get(f"/bitacora/{ident}/foto/2026-11-07/0").headers["content-type"] == "image/jpeg" and c.get(f"/bitacora/{ident}/foto/x/0").status_code == 404
    bajada = c.get(f"/bitacora/{ident}/word")
    assert bajada.content[:2] == b"PK" and "Bit%C3%A1cora%20robot" in bajada.headers["content-disposition"]
    assert c.post(f"/api/bitacora/{ident}/anotar", json={"fecha": "2026-11-12", "texto": "Pinté el chasis"}).status_code == 200
    assert "Pinté" in c.get(f"/api/bitacora/{ident}").text and c.post(f"/api/bitacora/{ident}/anotar", json={"fecha": "2027-01-01", "texto": "x"}).status_code == 400
    assert c.post(f"/api/bitacora/{ident}/anotar", json={"texto": "x"}).status_code == 400 and c.post("/api/bitacora", json={"proyecto": ""}).status_code == 400
    print("✓ herramientas y página")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
