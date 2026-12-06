"""Venta en el momento (pestaña Recibir y vender): cada venta baja el stock al tiro y se puede deshacer."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import catalogo, decisiones, inventario, lecturas, resultados, riesgo, ventas
from app.main import app

HOY = "2026-12-04"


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


def stock_lote(cliente, lote_id: str) -> int:
    lotes = cliente.get(f"/api/riesgo?hoy={HOY}").json()["lotes"]
    return next(l["cantidad"] for l in lotes if l["lote_id"] == lote_id)


def vender(cliente, pid="P001", unidades=1):
    return cliente.post("/api/ventas/caja", json={"producto_id": pid, "unidades": unidades, "hoy": HOY})


def test_cada_venta_baja_el_stock_al_tiro(cliente):
    assert stock_lote(cliente, "L0001") == 68          # Leche entera: un solo lote, ingresó hoy con 68
    r = vender(cliente, unidades=5)
    assert r.status_code == 200, r.text
    assert r.json()["stock"] == 63 and r.json()["nombre"] == "Leche entera 1 L"
    vender(cliente)
    assert stock_lote(cliente, "L0001") == 62           # las ventas se suman, no se reemplazan


def test_deshacer_devuelve_el_stock(cliente):
    v = vender(cliente, unidades=3).json()
    assert cliente.get(f"/api/ventas/hoy?hoy={HOY}").json()[0]["unidades"] == 3
    r = cliente.post("/api/ventas/caja/deshacer", json={"producto_id": "P001", "registrado": v["registrado"], "hoy": HOY})
    assert r.status_code == 200 and r.json()["stock"] == 68
    assert cliente.get(f"/api/ventas/hoy?hoy={HOY}").json() == []
    otra = cliente.post("/api/ventas/caja/deshacer", json={"producto_id": "P001", "registrado": v["registrado"], "hoy": HOY})
    assert otra.status_code == 404


def test_venta_fifo_sale_primero_del_lote_que_vence_antes(cliente):
    # Yogur batido: L0002 vence el 6 (34 u.) y L0003 el 15 (125 u.)
    vender(cliente, "P002", 10)
    assert stock_lote(cliente, "L0002") == 24 and stock_lote(cliente, "L0003") == 125


def test_conteo_de_hoy_no_resta_dos_veces(cliente):
    vender(cliente, unidades=8)                          # antes de contar: ya está reflejado en lo contado
    assert cliente.post("/api/lotes/L0001/conteo", json={"cantidad": 60, "hoy": HOY}).status_code == 200
    assert stock_lote(cliente, "L0001") == 60
    vender(cliente, unidades=2)                          # después de contar: sí se resta
    assert stock_lote(cliente, "L0001") == 58


def test_lo_vendido_hoy_no_se_cuenta_dos_veces_en_el_riesgo(cliente):
    antes = next(l for l in cliente.get(f"/api/riesgo?hoy={HOY}").json()["lotes"] if l["lote_id"] == "L0001")
    vender(cliente, unidades=5)
    despues = next(l for l in cliente.get(f"/api/riesgo?hoy={HOY}").json()["lotes"] if l["lote_id"] == "L0001")
    # Vendiendo menos de lo esperado para hoy, lo que sobraría al vencer no cambia
    assert despues["unidades_en_riesgo"] == pytest.approx(antes["unidades_en_riesgo"], abs=0.6)


def test_validaciones(cliente):
    assert vender(cliente, "NOEXISTE").status_code == 400
    assert vender(cliente, unidades=0).status_code == 422
    assert vender(cliente, unidades=5000).status_code == 422
