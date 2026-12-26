"""Texto a voz. La voz de siempre es una neuronal de Microsoft (edge-tts: se pide directo a su servicio, sin abrir
ningún navegador; por defecto Alonso). Si falla se reintenta, y si no hay internet JARVIS responde por escrito: siempre la
misma voz, nunca otra. Piper (en este mismo PC) habla solo si es la voz elegida.

Las voces de Piper son pares .onnx + .onnx.json en data/voces (por ejemplo es_MX-ald-medium, de
huggingface.co/rhasspy/piper-voices). VOZ en el .env elige la voz: una de Microsoft («…Neural») o una de Piper.
"""
import asyncio
import hashlib
import io
import json
import logging
import re
import threading
import wave
from collections import OrderedDict

import edge_tts

from . import config

log = logging.getLogger("jarvis.voz")
CARPETA = config.DATOS / "voces"
_cache: OrderedDict[str, bytes] = OrderedDict()
_cargadas: dict[str, object] = {}
_candado = threading.Lock()  # una síntesis local a la vez: Piper usa todos los núcleos que encuentra
_voces: list | None = None


def limpiar(texto: str) -> str:
    t = re.sub(r"```.*?```", " ", texto, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", t)
    t = re.sub(r"[*_#>|~]", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def es_de_microsoft(voz: str | None) -> bool:
    return bool(voz) and voz.endswith("Neural")


def locales() -> list[str]:
    return sorted(p.name[:-5] for p in CARPETA.glob("*.onnx")) if CARPETA.exists() else []


def tipo_de_audio(datos: bytes) -> str:
    return "audio/wav" if datos[:4] == b"RIFF" else "audio/mpeg"


def velocidad_a_escala(velocidad: str) -> float:
    """«+5%» (como en los ajustes) -> length_scale de Piper: más rápido es una escala menor."""
    m = re.fullmatch(r"\s*([+-]?\d+)\s*%?\s*", velocidad or "")
    return round(1 / (1 + max(-50, min(100, int(m[1]) if m else 0)) / 100), 3)


# ---------- Microsoft (con internet) ----------
async def _microsoft(texto: str, voz: str, velocidad: str) -> bytes:
    audio = bytearray()
    async for trozo in edge_tts.Communicate(texto, voz, rate=velocidad, pitch=config.voz_tono()).stream():
        if trozo["type"] == "audio":
            audio.extend(trozo["data"])
    return bytes(audio)


# ---------- Piper (en este PC) ----------
def _cargar(nombre: str):
    if nombre not in _cargadas:
        from piper import PiperVoice

        conf = CARPETA / f"{nombre}.onnx.json"
        datos = json.loads(conf.read_text(encoding="utf-8"))
        if str(datos.get("phoneme_type", "")).startswith("PhonemeType."):  # algunas voces lo traen mal escrito
            datos["phoneme_type"] = datos["phoneme_type"].split(".")[1].lower()
            conf.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        _cargadas[nombre] = PiperVoice.load(str(CARPETA / f"{nombre}.onnx"))
    return _cargadas[nombre]


def _piper(texto: str, nombre: str, escala: float) -> bytes:
    from piper import SynthesisConfig

    salida = io.BytesIO()
    with _candado:
        voz = _cargar(nombre)
        with wave.open(salida, "wb") as w:
            voz.synthesize_wav(texto, w, syn_config=SynthesisConfig(length_scale=escala))
    return salida.getvalue()


async def sintetizar(texto: str, voz: str | None = None, velocidad: str = "+0%") -> bytes:
    """Audio de la frase (MP3 de Microsoft o WAV de Piper; ver tipo_de_audio). b"" si no hay texto ni voz."""
    texto = limpiar(texto)
    if not texto:
        return b""
    voz = voz or config.voz()
    clave = hashlib.md5(f"{voz}|{velocidad}|{config.voz_tono()}|{texto}".encode()).hexdigest()
    if clave in _cache:
        _cache.move_to_end(clave)
        return _cache[clave]
    datos = b""
    if es_de_microsoft(voz):
        for espera in (0.5, 1.5, 0):  # el servicio falla a veces una frase suelta: casi siempre sale al segundo intento
            try:
                datos = await asyncio.wait_for(_microsoft(texto, voz, velocidad), 12)
            except Exception as e:  # noqa: BLE001
                log.info("voz de Microsoft: %s", type(e).__name__)
            if datos:
                break
            await asyncio.sleep(espera)
    elif voz in locales():
        datos = await asyncio.to_thread(_piper, texto, voz, velocidad_a_escala(velocidad))
    if datos:
        _cache[clave] = datos
        while len(_cache) > 200:
            _cache.popitem(last=False)
    return datos


async def voces() -> list[dict]:
    global _voces
    if _voces is None:
        try:
            todas = await edge_tts.list_voices()
            _voces = sorted(({"id": v["ShortName"], "genero": v["Gender"], "region": v["Locale"]} for v in todas
                             if v["Locale"].startswith("es-") or "Multilingual" in v["ShortName"]), key=lambda v: v["id"])
        except Exception:  # noqa: BLE001 - sin internet solo se listan las locales (y no se guarda: la próxima se reintenta)
            return [{"id": n, "genero": "", "region": "local"} for n in locales()]
    return _voces + [{"id": n, "genero": "", "region": "local"} for n in locales()]


def precalentar():
    """La voz local tarda unos segundos la primera vez: mejor al arrancar que cuando haga falta."""
    if config.voz() in locales():
        _piper("Listo.", config.voz(), 1.0)
