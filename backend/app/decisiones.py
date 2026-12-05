"""Registro de decisiones del encargado sobre las acciones sugeridas (aprobar, ajustar, descartar, marcar hecho).

Se guardan en disco: sobreviven a reinicios y el tablero muestra qué ya se decidió, en vez de volver a sugerirlo.
Si mañana el motor sugiere otro precio para el mismo lote, se vuelve a preguntar (la decisión anterior era
sobre otro precio).
"""
from __future__ import annotations

import threading
from datetime import date

from . import archivos, riesgo

ARCHIVO_DECISIONES = riesgo.DATA / "decisiones.jsonl"
_LOCK = threading.Lock()


def registrar(registro: dict) -> dict:
    with _LOCK:
        archivos.anexar_json(ARCHIVO_DECISIONES, registro)
    return registro


def listar() -> list[dict]:
    return [d for d in archivos.leer_json(ARCHIVO_DECISIONES)
            if isinstance(d.get("lote_id"), str) and isinstance(d.get("accion_tipo"), str)]


def borrar() -> None:
    ARCHIVO_DECISIONES.unlink(missing_ok=True)


def anotar(analisis: dict, hoy: date) -> dict:
    """Agrega a cada acción sugerida la última decisión tomada sobre ella (hasta `hoy`).

    `decision_vigente` es True si esa decisión sigue aplicando: misma acción y, si tiene precio, el mismo precio.
    """
    ultimas: dict[tuple[str, str], dict] = {}
    for d in listar():
        if str(d.get("hoy") or "0000") <= hoy.isoformat():
            ultimas[(d["lote_id"], d["accion_tipo"])] = d
    for lote in analisis["lotes"]:
        for a in lote["acciones"]:
            d = ultimas.get((lote["lote_id"], a["tipo"]))
            if d:
                a["decision"] = {k: d.get(k) for k in ("decision", "hoy", "precio_sugerido", "precio_final",
                                                       "responsable", "piezas")}
                a["decision_vigente"] = (a.get("precio_sugerido") is None
                                         or d.get("precio_sugerido") == a.get("precio_sugerido"))
    return analisis
