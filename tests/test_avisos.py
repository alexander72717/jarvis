"""Pruebas de los avisos de otros programas. Ejecutar: python -m tests.test_avisos"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from jarvis import memoria

memoria.RUTA = Path(tempfile.mkdtemp()) / "m.db"  # importar el servidor abre la memoria: jamás la real

from jarvis import config, extras  # noqa: E402
from jarvis.extras import avisos as a  # noqa: E402

sys.path.insert(0, str(config.RAIZ / "scripts"))
import avisar as guion  # noqa: E402


def main():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    dichos = []

    async def avisar(texto, forzar=False):
        dichos.append(texto)

    app = FastAPI()
    app.include_router(a.rutas)
    local = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5000))
    assert local.post("/api/avisar", json={"texto": "hola"}).status_code == 503
    extras.JARVIS = extras.Jarvis(None, None, avisar, None)
    try:
        fuera = TestClient(app, base_url="http://127.0.0.1:8765", client=("192.168.1.9", 5000))
        dominio = TestClient(app, base_url="http://malo.example:8765", client=("127.0.0.1", 5000))
        assert [x.post("/api/avisar", json={"texto": "x"}).status_code for x in (fuera, dominio)] == [403, 403]
        assert local.post("/api/avisar", json={"texto": "x"}, headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 403 and not dichos
        assert local.post("/api/avisar", json={"texto": "  \n "}).status_code == 400
        assert local.post("/api/avisar", json={"texto": "Listo\n\x07<b>ya</b> " + "a" * 500, "titulo": "Horno"}).status_code == 200
        assert dichos[0].startswith("Horno: Listo <b>ya</b> aaa") and len(dichos[0]) <= 207, dichos
        assert local.post("/api/avisar", json={"texto": "otro"}).status_code == 429 and len(dichos) == 1
        a._ultimo -= 2
        import urllib.error

        veces = []

        def ocupado(texto):
            veces.append(texto)
            if len(veces) == 1:
                raise urllib.error.HTTPError("", 429, "", {}, None)
            return True
        mandar, guion._mandar = guion._mandar, ocupado
        assert guion.avisar("falló") and len(veces) == 2, "dos programas a la vez: el segundo aviso espera, no se pierde"
        guion._mandar = mandar
        assert local.post("/api/avisar", json={"texto": 5}).status_code == 200 and dichos[1] == "5"
    finally:
        extras.JARVIS = None
    print("✓ solo desde este PC, uno por segundo, recortado y como texto")

    llegaron = []

    class Falso(BaseHTTPRequestHandler):
        def do_POST(self):
            llegaron.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_a):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()

    def correr(*args, puerto=servidor.server_port):
        return subprocess.run([sys.executable, str(config.RAIZ / "scripts" / "avisar.py"), *args], capture_output=True, text=True,
                              env={**os.environ, "JARVIS_PUERTO": str(puerto), "HTTP_PROXY": "http://127.0.0.1:1"})

    r = correr("--nombre", "Prueba", "--", sys.executable, "-c", "import sys; print('salida'); print('error', file=sys.stderr)")
    assert r.returncode == 0 and r.stdout.strip() == "salida" and r.stderr.strip() == "error"
    assert llegaron[0][0] == "/api/avisar" and llegaron[0][1]["texto"].startswith("Prueba terminó bien en "), llegaron
    r = correr("--", sys.executable, "-c", "raise SystemExit(2)", "--nombre", "clave-secreta")
    assert r.returncode == 2 and "falló (código 2)" in llegaron[1][1]["texto"] and "secreta" not in llegaron[1][1]["texto"], llegaron
    r = correr("--", "programa-que-no-existe-zzz")
    assert r.returncode == 127 and "No pude correr" in r.stderr and "no arrancó" in llegaron[2][1]["texto"]
    assert correr().returncode == 2 and len(llegaron) == 3
    servidor.shutdown()
    servidor.server_close()
    assert correr("--", sys.executable, "-c", "raise SystemExit(3)").returncode == 3, "con JARVIS apagado no falla"
    print("✓ el guion deja pasar la salida, avisa y devuelve el mismo código, con JARVIS prendido o apagado")

    assert [guion.dura(s) for s in (0.2, 45, 200, 3700)] == ["menos de 1 s", "45 s", "3 min 20 s", "1 h 1 min"]
    assert guion.nombre_de(["C:/x/python.exe", "D:/y/entrenar.py", "--clave", "123"]) == "python entrenar.py" and guion.nombre_de(["pio"]) == "pio"
    print("✓ nombres y duraciones claros, sin los argumentos")


if __name__ == "__main__":
    main()
    print("\nTodo bien ✓")
