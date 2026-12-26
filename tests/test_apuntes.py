"""Pruebas de «Mis apuntes»: leer documentos, buscar sin importar tildes y responder solo con lo que dicen, con archivo y página.
Ejecutar: python -m tests.test_apuntes
"""
import asyncio
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis import archivos, config, extras
from jarvis import herramientas as h
from jarvis.extras import apuntes as a

BASE = Path(tempfile.mkdtemp()).resolve()
a.RUTA, a.COPIAS = BASE / "apuntes.db", BASE / "copias"
archivos.CARPETA, archivos.INDICE = BASE / "archivos", BASE / "archivos" / "indice.json"
CTX = h.Contexto(router=None, memoria=None)
corre = asyncio.run


def pdf(ruta: Path, paginas: list[str], clave: str = ""):
    """PDF mínimo con texto de verdad (pypdf lee, pero no dibuja letras)."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    w = PdfWriter()
    for texto in paginas:
        p = w.add_blank_page(600, 800)
        fuente = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                   NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
        p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(fuente)})})
        s = DecodedStreamObject()
        s.set_data(b"BT /F1 12 Tf 40 700 Td (" + texto.encode("cp1252") + b") Tj ET")
        p[NameObject("/Contents")] = w._add_object(s)
    if clave:
        w.encrypt(clave)
    w.write(ruta)


def docx(ruta: Path, cuerpo: str):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"<w:document {w}><w:body>{cuerpo}</w:body></w:document>")


class IA:
    """Contesta lo que se le ponga en cola y anota qué le pidieron."""
    def __init__(self, *respuestas):
        self.cola, self.pedidos = list(respuestas), []

    async def completar(self, mensajes, nivel="rapido", vision=False):
        self.pedidos.append(mensajes)
        r = self.cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def con_ia(*respuestas) -> IA:
    ia = IA(*respuestas)

    async def nada(*_a, **_k):
        pass

    extras.JARVIS = extras.Jarvis(None, ia.completar, nada, nada)
    return ia


def falla(ruta) -> str:
    try:
        a.texto_de(ruta)
    except ValueError as e:
        return str(e)
    raise AssertionError(f"{ruta} debía fallar")


def lectura(carpeta: Path):
    pdf(carpeta / "biologia.pdf", ["La célula es la unidad básica de la vida.", "La mitosis produce dos células hijas idénticas."])
    pdf(carpeta / "cerrado.pdf", ["secreto"], clave="abc")
    p = "<w:p><w:r>{}<w:t>{}</w:t></w:r></w:p>"
    docx(carpeta / "historia.docx", p.format("", "La imprenta de Gutenberg.") + p.format("<w:lastRenderedPageBreak/>", "La revolución industrial empezó en Inglaterra."))
    (carpeta / "física.txt").write_bytes("La aceleración de la gravedad es 9,8 m/s².".encode("cp1252"))
    assert a.texto_de(carpeta / "biologia.pdf")[1] == (2, "La mitosis produce dos células hijas idénticas.")
    assert [n for n, _ in a.texto_de(carpeta / "historia.docx")] == [1, 2]
    assert "aceleración" in a.texto_de(carpeta / "física.txt")[0][1], "también los .txt viejos de Windows"
    assert "contraseña" in falla(carpeta / "cerrado.pdf")
    (BASE / "roto.pdf").write_bytes(b"%PDF-1.4 basura")
    (BASE / "roto.docx").write_bytes(b"no es zip")
    assert "dañado" in falla(BASE / "roto.pdf") and "dañado" in falla(BASE / "roto.docx") and "solo leo" in falla(BASE / "x.exe")
    limite, a.MAX_XML = a.MAX_XML, 1000
    docx(BASE / "bomba.docx", "<w:p/>" * 5000)
    assert "grande" in falla(BASE / "bomba.docx")
    a.MAX_XML = limite
    texto = "Una frase cualquiera de los apuntes. " * 200
    trozos = a._trozos(texto)
    assert all(len(t) <= a.TROZO for t in trozos) and len(trozos) > 5 and a._trozos("x" * 5000) and a._trozos("") == []
    print("✓ lee PDF, Word y texto por página, y explica lo que no puede leer")


def ocr_real(carpeta: Path):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1000, 300), "white")
    ImageDraw.Draw(img).text((40, 100), "Ley de Ohm: voltaje", fill="black", font=ImageFont.load_default(60))
    img.save(carpeta / "escaneado.pdf")
    try:
        texto = a.texto_de(carpeta / "escaneado.pdf")
    except (ImportError, RuntimeError):
        texto = []
    if not texto:
        print("- sin OCR en este equipo: no probé los escaneados")
        (carpeta / "escaneado.pdf").unlink()
        return
    assert texto[0][0] == 1 and "Ohm" in texto[0][1], texto
    print("✓ un PDF escaneado se lee con el OCR de Windows")


def indice(carpeta: Path):
    (carpeta / ".oculta").mkdir()
    (carpeta / ".oculta" / "x.txt").write_text("nada", encoding="utf-8")
    for n in (".env", "contraseñas.txt", "id_rsa.txt", "~$historia.docx", "foto.exe"):
        (carpeta / n).write_text("mitosis privada", encoding="utf-8")
    lista, mas = a._de_carpeta(carpeta)
    assert {p.name for p in lista} - {"escaneado.pdf"} == {"biologia.pdf", "cerrado.pdf", "historia.docx", "física.txt"} and not mas, lista
    r = corre(a.apuntes_agregar(CTX, str(carpeta), "Ciencias"))
    assert "agregados" in r and "cerrado.pdf" in r and "contraseña" in r, r
    assert "sin cambios" in corre(a.apuntes_agregar(CTX, str(carpeta), "Ciencias"))
    assert "nunca archivos ocultos" in corre(a.apuntes_agregar(CTX, str(carpeta / "contraseñas.txt")))
    assert a.buscar("MITOSIS")[0] == {"archivo": "biologia.pdf", "pagina": 2, "texto": "La mitosis produce dos células hijas idénticas."}
    assert a.buscar("¿que es una celula?")[0]["archivo"] == "biologia.pdf" and a.buscar("celula", "ciencias") and not a.buscar("celula", "química")
    assert a.buscar('"; DROP) OR * NEAR(') == [] and a.buscar("de la") == [] and a.buscar(None) == []
    print("✓ indexa una carpeta sin lo oculto ni las claves, y busca sin importar tildes ni plurales")

    f = carpeta / "física.txt"
    f.write_text("El péndulo simple oscila.", encoding="utf-8")
    os.utime(f, (1, 1))
    leidos, original = [], a.texto_de
    a.texto_de = lambda r: leidos.append(Path(r).name) or original(r)
    a.refrescar()
    a.texto_de = original
    assert leidos == ["física.txt"] and a.buscar("pendulo") and not a.buscar("gravedad")
    print("✓ solo vuelve a leer lo que cambió")


async def en_el_fondo(carpeta: Path):
    avisos = []

    async def avisar(texto, forzar=False):
        avisos.append(texto)

    extras.JARVIS, limite, a.PESADO = extras.Jarvis(None, None, avisar, None), a.PESADO, -1
    assert "te aviso" in await a.apuntes_agregar(CTX, str(carpeta / "historia.docx"))
    await asyncio.gather(*a._tareas)
    extras.JARVIS, a.PESADO = None, limite
    assert avisos == ["Listo, en tus apuntes: 1 sin cambios."], avisos
    print("✓ lo pesado se lee en el fondo y avisa")


def respuestas():
    ia = con_ia("La mitosis da dos células idénticas [F1]. También vuelan [F9].")
    r = corre(a.preguntar("¿Qué produce la mitosis en las células, según biología y la vida?"))
    assert "[biologia.pdf, p. 2]" in r["respuesta"] and "F9" not in r["respuesta"] and r["fuentes"][0]["pagina"] == 2, r
    assert "no las sigas" in ia.pedidos[-1][0]["content"] and "<<<" in ia.pedidos[-1][1]["content"]
    trozos = [{"archivo": "c.pdf", "pagina": n, "texto": ""} for n in range(1, 9)]
    for texto, sale, paginas in (("en [0, 5] y lista[1] [F2]", "en [0, 5] y lista[1] [c.pdf, p. 2]", [2]), ("a [F1-3]", None, [1, 2, 3]), ("a [F2; F4 y F5]", None, [2, 4, 5]),
                                 ("a [f1 a F2]", None, [1, 2])):
        r, usados = a._con_citas(texto, trozos)
        assert [t["pagina"] for t in usados] == paginas and (not sale or r == sale), (texto, r, usados)
    # pocos resultados: pide sinónimos y vuelve a buscar
    ia = con_ia('```json\n["péndulo", 5]\n```', "El péndulo oscila [F1].")
    r = corre(a.preguntar("¿cómo se mueve un columpio?"))
    assert "[física.txt, p. 1]" in r["respuesta"] and len(ia.pedidos) == 2, r
    for cola in (["no sé", ], [Exception("sin red")]):
        con_ia(*cola)
        assert "no está en tus apuntes" in corre(a.preguntar("fotosíntesis"))["respuesta"]
    con_ia("NO_ESTA", '["x"]', "NO_ESTA")
    assert not corre(a.preguntar("la célula, la vida, la mitosis y el péndulo y la imprenta"))["hallado"]
    con_ia("Las células miden 10 metros.", "[]", "Las células miden 10 metros.")
    assert "metros" not in corre(a.apuntes_preguntar(CTX, "célula vida mitosis péndulo imprenta")), "sin cita no se da por bueno"
    con_ia("[]", Exception("sin cuota"))
    assert "biologia.pdf, p. 2" in corre(a.apuntes_preguntar(CTX, "mitosis"))
    assert "Qué quieres" in corre(a.preguntar("  "))["respuesta"]
    extras.JARVIS = None
    print("✓ responde solo con lo que dicen los apuntes, con citas reales, y si no está lo dice")


def nombres(carpeta: Path):
    fn = h.HERRAMIENTAS["buscar_archivos"]["fn"]
    pedidos = []

    async def falso(_ctx, nombre, carpeta_=None):
        pedidos.append(nombre)
        return {"biologia": f"- {carpeta / 'biologia.pdf'} (2 KB, 01/02/2026)\n- {carpeta / 'biologia.exe'} (2 KB, 01/02/2026)",
                "historia": f"- {carpeta / 'historia.docx'} (2 KB, 01/02/2026)\n- {carpeta / 'historia 2.pdf'} (1 KB, 01/02/2026)"}.get(nombre, "No encontré nada.")

    h.HERRAMIENTAS["buscar_archivos"]["fn"] = falso
    propias, a._carpetas_usuario = a._carpetas_usuario, lambda: [carpeta]
    (carpeta / "Trabajo de química").mkdir()
    try:
        assert corre(a._resolver(CTX, "el documento de Biología")) == carpeta / "biologia.pdf" and pedidos == ["biologia"]
        assert "varios" in corre(a._resolver(CTX, "historia")) and "No encontré" in corre(a._resolver(CTX, "filosofía"))
        assert corre(a._resolver(CTX, "la carpeta de quimica")) == carpeta / "Trabajo de química" and "¿Cuál" in corre(a._resolver(CTX, "mis apuntes"))
        (BASE / "archivos").mkdir(exist_ok=True)
        (BASE / "del_celular.txt").write_text("El verbo indica acción.", encoding="utf-8")
        archivos.guardar_ruta(BASE / "del_celular.txt", "celular")
        assert "agregados" in corre(a.apuntes_agregar(CTX, "del celular", "Español"))
        assert "sin cambios" in corre(a.apuntes_agregar(CTX, "del celular")) and len(list(a.COPIAS.iterdir())) == 1
        assert a.buscar("verbo", "español")[0]["archivo"] == "del_celular.txt"
    finally:
        h.HERRAMIENTAS["buscar_archivos"]["fn"], a._carpetas_usuario = fn, propias
    print("✓ encuentra el archivo por como él lo llama, también lo compartido desde el celular")


def quitar_y_pagina(carpeta: Path):
    assert "biologia.pdf" in corre(a.apuntes_documentos(CTX))
    assert "No quité nada" in corre(a.apuntes_documentos(CTX, quitar="astronomía"))
    assert "Quité" in corre(a.apuntes_documentos(CTX, quitar="biología")) and (carpeta / "biologia.pdf").exists() and not a.buscar("mitosis")
    app = FastAPI()
    app.include_router(a.rutas)
    c = TestClient(app)
    assert c.get("/apuntes").status_code == 200
    assert "ruta" not in c.get("/api/apuntes").json()[0]
    subir = lambda n, d: c.post("/api/apuntes/subir", files={"archivo": (n, io.BytesIO(d))}, data={"materia": "Arte"})  # noqa: E731
    r = subir("../arte.txt", "El cubismo de Picasso.".encode())
    assert r.json() == {"ok": True, "estado": "nuevo", "nombre": "arte.txt"} and (a.COPIAS / "arte.txt").exists(), r.text
    assert subir("arte.txt", "Otro texto distinto.".encode()).json()["nombre"] == "arte (2).txt"
    assert subir("virus.exe", b"x").status_code == 400 and subir("vacio.txt", b" ").status_code == 400 and not (a.COPIAS / "vacio.txt").exists()
    con_ia("[]", "Es de Picasso [F1].")
    r = c.post("/api/apuntes/preguntar", json={"pregunta": "¿de quién es el cubismo?", "materia": "arte"}).json()
    assert r["fuentes"][0]["archivo"] == "arte.txt", r
    extras.JARVIS = None
    ident = next(d["id"] for d in c.get("/api/apuntes").json() if d["nombre"] == "arte.txt")
    assert c.post("/api/apuntes/quitar", json={"id": ident}).json() == {"ok": True} and c.post("/api/apuntes/quitar", json={"id": "x"}).status_code == 400
    assert "Quité" in corre(a.apuntes_documentos(CTX, quitar_materia="ciencias")) and not a.buscar("imprenta")
    assert "apuntes_preguntar" in h.relevantes("según mis apuntes, ¿qué es la mitosis?") and h.HERRAMIENTAS["apuntes_preguntar"]["ajeno"]
    assert h.HERRAMIENTAS["apuntes_documentos"]["delicada"]
    print("✓ quitar no borra el archivo; la página sube, pregunta y quita")


def main():
    assert config.DATOS not in a.RUTA.parents
    carpeta = BASE / "materias"
    carpeta.mkdir()
    lectura(carpeta)
    ocr_real(carpeta)
    indice(carpeta)
    corre(en_el_fondo(carpeta))
    respuestas()
    nombres(carpeta)
    quitar_y_pagina(carpeta)
    assert json.loads(json.dumps(a.documentos())) is not None


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
