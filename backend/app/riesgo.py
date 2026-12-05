"""
Motor de riesgo de merma y sugerencia de acciones de AlTiro.

Idea central: para cada lote, ¿alcanza la venta esperada hasta su vencimiento
para venderlo entero? Si no, ¿qué descuento mínimo (respetando el piso de precio
del comercio) lo vende a tiempo? Si ni así alcanza: pack, aviso a suscritos o donación.

Es deliberadamente simple y explicable: un encargado de minimarket tiene que
entender por qué se le sugiere algo. Todos los supuestos están en CONFIG.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"

CONFIG = {
    # Semanas de historia para estimar la venta por día de la semana
    "semanas_pronostico": 4,
    # Escalera de descuentos que puede sugerir el sistema (el comercio la ajusta)
    "escalera_descuentos": [0.10, 0.20, 0.30, 0.40, 0.50],
    # Piso de precio como fracción del costo. 1.0 = nunca vender bajo costo
    "piso_sobre_costo": 1.0,
    # El último día se permite bajar hasta esta fracción del costo: recuperar algo es mejor que botar
    "piso_ultimo_dia": 0.6,
    # SUPUESTO a calibrar en piloto: % extra de venta por cada 1% de descuento
    "elasticidad": {"Lácteos": 3.0, "Panadería": 2.5, "Fiambres": 2.5, "Carnes": 2.5,
                    "Frutas y verduras": 3.0, "Preparados": 3.5},
    # Se considera "vendido a tiempo" si se espera vender al menos esta fracción del lote
    "umbral_liquidado": 0.95,
    # Bajo este monto a costo, un lote en riesgo nunca se marca rojo (evita ruido)
    "monto_minimo_rojo": 5000,
}


@dataclass
class Accion:
    tipo: str                      # descuento | pack | aviso | donacion
    detalle: str
    precio_sugerido: int | None = None
    descuento: float | None = None
    unidades_rescatadas: float = 0.0
    monto_rescatado: int = 0       # ingreso por unidades que sin acción serían merma


@dataclass
class LoteEnRiesgo:
    lote_id: str
    producto_id: str
    nombre: str
    categoria: str
    cantidad: int
    fecha_vencimiento: str
    dias_restantes: int
    venta_esperada: float          # venta que le alcanza a este lote sin acción
    unidades_en_riesgo: float
    costo_merma: int               # $ a costo que se perderían sin acción
    nivel: str                     # verde | amarillo | rojo
    explicacion: str
    acciones: list[Accion] = field(default_factory=list)


def cargar(data_dir: Path = DATA) -> dict[str, pd.DataFrame]:
    d = {n: pd.read_csv(data_dir / f"{n}.csv")
         for n in ("productos", "ventas", "lotes", "clientes")}
    if data_dir == DATA:   # catálogo completo: base + productos importados por el local
        from . import catalogo
        d["productos"] = catalogo.cargar()
    # Lotes creados desde la app al confirmar una foto (ver lecturas.py)
    extra = data_dir / "lotes_cargados.csv"
    if extra.exists():
        d["lotes"] = pd.concat([d["lotes"], pd.read_csv(extra)], ignore_index=True)
    return d


def pronostico_diario(ventas: pd.DataFrame, hoy: date, semanas: int) -> pd.DataFrame:
    """Venta promedio por producto y día de la semana en las últimas `semanas`."""
    v = ventas.copy()
    v["fecha"] = pd.to_datetime(v["fecha"]).dt.date
    v = v[(v["fecha"] < hoy) & (v["fecha"] >= hoy - timedelta(weeks=semanas))]
    return v.groupby(["producto_id", "dia_semana"])["unidades"].mean().unstack(fill_value=0)


def venta_en_ventana(pron: pd.DataFrame, producto_id: str, desde: date, hasta: date) -> float:
    """Venta esperada entre `desde` y `hasta`, ambos incluidos."""
    if hasta < desde or producto_id not in pron.index:
        return 0.0
    fila = pron.loc[producto_id]
    return float(sum(fila.get((desde + timedelta(days=i)).weekday(), 0.0)
                     for i in range((hasta - desde).days + 1)))


def redondear_precio(x: float) -> int:
    """Precio chileno terminado en 90 (ej. 1.290), SIEMPRE redondeando hacia abajo.

    Así un descuento nunca queda menor al anunciado ni puede subir el precio.
    Bajo $190 no hay un "90" razonable hacia abajo: se baja a la decena.
    """
    if x >= 190:
        return int(np.floor((x - 90) / 100) * 100 + 90)
    return int(max(10, np.floor(x / 10) * 10))


def analizar(hoy: date | None = None, data_dir: Path = DATA, config: dict | None = None) -> dict:
    cfg = {**CONFIG, **(config or {})}
    hoy = hoy or date.today()
    d = cargar(data_dir)
    prod = d["productos"].set_index("producto_id")
    pron = pronostico_diario(d["ventas"], hoy, cfg["semanas_pronostico"])
    clientes = d["clientes"]

    lotes = d["lotes"].copy()
    lotes["fecha_vencimiento"] = pd.to_datetime(lotes["fecha_vencimiento"]).dt.date
    lotes = lotes[lotes["fecha_vencimiento"] >= hoy]   # los ya vencidos se retiran, no se venden

    resultado: list[LoteEnRiesgo] = []

    for pid, grupo in lotes.groupby("producto_id"):
        if pid not in prod.index:
            continue
        p = prod.loc[pid]
        if pd.isna(p.precio) or pd.isna(p.costo) or pid not in pron.index:
            # Producto importado sin precio/costo o sin historial de ventas: no se puede estimar la venta,
            # así que solo se avisa por cercanía del vencimiento (sin inventar descuentos).
            resultado += [_solo_por_fecha(l, pid, p, hoy, clientes) for l in grupo.itertuples()]
            continue
        consumido = 0.0   # FIFO: los lotes que vencen antes se venden primero
        for lote in grupo.sort_values("fecha_vencimiento").itertuples():
            dias = (lote.fecha_vencimiento - hoy).days
            demanda_total = venta_en_ventana(pron, pid, hoy, lote.fecha_vencimiento)
            disponible = max(0.0, demanda_total - consumido)
            vende = min(lote.cantidad, disponible)
            consumido += vende
            en_riesgo = lote.cantidad - vende

            if en_riesgo <= 0.5:
                nivel = "verde"
            elif (en_riesgo / lote.cantidad >= 0.5 or dias <= 1) and en_riesgo * p.costo >= cfg["monto_minimo_rojo"]:
                nivel = "rojo"
            else:
                nivel = "amarillo"

            venta_dia = demanda_total / (dias + 1) if dias >= 0 else 0
            explicacion = (
                f"Quedan {lote.cantidad} u. que vencen "
                + ("HOY. " if dias == 0 else "mañana. " if dias == 1 else f"en {dias} días. ")
                +
f"Se venden ~{venta_dia:.1f} u./día, así que alcanzarían a salir ~{vende:.0f}. "
                + (f"Sobran ~{en_riesgo:.0f} u. (${en_riesgo * p.costo:,.0f} a costo)."
                   .replace(",", ".") if en_riesgo > 0.5 else "Se vende a tiempo.")
            )

            item = LoteEnRiesgo(
                lote_id=lote.lote_id, producto_id=pid, nombre=p.nombre, categoria=p.categoria,
                cantidad=int(lote.cantidad), fecha_vencimiento=lote.fecha_vencimiento.isoformat(),
                dias_restantes=dias, venta_esperada=round(vende, 1),
                unidades_en_riesgo=round(en_riesgo, 1),
                costo_merma=int(round(en_riesgo * p.costo)), nivel=nivel, explicacion=explicacion,
            )
            if nivel != "verde":
                item.acciones = sugerir_acciones(item, p, prod, demanda_total, dias, clientes, cfg)
            resultado.append(item)

    orden = {"rojo": 0, "amarillo": 1, "verde": 2}
    resultado.sort(key=lambda x: (orden[x.nivel], -x.costo_merma))
    en_riesgo = [r for r in resultado if r.nivel != "verde"]

    return {
        "hoy": hoy.isoformat(),
        "resumen": {
            "lotes_analizados": len(resultado),
            "lotes_en_riesgo": len(en_riesgo),
            "lotes_rojos": sum(r.nivel == "rojo" for r in resultado),
            "merma_estimada_sin_accion": sum(r.costo_merma for r in en_riesgo),
            "monto_rescatable": sum(max((a.monto_rescatado for a in r.acciones), default=0)
                                    for r in en_riesgo),
        },
        "lotes": [asdict(r) for r in resultado],
        "supuestos": cfg,
    }


def _solo_por_fecha(lote, pid: str, p, hoy: date, clientes: pd.DataFrame) -> LoteEnRiesgo:
    dias = (lote.fecha_vencimiento - hoy).days
    nivel = "rojo" if dias <= 1 else "amarillo" if dias <= 3 else "verde"
    cuando = "HOY" if dias == 0 else "mañana" if dias == 1 else f"en {dias} días"
    item = LoteEnRiesgo(
        lote_id=lote.lote_id, producto_id=pid, nombre=p.nombre, categoria=p.categoria,
        cantidad=int(lote.cantidad), fecha_vencimiento=lote.fecha_vencimiento.isoformat(),
        dias_restantes=dias, venta_esperada=0.0, unidades_en_riesgo=float(lote.cantidad),
        costo_merma=0 if pd.isna(p.costo) else int(lote.cantidad * p.costo), nivel=nivel,
        explicacion=f"Quedan {lote.cantidad} u. que vencen {cuando}. Aún no hay precio, costo o historial "
                    f"de ventas de este producto, así que se avisa solo por fecha.",
    )
    if nivel != "verde":
        interesados = clientes[clientes["acepta_avisos"]
                               & clientes["intereses"].str.contains(p.categoria, regex=False)]
        if len(interesados):
            item.acciones.append(Accion(tipo="aviso",
                                        detalle=f"Avisar a {len(interesados)} clientes suscritos a '{p.categoria}'."))
        if dias <= 1:
            item.acciones.append(Accion(tipo="donacion", detalle="Si al cierre quedan unidades aptas para "
                                                                 "consumo, coordinar donación antes del vencimiento."))
    return item


def sugerir_acciones(item: LoteEnRiesgo, p, prod: pd.DataFrame, demanda_ventana: float,
                     dias: int, clientes: pd.DataFrame, cfg: dict) -> list[Accion]:
    """`demanda_ventana`: venta normal esperada del producto entre hoy y el vencimiento.
    Supuesto: el descuento sobre este lote atrae venta extra = demanda_ventana * elasticidad * dcto."""
    acciones: list[Accion] = []
    elast = cfg["elasticidad"].get(p.categoria, 2.5)
    piso = p.costo * (cfg["piso_ultimo_dia"] if dias == 0 else cfg["piso_sobre_costo"])
    vendidas_sin = item.venta_esperada

    mejor: Accion | None = None
    for desc in cfg["escalera_descuentos"]:
        precio = redondear_precio(p.precio * (1 - desc))
        if precio < piso:
            break
        # el redondeo puede dar un descuento algo mayor al escalón: se usa y se muestra el REAL
        desc_real = 1 - precio / p.precio
        vendidas = min(item.cantidad, vendidas_sin + demanda_ventana * elast * desc_real)
        rescatadas = max(0.0, vendidas - vendidas_sin)
        mejor = Accion(
            tipo="descuento",
            detalle=f"Bajar a ${precio:,} ({round(desc_real * 100)}% dcto.) solo este lote."
                    .replace(",", "."),
            precio_sugerido=precio, descuento=round(desc_real, 3),
            unidades_rescatadas=round(rescatadas, 1),
            monto_rescatado=int(round(rescatadas * precio)),
        )
        if vendidas >= cfg["umbral_liquidado"] * item.cantidad:
            break
    if mejor:
        acciones.append(mejor)

    restante = item.unidades_en_riesgo - (mejor.unidades_rescatadas if mejor else 0)
    if restante > 0.5:
        if p.complemento_id in prod.index:
            c = prod.loc[p.complemento_id]
            separado = p.precio + c.precio
            precio_pack = redondear_precio(separado * 0.85)
            desc_pack = 1 - precio_pack / separado
            acciones.append(Accion(
                tipo="pack",
                detalle=f"Pack '{p.nombre} + {c.nombre}' a ${precio_pack:,} "
                        f"({round(desc_pack * 100)}% menos que por separado).".replace(",", "."),
                precio_sugerido=precio_pack, descuento=round(desc_pack, 3),
            ))
        interesados = clientes[clientes["acepta_avisos"]
                               & clientes["intereses"].str.contains(p.categoria, regex=False)]
        if len(interesados):
            acciones.append(Accion(
                tipo="aviso",
                detalle=f"Avisar a {len(interesados)} clientes suscritos a '{p.categoria}'.",
            ))
        if dias <= 1:
            acciones.append(Accion(
                tipo="donacion",
                detalle="Si al cierre quedan unidades aptas para consumo, coordinar donación "
                        "antes del vencimiento.",
            ))
    return acciones


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy", default=date.today().isoformat())
    a = ap.parse_args()
    r = analizar(date.fromisoformat(a.hoy))
    print(json.dumps(r["resumen"], ensure_ascii=False, indent=2))
    for l in r["lotes"]:
        if l["nivel"] == "verde":
            continue
        print(f"\n[{l['nivel'].upper()}] {l['nombre']} · lote {l['lote_id']} · {l['explicacion']}")
        for ac in l["acciones"]:
            print(f"   → {ac['tipo']}: {ac['detalle']}"
                  + (f" Rescata ~{ac['unidades_rescatadas']:.0f} u. (${ac['monto_rescatado']:,})"
                     .replace(",", ".") if ac["monto_rescatado"] else ""))
