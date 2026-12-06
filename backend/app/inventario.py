"""Stock de cada lote: cuánto queda, conteos reales y cierre del lote.

- **Stock estimado**: la cantidad del lote en su fecha de ingreso (o del último conteo), menos la venta de cada día
  repartida FIFO entre los lotes abiertos del producto (el que vence antes se vende primero). Para los días con venta
  registrada se usa la real; si no hay registro, la pronosticada.
- **Conteo** ("Quedan X"): la persona cuenta el lote y ese número reemplaza al estimado desde ese día.
- **Cierre**: el lote sale del análisis porque se agotó o porque se retiró vencido (registrando cuántas unidades se
  botaron o donaron). Ese registro es la base para medir la merma real.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

import pandas as pd

from . import archivos, riesgo

ARCHIVO_CONTEOS = riesgo.DATA / "conteos.csv"
ARCHIVO_CIERRES = riesgo.DATA / "cierres.csv"
COLS_CONTEOS = ["lote_id", "fecha", "cantidad", "responsable", "registrado"]
COLS_CIERRES = ["lote_id", "fecha", "motivo", "botadas", "donadas", "responsable", "registrado"]
MOTIVOS = {"agotado": "se vendió o se acabó", "retirado": "se retiró de la venta"}

_LOCK = threading.Lock()
MAX_DIAS_HISTORIA = 1100   # el stock se recalcula como mucho desde ~3 años atrás (acota el cálculo)


class ErrorInventario(ValueError):
    pass


def _leer(ruta, columnas, numericas) -> pd.DataFrame:
    return archivos.leer_csv(ruta, columnas, numericas, fechas=("fecha",), dtype={"lote_id": str})


def _agregar(ruta, columnas, fila: dict) -> None:
    with _LOCK:
        archivos.anexar_csv(ruta, columnas, fila)


def conteos() -> pd.DataFrame:
    return _leer(ARCHIVO_CONTEOS, COLS_CONTEOS, ("cantidad",))


def cierres() -> pd.DataFrame:
    return _leer(ARCHIVO_CIERRES, COLS_CIERRES, ("botadas", "donadas"))


def cerrados(hoy: date) -> set[str]:
    """Lotes cerrados hasta `hoy` (con la fecha de prueba en el pasado, un cierre posterior aún no cuenta)."""
    c = cierres()
    return set(c.loc[pd.to_datetime(c["fecha"]).dt.date <= hoy, "lote_id"]) if len(c) else set()


# ---------------------------------------------------------------- stock

def _vendido_hoy(lotes: pd.DataFrame, cont: pd.DataFrame, vendidas: dict, hoy: date) -> dict[str, float]:
    """Unidades vendidas hoy por producto que aún hay que restar del stock.

    Si hoy se contó un lote del producto, las ventas anotadas antes del conteo ya están reflejadas en lo contado:
    solo se restan las posteriores.
    """
    total = {pid: float(u) for (pid, f), u in vendidas.items() if f == hoy}
    if not total or cont.empty:
        return total
    de_hoy = cont[cont["fecha"] == hoy.isoformat()]
    if de_hoy.empty:
        return total
    producto = dict(zip(lotes["lote_id"], lotes["producto_id"]))
    ultimo: dict[str, str] = {}
    for c in de_hoy.itertuples():
        pid = producto.get(c.lote_id)
        if pid and str(c.registrado) > ultimo.get(pid, ""):
            ultimo[pid] = str(c.registrado)
    if not ultimo:
        return total
    from . import ventas   # aquí para evitar import circular
    reales = ventas.vendido_hoy_desde(hoy)
    for pid, desde in ultimo.items():
        filas = reales[(reales["producto_id"] == pid) & (reales["registrado"].astype(str) > desde)]
        total[pid] = float(filas["unidades"].sum())
    return total


def stock_lotes(lotes: pd.DataFrame, ventas: pd.DataFrame, pron: pd.DataFrame, hoy: date) -> dict[str, dict]:
    """Stock de cada lote en este momento: {lote_id: {stock, origen, fecha_base}}. Al de los días anteriores se le
    resta lo vendido hoy hasta ahora.

    `lotes` necesita lote_id, producto_id, cantidad, fecha_vencimiento (date) y fecha_stock (date: día en que
    `cantidad` era cierta; si falta, se asume `hoy`).
    """
    cont = conteos()
    cont = cont[pd.to_datetime(cont["fecha"]).dt.date <= hoy] if len(cont) else cont
    eventos: dict[str, list[tuple[date, float, str]]] = {}
    for l in lotes.itertuples():
        base = hoy if pd.isna(l.fecha_stock) else l.fecha_stock   # sin fecha: el stock vale desde hoy
        eventos[l.lote_id] = [(min(base, hoy), float(l.cantidad), "estimado")]
    for c in cont.itertuples():
        if c.lote_id in eventos:
            eventos[c.lote_id].append((date.fromisoformat(str(c.fecha)), float(c.cantidad), "contado"))
    inicio = hoy - timedelta(days=MAX_DIAS_HISTORIA)
    for i, ev in eventos.items():
        ev.sort(key=lambda e: e[0])   # a igual fecha, el conteo (agregado después) queda último y manda
        antiguos = [e for e in ev if e[0] < inicio]
        if antiguos:   # muy antiguo: se parte del último dato conocido, puesto en el día de inicio
            eventos[i] = [(inicio, antiguos[-1][1], antiguos[-1][2])] + [e for e in ev if e[0] >= inicio]

    vendidas = {}
    if len(ventas):
        v = ventas.copy()
        v["fecha"] = pd.to_datetime(v["fecha"]).dt.date
        vendidas = v.groupby(["producto_id", "fecha"])["unidades"].sum().to_dict()
    vendido_hoy = _vendido_hoy(lotes, cont, vendidas, hoy)

    out: dict[str, dict] = {}
    for pid, grupo in lotes.groupby("producto_id"):
        grupo = grupo.sort_values("fecha_vencimiento")
        ids = list(grupo["lote_id"])
        vence = dict(zip(grupo["lote_id"], grupo["fecha_vencimiento"]))
        stock: dict[str, float] = {}
        estado = {i: ("estimado", None) for i in ids}
        dia = min(eventos[i][0][0] for i in ids)
        while dia <= hoy:
            for i in ids:   # ingresos y conteos de este día fijan el stock al inicio del día
                for f, cant, origen in eventos[i]:
                    if f == dia:
                        stock[i] = cant
                        estado[i] = (origen, f)
            if dia == hoy:   # hoy solo se resta lo ya vendido (venta en caja o anotada), nunca lo pronosticado
                demanda = vendido_hoy.get(pid, 0.0)
            elif (pid, dia) in vendidas:
                demanda = float(vendidas[(pid, dia)])
            elif pid in pron.index:
                demanda = float(pron.loc[pid].get(dia.weekday(), 0.0))
            else:
                demanda = 0.0
            for i in ids:   # FIFO: se vende primero lo que vence antes; lo vencido ya no se vende
                if demanda <= 0:
                    break
                if i in stock and stock[i] > 0 and vence[i] >= dia:
                    sale = min(stock[i], demanda)
                    stock[i] -= sale
                    demanda -= sale
            if dia == hoy:
                break
            dia += timedelta(days=1)
        for i in ids:
            origen, f = estado[i]
            out[i] = {"stock": round(stock.get(i, 0.0), 1), "origen": origen,
                      "fecha_base": f.isoformat() if f else None}
    return out


# ---------------------------------------------------------------- registro

def _lote(lote_id: str, hoy: date) -> dict:
    d = riesgo.cargar()
    lotes = d["lotes"]
    fila = lotes[lotes["lote_id"] == lote_id]
    if fila.empty:
        raise ErrorInventario("Lote no encontrado.")
    if lote_id in cerrados(hoy):
        raise ErrorInventario("Ese lote ya está cerrado.")
    return fila.iloc[0].to_dict()


def registrar_conteo(lote_id: str, cantidad: int, hoy: date, responsable: str = "encargado") -> dict:
    """"Quedan X": reemplaza el stock estimado. Contar 0 cierra el lote como agotado."""
    lote = _lote(lote_id, hoy)
    if cantidad is None or cantidad < 0:
        raise ErrorInventario("Indica cuántas unidades quedan (0 o más).")
    if cantidad > int(lote["cantidad"]):
        raise ErrorInventario(f"Ese lote ingresó con {int(lote['cantidad'])} u.: no pueden quedar más.")
    ahora = datetime.now().isoformat(timespec="microseconds")   # se compara con la hora de las ventas de hoy
    _agregar(ARCHIVO_CONTEOS, COLS_CONTEOS, {"lote_id": lote_id, "fecha": hoy.isoformat(), "cantidad": cantidad,
                                             "responsable": responsable, "registrado": ahora})
    if cantidad == 0:
        return registrar_cierre(lote_id, "agotado", 0, 0, hoy, responsable)
    return {"lote_id": lote_id, "stock": cantidad, "cerrado": False}


def registrar_cierre(lote_id: str, motivo: str, botadas: int, donadas: int, hoy: date,
                     responsable: str = "encargado") -> dict:
    """Cierra el lote. Si se retiró, registra cuántas unidades se botaron y cuántas se donaron (la merma real)."""
    lote = _lote(lote_id, hoy)
    if motivo not in MOTIVOS:
        raise ErrorInventario("Motivo debe ser 'agotado' o 'retirado'.")
    botadas, donadas = int(botadas or 0), int(donadas or 0)
    if botadas < 0 or donadas < 0:
        raise ErrorInventario("Las unidades no pueden ser negativas.")
    if botadas + donadas > int(lote["cantidad"]):
        raise ErrorInventario(f"Ese lote ingresó con {int(lote['cantidad'])} u.: revisa las cantidades.")
    _agregar(ARCHIVO_CIERRES, COLS_CIERRES, {"lote_id": lote_id, "fecha": hoy.isoformat(), "motivo": motivo,
                                             "botadas": botadas, "donadas": donadas, "responsable": responsable,
                                             "registrado": datetime.now().isoformat(timespec="seconds")})
    return {"lote_id": lote_id, "cerrado": True, "motivo": motivo, "botadas": botadas, "donadas": donadas}
