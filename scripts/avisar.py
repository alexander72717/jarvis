"""Corre un comando y, al terminar, JARVIS avisa en la isla si salió bien o falló y cuánto tardó.

    python scripts/avisar.py -- pio run -t upload
    python scripts/avisar.py --nombre "Entrenamiento" -- python entrenar.py

La salida del comando se ve como siempre y se devuelve su mismo código. Si JARVIS está apagado, no pasa nada.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def puerto() -> str:
    if os.getenv("JARVIS_PUERTO"):
        return os.environ["JARVIS_PUERTO"]
    try:
        hallado = re.search(r"^\s*JARVIS_PUERTO\s*=\s*['\"]?(\d+)", (Path(__file__).resolve().parent.parent / ".env").read_text(encoding="utf-8"), re.M)
    except (OSError, ValueError):
        hallado = None
    return hallado[1] if hallado else "8765"


def avisar(texto: str) -> bool:
    for _ in range(5):
        try:
            return _mandar(texto)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return False
            time.sleep(1.1)  # dos programas terminaron a la vez: solo deja pasar uno por segundo
    return False


def _mandar(texto: str) -> bool:
    try:
        pedido = urllib.request.Request(f"http://127.0.0.1:{puerto()}/api/avisar", json.dumps({"texto": texto}).encode(), {"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(pedido, timeout=4) as r:  # sin proxy: es este mismo PC
            return r.status == 200
    except urllib.error.HTTPError:
        raise
    except (OSError, ValueError):
        return False


def dura(segundos: float) -> str:
    s = round(segundos)
    partes = [(s // 3600, "h"), (s // 60 % 60, "min"), (s % 60 if s < 3600 else 0, "s")]
    return " ".join(f"{n} {u}" for n, u in partes if n) or "menos de 1 s"


def nombre_de(comando: list[str]) -> str:
    """«python entrenar.py --x» -> «python entrenar.py». Los demás argumentos no: pueden traer claves."""
    segundo = Path(comando[1]).name if len(comando) > 1 and re.fullmatch(r"[\w.\\/: -]{1,120}", comando[1]) and not comando[1].startswith("-") else ""
    return f"{Path(comando[0]).stem} {segundo}".strip()


def main(argumentos: list[str]) -> int:
    lector = argparse.ArgumentParser(description="Corre un comando y JARVIS avisa cuando termina.")
    lector.add_argument("--nombre", help="cómo llamarlo en el aviso")
    lector.add_argument("comando", nargs=argparse.REMAINDER, help="-- comando y sus argumentos")
    o = lector.parse_args(argumentos)
    comando = o.comando[1:] if o.comando[:1] == ["--"] else o.comando
    if not comando:
        lector.error("falta el comando: python scripts/avisar.py -- comando args…")
    nombre, inicio = o.nombre or nombre_de(comando), time.monotonic()
    try:
        # which: en Windows npm, pio y otros son .cmd y no se encuentran solos
        proceso = subprocess.Popen([shutil.which(comando[0]) or comando[0], *comando[1:]])
    except OSError as e:
        print(f"No pude correr «{comando[0]}»: {e}", file=sys.stderr)
        avisar(f"{nombre} no arrancó")
        return 127
    while True:
        try:
            codigo = proceso.wait()
            break
        except KeyboardInterrupt:  # Ctrl+C también le llega al comando: él decide cómo cerrar
            continue
    tardo = dura(time.monotonic() - inicio)
    avisar(f"{nombre} terminó bien en {tardo}" if codigo == 0 else f"{nombre} falló (código {codigo}) a los {tardo}")
    return codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
