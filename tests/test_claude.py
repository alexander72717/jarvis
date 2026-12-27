"""Pruebas de la conexión con Claude Code usando una línea de comandos simulada (no gasta tu plan).
Ejecutar: .venv\\Scripts\\python -m tests.test_claude
"""
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

from jarvis import claude_code as c
from jarvis.herramientas import Contexto


def main():
    c.CARPETA = Path(tempfile.mkdtemp())
    os.environ.update(ANTHROPIC_BASE_URL="http://otra", CLAUDECODE="1", CLAUDE_CONFIG_DIR="x")
    assert c._entorno()["CLAUDE_CONFIG_DIR"] == "x"
    del os.environ["CLAUDE_CONFIG_DIR"]
    c.ejecutable = lambda: "claude"
    llamadas, avisos = [], []

    class Proc:
        async def communicate(self):
            return json.dumps({"is_error": False, "session_id": "ses-1", "permission_denials": [],
                               "result": "Listo.\nRESUMEN: Encontré dos errores y te dejé el plan."}).encode(), b""

    sesion = [True]

    async def conectado():
        return sesion[0]

    c.conectado, conectado_real = conectado, c.conectado

    async def lanzar(*args, **kw):
        assert not {"ANTHROPIC_BASE_URL", "CLAUDECODE"} & set(kw["env"]) and kw["env"].get("PATH"), "no hereda la sesión de Claude que arrancó a JARVIS"
        llamadas.append((args, kw["cwd"]))
        return Proc()

    async def avisar(texto):
        avisos.append(texto)

    c.asyncio.create_subprocess_exec, c.AVISAR = lanzar, avisar
    ctx = Contexto(router=None, memoria=None, canal="pc", sesion="web")

    async def flujo():
        await c.preguntar_a_claude(ctx, "revisa el router", str(Path.home()))
        await asyncio.gather(*c.TAREAS.values())
        args = llamadas[-1][0]
        assert args[args.index("--permission-mode") + 1] == "plan", "preguntar debe ser de solo lectura"
        assert "dos errores" in avisos[-1]
        await c.seguir_con_claude(ctx, "¿y el segundo?")
        await asyncio.gather(*c.TAREAS.values())
        args = llamadas[-1][0]
        assert args[args.index("--resume") + 1] == "ses-1" and args[args.index("--permission-mode") + 1] == "plan"
        await c.encargar_a_claude(ctx, "arréglalo", continuar=c._todas()[0]["id"])
        await asyncio.gather(*c.TAREAS.values())
        args = llamadas[-1][0]
        assert args[args.index("--permission-mode") + 1] == "acceptEdits" and "--resume" in args

    asyncio.run(flujo())
    print("✓ preguntar solo lee; seguir mantiene la sesión y solo lee; encargar edita (con confirmación de JARVIS)")
    assert c._resumen("bla bla\nRESUMEN: corto y claro.") == "corto y claro."
    print("✓ resumen para leer en voz alta")

    c.TAREAS.clear()

    async def sin_sesion():
        # la sesión caduca a mitad: el error crudo se cambia por qué hacer; una respuesta buena que hable de OAuth se respeta
        for error, texto, espera in ((True, "Failed to authenticate: OAuth session expired and could not be refreshed", c.SIN_SESION), (False, "Usa OAuth", "Usa OAuth"),
                                     (True, "El proveedor OAuth no responde", "El proveedor OAuth no responde")):
            async def comunicar(_self, r=(error, texto)):
                return json.dumps({"is_error": r[0], "result": r[1]}).encode(), b""
            Proc.communicate = comunicar
            await c.preguntar_a_claude(ctx, "hola")
            await asyncio.gather(*c.TAREAS.values())
            assert c._todas()[0]["respuesta"] == espera, c._todas()[0]
        # un error de sesión viejo no se cuenta como de ahora (JARVIS dijo que seguía sin conectarse leyendo uno de antes del arreglo)
        caida = next(t for t in c._todas() if t["respuesta"] == c.SIN_SESION)
        for texto in (await c.tareas_claude(ctx), await c.tareas_claude(ctx, caida["id"])):
            assert "falló entonces" in texto and time.strftime("%d/%m a las") in texto, texto
        fallo = [None]

        async def probar():
            return fallo[0]

        c._probar = probar
        assert "FUNCIONA" in await c.conectar_claude(ctx)
        fallo[0] = "Límite de uso alcanzado"
        assert "Límite de uso" in await c.conectar_claude(ctx), "con sesión pero con otro error, se dice cuál"
        fallo[0] = "OAuth token has been revoked"  # hay sesión guardada pero ya no vale: toca entrar otra vez
        assert "en el PC" in await c.conectar_claude(Contexto(router=None, memoria=None, canal="celular", sesion="web"))
        sesion[0], antes = False, len(llamadas)
        assert await c.preguntar_a_claude(ctx, "hola") == await c.encargar_a_claude(ctx, "x") == await c.seguir_con_claude(ctx, "x") == c.SIN_SESION
        assert len(llamadas) == antes, "sin sesión no promete que ya está trabajando"
        abiertas = []

        class Ventana:
            def poll(self):
                return 0 if sesion[0] else None

        c._abrir_ventana_sesion = lambda: abiertas.append(1) or Ventana()
        celular = Contexto(router=None, memoria=None, canal="celular", sesion="web")
        assert "en el PC" in await c.conectar_claude(celular) and not abiertas, "desde el celular no se abre nada en el PC"
        juntas = sorted(await asyncio.gather(c.conectar_claude(ctx), c.conectar_claude(ctx)))
        assert "NO está conectado" in juntas[0] and "ya está abierta" in juntas[1] and abiertas == [1], juntas
        sesion[0] = True
        await c._entrando
        assert "ya está conectado" in avisos[-1]
        c.ejecutable = lambda: "no-existe-claude"
        assert await conectado_real() is None, "si no se puede saber, se intenta igual"

    asyncio.run(sin_sesion())
    print("✓ sin sesión lo dice de una vez, abre la ventana correcta y avisa al quedar conectado")
    c.ejecutable = lambda: None
    assert "no está instalado" in asyncio.run(c.preguntar_a_claude(ctx, "hola"))
    print("✓ sin Claude Code instalado explica cómo instalarlo")
    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    main()
