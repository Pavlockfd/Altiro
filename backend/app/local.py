"""Nombre del local: aparece en el cartel imprimible y en los mensajes a clientes. Se guarda en data/local.json."""
from __future__ import annotations

import json
import threading

from . import riesgo

ARCHIVO_LOCAL = riesgo.DATA / "local.json"
_LOCK = threading.Lock()
VACIO = {"nombre": ""}


def leer() -> dict:
    if not ARCHIVO_LOCAL.exists():
        return dict(VACIO)
    try:
        datos = json.loads(ARCHIVO_LOCAL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(VACIO)
    if not isinstance(datos, dict):
        return dict(VACIO)
    return {k: str(datos.get(k) or "")[:80] for k in VACIO}


def guardar(datos: dict) -> dict:
    nuevo = {k: str(datos.get(k) or "").strip()[:80] for k in VACIO}
    with _LOCK:
        from . import archivos
        archivos.escribir_atomico(ARCHIVO_LOCAL, json.dumps(nuevo, ensure_ascii=False, indent=2))
    return nuevo


def borrar() -> None:
    ARCHIVO_LOCAL.unlink(missing_ok=True)
