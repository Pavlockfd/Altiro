"""
Motor de riesgo de merma y sugerencia de acciones de AlTiro.

Idea central: para cada lote, ¿alcanza la venta esperada hasta su vencimiento
para venderlo entero? Si no, ¿qué descuento mínimo (respetando el piso de precio
del comercio) lo vende a tiempo? Si ni así alcanza: pack o aviso a clientes suscritos. Qué hacer con lo que
igual sobre al vencer lo decide el comercio; AlTiro registra cuánto se botó.

Es deliberadamente simple y explicable: un encargado de minimarket tiene que
entender por qué se le sugiere algo. Todos los supuestos están en CONFIG.
"""
from __future__ import annotations

import os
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
    # Productos sin historial de ventas: se avisa según la fracción de vida útil que queda (no con días fijos)
    "aviso_fraccion_amarillo": 0.30, "aviso_tope_amarillo_dias": 30,
    "aviso_fraccion_rojo": 0.10, "aviso_tope_rojo_dias": 7,
}


@dataclass
class Accion:
    tipo: str                      # descuento | pack | aviso | retirar
    detalle: str
    precio_sugerido: int | None = None
    descuento: float | None = None
    precio_referencia: int | None = None   # con qué se compara en el cartel: precio normal, o la suma por separado del pack
    producto_oferta: str | None = None     # qué se ofrece, si no es solo el producto del lote (el pack: "A + B")
    precio_minimo: int | None = None       # piso: si la persona ajusta el precio, no puede bajar de aquí
    unidades_rescatadas: float = 0.0   # unidades que sin la acción se botarían y con ella se venden
    merma_evitada: int = 0         # $ a costo de esas unidades: lo que se deja de perder
    ganancia_neta: int = 0         # caja con la acción menos caja sin hacer nada (incluye lo que se deja de
                                   # cobrar a las unidades que igual se habrían vendido a precio normal)


@dataclass
class LoteEnRiesgo:
    lote_id: str
    producto_id: str
    nombre: str
    categoria: str
    cantidad: int                  # stock actual (estimado o contado), no la cantidad de ingreso
    fecha_vencimiento: str
    dias_restantes: int            # negativo: ya venció
    vence_en: str                  # "vence en 5 días", "venció ayer"...
    cantidad_inicial: int
    stock_origen: str              # estimado | contado
    fecha_stock: str | None        # día del ingreso o del último conteo
    venta_esperada: float          # venta que le alcanza a este lote sin acción
    unidades_en_riesgo: float
    costo_merma: int               # $ a costo que se perderían sin acción
    nivel: str                     # vencido | rojo | amarillo | verde
    explicacion: str
    acciones: list[Accion] = field(default_factory=list)


SUPUESTO_ELASTICIDAD = ("Estimado: supone cuánto sube la venta con cada 1% de descuento según la categoría "
                        "(ej. lácteos +3%). Es un supuesto, aún no medido en este local.")


# En un local real (MODO_PRUEBAS=0) no se cargan los datos del minimarket de ejemplo (productos, ventas, lotes y
# clientes sintéticos): solo lo que carga el propio local.
DEMO = os.getenv("MODO_PRUEBAS", "1") != "0"
# Los CSV del minimarket de ejemplo están generados para este día. Al cargarlos se corren a la fecha real, así la demo
# siempre se ve como si los datos fueran de hoy. Las pruebas automáticas apagan DEMO_A_HOY para usar el día fijo.
DIA_BASE_DEMO = date(2026, 12, 4)
DEMO_A_HOY = True


def desfase_demo() -> timedelta:
    """Cuánto se corren las fechas del minimarket de ejemplo para que su 'hoy' sea el día real."""
    return date.today() - DIA_BASE_DEMO if DEMO_A_HOY else timedelta(0)


def dia_demo() -> date:
    """El 'hoy' del minimarket de ejemplo: el día real (o el día fijo de base, en las pruebas automáticas)."""
    return DIA_BASE_DEMO + desfase_demo()


def _correr_fechas(df: pd.DataFrame, columnas: tuple[str, ...]) -> pd.DataFrame:
    corre = desfase_demo()
    if not corre or df.empty:
        return df
    df = df.copy()
    for c in columnas:
        if c in df.columns:
            f = pd.to_datetime(df[c], errors="coerce")
            df[c] = (f + corre).dt.strftime("%Y-%m-%d").where(f.notna(), df[c])
    if "dia_semana" in df.columns and "fecha" in columnas:
        df["dia_semana"] = pd.to_datetime(df["fecha"]).dt.weekday
    return df


def cargar(data_dir: Path = DATA) -> dict[str, pd.DataFrame]:
    solo_columnas = data_dir == DATA and not DEMO
    d = {n: pd.read_csv(data_dir / f"{n}.csv", nrows=0 if solo_columnas else None)
         for n in ("productos", "ventas", "lotes", "clientes")}
    if data_dir == DATA:   # minimarket de ejemplo: sus fechas pasan a ser relativas al día real
        d["ventas"] = _correr_fechas(d["ventas"], ("fecha",))
        d["lotes"] = _correr_fechas(d["lotes"], ("fecha_vencimiento", "fecha_stock"))
    if data_dir == DATA:   # catálogo completo (base + importado) y ventas reales cargadas por el local
        from . import catalogo, ventas
        d["productos"] = catalogo.cargar()
        reales = ventas.para_motor()
        if len(reales):   # si un día y producto está en ambas, manda la venta real
            d["ventas"] = (pd.concat([x for x in (d["ventas"], reales) if len(x)], ignore_index=True)
                           .drop_duplicates(["fecha", "producto_id"], keep="last"))
    # Lotes creados desde la app al confirmar una foto (ver lecturas.py)
    if data_dir == DATA:
        from . import lecturas
        extra = lecturas.ARCHIVO_LOTES
    else:
        extra = data_dir / "lotes_cargados.csv"
    if extra.exists():
        from . import archivos
        nuevos = archivos.leer_csv(extra, ["lote_id", "producto_id", "cantidad", "fecha_vencimiento"],
                                   ("cantidad",), fechas=("fecha_vencimiento",), dtype={"lote_id": str})
        if "fecha_stock" in nuevos.columns:   # vacía o ilegible = el stock vale desde hoy
            f = pd.to_datetime(nuevos["fecha_stock"], errors="coerce", format="%Y-%m-%d")
            nuevos["fecha_stock"] = f.dt.strftime("%Y-%m-%d").where(f.notna(), None)
        nuevos = nuevos[nuevos["cantidad"] > 0]
        d["lotes"] = pd.concat([x for x in (d["lotes"], nuevos) if len(x)] or [d["lotes"]], ignore_index=True)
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


def redondear_precio_arriba(x: float) -> int:
    """El menor precio terminado en 90 que no baja de `x` (para respetar un piso al redondear)."""
    if x <= 190:
        return int(np.ceil(x / 10) * 10)
    return int(np.ceil((x - 90) / 100) * 100 + 90)


def vence_en(dias: int) -> str:
    """Texto corto para la persona: 'vence mañana', 'vence en 2 semanas', 'venció hace 3 días'."""
    if dias < 0:
        return "venció ayer" if dias == -1 else f"venció hace {-dias} días"
    if dias <= 1:
        return "vence hoy" if dias == 0 else "vence mañana"
    if dias < 14:
        return f"vence en {dias} días"
    if dias < 60:
        return f"vence en {dias // 7} semanas"
    return f"vence en {dias // 30} meses"


def umbrales_aviso(vida_util: float, cfg: dict = CONFIG) -> tuple[int, int]:
    """(días para rojo, días para amarillo) según la vida útil: un yogur avisa antes que una conserva en días
    absolutos, pero ambos cuando les queda la misma fracción de vida."""
    vida = max(1, int(vida_util or 1))
    rojo = min(cfg["aviso_tope_rojo_dias"], max(1, round(vida * cfg["aviso_fraccion_rojo"])))
    amarillo = min(cfg["aviso_tope_amarillo_dias"], max(rojo + 1, round(vida * cfg["aviso_fraccion_amarillo"])))
    return rojo, amarillo


def _texto_stock(cantidad: int, origen: str) -> str:
    return f"Quedan {cantidad} (contadas)" if origen == "contado" else f"Quedan unas {cantidad} (estimado)"


def _por_dia(venta_dia: float) -> str:
    return "menos de 1 al día" if venta_dia < 1 else f"unas {venta_dia:.0f} al día"


def _pesos(monto: float) -> str:
    return f"${monto:,.0f}".replace(",", ".")


MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")


def _cuales(item: "LoteEnRiesgo") -> str:
    """A qué unidades va el descuento: las de este lote, no todo el producto ('a las 12 que vencen mañana')."""
    n, dias = int(item.cantidad), item.dias_restantes
    if dias == 0:
        cuando = "hoy"
    elif dias == 1:
        cuando = "mañana"
    else:
        f = date.fromisoformat(str(item.fecha_vencimiento)[:10])
        cuando = f"el {f.day} de {MESES[f.month - 1]}"
    return f"a la unidad que vence {cuando}" if n == 1 else f"a las {n} unidades que vencen {cuando}"


def analizar(hoy: date | None = None, data_dir: Path = DATA, config: dict | None = None) -> dict:
    from . import inventario   # aquí para evitar import circular (inventario usa cargar())

    cfg = {**CONFIG, **(config or {})}
    hoy = hoy or date.today()
    d = cargar(data_dir)
    prod = d["productos"].set_index("producto_id")
    pron = pronostico_diario(d["ventas"], hoy, cfg["semanas_pronostico"])
    clientes = d["clientes"]

    lotes = d["lotes"].copy()
    lotes["fecha_vencimiento"] = pd.to_datetime(lotes["fecha_vencimiento"]).dt.date
    lotes["fecha_stock"] = (pd.to_datetime(lotes["fecha_stock"]).dt.date if "fecha_stock" in lotes
                            else None)
    lotes = lotes[~lotes["lote_id"].isin(inventario.cerrados(hoy))]
    stock = inventario.stock_lotes(lotes, d["ventas"], pron, hoy)
    lotes["stock"] = [int(round(stock.get(i, {}).get("stock", c))) for i, c in zip(lotes["lote_id"], lotes["cantidad"])]
    lotes = lotes[lotes["stock"] > 0]   # agotados según la venta estimada: no hay nada que hacer

    # Lo ya vendido hoy salió del stock: no se cuenta otra vez dentro de la venta esperada de hoy
    v = d["ventas"]
    ya_hoy = (v[pd.to_datetime(v["fecha"]).dt.date == hoy].groupby("producto_id")["unidades"].sum().to_dict()
              if len(v) else {})

    def demanda_hasta(pid: str, vence: date) -> float:
        total = venta_en_ventana(pron, pid, hoy, vence)
        return max(0.0, total - min(float(ya_hoy.get(pid, 0.0)), venta_en_ventana(pron, pid, hoy, hoy)))

    def base(lote, p, dias, nivel, explicacion, **resto) -> LoteEnRiesgo:
        s = stock.get(lote.lote_id, {})
        return LoteEnRiesgo(
            lote_id=lote.lote_id, producto_id=lote.producto_id, nombre=p.nombre, categoria=p.categoria,
            cantidad=int(lote.stock), fecha_vencimiento=lote.fecha_vencimiento.isoformat(),
            dias_restantes=dias, vence_en=vence_en(dias), cantidad_inicial=int(lote.cantidad),
            stock_origen=s.get("origen", "estimado"), fecha_stock=s.get("fecha_base"),
            nivel=nivel, explicacion=explicacion, **resto)

    resultado: list[LoteEnRiesgo] = []

    # Vencidos con stock: no se venden ni se rebajan, se retiran (y se registra cuánto se botó o donó)
    for lote in lotes[lotes["fecha_vencimiento"] < hoy].itertuples():
        if lote.producto_id not in prod.index:
            continue
        p = prod.loc[lote.producto_id]
        dias = (lote.fecha_vencimiento - hoy).days
        costo = 0 if pd.isna(p.costo) else int(round(lote.stock * p.costo))
        item = base(lote, p, dias, "vencido",
                    f"{_texto_stock(lote.stock, stock.get(lote.lote_id, {}).get('origen'))} y {vence_en(dias)}. "
                    "Retíralo de la venta hoy: un producto vencido no se puede vender.",
                    venta_esperada=0.0, unidades_en_riesgo=float(lote.stock), costo_merma=costo)
        item.acciones = [Accion(tipo="retirar", detalle="Sacar de la góndola y registrar cuántas unidades se "
                                                        "botaron o se donaron.")]
        resultado.append(item)

    for pid, grupo in lotes[lotes["fecha_vencimiento"] >= hoy].groupby("producto_id"):
        if pid not in prod.index:
            continue
        p = prod.loc[pid]
        if pd.isna(p.precio) or pd.isna(p.costo) or pid not in pron.index:
            # Producto importado sin precio/costo o sin historial de ventas: no se puede estimar la venta,
            # así que solo se avisa por cercanía del vencimiento según su vida útil (sin inventar descuentos).
            resultado += [_solo_por_fecha(l, p, hoy, clientes, cfg, base, stock) for l in grupo.itertuples()]
            continue
        consumido = 0.0   # FIFO: los lotes que vencen antes se venden primero
        for lote in grupo.sort_values("fecha_vencimiento").itertuples():
            dias = (lote.fecha_vencimiento - hoy).days
            demanda_total = demanda_hasta(pid, lote.fecha_vencimiento)
            disponible = max(0.0, demanda_total - consumido)
            vende = min(lote.stock, disponible)
            consumido += vende
            en_riesgo = lote.stock - vende

            if en_riesgo <= 0.5:
                nivel = "verde"
            elif (en_riesgo / lote.stock >= 0.5 or dias <= 1) and en_riesgo * p.costo >= cfg["monto_minimo_rojo"]:
                nivel = "rojo"
            else:
                nivel = "amarillo"

            venta_dia = demanda_total / (dias + 1)
            explicacion = (
                f"{_texto_stock(lote.stock, stock.get(lote.lote_id, {}).get('origen'))} y {vence_en(dias)}. "
                f"Se venden {_por_dia(venta_dia)}: "
                + (f"alcanzarían a salir {vende:.0f} y sobrarían {en_riesgo:.0f} "
                   f"(perderías {_pesos(en_riesgo * p.costo)} de lo que te costaron)."
                   if en_riesgo > 0.5 else "se vende a tiempo.")
            )
            item = base(lote, p, dias, nivel, explicacion, venta_esperada=round(vende, 1),
                        unidades_en_riesgo=round(en_riesgo, 1), costo_merma=int(round(en_riesgo * p.costo)))
            if nivel != "verde":
                item.acciones = sugerir_acciones(item, p, prod, demanda_total, dias, clientes, cfg)
            resultado.append(item)

    orden = {"vencido": 0, "rojo": 1, "amarillo": 2, "verde": 3}
    resultado.sort(key=lambda x: (orden[x.nivel], x.dias_restantes if x.nivel == "verde" else -x.costo_merma))
    en_riesgo = [r for r in resultado if r.nivel in ("rojo", "amarillo")]
    vencidos = [r for r in resultado if r.nivel == "vencido"]

    return {
        "hoy": hoy.isoformat(),
        "resumen": {
            "lotes_analizados": len(resultado),
            "lotes_en_riesgo": len(en_riesgo),
            "lotes_rojos": sum(r.nivel == "rojo" for r in resultado),
            "lotes_vencidos": len(vencidos),
            "unidades_a_retirar": sum(r.cantidad for r in vencidos),
            "costo_vencido": sum(r.costo_merma for r in vencidos),
            "merma_estimada_sin_accion": sum(r.costo_merma for r in en_riesgo),
            "merma_evitable": sum(max((a.merma_evitada for a in r.acciones), default=0) for r in en_riesgo),
            "ganancia_neta_descuentos": sum(max((a.ganancia_neta for a in r.acciones), default=0)
                                            for r in en_riesgo),
            "supuesto": SUPUESTO_ELASTICIDAD,
        },
        "lotes": [asdict(r) for r in resultado],
        "supuestos": cfg,
    }


def _solo_por_fecha(lote, p, hoy: date, clientes: pd.DataFrame, cfg: dict, base, stock: dict) -> LoteEnRiesgo:
    dias = (lote.fecha_vencimiento - hoy).days
    rojo, amarillo = umbrales_aviso(p.vida_util_dias, cfg)
    nivel = "rojo" if dias <= rojo else "amarillo" if dias <= amarillo else "verde"
    item = base(lote, p, dias, nivel,
                f"{_texto_stock(lote.stock, stock.get(lote.lote_id, {}).get('origen'))} y {vence_en(dias)}. "
                f"Aún no hay precio, costo o historial de ventas de este producto, así que se avisa por fecha: "
                f"con su vida útil de {int(p.vida_util_dias)} días, se marca a los {amarillo} días del vencimiento "
                f"y es urgente a los {rojo}.",
                venta_esperada=0.0, unidades_en_riesgo=float(lote.stock),
                costo_merma=0 if pd.isna(p.costo) else int(lote.stock * p.costo))
    if nivel != "verde":
        interesados = clientes[clientes["acepta_avisos"]
                               & clientes["intereses"].str.contains(p.categoria, regex=False)]
        if len(interesados):
            item.acciones.append(Accion(tipo="aviso",
                                        detalle=f"Avisar a {len(interesados)} clientes suscritos a '{p.categoria}'."))
    return item


def sugerir_acciones(item: LoteEnRiesgo, p, prod: pd.DataFrame, demanda_ventana: float,
                     dias: int, clientes: pd.DataFrame, cfg: dict) -> list[Accion]:
    """`demanda_ventana`: venta normal esperada del producto entre hoy y el vencimiento.
    Supuesto: el descuento sobre este lote atrae venta extra = demanda_ventana * elasticidad * dcto."""
    acciones: list[Accion] = []
    elast = cfg["elasticidad"].get(p.categoria, 2.5)
    piso = p.costo * (cfg["piso_ultimo_dia"] if dias == 0 else cfg["piso_sobre_costo"])
    vendidas_sin = item.venta_esperada

    caja_sin = vendidas_sin * p.precio      # sin hacer nada: lo que alcanza a venderse a precio normal
    probados: list[Accion] = []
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
            detalle=f"Bajar {item.nombre} de {_pesos(p.precio)} a {_pesos(precio)} ({round(desc_real * 100)}% menos), "
                    f"solo {_cuales(item)}.",
            precio_sugerido=precio, descuento=round(desc_real, 3), precio_referencia=int(p.precio),
            precio_minimo=int(np.ceil(piso)),
            unidades_rescatadas=round(rescatadas, 1),
            merma_evitada=int(round(rescatadas * p.costo)),
            ganancia_neta=int(round(vendidas * precio - caja_sin)),
        )
        probados.append(mejor)
        if vendidas >= cfg["umbral_liquidado"] * item.cantidad:
            break
    if mejor and mejor.ganancia_neta <= 0:
        # El descuento que vende el lote deja menos caja que no hacer nada: se sugiere el escalón que más deja,
        # y si ninguno deja más, no se sugiere descuento (quedan el pack o el aviso).
        rentables = [a for a in probados if a.ganancia_neta > 0]
        mejor = max(rentables, key=lambda a: a.ganancia_neta) if rentables else None
    if mejor:
        acciones.append(mejor)

    restante = item.unidades_en_riesgo - (mejor.unidades_rescatadas if mejor else 0)
    if restante > 0.5:
        if p.complemento_id in prod.index and not pd.isna(prod.loc[p.complemento_id].precio):
            c = prod.loc[p.complemento_id]
            separado = p.precio + c.precio                  # ambos a precio normal (lo que dice el cartel)
            # El pack debe convenir aunque se aplique el descuento sugerido: si no, serían dos ofertas que se
            # contradicen (comprar por separado con descuento saldría más barato que el pack).
            alternativa = (mejor.precio_sugerido if mejor else p.precio) + c.precio
            piso_pack = piso + (0 if pd.isna(c.costo) else c.costo)
            precio_pack = max(redondear_precio(alternativa * 0.85), redondear_precio_arriba(piso_pack))
            if precio_pack < alternativa:
                desc_pack = 1 - precio_pack / separado
                acciones.append(Accion(
                    tipo="pack",
                    detalle=f"Pack '{p.nombre} + {c.nombre}' a ${precio_pack:,} "
                            f"({round(desc_pack * 100)}% menos que por separado).".replace(",", "."),
                    precio_sugerido=precio_pack, descuento=round(desc_pack, 3), precio_referencia=int(separado),
                    producto_oferta=f"{p.nombre} + {c.nombre}", precio_minimo=int(np.ceil(piso_pack)),
                ))
        interesados = clientes[clientes["acepta_avisos"]
                               & clientes["intereses"].str.contains(p.categoria, regex=False)]
        if len(interesados):
            acciones.append(Accion(
                tipo="aviso",
                detalle=f"Avisar a {len(interesados)} clientes suscritos a '{p.categoria}'.",
            ))
    return acciones


if __name__ == "__main__":
    import argparse, json, sys
    sys.stdout.reconfigure(encoding="utf-8")   # la consola de Windows no muestra flechas ni tildes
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
                  + (f" Evita ~{ac['unidades_rescatadas']:.0f} u. de merma (${ac['merma_evitada']:,} a costo),"
                     f" caja neta {ac['ganancia_neta']:+,}".replace(",", ".") if ac["merma_evitada"] else ""))
