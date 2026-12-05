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
import re
import threading
import uuid
from datetime import date, datetime, timedelta

import pandas as pd

from . import archivos, catalogo, riesgo

ARCHIVO_LECTURAS = riesgo.DATA / "lecturas.jsonl"        # una línea JSON por confirmación
ARCHIVO_LOTES = riesgo.DATA / "lotes_cargados.csv"        # lotes creados desde fotos
ARCHIVO_PENDIENTES = riesgo.DATA / "lecturas_pendientes.jsonl"   # lecturas de la IA aún sin confirmar
MAX_DIAS_SIN_PRODUCTO = 5 * 365   # sin producto conocido, una fecha a más de 5 años es sospechosa

# Reentrante: confirmar() lo toma entero (revisar que no esté confirmada + crear el lote + guardar), así dos
# confirmaciones simultáneas de la misma foto no crean dos lotes.
_LOCK = threading.RLock()
_PENDIENTES: dict[str, dict] = {}   # copia en memoria de ARCHIVO_PENDIENTES (sobrevive a reinicios)
MAX_PENDIENTES = 2000              # lecturas sin confirmar que se recuerdan (las más antiguas se olvidan)
COLS_LOTES = ["lote_id", "producto_id", "cantidad", "fecha_vencimiento", "origen_carga", "fecha_stock"]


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
    pend = {"ts": datetime.now().isoformat(timespec="seconds"), "foto_sha": foto_sha,
            "modo": lectura.get("modo", "ia"), "lectura": dict(lectura),
            "producto_por_codigo": producto["producto_id"] if producto else None}
    with _LOCK:   # también a disco: si el servidor se reinicia a mitad de una carga, la confirmación igual funciona
        _PENDIENTES[lectura_id] = pend
        while len(_PENDIENTES) > MAX_PENDIENTES:
            _PENDIENTES.pop(next(iter(_PENDIENTES)))
        archivos.anexar_json(ARCHIVO_PENDIENTES, {"lectura_id": lectura_id, **pend})
        _podar_pendientes()
    return out


def _podar_pendientes() -> None:
    """El archivo de pendientes no crece sin fin: pasado el doble del máximo, se dejan las más recientes."""
    if ARCHIVO_PENDIENTES.exists() and ARCHIVO_PENDIENTES.stat().st_size > MAX_PENDIENTES * 2 * 1500:
        regs = archivos.leer_json(ARCHIVO_PENDIENTES)[-MAX_PENDIENTES:]
        archivos.escribir_atomico(ARCHIVO_PENDIENTES,
                                  "".join(archivos.json_linea(r) for r in regs))


def _pendiente_valida(reg: dict) -> bool:
    return (isinstance(reg.get("lectura"), dict) and isinstance(reg.get("ts"), str)
            and isinstance(reg.get("modo"), str))


def _pendiente(lectura_id: str) -> dict:
    """Busca la lectura en memoria y, si el servidor se reinició, en el archivo."""
    if not re.fullmatch(r"[0-9a-f]{12}", lectura_id or ""):
        raise ErrorConfirmacion("Lectura no encontrada. Vuelve a sacar la foto.")
    if lectura_id not in _PENDIENTES:
        for reg in archivos.leer_json(ARCHIVO_PENDIENTES):
            if reg.get("lectura_id") == lectura_id and _pendiente_valida(reg):
                _PENDIENTES[lectura_id] = {k: v for k, v in reg.items() if k != "lectura_id"}
    if lectura_id not in _PENDIENTES:
        raise ErrorConfirmacion("Lectura no encontrada. Vuelve a sacar la foto.")
    return _PENDIENTES[lectura_id]


def evaluar_pendiente(lectura_id: str, producto_id: str | None, hoy: date) -> dict:
    pend = _pendiente(lectura_id)
    producto = catalogo.obtener(producto_id) if producto_id else None
    return evaluar(pend["lectura"], producto, hoy)


# ---------------------------------------------------------------- confirmación

def confirmar(lectura_id: str, c: dict, hoy: date) -> dict:
    """c: producto_id, producto_origen (codigo|lista|nuevo), fecha (None = sin fecha visible),
    fecha_mostrada, trampa, origen, archivo, crear_lote, cantidad, responsable."""
    with _LOCK:
        return _confirmar(lectura_id, c, hoy)


def _confirmar(lectura_id: str, c: dict, hoy: date) -> dict:
    pend = _pendiente(lectura_id)
    if any(r["lectura_id"] == lectura_id for r in listar()):
        # Un doble toque o un reintento no debe crear dos lotes iguales
        raise ErrorConfirmacion("Esta foto ya se confirmó. Para otro lote, saca una foto nueva.")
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
        "origen": c.get("origen", "app"), "archivo": c.get("archivo"), "foto_sha": pend.get("foto_sha"),
        "modo_ia": pend["modo"], "responsable": c.get("responsable", "encargado"),
        "ia": {"fecha": fecha_ia, "confianza": lectura.get("confianza"), "solo_mes_anio": lectura.get("solo_mes_anio"),
               "texto_fecha": lectura.get("texto_fecha"), "texto_leido": lectura.get("texto_leido"),
               "producto_visible": lectura.get("producto_visible"),
               "alertas": ev["alertas"], "revisar": ev["revisar"]},
        "producto": {"producto_id": producto["producto_id"] if producto else None,
                     "nombre": producto["nombre"] if producto else None,
                     "origen": c.get("producto_origen"), "por_codigo": pend.get("producto_por_codigo")},
        "mostrado": {"fecha": fecha_mostrada},
        "final": {"fecha": fecha_final},
        "fecha_ia_correcta": fecha_ia == fecha_final,
        "trampa": bool(c.get("trampa")),
        "trampa_detectada": (fecha_final != fecha_mostrada) if c.get("trampa") else None,
        "lote_id": None,
    }

    if c.get("crear_lote"):
        registro["lote_id"] = _crear_lote(producto, c.get("cantidad"), fecha_final, hoy)

    archivos.anexar_json(ARCHIVO_LECTURAS, registro)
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
    if date.fromisoformat(fecha) > hoy + timedelta(days=5 * 366):
        raise ErrorConfirmacion("Esa fecha está a más de 5 años: revisa el año en el envase.")
    with _LOCK:
        previos = archivos.leer_csv(ARCHIVO_LOTES, COLS_LOTES, dtype={"lote_id": str})
        if ARCHIVO_LOTES.exists() and "fecha_stock" not in pd.read_csv(ARCHIVO_LOTES, nrows=0).columns:
            # archivos de antes de existir fecha_stock: se agrega la columna (vacía = desde hoy)
            archivos.escribir_atomico(ARCHIVO_LOTES, previos[COLS_LOTES].to_csv(index=False))
        # el número sigue al mayor existente (no a la cantidad de líneas: una línea dañada no repite un id)
        usados = [int(m.group(1)) for x in previos["lote_id"].astype(str) if (m := re.fullmatch(r"F(\d+)", x))]
        lote_id = f"F{max(usados, default=0) + 1:04d}"
        archivos.anexar_csv(ARCHIVO_LOTES, COLS_LOTES,
                            {"lote_id": lote_id, "producto_id": producto["producto_id"], "cantidad": cantidad,
                             "fecha_vencimiento": fecha, "origen_carga": "foto", "fecha_stock": hoy.isoformat()})
    return lote_id


# ---------------------------------------------------------------- consulta y métricas

def listar(origen: str | None = None) -> list[dict]:
    regs = [r for r in archivos.leer_json(ARCHIVO_LECTURAS) if _lectura_valida(r)]
    return [r for r in regs if origen in (None, r["origen"])]


def _lectura_valida(r: dict) -> bool:
    """Un registro con la forma esperada (uno editado a mano o a medias se ignora, no bota las métricas)."""
    try:
        return (isinstance(r["lectura_id"], str) and isinstance(r["ia"], dict) and isinstance(r["final"], dict)
                and isinstance(r["producto"], dict) and isinstance(r["ia"].get("alertas", []), list)
                and all(k in r for k in ("origen", "modo_ia", "trampa", "fecha_ia_correcta")))
    except (KeyError, TypeError):
        return False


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
        w.writerow([archivos.celda_segura(x) for x in [r["archivo"] or r["lectura_id"], r["ia"]["fecha"], r["ia"]["texto_fecha"], r["ia"]["confianza"],
                    " | ".join(map(str, r["ia"].get("alertas") or [])), r["final"]["fecha"] or "sin fecha",
                    "si" if r["fecha_ia_correcta"] else "no", r["producto"]["nombre"] or "",
                    r["producto"]["origen"] or "", "si" if r["trampa"] else "",
                    {True: "si", False: "no"}.get(r["trampa_detectada"], ""), r.get("lote_id") or ""]])
    return buf.getvalue()
