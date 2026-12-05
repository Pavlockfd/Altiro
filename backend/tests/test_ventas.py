"""Ventas reales del local: planilla de la caja, ventas a mano y el motor usándolas (también en un local real)."""
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import catalogo, decisiones, inventario, lecturas, resultados, riesgo, ventas
from app.main import app

HOY = date(2026, 12, 4)


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    for modulo, nombre, archivo in [(ventas, "ARCHIVO", "ventas_cargadas.csv"),
                                    (catalogo, "ARCHIVO_IMPORTADO", "catalogo_importado.csv"),
                                    (lecturas, "ARCHIVO_LOTES", "lotes_cargados.csv"),
                                    (lecturas, "ARCHIVO_LECTURAS", "lecturas.jsonl"),
                                    (decisiones, "ARCHIVO_DECISIONES", "decisiones.jsonl"),
                                    (inventario, "ARCHIVO_CONTEOS", "conteos.csv"),
                                    (inventario, "ARCHIVO_CIERRES", "cierres.csv"),
                                    (resultados, "ARCHIVO_CARGAS", "cargas.csv")]:
        monkeypatch.setattr(modulo, nombre, tmp_path / archivo)
    return TestClient(app)


def subir(cliente, texto: str, confirmar=False, nombre="ventas.csv"):
    return cliente.post(f"/api/ventas/importar?confirmar={str(confirmar).lower()}&hoy={HOY}",
                        files={"archivo": (nombre, texto.encode("utf-8"), "text/csv")})


# Planilla como la exporta una caja: una fila por boleta, fechas chilenas, separador ;
PLANILLA = """Fecha;Descripción;Cant.;Total
03-12-2026;Leche entera 1 L;2;2380
03-12-2026;LECHE ENTERA 1 L;3;3570
03/12/2026;Marraqueta (kg);1,5;2985
02-12-2026;Leche entera 1 L;4;4760
02-12-2026;Bebida inventada 3 L;1;2500
05-12-2026;Leche entera 1 L;9;10710
"""


def test_vista_previa_suma_por_producto_y_dia(cliente):
    r = subir(cliente, PLANILLA)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["columnas_detectadas"] == {"fecha": "Fecha", "nombre": "Descripción", "cantidad": "Cant."}
    assert v["productos"] == 2 and v["dias"] == 2 and v["unidades"] == 10.5   # 5 + 1,5 + 4 (sin la fecha futura)
    assert v["sin_producto"] == 1 and v["ejemplos_sin_producto"] == ["Bebida inventada 3 L"]
    assert v["fuera_de_rango"] == 1 and not v["importado"]
    assert any("no están en tu lista" in a for a in v["avisos"]) and any("4 semanas" in a for a in v["avisos"])
    assert ventas.leer().empty                              # la vista previa no guarda nada


def test_importar_y_volver_a_subir_no_duplica(cliente):
    assert subir(cliente, PLANILLA, confirmar=True).json()["importado"]
    subir(cliente, PLANILLA, confirmar=True)
    df = ventas.leer()
    leche = df[(df["producto_id"] == "P001") & (df["fecha"] == "2026-12-03")]
    assert len(leche) == 1 and leche["unidades"].iloc[0] == 5
    assert len(df) == 3


def test_las_ventas_reales_mandan_en_el_motor(cliente):
    antes = riesgo.cargar()["ventas"]
    sinteticas = antes[(antes["producto_id"] == "P001") & (antes["fecha"] == "2026-12-03")]["unidades"].iloc[0]
    subir(cliente, PLANILLA, confirmar=True)
    v = riesgo.cargar()["ventas"]
    fila = v[(v["producto_id"] == "P001") & (v["fecha"] == "2026-12-03")]
    assert len(fila) == 1 and fila["unidades"].iloc[0] == 5 != sinteticas


def test_por_codigo_de_barras(cliente):
    p = catalogo.agregar("Jurel San José 425 g", codigo_barras="7802215505003", precio=1990)
    r = subir(cliente, "fecha,ean,unidades\n2026-12-01,7802215505003,6\n", confirmar=True).json()
    assert r["productos"] == 1 and ventas.leer()["producto_id"].tolist() == [p["producto_id"]]


def test_planilla_sin_columnas_necesarias(cliente):
    r = subir(cliente, "producto,precio\nLeche entera 1 L,1190\n")
    assert r.status_code == 400 and "la fecha" in r.json()["detail"] and "la cantidad" in r.json()["detail"]


def test_planilla_sin_nada_util(cliente):
    r = subir(cliente, "fecha,producto,cantidad\n2026-12-01,Algo que no existe,3\n")
    assert r.status_code == 400 and "no están en tu lista" in r.json()["detail"]


def test_venta_a_mano_reemplaza_la_del_mismo_dia(cliente):
    datos = {"producto_id": "P001", "unidades": 7, "hoy": HOY.isoformat()}
    assert cliente.post("/api/ventas", json=datos).status_code == 200
    assert cliente.post("/api/ventas", json={**datos, "unidades": 9}).status_code == 200
    df = ventas.leer()
    assert len(df) == 1 and df["unidades"].iloc[0] == 9 and df["origen"].iloc[0] == "manual"
    assert cliente.get(f"/api/ventas/resumen?hoy={HOY}").json()["dias"] == 1


@pytest.mark.parametrize("datos, error", [
    ({"producto_id": "P001", "unidades": 3, "fecha": "2026-12-10"}, "aún no pasan"),
    ({"producto_id": "NOEXISTE", "unidades": 3}, "no está en tu lista"),
    ({"producto_id": "P001", "unidades": 3, "fecha": "ayer"}, "Fecha inválida"),
])
def test_venta_a_mano_invalida(cliente, datos, error):
    r = cliente.post("/api/ventas", json={**datos, "hoy": HOY.isoformat()})
    assert r.status_code == 400 and error in r.json()["detail"]


def test_venta_negativa_se_rechaza(cliente):
    assert cliente.post("/api/ventas", json={"producto_id": "P001", "unidades": -2}).status_code == 422


# ---------------------------------------------------------------- local real (sin datos de ejemplo)

def test_local_real_no_ve_el_minimarket_de_ejemplo(cliente, monkeypatch):
    monkeypatch.setattr(riesgo, "DEMO", False)
    d = riesgo.cargar()
    assert d["productos"].empty and d["ventas"].empty and d["lotes"].empty
    assert riesgo.analizar(HOY)["lotes"] == []


def test_local_real_con_su_planilla_de_ventas_recibe_sugerencias(cliente, monkeypatch):
    monkeypatch.setattr(riesgo, "DEMO", False)
    catalogo.importar("nombre,precio,costo,categoria\nYogur natural 1 kg,2990,1800,Lácteos\n".encode(), "c.csv",
                      confirmar=True)
    pid = catalogo.listar()[0]["producto_id"]
    filas = "".join(f"{(HOY - timedelta(days=i)).strftime('%d-%m-%Y')};Yogur natural 1 kg;4\n" for i in range(1, 29))
    assert subir(cliente, "fecha;producto;cantidad\n" + filas, confirmar=True).json()["dias"] == 28
    lote = lecturas._crear_lote(catalogo.obtener(pid), 30, (HOY + timedelta(days=2)).isoformat(), HOY)
    l = next(x for x in riesgo.analizar(HOY)["lotes"] if x["lote_id"] == lote)
    assert l["nivel"] in ("rojo", "amarillo") and "unas 4 al día" in l["explicacion"]
    assert any(a["tipo"] == "descuento" for a in l["acciones"])


# ---------------------------------------------------------------- archivos y datos de ejemplo de la demo

def test_planilla_de_caja_de_ejemplo_se_importa_entera(cliente):
    from app import pruebas
    r = cliente.post(f"/api/ventas/importar?hoy={HOY}", files={"archivo": (
        "ventas_caja_ejemplo.csv", pruebas.VENTAS_EJEMPLO.read_bytes(), "text/csv")}).json()
    assert r["dias"] == 28 and r["productos"] == 27 and r["fecha_ilegible"] == 0 and r["fuera_de_rango"] == 0
    assert r["ejemplos_sin_producto"] == ["Bolsa reutilizable"]
    assert cliente.get("/api/pruebas/ventas-ejemplo.csv").status_code == 200


def test_historial_de_ejemplo(cliente):
    from app import pruebas
    pruebas.reiniciar(["historial_ejemplo"])
    pruebas.reiniciar(["historial_ejemplo"])                       # cargarlo dos veces no lo duplica
    c = inventario.cierres()
    retiros = c[c["motivo"] == "retirado"]
    assert len(retiros) == 45 and c["lote_id"].is_unique and c["lote_id"].str.startswith("H").all()
    r = resultados.calcular(pruebas.DIA_DEMO, 28)
    assert r["historial_ejemplo"] and r["merma_real"]["lotes_retirados"] == 45
    # sin tendencia inventada: la segunda quincena no bota mucho menos que la primera
    fechas = pd.to_datetime(retiros["fecha"])
    corte = pd.Timestamp(pruebas.DIA_DEMO) - pd.Timedelta(days=14)
    assert (fechas >= corte).sum() >= 0.6 * (fechas < corte).sum()
    # quitarlo no toca lo que cargó el usuario
    lote = lecturas._crear_lote(catalogo.obtener("P001"), 10, "2026-12-20", HOY)
    pruebas.reiniciar(["sin_historial"])
    assert inventario.cierres().empty and not any(str(d.get("lote_id")).startswith("H") for d in decisiones.listar())
    assert pd.read_csv(lecturas.ARCHIVO_LOTES, dtype={"lote_id": str})["lote_id"].tolist() == [lote]
    assert not resultados.calcular(pruebas.DIA_DEMO, 28)["historial_ejemplo"]
