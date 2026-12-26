"""Pruebas de los juegos de Steam con una biblioteca inventada. Ejecutar: python -m tests.test_steam"""
import asyncio
import os
import random
import tempfile
from pathlib import Path

from jarvis import config
from jarvis.extras import steam as s
from jarvis.herramientas import Contexto, relevantes

AHORA = 1_800_000_000
DIA = 86400


def ficha(carpeta: Path, ident, nombre, tamano, ultima=0):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"appmanifest_{ident}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{ident}"\n\t"name"\t\t"{nombre}"\n\t"SizeOnDisk"\t\t"{tamano}"\n\t"LastPlayed"\t\t"{ultima}"\n\t"UserConfig"\n\t{{\n\t\t"name"\t\t"otro"\n\t}}\n}}\n',
        encoding="utf-8")


def main():
    v = s.leer_vdf('"A" { "Ruta" "D:\\\\Juegos" "x" "dice \\"hola\\"" // nota\n suelto 5 "B" { "C" "1" } } }} "cola" "ok" "sin valor"')
    assert v == {"a": {"ruta": "D:\\Juegos", "x": 'dice "hola"', "suelto": "5", "b": {"c": "1"}}, "cola": "ok"}, v
    assert s.leer_vdf('"a" { "b" { "c" "1"') == {"a": {"b": {"c": "1"}}} and s.leer_vdf("") == {} and s.leer_vdf("{{{") == {}
    print("✓ lee el formato de Valve, también cortado o raro")

    base = Path(tempfile.mkdtemp())
    raiz, otra = base / "Steam", base / "Biblio"
    apps = raiz / "steamapps"
    ficha(apps, 10, "Naves del Espacio", 50_000_000_000)
    ficha(apps, 20, "Granja Feliz™", 2_000_000_000)
    ficha(apps, 228980, "Steamworks Common Redistributables", 1)
    ficha(otra / "steamapps", 30, "Carreras 3", 90_000_000_000)
    ficha(otra / "steamapps", 40, "Sin Estrenar", 700_000_000)
    (apps / "appmanifest_99.acf").write_bytes(b'"AppState" { "appid" "99" \xff\xfe')
    ruta = str(otra).replace("\\", "\\\\")
    (apps / "libraryfolders.vdf").write_text(f'"libraryfolders" {{ "0" {{ "path" "{str(raiz)}" }} "1" {{ "path" "{ruta}" }} "2" "Z:\\\\no existe" "contentstatsid" "5" }}', encoding="utf-8")

    def cuenta(ident, contenido, edad):
        f = raiz / "userdata" / ident / "config" / "localconfig.vdf"
        f.parent.mkdir(parents=True)
        f.write_text(f'"UserLocalConfigStore" {{ "Software" {{ "valve" {{ "Steam" {{ "apps" {{ {contenido} }} }} }} }} }}', encoding="utf-8")
        os.utime(f, (AHORA - edad, AHORA - edad))

    cuenta("1", '"10" { "Playtime" "99999" }', 500)
    cuenta("2", f'"10" {{ "LastPlayed" "{AHORA - 200 * DIA}" "Playtime" "2400" }} "20" {{ "LastPlayed" "{AHORA - 3 * DIA}" "Playtime" "95" "Playtime2wks" "40" }}'
                f' "30" {{ "LastPlayed" "{AHORA - 100 * DIA}" "Playtime" "600" }} "40" {{ "LastPlayed" "86400" }}', 0)
    lista = s.juegos(raiz)
    por = {j["id"]: j for j in lista}
    assert set(por) == {"10", "20", "30", "40"} and por["10"]["minutos"] == 2400 and por["40"]["ultima"] == 0, lista
    print("✓ junta las bibliotecas, ignora lo que no es juego y usa la cuenta más reciente")

    r = s.responder(lista, "abandonados", ahora=AHORA)
    assert r.index("Naves") < r.index("Carreras") and "Granja" not in r and "Sin estrenar: Sin Estrenar" in r, r
    r = s.responder(lista, "espacio", ahora=AHORA)
    assert "Carreras 3 90 GB, Naves del Espacio 50 GB" in r and "liberas 141 GB" in r and "yo no borro" in r, r
    r = s.responder(lista, "resumen", "granja", ahora=AHORA)
    assert "2 h en total, 40 min en las últimas dos semanas; lo jugaste hace 3 días" in r, r
    assert "No veo" in s.responder(lista, "resumen", "ajedrez", ahora=AHORA)
    for semilla in range(20):
        r = s.responder(lista, "a_que_juego", ahora=AHORA, azar=random.Random(semilla))
        assert not r.startswith("Te propongo Granja") and "seguir con lo de estos días: Granja" in r, r
    uno = [por["20"]]
    assert "Te propongo Granja" in s.responder(uno, "a_que_juego", ahora=AHORA) and "no te sugiero" in s.responder(uno, "espacio", ahora=AHORA)
    assert "Ninguno" in s.responder(uno, "abandonados", ahora=AHORA) and "No encontré" in s.responder([], "x") and "más jugados" in s.responder(lista, "cualquier cosa")
    print("✓ abandonados, espacio, horas de uno y qué jugar")

    ctx, original, es = Contexto(router=None, memoria=None), s.carpeta, config.ES_WINDOWS
    try:
        config.ES_WINDOWS, s.carpeta = True, lambda: raiz
        assert "Naves" in asyncio.run(s.juegos_steam(ctx, None, None))
        s.carpeta = lambda: None
        assert "No encontré Steam" in asyncio.run(s.juegos_steam(ctx, "espacio"))
    finally:
        s.carpeta, config.ES_WINDOWS = original, es
    assert s.juegos(base / "nada") == [] and "juegos_steam" in relevantes("¿a qué juego?") and "juegos_steam" not in relevantes("pon música")
    print("✓ sin Steam o con archivos dañados responde claro")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
