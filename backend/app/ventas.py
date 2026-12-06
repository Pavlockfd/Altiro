"""
Ventas reales del local: el motor las necesita para saber cuánto se vende de cada producto por día.

Dos formas de cargarlas:
1. **Planilla de la caja** (Excel o CSV): la que exporta el sistema de caja o el punto de venta. Se reconocen las
   columnas por su nombre (fecha, producto o código de barras, cantidad). Sirve con una fila por boleta o por día:
   se suman por producto y día. Antes de guardar se muestra una vista previa.
2. **A mano**: "hoy vendí 12 de este producto", para quien no tiene caja con exportación.

Archivo: data/ventas_cargadas.csv (fecha, producto_id, unidades, origen, registrado).
Si un mismo día y producto viene de nuevo en otra planilla, manda la última (re-subir la misma planilla no duplica).
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

import pandas as pd

from . import archivos, catalogo, riesgo

ARCHIVO = riesgo.DATA / "ventas_cargadas.csv"
COLUMNAS = ["fecha", "producto_id", "unidades", "origen", "registrado"]
MAX_DIAS_ATRAS = 400          # historia útil: el motor usa las últimas semanas
MAX_UNIDADES_DIA = 100_000
_LOCK = threading.Lock()

ALIAS = {
    "fecha": ["fecha", "fecha venta", "fecha boleta", "fecha emision", "dia", "date"],
    "codigo_barras": ["codigo de barras", "codigo barras", "cod barras", "ean", "ean13", "barcode", "upc", "gtin",
                      "codigo", "cod", "sku"],
    "nombre": ["producto", "nombre", "descripcion", "detalle", "articulo", "item", "glosa", "nombre producto"],
    "cantidad": ["cantidad", "unidades", "cant", "qty", "vendidas", "unidades vendidas", "cantidad vendida", "kilos"],
}


class ErrorVentas(ValueError):
    pass


def _mapear(cols: list[str]) -> dict[str, str]:
    normal = {c: catalogo._norm(c) for c in cols}
    mapa: dict[str, str] = {}
    for campo, alias in ALIAS.items():
        for a in alias:   # primero coincidencia exacta, luego parcial
            hit = next((c for c, n in normal.items() if n == a and c not in mapa.values()), None) or \
                  next((c for c, n in normal.items() if a in n.split() and c not in mapa.values()), None)
            if hit:
                mapa[campo] = hit
                break
    return mapa


def _fechas(serie: pd.Series) -> pd.Series:
    """Fechas como vienen en Chile (31-12-2026, 31/12/2026), ISO (2026-12-31) o fecha de Excel."""
    texto = serie.astype(str).str.strip().str[:19]
    iso = pd.to_datetime(texto.str[:10], errors="coerce", format="%Y-%m-%d")
    # cada fila se lee por separado (una planilla puede mezclar 03-12-2026 y 03/12/2026)
    resto = pd.to_datetime(texto.where(iso.isna()).str.replace(r"[/.]", "-", regex=True),
                           errors="coerce", dayfirst=True, format="mixed")
    return iso.fillna(resto).dt.date


def leer() -> pd.DataFrame:
    df = archivos.leer_csv(ARCHIVO, COLUMNAS, ("unidades",), fechas=("fecha",), dtype={"producto_id": str})
    return df.dropna(subset=["producto_id"])


def para_motor() -> pd.DataFrame:
    """Ventas cargadas con el formato del motor: fecha, dia_semana, producto_id, unidades."""
    df = leer()
    if df.empty:
        return pd.DataFrame(columns=["fecha", "dia_semana", "producto_id", "unidades"])
    df = df.groupby(["fecha", "producto_id"], as_index=False)["unidades"].sum()
    df["dia_semana"] = pd.to_datetime(df["fecha"]).dt.weekday
    return df[["fecha", "dia_semana", "producto_id", "unidades"]]


def importar(contenido: bytes, nombre_archivo: str, hoy: date, confirmar: bool = False) -> dict:
    """Sin confirmar: vista previa. Confirmando: guarda (por producto y día; reemplaza lo que ya estaba)."""
    df = catalogo._leer_planilla(contenido, nombre_archivo).dropna(how="all")
    if len(df) > catalogo.MAX_FILAS:
        raise ErrorVentas(f"La planilla tiene más de {catalogo.MAX_FILAS:,} filas. Exporta un período más corto."
                          .replace(",", "."))
    df.columns = [catalogo._texto(c)[:60] or f"columna {i + 1}" for i, c in enumerate(df.columns)]
    mapa = _mapear(list(df.columns))
    faltan = [n for c, n in (("fecha", "la fecha"), ("cantidad", "la cantidad")) if c not in mapa]
    if "nombre" not in mapa and "codigo_barras" not in mapa:
        faltan.insert(0, "el producto (nombre o código de barras)")
    if faltan:
        raise ErrorVentas(f"No encontré la columna con {', '.join(faltan)}. Columnas del archivo: {list(df.columns)}")

    # Producto: primero por código de barras, después por nombre exacto (sin tildes ni mayúsculas)
    cat = catalogo.listar()
    por_codigo = {p["codigo_barras"].lstrip("0"): p["producto_id"] for p in cat if p["codigo_barras"]}
    por_nombre = {catalogo._norm(p["nombre"]): p["producto_id"] for p in cat}
    ids, sin_producto = [], {}
    for _, r in df.iterrows():
        pid = None
        if "codigo_barras" in mapa:
            cod = catalogo.limpiar_codigo(r[mapa["codigo_barras"]])
            pid = por_codigo.get(cod.lstrip("0")) if cod else None
        if not pid and "nombre" in mapa:
            nombre = catalogo._texto(r[mapa["nombre"]])
            pid = por_nombre.get(catalogo._norm(nombre))
            if not pid and nombre:
                sin_producto[nombre] = sin_producto.get(nombre, 0) + 1
        ids.append(pid)
    df["_pid"] = ids
    df["_fecha"] = _fechas(df[mapa["fecha"]])
    df["_cant"] = [catalogo._numero(x) for x in df[mapa["cantidad"]]]

    fecha_mala = df["_fecha"].isna()
    futura = df["_fecha"].notna() & (df["_fecha"] > hoy)
    antigua = df["_fecha"].notna() & (df["_fecha"] < hoy - timedelta(days=MAX_DIAS_ATRAS))
    sin_cant = df["_cant"].isna()
    validas = df[df["_pid"].notna() & ~fecha_mala & ~futura & ~antigua & ~sin_cant]
    por_dia = validas.groupby(["_fecha", "_pid"], as_index=False)["_cant"].sum()
    por_dia["_cant"] = por_dia["_cant"].clip(lower=0, upper=MAX_UNIDADES_DIA)   # devoluciones: nunca bajo 0

    dias = sorted(por_dia["_fecha"].unique())
    resumen = {
        "columnas_detectadas": mapa, "filas": len(df), "filas_usadas": len(validas),
        "productos": int(por_dia["_pid"].nunique()), "dias": len(dias),
        "desde": dias[0].isoformat() if dias else None, "hasta": dias[-1].isoformat() if dias else None,
        "unidades": round(float(por_dia["_cant"].sum()), 1),
        "sin_producto": len(sin_producto), "ejemplos_sin_producto": list(sin_producto)[:5],
        "fecha_ilegible": int(fecha_mala.sum()), "fuera_de_rango": int((futura | antigua).sum()),
        "sin_cantidad": int(sin_cant.sum()), "importado": False,
    }
    avisos = []
    if sin_producto:
        avisos.append(f"{len(sin_producto)} productos de la planilla no están en tu lista: sus ventas no se usan. "
                      "Súbelos primero en «Importar la lista de productos» y vuelve a subir esta planilla.")
    if dias and len(dias) < 14:
        avisos.append(f"La planilla trae {len(dias)} días. Con 4 semanas el motor calcula mejor (usa el promedio "
                      "de cada día de la semana).")
    resumen["avisos"] = avisos
    if not len(por_dia):
        raise ErrorVentas("No quedó ninguna venta para guardar: " + (avisos[0] if avisos else
                          "revisa que la fecha y la cantidad estén bien escritas."))

    if confirmar:
        ahora = datetime.now().isoformat(timespec="seconds")
        nuevas = pd.DataFrame({"fecha": [d.isoformat() for d in por_dia["_fecha"]], "producto_id": por_dia["_pid"],
                               "unidades": por_dia["_cant"].round(2), "origen": "planilla", "registrado": ahora})
        with _LOCK:
            previas = leer()
            claves = set(zip(nuevas["fecha"], nuevas["producto_id"]))
            quedan = pd.Series([(f, p) not in claves for f, p in zip(previas["fecha"], previas["producto_id"])],
                               index=previas.index, dtype=bool)
            previas = previas.loc[quedan]
            todo = pd.concat([x for x in (previas[COLUMNAS], nuevas) if len(x)], ignore_index=True)
            todo = todo.sort_values(["fecha", "producto_id"])
            archivos.escribir_atomico(ARCHIVO, todo.to_csv(index=False))
        resumen["importado"] = True
    return resumen


def registrar(producto_id: str, unidades: float, fecha: date, hoy: date) -> dict:
    """Venta anotada a mano: reemplaza lo anotado antes para ese producto y día."""
    if not catalogo.obtener(producto_id):
        raise ErrorVentas("El producto no está en tu lista.")
    if not 0 <= unidades <= MAX_UNIDADES_DIA:
        raise ErrorVentas("Escribe cuántas unidades se vendieron (0 o más).")
    if fecha > hoy:
        raise ErrorVentas("No se pueden anotar ventas de días que aún no pasan.")
    if fecha < hoy - timedelta(days=MAX_DIAS_ATRAS):
        raise ErrorVentas("Esa fecha es demasiado antigua.")
    with _LOCK:
        previas = leer()
        previas = previas[~((previas["fecha"] == fecha.isoformat()) & (previas["producto_id"] == producto_id))]
        fila = {"fecha": fecha.isoformat(), "producto_id": producto_id, "unidades": round(float(unidades), 2),
                "origen": "manual", "registrado": datetime.now().isoformat(timespec="seconds")}
        todo = pd.concat([x for x in (previas[COLUMNAS], pd.DataFrame([fila])) if len(x)], ignore_index=True)
        archivos.escribir_atomico(ARCHIVO, todo.to_csv(index=False))
    return fila


MAX_UNIDADES_VENTA = 1000     # una venta en caja (un cliente)


def vender(producto_id: str, unidades: float, hoy: date) -> dict:
    """Venta en el momento (pestaña Recibir y vender): se SUMA a lo vendido hoy y el stock baja al tiro.

    Cada venta queda como una fila con origen "caja"; `registrado` (con microsegundos) la identifica para deshacerla.
    """
    if not catalogo.obtener(producto_id):
        raise ErrorVentas("El producto no está en tu lista.")
    if not 0 < unidades <= MAX_UNIDADES_VENTA:
        raise ErrorVentas(f"Escribe cuántas unidades se vendieron (entre 1 y {MAX_UNIDADES_VENTA}).")
    fila = {"fecha": hoy.isoformat(), "producto_id": producto_id, "unidades": round(float(unidades), 2),
            "origen": "caja", "registrado": datetime.now().isoformat(timespec="microseconds")}
    with _LOCK:
        archivos.anexar_csv(ARCHIVO, COLUMNAS, fila)
    return fila


def deshacer(producto_id: str, registrado: str, hoy: date) -> bool:
    """Borra una venta en caja de hoy (la que se registró en `registrado`). Las de días anteriores no se tocan."""
    with _LOCK:
        df = leer()
        es = ((df["origen"] == "caja") & (df["producto_id"] == producto_id) & (df["registrado"] == registrado)
              & (df["fecha"] == hoy.isoformat()))
        if not es.any():
            return False
        df = df.drop(index=es[es].index[0])
        archivos.escribir_atomico(ARCHIVO, df[COLUMNAS].to_csv(index=False))
    return True


def de_hoy(hoy: date) -> list[dict]:
    """Ventas en caja de hoy, la más reciente primero."""
    df = leer()
    df = df[(df["origen"] == "caja") & (df["fecha"] == hoy.isoformat())].sort_values("registrado", ascending=False)
    return df[["producto_id", "unidades", "registrado"]].to_dict("records")


def vendido_hoy_desde(hoy: date) -> pd.DataFrame:
    """Ventas reales de hoy con la hora en que se anotaron (para no restar dos veces lo que ya reflejó un conteo)."""
    df = leer()
    return df[df["fecha"] == hoy.isoformat()][["producto_id", "unidades", "registrado"]]


def resumen(hoy: date) -> dict:
    """Qué ventas tiene el motor: días, productos y si alcanzan para calcular bien."""
    df = leer()
    if df.empty:
        return {"dias": 0, "productos": 0, "desde": None, "hasta": None, "ultimas_4_semanas": 0}
    fechas = pd.to_datetime(df["fecha"]).dt.date
    recientes = fechas[fechas >= hoy - timedelta(weeks=4)]
    return {"dias": int(fechas.nunique()), "productos": int(df["producto_id"].nunique()),
            "desde": min(fechas).isoformat(), "hasta": max(fechas).isoformat(),
            "ultimas_4_semanas": int(recientes.nunique())}


def borrar() -> None:
    ARCHIVO.unlink(missing_ok=True)
