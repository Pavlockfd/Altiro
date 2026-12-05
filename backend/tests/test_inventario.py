"""Bloque A: vencidos que se retiran, stock que baja con la venta, conteos "Quedan X" y aviso según vida útil."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import inventario, riesgo
from app.main import app

HOY = date(2026, 12, 4)


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(inventario, "ARCHIVO_CONTEOS", tmp_path / "conteos.csv")
    monkeypatch.setattr(inventario, "ARCHIVO_CIERRES", tmp_path / "cierres.csv")
    return TestClient(app)


def lote(r, lote_id):
    return next((l for l in r["lotes"] if l["lote_id"] == lote_id), None)


def test_el_stock_baja_con_la_venta_dia_a_dia(cliente):
    # Leche L0001: 68 u. contadas el 4 dic. Vie+sáb+dom se venden ~60 (pronóstico por día de la semana)
    hoy = riesgo.analizar(HOY)
    assert lote(hoy, "L0001")["cantidad"] == 68 and lote(hoy, "L0001")["stock_origen"] == "estimado"
    despues = lote(riesgo.analizar(date(2026, 12, 7)), "L0001")
    assert 0 < despues["cantidad"] < 68 and despues["cantidad_inicial"] == 68
    assert "estimado" in despues["explicacion"]


def test_fifo_el_que_vence_antes_se_vende_primero(cliente):
    # Ensaladas: L0046 (2 u., vence 5 dic) se vende antes que L0047/L0048 (vencen 6 dic)
    r = riesgo.analizar(date(2026, 12, 6))
    assert lote(r, "L0046") is None or lote(r, "L0046")["nivel"] == "vencido"
    assert lote(r, "L0048")["cantidad"] == 8          # el último en la fila aún no se toca


def test_vencido_aparece_para_retirar_y_nunca_con_descuento(cliente):
    r = riesgo.analizar(date(2026, 12, 7))
    vencidos = [l for l in r["lotes"] if l["nivel"] == "vencido"]
    assert vencidos and r["resumen"]["lotes_vencidos"] == len(vencidos)
    assert r["lotes"][0]["nivel"] == "vencido"                       # lo primero que se ve
    for l in vencidos:
        assert l["dias_restantes"] < 0 and l["vence_en"].startswith("venció")
        assert [a["tipo"] for a in l["acciones"]] == ["retirar"]       # ni descuento ni pack
    assert r["resumen"]["unidades_a_retirar"] == sum(l["cantidad"] for l in vencidos)


def test_retirar_un_vencido_lo_cierra_y_registra_la_merma(cliente):
    dia = date(2026, 12, 7)
    v = next(l for l in riesgo.analizar(dia)["lotes"] if l["nivel"] == "vencido")
    r = cliente.post(f"/api/lotes/{v['lote_id']}/cierre",
                     json={"motivo": "retirado", "botadas": 3, "donadas": 2, "hoy": dia.isoformat()})
    assert r.status_code == 200 and r.json()["cerrado"]
    assert lote(riesgo.analizar(dia), v["lote_id"]) is None
    fila = inventario.cierres().iloc[0]
    assert (fila["motivo"], fila["botadas"], fila["donadas"]) == ("retirado", 3, 2)
    # no se puede cerrar dos veces ni registrar más unidades de las que ingresaron
    assert cliente.post(f"/api/lotes/{v['lote_id']}/cierre", json={"motivo": "retirado",
                        "hoy": dia.isoformat()}).status_code == 400
    otro = next(l for l in riesgo.analizar(dia)["lotes"] if l["nivel"] == "vencido")
    assert cliente.post(f"/api/lotes/{otro['lote_id']}/cierre", json={"motivo": "retirado", "botadas": 99999,
                        "hoy": dia.isoformat()}).status_code == 400


def test_quedan_x_reemplaza_el_estimado_y_sigue_bajando(cliente):
    r = cliente.post("/api/lotes/L0001/conteo", json={"cantidad": 50, "hoy": "2026-12-05"})
    assert r.status_code == 200
    mismo_dia = lote(riesgo.analizar(date(2026, 12, 5)), "L0001")
    assert mismo_dia["cantidad"] == 50 and mismo_dia["stock_origen"] == "contado"
    assert mismo_dia["fecha_stock"] == "2026-12-05" and "estimado" not in mismo_dia["explicacion"]
    # el conteo del 5 no cambia lo que se veía el 4 (fecha de prueba en el pasado)
    assert lote(riesgo.analizar(HOY), "L0001")["cantidad"] == 68
    assert lote(riesgo.analizar(date(2026, 12, 6)), "L0001")["cantidad"] < 50


def test_quedan_cero_cierra_el_lote_como_agotado(cliente):
    r = cliente.post("/api/lotes/L0001/conteo", json={"cantidad": 0, "hoy": HOY.isoformat()}).json()
    assert r["cerrado"] and r["motivo"] == "agotado"
    assert lote(riesgo.analizar(HOY), "L0001") is None


def test_conteo_invalido(cliente):
    assert cliente.post("/api/lotes/L0001/conteo", json={"cantidad": 69, "hoy": HOY.isoformat()}).status_code == 400
    assert cliente.post("/api/lotes/L0001/conteo", json={"cantidad": -1, "hoy": HOY.isoformat()}).status_code == 422
    assert cliente.post("/api/lotes/NO-EXISTE/conteo", json={"cantidad": 1}).status_code == 400


@pytest.mark.parametrize("vida, rojo, amarillo", [
    (21, 2, 6),        # yogur: urgente a 2 días, se marca a los 6
    (7, 1, 2),         # pan de molde
    (1, 1, 2),         # marraqueta: nunca menos de 1 día
    (1095, 7, 30),     # conserva: topes de 7 y 30 días, no 110 y 328
])
def test_aviso_segun_vida_util(vida, rojo, amarillo):
    assert riesgo.umbrales_aviso(vida) == (rojo, amarillo)


@pytest.mark.parametrize("dias, texto", [(-3, "venció hace 3 días"), (-1, "venció ayer"), (0, "vence hoy"),
                                         (1, "vence mañana"), (5, "vence en 5 días"), (20, "vence en 2 semanas"),
                                         (400, "vence en 13 meses")])
def test_vence_en(dias, texto):
    assert riesgo.vence_en(dias) == texto
