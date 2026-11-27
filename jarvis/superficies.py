"""Dónde muestra JARVIS un tablero de análisis: siempre en sus pantallas (en el PC, el visor junto a la conversación;
en el celular, el panel). Nunca en un navegador aparte."""
import re
import unicodedata


_VACIAS = set(("para pero como este esta esto esos esas sobre entre desde hasta cuando donde porque tiene tienen puede pueden "
               "seria hacer queda mucho poco menos senor usted ustedes nuestro nuestra todo toda todos todas cada mismo misma "
               "algo bien ahora entonces tambien unos unas aqui alli listo bueno claro dale vale gracias quiero quisiera").split())


def _claves(texto: str) -> set[str]:
    """Las palabras que dicen de qué se habla (raíces de 5 letras, sin tildes ni relleno) y las cifras."""
    t = unicodedata.normalize("NFD", re.sub(r"<[^>]+>", " ", texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    palabras = {w[:5] for w in re.findall(r"[a-zñ]{4,}", t) if w not in _VACIAS}
    return palabras | {n.replace(".", "") for n in re.findall(r"\d[\d.]{1,}", t)}


async def mostrar_tablero(ctx, t: dict, donde: str = "auto") -> str:
    """Siempre en las pantallas de JARVIS (en el PC, el visor junto a la conversación): nunca en un navegador aparte."""
    if ctx.difundir:
        await ctx.difundir({"type": "tablero", "tablero": t})
    if ctx.difundir:
        await ctx.difundir({"type": "tablero_mostrar", "id": t["id"], "titulo": t["titulo"]})
        return "en tu panel"
    return f"en /tablero?id={t['id']}"
