"""
Lecturas de fechas: la IA propone, la persona confirma o corrige, y todo queda registrado.

Flujo:
  1. Foto de la fecha -> la IA propone la fecha de vencimiento (POST /api/etiqueta).
  2. La persona identifica el producto: código de barras, búsqueda en el catálogo o producto nuevo.
  3. Con el producto elegido se evalúa la fecha (vida útil real del producto) -> alertas.
  4. La persona confirma; se guarda POR SEPARADO lo que leyó la IA y lo que confirmó la persona.

Reglas para evitar confirmar por costumbre:
  - si la lectura es dudosa, la fecha NO se precarga: la persona la escribe mirando el envase;
  - no se crea un lote con una fecha ya vencida.
"""
from __future__ import annotations

import csv
import io
import json
import threading
import uuid
from datetime import date, datetime

from . import catalogo, riesgo

ARCHIVO_LECTURAS = riesgo.DATA / "lecturas.jsonl"        # una línea JSON por confirmación
ARCHIVO_LOTES = riesgo.DATA / "lotes_cargados.csv"        # lotes creados desde fotos
MAX_DIAS_SIN_PRODUCTO = 5 * 365   # sin producto conocido, una fecha a más de 5 años es sospechosa

_LOCK = threading.Lock()
_PENDIENTES: dict[str, dict] = {}   # lecturas de la IA esperando confirmación


class ErrorConfirmacion(ValueError):
    pass


# ---------------------------------------------------------------- alertas

def alertas_fecha(lectura: dict, producto: dict | None, hoy: date) -> list[str]:
    """Motivos para que la persona revise la fecha. Lista vacía = lectura sin dudas."""
    fecha = lectura.get("fecha_vencimiento")
    if not fecha:
        return ["No se encontró fecha de vencimiento: escríbela mirando el envase."]
    alertas = []
    f = date.fromisoformat(fecha)
    if f < hoy:
        alertas.append(f"La fecha leída ({fecha}) ya pasó: revisa si se leyó bien o si el producto está vencido.")
    if producto:
        vida = int(producto["vida_util_dias"])
        if (f - hoy).days > vida * 2 + 7:
            alertas.append(f"Fecha más lejana de lo normal para {producto['nombre']} "
                           f"(dura ~{vida} días): revísala.")
    elif (f - hoy).days > MAX_DIAS_SIN_PRODUCTO:
        alertas.append("Fecha a más de 5 años: revísala.")
    if lectura.get("fecha_ambigua"):
        alertas.append("Etiqueta en inglés: día y mes podrían estar invertidos. Confirma cuál es cuál.")
    if lectura.get("elaboracion_posterior"):
        alertas.append("La fecha de elaboración leída es posterior al vencimiento: una de las dos está mal leída.")
    if lectura.get("confianza") != "alta":
        alertas.append(f"La IA tiene confianza {lectura.get('confianza')} en esta lectura.")
    return alertas


def evaluar(lectura: dict, producto: dict | None, hoy: date) -> dict:
    alertas = alertas_fecha(lectura, producto, hoy)
    info = []
    if lectura.get("solo_mes_anio"):
        info.append("La etiqueta solo trae mes y año: se usa el último día del mes.")
    return {"alertas": alertas, "info": info, "revisar": bool(alertas),
            # Regla anti-costumbre: si hay que revisar, la fecha NO viene precargada
            "fecha_precargada": None if alertas else lectura.get("fecha_vencimiento")}


# ---------------------------------------------------------------- registro de lecturas

def registrar(lectura: dict, foto_sha: str, codigo: dict | None, hoy: date) -> dict:
    """Guarda la lectura de la IA como pendiente y devuelve la respuesta para la pantalla."""
    out = dict(lectura)
    if not lectura.get("ok"):
        return out
    producto = (codigo or {}).get("producto")
    out["codigo_barras"] = codigo
    out.update(evaluar(lectura, producto, hoy))
    out["lectura_id"] = lectura_id = uuid.uuid4().hex[:12]
    _PENDIENTES[lectura_id] = {"ts": datetime.now().isoformat(timespec="seconds"), "foto_sha": foto_sha,
                               "modo": lectura.get("modo", "ia"), "lectura": dict(lectura),
                               "producto_por_codigo": producto["producto_id"] if producto else None}
    return out


def evaluar_pendiente(lectura_id: str, producto_id: str | None, hoy: date) -> dict:
    pend = _PENDIENTES.get(lectura_id)
    if not pend:
        raise ErrorConfirmacion("Lectura no encontrada (¿se reinició el servidor?). Vuelve a sacar la foto.")
    producto = catalogo.obtener(producto_id) if producto_id else None
    return evaluar(pend["lectura"], producto, hoy)


# ---------------------------------------------------------------- confirmación

def confirmar(lectura_id: str, c: dict, hoy: date) -> dict:
    """c: producto_id, producto_origen (codigo|lista|nuevo), fecha (None = sin fecha visible),
    fecha_mostrada, trampa, origen, archivo, crear_lote, cantidad, responsable."""
    pend = _PENDIENTES.get(lectura_id)
    if not pend:
        raise ErrorConfirmacion("Lectura no encontrada (¿se reinició el servidor?). Vuelve a sacar la foto.")
    lectura = pend["lectura"]

    fecha_final = c.get("fecha") or None
    if fecha_final:
        try:
            fecha_final = date.fromisoformat(fecha_final).isoformat()
        except ValueError:
            raise ErrorConfirmacion("Fecha inválida: usa el formato AAAA-MM-DD.")
    producto = catalogo.obtener(c["producto_id"]) if c.get("producto_id") else None
    if c.get("producto_id") and not producto:
        raise ErrorConfirmacion("El producto elegido no está en el catálogo.")
    ev = evaluar(lectura, producto, hoy)
    fecha_ia = lectura.get("fecha_vencimiento")
    fecha_mostrada = c.get("fecha_mostrada")

    registro = {
        "lectura_id": lectura_id,
        "ts_lectura": pend["ts"], "ts_confirmacion": datetime.now().isoformat(timespec="seconds"),
        "origen": c.get("origen", "app"), "archivo": c.get("archivo"), "foto_sha": pend["foto_sha"],
        "modo_ia": pend["modo"], "responsable": c.get("responsable", "encargado"),
        "ia": {"fecha": fecha_ia, "confianza": lectura.get("confianza"), "solo_mes_anio": lectura.get("solo_mes_anio"),
               "texto_fecha": lectura.get("texto_fecha"), "texto_leido": lectura.get("texto_leido"),
               "producto_visible": lectura.get("producto_visible"),
               "alertas": ev["alertas"], "revisar": ev["revisar"]},
        "producto": {"producto_id": producto["producto_id"] if producto else None,
                     "nombre": producto["nombre"] if producto else None,
                     "origen": c.get("producto_origen"), "por_codigo": pend["producto_por_codigo"]},
        "mostrado": {"fecha": fecha_mostrada},
        "final": {"fecha": fecha_final},
        "fecha_ia_correcta": fecha_ia == fecha_final,
        "trampa": bool(c.get("trampa")),
        "trampa_detectada": (fecha_final != fecha_mostrada) if c.get("trampa") else None,
        "lote_id": None,
    }

    if c.get("crear_lote"):
        registro["lote_id"] = _crear_lote(producto, c.get("cantidad"), fecha_final, hoy)

    with _LOCK:
        ARCHIVO_LECTURAS.parent.mkdir(parents=True, exist_ok=True)
        with open(ARCHIVO_LECTURAS, "a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro


def _crear_lote(producto: dict | None, cantidad, fecha: str | None, hoy: date) -> str:
    if not producto:
        raise ErrorConfirmacion("Para crear el lote identifica el producto (código de barras o lista).")
    try:
        cantidad = int(cantidad)
    except (TypeError, ValueError):
        cantidad = 0
    if not 1 <= cantidad <= 10000:
        raise ErrorConfirmacion("Indica una cantidad entre 1 y 10.000.")
    if not fecha:
        raise ErrorConfirmacion("Para crear el lote se necesita la fecha de vencimiento.")
    if date.fromisoformat(fecha) < hoy:
        raise ErrorConfirmacion("Esa fecha ya pasó: el producto está vencido y debe retirarse, no venderse.")
    with _LOCK:
        nuevo = not ARCHIVO_LOTES.exists()
        n = 0 if nuevo else max(0, sum(1 for _ in open(ARCHIVO_LOTES, encoding="utf-8")) - 1)
        lote_id = f"F{n + 1:04d}"
        with open(ARCHIVO_LOTES, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if nuevo:
                w.writerow(["lote_id", "producto_id", "cantidad", "fecha_vencimiento", "origen_carga"])
            w.writerow([lote_id, producto["producto_id"], cantidad, fecha, "foto"])
    return lote_id


# ---------------------------------------------------------------- consulta y métricas

def listar(origen: str | None = None) -> list[dict]:
    if not ARCHIVO_LECTURAS.exists():
        return []
    with open(ARCHIVO_LECTURAS, encoding="utf-8") as f:
        regs = [json.loads(l) for l in f if l.strip()]
    return [r for r in regs if origen in (None, r["origen"])]


def _tasa(regs: list[dict]) -> dict:
    n = len(regs)
    k = sum(r["fecha_ia_correcta"] for r in regs)
    return {"n": n, "fecha_ia_correcta": k, "porcentaje": round(100 * k / n, 1) if n else None}


def metricas(origen: str | None = None) -> dict:
    # Las respuestas de ejemplo o simuladas (panel de pruebas) no miden a la IA
    todos = [r for r in listar(origen) if r["modo_ia"] not in ("ejemplo", "simulada")]
    trampas = [r for r in todos if r["trampa"]]
    # Una trampa no detectada deja guardada la fecha alterada: ahí no se sabe la fecha real, se excluye
    regs = [r for r in todos if not (r["trampa"] and not r["trampa_detectada"])]
    con_fecha = [r for r in regs if r["final"]["fecha"]]
    sin_alerta = [r for r in regs if not r["ia"]["revisar"]]
    return {
        "total": _tasa(regs),
        "fotos_con_fecha_visible": _tasa(con_fecha),
        "fotos_sin_fecha_visible": _tasa([r for r in regs if not r["final"]["fecha"]]),
        "por_confianza": {c: _tasa([r for r in regs if r["ia"]["confianza"] == c]) for c in ("alta", "media", "baja")},
        "marcadas_para_revisar": _tasa([r for r in regs if r["ia"]["revisar"]]),
        "sin_alerta": _tasa(sin_alerta),
        # Lo más importante: errores de la IA que NO venían marcados (los que podrían pasar inadvertidos)
        "errores_sin_alerta": [r["archivo"] or r["lectura_id"] for r in sin_alerta if not r["fecha_ia_correcta"]],
        "trampas": {"n": len(trampas), "detectadas": sum(bool(r["trampa_detectada"]) for r in trampas),
                    "no_detectadas": [r["archivo"] or r["lectura_id"] for r in trampas if not r["trampa_detectada"]]},
    }


def csv_lecturas(origen: str | None = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["archivo", "fecha_ia", "texto_fecha", "confianza", "alertas", "fecha_confirmada",
                "fecha_ia_correcta", "producto", "producto_via", "trampa", "trampa_detectada", "lote_creado"])
    for r in listar(origen):
        w.writerow([r["archivo"] or r["lectura_id"], r["ia"]["fecha"], r["ia"]["texto_fecha"], r["ia"]["confianza"],
                    " | ".join(r["ia"]["alertas"]), r["final"]["fecha"] or "sin fecha",
                    "si" if r["fecha_ia_correcta"] else "no", r["producto"]["nombre"] or "",
                    r["producto"]["origen"] or "", "si" if r["trampa"] else "",
                    {True: "si", False: "no", None: ""}[r["trampa_detectada"]], r["lote_id"] or ""])
    return buf.getvalue()
