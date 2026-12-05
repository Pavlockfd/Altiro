"""
Genera datos SINTÉTICOS de un minimarket chileno para el prototipo AlTiro (D07).

Nada aquí corresponde a personas o comercios reales. Los clientes se identifican
solo con códigos (CLI-001...) y no tienen nombre, RUT, teléfono ni dirección.

Uso:
    python data/generar_datos.py --hoy 2026-12-04 --semilla 7

Genera en data/:
    productos.csv   catálogo de perecibles con costo, precio y vida útil
    ventas.csv      8 semanas de ventas diarias por producto
    lotes.csv       inventario actual por lote con fecha de vencimiento (stock contado al día HOY)
    clientes.csv    clientes suscritos (opt-in) a avisos, por categoría
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).parent

# id, nombre, categoria, costo, precio, vida_util_dias, venta_base_diaria, complemento
PRODUCTOS = [
    # Lácteos
    ("P001", "Leche entera 1 L", "Lácteos", 890, 1190, 20, 14, "P012"),
    ("P002", "Yogur batido frutilla 120 g", "Lácteos", 210, 350, 18, 22, "P020"),
    ("P003", "Yogur natural 1 kg", "Lácteos", 1450, 2190, 15, 3, "P020"),
    ("P004", "Quesillo 380 g", "Lácteos", 1890, 2790, 10, 4, "P013"),
    ("P005", "Queso gauda laminado 250 g", "Lácteos", 2100, 3290, 21, 5, "P012"),
    ("P006", "Leche cultivada 1 L", "Lácteos", 1150, 1690, 14, 3, "P020"),
    ("P007", "Postre de leche 120 g", "Lácteos", 280, 450, 21, 8, "P002"),
    ("P008", "Crema de leche 200 ml", "Lácteos", 790, 1190, 25, 2, "P019"),
    # Panadería
    ("P010", "Marraqueta (kg)", "Panadería", 1200, 2290, 1, 18, "P014"),
    ("P011", "Hallulla (kg)", "Panadería", 1250, 2390, 2, 12, "P014"),
    ("P012", "Pan de molde blanco", "Panadería", 1390, 2190, 8, 6, "P005"),
    ("P013", "Pan amasado (6 u)", "Panadería", 900, 1590, 2, 7, "P004"),
    ("P015", "Queque de vainilla", "Panadería", 1500, 2690, 6, 2, "P001"),
    # Fiambres y carnes
    ("P014", "Jamón de pavo laminado 250 g", "Fiambres", 1690, 2590, 12, 9, "P011"),
    ("P016", "Salchichas 10 u", "Fiambres", 1290, 1990, 25, 6, "P011"),
    ("P017", "Trutro de pollo (kg)", "Carnes", 2600, 3790, 4, 5, "P023"),
    ("P018", "Carne molida 5% (500 g)", "Carnes", 2900, 4290, 3, 4, "P024"),
    # Frutas y verduras
    ("P019", "Frutillas (500 g)", "Frutas y verduras", 1400, 2490, 4, 6, "P008"),
    ("P020", "Plátano (kg)", "Frutas y verduras", 750, 1290, 6, 15, "P002"),
    ("P021", "Palta hass (kg)", "Frutas y verduras", 2800, 4490, 5, 7, "P010"),
    ("P022", "Lechuga escarola (u)", "Frutas y verduras", 550, 990, 4, 6, "P023"),
    ("P023", "Tomate (kg)", "Frutas y verduras", 900, 1590, 7, 12, "P022"),
    ("P024", "Cebolla (kg)", "Frutas y verduras", 600, 990, 20, 8, "P018"),
    ("P025", "Duraznos (kg)", "Frutas y verduras", 1300, 2290, 5, 5, "P002"),
    # Preparados
    ("P030", "Empanada de pino (u)", "Preparados", 900, 1800, 2, 10, "P031"),
    ("P031", "Ensalada surtida 350 g", "Preparados", 1300, 2490, 3, 4, "P030"),
    ("P032", "Sándwich ave mayo", "Preparados", 1100, 2190, 2, 6, "P002"),
]

# Multiplicadores por día de la semana (lunes=0 ... domingo=6)
MULT_DIA = np.array([0.85, 0.90, 0.95, 1.00, 1.25, 1.35, 0.80])

# Productos que intencionalmente quedan sobre-stockeados para que la demo muestre riesgo
SOBRESTOCK = {"P003": 1.8, "P004": 1.7, "P019": 1.6, "P021": 1.4, "P030": 1.5,
              "P017": 1.5, "P015": 1.9, "P006": 1.6, "P031": 1.6, "P012": 1.4}


def generar(hoy: date, semilla: int, semanas: int = 8) -> None:
    rng = np.random.default_rng(semilla)

    productos = pd.DataFrame(PRODUCTOS, columns=[
        "producto_id", "nombre", "categoria", "costo", "precio",
        "vida_util_dias", "venta_base_diaria", "complemento_id"])
    productos.to_csv(AQUI / "productos.csv", index=False)

    # --- Ventas históricas ---
    filas = []
    inicio = hoy - timedelta(days=7 * semanas)
    for d in range(7 * semanas):
        dia = inicio + timedelta(days=d)
        tendencia = 1.0 + 0.10 * (d / (7 * semanas))          # diciembre sube
        lluvia = 0.85 if rng.random() < 0.08 else 1.0          # días malos ocasionales
        for p in productos.itertuples():
            media = p.venta_base_diaria * MULT_DIA[dia.weekday()] * tendencia * lluvia
            unidades = int(rng.poisson(media))
            if rng.random() < 0.03:                            # quiebre de stock ocasional
                unidades = 0
            filas.append((dia.isoformat(), dia.weekday(), p.producto_id, unidades))
    ventas = pd.DataFrame(filas, columns=["fecha", "dia_semana", "producto_id", "unidades"])
    ventas.to_csv(AQUI / "ventas.csv", index=False)

    # --- Inventario actual por lote ---
    lotes = []
    n = 1
    for p in productos.itertuples():
        n_lotes = 1 if p.vida_util_dias <= 2 else int(rng.integers(1, 4))
        cobertura = SOBRESTOCK.get(p.producto_id, rng.uniform(0.6, 1.1))
        total = max(2, int(p.venta_base_diaria * min(p.vida_util_dias, 7) * cobertura))
        partes = rng.dirichlet(np.ones(n_lotes)) * total
        for parte in partes:
            dias_restantes = int(rng.integers(0, max(1, p.vida_util_dias) + 1))
            lotes.append({
                "lote_id": f"L{n:04d}",
                "producto_id": p.producto_id,
                "cantidad": max(1, int(round(parte))),
                "fecha_vencimiento": (hoy + timedelta(days=dias_restantes)).isoformat(),
                "origen_carga": rng.choice(["foto", "factura", "manual"], p=[0.5, 0.3, 0.2]),
                "fecha_stock": hoy.isoformat(),   # día en que `cantidad` es el stock real del lote
            })
            n += 1
    pd.DataFrame(lotes).to_csv(AQUI / "lotes.csv", index=False)

    # --- Clientes suscritos (opt-in), sin datos personales ---
    categorias = productos["categoria"].unique().tolist()
    clientes = []
    for i in range(1, 121):
        intereses = rng.choice(categorias, size=int(rng.integers(1, 4)), replace=False)
        clientes.append({
            "cliente_id": f"CLI-{i:03d}",
            "intereses": "|".join(intereses),
            "canal": rng.choice(["whatsapp", "correo"], p=[0.8, 0.2]),
            "acepta_avisos": True,
            "fecha_opt_in": (hoy - timedelta(days=int(rng.integers(1, 120)))).isoformat(),
        })
    pd.DataFrame(clientes).to_csv(AQUI / "clientes.csv", index=False)

    print(f"Datos sintéticos generados para HOY={hoy}: {len(productos)} productos, "
          f"{len(ventas)} filas de ventas, {len(lotes)} lotes, {len(clientes)} clientes.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy", default=date.today().isoformat())
    ap.add_argument("--semilla", type=int, default=7)
    a = ap.parse_args()
    generar(date.fromisoformat(a.hoy), a.semilla)
