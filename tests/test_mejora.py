"""Pruebas del informe y de la revisión nocturna con datos temporales.
Ejecutar: python -X utf8 -m tests.test_mejora
"""
import json
import tempfile
from datetime import datetime
from pathlib import Path
from shutil import rmtree
from types import SimpleNamespace
from unittest.mock import patch

from jarvis import mejora, registro


class MemoriaFalsa:
    def _q(self, sql, args):
        return SimpleNamespace(fetchall=lambda: [
            {"rol": "assistant", "contenido": "Abrí el calendario."},
            {"rol": "user", "contenido": "Eso no es lo que te pedí."},
        ])


def main():
    carpeta = Path(tempfile.mkdtemp())
    try:
        with patch.object(mejora, "CARPETA", carpeta), patch.object(registro, "ARCHIVO", carpeta / "acciones.jsonl"):
            dia, ayer = "2026-11-27", "2026-11-26"
            error = f"{dia} 21:00:00 ERROR jarvis.prueba: Fallo al abrir"
            lineas = [f"  Línea de traza {n}" for n in range(1, 31)]
            log = "\n".join([
                f"{ayer} 20:00:00 WARNING jarvis.prueba: Otro día",
                f"{dia} 20:00:00 WARNING jarvis.prueba: Falló el intento 12",
                f"{dia} 20:00:01 WARNING jarvis.prueba: Falló el intento 34",
                error,
                *lineas,
                f"{ayer} 22:00:00 ERROR jarvis.prueba: Otro error",
                "  Traza de otro día",
            ])
            errores = mejora.informe(dia, memoria=None, log_texto=log)
            assert errores["avisos"] == [
                {"texto": "Falló el intento 12", "tipo": "WARNING jarvis.prueba", "veces": 2},
                {"texto": "Fallo al abrir", "tipo": "ERROR jarvis.prueba", "veces": 1},
            ]
            assert [traza.splitlines() for traza in errores["trazas"]] == [[error, "  …", *lineas[-20:]]]
            print("✓ filtra por día, agrupa avisos y recorta la traza")

            ruido = mejora.informe(
                dia, log_texto=f"{dia} 21:00:00 WARNING jarvis.enlace: se perdió el cerebro (timed out)",
            )
            assert len(ruido["avisos"]) == 1
            assert not mejora.hay_algo(ruido)
            assert mejora.hay_algo({"avisos": [], "trazas": errores["trazas"], "acciones": [], "correcciones": []})

            fila = {"cuando": f"{dia} 21:30:00", "accion": "abrir", "datos": "{}", "canal": "web", "autorizada": True}
            registro.ARCHIVO.write_text("".join(
                json.dumps({**fila, "resultado": resultado}) + "\n" for resultado in ("No pude abrirlo", "Listo")
            ), encoding="utf-8")
            acciones = mejora.informe(dia, log_texto="")
            assert acciones["acciones"] == ["21:30 abrir {} -> No pude abrirlo"]
            assert mejora.hay_algo(acciones)
            print("✓ incluye solo las acciones fallidas")

            correcciones = mejora.informe(ayer, memoria=MemoriaFalsa(), log_texto="")
            assert correcciones["correcciones"] == [{"jarvis": "Abrí el calendario.", "usuario": "Eso no es lo que te pedí."}]
            assert mejora.hay_algo(correcciones)
            print("✓ recoge las correcciones y detecta si hay algo que revisar")

            informe = mejora.juntar(errores, acciones, correcciones)
            assert informe == {
                "avisos": errores["avisos"], "trazas": errores["trazas"],
                "acciones": acciones["acciones"], "correcciones": correcciones["correcciones"],
            }
            texto = mejora.texto_informe(informe)
            for titulo in ("Veces que el usuario corrigió a JARVIS", "Herramientas que fallaron",
                           "Errores con traza", "Avisos del registro (veces)"):
                assert f"## {titulo}" in texto
            assert len(texto) <= mejora.MAXIMO
            largo = mejora.juntar(informe, {"avisos": informe["avisos"] * mejora.MAXIMO})
            assert len(mejora.texto_informe(largo)) == mejora.MAXIMO
            print("✓ junta los informes y limita el texto con sus secciones")

            noche = datetime.fromisoformat(f"{dia}T23:30")
            manana = datetime.fromisoformat(f"{dia}T10:00")
            assert mejora.pendiente(noche) == dia
            assert mejora.pendiente(manana) == ayer
            mejora._guardar({"dia": dia, "inicio": f"{dia}T15:00", "estado": "sin fallos"})
            assert mejora.pendiente(noche) == dia
            mejora._guardar({"dia": dia, "inicio": f"{dia}T23:00", "estado": "sin fallos"})
            assert mejora.pendiente(noche) is None
            print("✓ distingue una revisión de tarde de la revisión nocturna")

            pegado = mejora.texto_informe({"avisos": [], "trazas": [], "acciones": [],
                                           "correcciones": [{"jarvis": "listo", "usuario": "no funcionó, mi llave es gsk_abcdefghijklmnopqrstuvwx"}]})
            assert "gsk_" not in pegado and "[oculto]" in pegado, "una llave pegada no viaja a Claude"
            mejora._guardar({"dia": ayer, "inicio": f"{ayer}T23:00", "estado": "lista", "rama": f"mejora/{ayer}"})
            assert mejora._ultimo()["dia"] == dia and mejora._ultimo(solo_listas=True)["dia"] == ayer, "una revisión nueva no esconde la pendiente"
            print("✓ tapa las llaves y no pierde arreglos pendientes de otro día")
    finally:
        rmtree(carpeta)


if __name__ == "__main__":
    main()
