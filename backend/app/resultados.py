"""Resultados: qué pasó de verdad en el local en los últimos días.

- **Merma real**: lo que la persona registró al retirar lotes vencidos (unidades botadas y donadas), valorizado a
  costo. No es una estimación: es lo que se contó.
- **Vencido sin retirar**: un lote que llegó a su fecha sin venderse y que nadie ha retirado cuenta solo como botado
  (todo lo que le quedaba), el día siguiente a su vencimiento, marcado como automático. Cuando alguien lo retira y
  registra lo que de verdad se botó o donó, ese registro lo reemplaza.
- **Acciones**: qué sugerencias se aprobaron, ajustaron o descartaron, y lo que el motor estimaba que evitarían en
  el momento de aprobarlas (eso sí es estimado, y se muestra como tal).
- **Tiempo de carga**: cuántos segundos tomó registrar cada lote, desde que se empieza hasta que se crea.

Los datos vienen de los registros que ya existen (cierres, decisiones, cargas): no se inventa nada.
"""
from __future__ import annotations

import statistics
import threading
from datetime import date, datetime, timedelta

import pandas as pd

from . import archivos, decisiones, inventario, riesgo

ARCHIVO_CARGAS = riesgo.DATA / "cargas.csv"
COLS_CARGAS = ["lote_id", "fecha", "segundos", "via", "registrado"]
_LOCK = threading.Lock()

NOTAS = [
    "La merma real es lo que se registró al retirar lotes vencidos: botado y donado, a costo.",
    "Lo que vence sin venderse cuenta solo como botado (lo que quedaba del lote), marcado como automático. "
    "Al retirarlo desde «Hoy» se reemplaza por lo que de verdad se botó o donó.",
    "Lo evitado por las acciones es la estimación del motor al momento de aprobarlas; no se mide aparte.",
    "Aún no hay línea base: para comparar con el antes, registra la merma de 2 semanas sin usar las sugerencias.",
]


# ---------------------------------------------------------------- tiempo de carga

def registrar_carga(lote_id: str, segundos: float | None, via: str, hoy: date) -> None:
    """Guarda cuánto tardó cargar un lote. Tiempos absurdos (pestaña olvidada abierta) no se guardan."""
    if segundos is None or not 0 < segundos < 3600:
        return
    with _LOCK:
        archivos.anexar_csv(ARCHIVO_CARGAS, COLS_CARGAS, {"lote_id": lote_id, "fecha": hoy.isoformat(), "segundos": round(segundos, 1), "via": via,
                        "registrado": datetime.now().isoformat(timespec="seconds")})


def cargas() -> pd.DataFrame:
    return archivos.leer_csv(ARCHIVO_CARGAS, COLS_CARGAS, ("segundos",), fechas=("fecha",), dtype={"lote_id": str})


def _tiempos(segundos: list[float]) -> dict:
    if not segundos:
        return {"lotes": 0, "mediana_segundos": None, "mas_lento_segundos": None}
    return {"lotes": len(segundos), "mediana_segundos": round(statistics.median(segundos), 1),
            "mas_lento_segundos": round(max(segundos), 1)}


# ---------------------------------------------------------------- resultados

def calcular(hoy: date, dias: int = 28, analisis: dict | None = None) -> dict:
    """`analisis`: riesgo.analizar(hoy) si ya se tiene (la API lo guarda en caché); si no, se calcula."""
    dias = max(1, min(int(dias), 366))
    desde = hoy - timedelta(days=dias - 1)
    en_rango = lambda f: desde.isoformat() <= str(f) <= hoy.isoformat()

    d = riesgo.cargar()
    prod = d["productos"].set_index("producto_id")
    lotes = d["lotes"].drop_duplicates("lote_id", keep="last").set_index("lote_id")

    def info(lote_id: str) -> dict:
        if lote_id not in lotes.index or lotes.loc[lote_id, "producto_id"] not in prod.index:
            return {"nombre": "?", "categoria": "Sin categoría", "costo": None}
        p = prod.loc[lotes.loc[lote_id, "producto_id"]]
        return {"nombre": p.nombre, "categoria": p.categoria, "costo": None if pd.isna(p.costo) else float(p.costo)}

    # Cierres: merma real
    retiros, agotados = [], 0
    for c in inventario.cierres().itertuples():
        if not en_rango(c.fecha):
            continue
        if c.motivo == "agotado":
            agotados += 1
            continue
        i = info(c.lote_id)
        botadas, donadas = int(c.botadas), int(c.donadas)
        retiros.append({"fecha": c.fecha, "lote_id": c.lote_id, "producto": i["nombre"], "categoria": i["categoria"],
                        "botadas": botadas, "donadas": donadas,
                        "costo_botado": None if i["costo"] is None else int(round(botadas * i["costo"])),
                        "costo_donado": None if i["costo"] is None else int(round(donadas * i["costo"])),
                        "automatico": False})

    # Vencidos que nadie retiró (el análisis ya deja fuera los cerrados y los agotados): todo lo que quedaba se
    # cuenta como botado el primer día en que ya no se podía vender
    analisis = analisis if analisis is not None else riesgo.analizar(hoy)
    for l in analisis["lotes"]:
        if l["nivel"] != "vencido" or l["cantidad"] <= 0:
            continue
        fecha = (date.fromisoformat(l["fecha_vencimiento"]) + timedelta(days=1)).isoformat()
        if not en_rango(fecha):
            continue
        i = info(l["lote_id"])
        retiros.append({"fecha": fecha, "lote_id": l["lote_id"], "producto": l["nombre"], "categoria": l["categoria"],
                        "botadas": int(l["cantidad"]), "donadas": 0,
                        "costo_botado": None if i["costo"] is None else int(round(l["cantidad"] * i["costo"])),
                        "costo_donado": 0 if i["costo"] is not None else None,
                        "automatico": True, "stock_origen": l.get("stock_origen", "estimado")})
    automaticos = [x for x in retiros if x["automatico"]]

    # Decisiones: la última sobre cada acción de cada lote
    ultimas: dict[tuple, dict] = {}
    for x in decisiones.listar():
        if en_rango(x.get("hoy")):
            ultimas[(x["lote_id"], x["accion_tipo"])] = x
    tomadas = list(ultimas.values())
    aprobadas = [x for x in tomadas if x["decision"] in ("aprobada", "ajustada")]

    # Serie por día (para gráficos)
    serie = []
    for k in range(dias):
        f = (desde + timedelta(days=k)).isoformat()
        r = [x for x in retiros if x["fecha"] == f]
        serie.append({"fecha": f, "botadas": sum(x["botadas"] for x in r), "donadas": sum(x["donadas"] for x in r),
                      "costo_botado": sum(x["costo_botado"] or 0 for x in r),
                      "botadas_automaticas": sum(x["botadas"] for x in r if x["automatico"]),
                      "acciones_aprobadas": sum(1 for x in aprobadas if x.get("hoy") == f),
                      # lo que el motor estimó al aprobar las acciones de ese día (no es lo medido)
                      "merma_evitada": sum((x.get("estimado") or {}).get("merma_evitada", 0)
                                           for x in aprobadas if x.get("hoy") == f),
                      "ganancia_neta": sum((x.get("estimado") or {}).get("ganancia_neta", 0)
                                           for x in aprobadas if x.get("hoy") == f)})

    por_categoria: dict[str, dict] = {}
    for x in retiros:
        g = por_categoria.setdefault(x["categoria"], {"categoria": x["categoria"], "botadas": 0, "donadas": 0,
                                                      "costo_botado": 0})
        g["botadas"] += x["botadas"]; g["donadas"] += x["donadas"]; g["costo_botado"] += x["costo_botado"] or 0

    cg = cargas()
    cg = cg[[en_rango(f) for f in cg["fecha"]]] if len(cg) else cg
    seg = lambda via=None: [float(s) for s, v in zip(cg["segundos"], cg["via"]) if via in (None, v)]

    return {
        "desde": desde.isoformat(), "hasta": hoy.isoformat(), "dias": dias,
        "merma_real": {
            "lotes_retirados": len(retiros) - len(automaticos),
            "lotes_vencidos_sin_retirar": len(automaticos),
            "unidades_automaticas": sum(x["botadas"] for x in automaticos),
            "costo_automatico": sum(x["costo_botado"] or 0 for x in automaticos),
            "unidades_botadas": sum(x["botadas"] for x in retiros),
            "unidades_donadas": sum(x["donadas"] for x in retiros),
            "costo_botado": sum(x["costo_botado"] or 0 for x in retiros),
            "costo_donado": sum(x["costo_donado"] or 0 for x in retiros),
            "retiros_sin_costo": sum(1 for x in retiros if x["costo_botado"] is None and x["botadas"]),
        },
        "lotes_agotados": agotados,
        "acciones": {
            "decididas": len(tomadas),
            "aprobadas": len(aprobadas),
            "descartadas": sum(1 for x in tomadas if x["decision"] == "descartada"),
            "por_tipo": {t: sum(1 for x in aprobadas if x["accion_tipo"] == t)
                         for t in ("descuento", "pack", "aviso")},
            "merma_evitada_estimada": sum((x.get("estimado") or {}).get("merma_evitada", 0) for x in aprobadas),
            "ganancia_neta_estimada": sum((x.get("estimado") or {}).get("ganancia_neta", 0) for x in aprobadas),
        },
        "carga": {**_tiempos(seg()), "con_foto": _tiempos(seg("foto")), "a_mano": _tiempos(seg("manual"))},
        "serie": serie,
        "por_categoria": sorted(por_categoria.values(), key=lambda g: -g["costo_botado"]),
        "retiros": sorted(retiros, key=lambda x: x["fecha"], reverse=True),
        "notas": NOTAS,
        # demo: hay retiros del historial de ejemplo (sintético) en el período; la pantalla lo avisa
        "historial_ejemplo": any(str(x["lote_id"]).startswith("H") for x in retiros),
    }
