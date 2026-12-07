"""Bloque C: cifras honestas y resultados reales (merma registrada, acciones aprobadas, tiempo de carga)."""
import pytest
from fastapi.testclient import TestClient

from app import barras, catalogo, decisiones, inventario, lecturas, resultados, riesgo
from app.main import app

HOY = "2026-12-04"


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    for modulo, nombre, archivo in [(lecturas, "ARCHIVO_LECTURAS", "lecturas.jsonl"),
                                    (lecturas, "ARCHIVO_LOTES", "lotes_cargados.csv"),
                                    (lecturas, "ARCHIVO_PENDIENTES", "pendientes.jsonl"),
                                    (decisiones, "ARCHIVO_DECISIONES", "decisiones.jsonl"),
                                    (inventario, "ARCHIVO_CONTEOS", "conteos.csv"),
                                    (inventario, "ARCHIVO_CIERRES", "cierres.csv"),
                                    (catalogo, "ARCHIVO_IMPORTADO", "catalogo_importado.csv"),
                                    (resultados, "ARCHIVO_CARGAS", "cargas.csv")]:
        monkeypatch.setattr(modulo, nombre, tmp_path / archivo)
    monkeypatch.setattr(barras, "BUSCAR_EXTERNO", False)
    return TestClient(app)


def test_sin_registros_no_inventa_resultados(cliente):
    r = cliente.get(f"/api/resultados?hoy={HOY}").json()
    assert r["merma_real"]["unidades_botadas"] == 0 and r["acciones"]["aprobadas"] == 0
    assert r["carga"]["lotes"] == 0 and r["carga"]["mediana_segundos"] is None
    assert len(r["serie"]) == 28 and r["serie"][-1]["fecha"] == HOY and r["notas"]


def test_merma_real_sale_de_los_retiros_registrados(cliente):
    # A los 3 días hay lotes vencidos: se retira uno registrando lo botado y donado
    dia = "2026-12-07"
    vencido = next(l for l in cliente.get(f"/api/riesgo?hoy={dia}").json()["lotes"] if l["nivel"] == "vencido")
    assert cliente.post(f"/api/lotes/{vencido['lote_id']}/cierre",
                        json={"motivo": "retirado", "botadas": 3, "donadas": 2, "hoy": dia}).status_code == 200
    r = cliente.get(f"/api/resultados?hoy={dia}").json()
    m = r["merma_real"]
    costo = riesgo.cargar()["productos"].set_index("producto_id").loc[vencido["producto_id"], "costo"]
    registrado = [x for x in r["retiros"] if not x["automatico"]]
    assert len(registrado) == 1 and (registrado[0]["botadas"], registrado[0]["donadas"]) == (3, 2)
    assert registrado[0]["costo_botado"] == round(3 * costo)
    assert m["lotes_retirados"] == 1 and m["unidades_donadas"] == 2
    # los otros vencidos que nadie retiró se suman solos; el retirado ya no se cuenta como automático
    assert m["unidades_botadas"] == 3 + m["unidades_automaticas"]
    assert vencido["lote_id"] not in {x["lote_id"] for x in r["retiros"] if x["automatico"]}
    hoy_serie = r["serie"][-1]
    assert hoy_serie["botadas"] == 3 + hoy_serie["botadas_automaticas"]
    # con la fecha en el pasado, ese retiro aún no ocurrió
    assert cliente.get(f"/api/resultados?hoy={HOY}").json()["merma_real"]["lotes_retirados"] == 0


def test_lo_que_vence_sin_venderse_cuenta_solo_como_botado(cliente):
    dia = "2026-12-07"
    vencidos = [l for l in cliente.get(f"/api/riesgo?hoy={dia}").json()["lotes"] if l["nivel"] == "vencido"]
    assert vencidos
    r = cliente.get(f"/api/resultados?hoy={dia}").json()
    auto = {x["lote_id"]: x for x in r["retiros"] if x["automatico"]}
    costos = riesgo.cargar()["productos"].set_index("producto_id")["costo"]
    for l in vencidos:
        x = auto[l["lote_id"]]
        # todo lo que le quedaba, el día siguiente a su vencimiento, a costo
        assert x["botadas"] == l["cantidad"] and x["donadas"] == 0
        assert x["costo_botado"] == round(l["cantidad"] * costos[l["producto_id"]])
        assert x["fecha"] > l["fecha_vencimiento"]
    m = r["merma_real"]
    assert m["lotes_vencidos_sin_retirar"] == len(vencidos) and m["lotes_retirados"] == 0
    assert m["unidades_automaticas"] == sum(l["cantidad"] for l in vencidos) == m["unidades_botadas"]
    assert sum(d["costo_botado"] for d in r["serie"]) == m["costo_botado"] > 0

    # al retirarlo y registrar lo que de verdad pasó, eso reemplaza lo automático
    l = vencidos[0]
    cliente.post(f"/api/lotes/{l['lote_id']}/cierre", json={"motivo": "retirado", "botadas": 1, "donadas": 0, "hoy": dia})
    r2 = cliente.get(f"/api/resultados?hoy={dia}").json()
    assert [x["botadas"] for x in r2["retiros"] if x["lote_id"] == l["lote_id"]] == [1]
    assert r2["merma_real"]["unidades_botadas"] == m["unidades_botadas"] - l["cantidad"] + 1


def test_accion_aprobada_guarda_lo_que_se_estimaba(cliente):
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if any(a["tipo"] == "descuento" for a in l["acciones"]))
    accion = next(a for a in lote["acciones"] if a["tipo"] == "descuento")
    d = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "aprobada", "hoy": HOY}).json()
    assert d["estimado"]["merma_evitada"] == accion["merma_evitada"]
    a = cliente.get(f"/api/resultados?hoy={HOY}").json()["acciones"]
    assert a["aprobadas"] == 1 and a["por_tipo"]["descuento"] == 1
    assert a["merma_evitada_estimada"] == accion["merma_evitada"]
    assert a["ganancia_neta_estimada"] == accion["ganancia_neta"]


def test_tiempo_de_carga(cliente):
    for seg in (12.0, 30.0, 18.0):
        assert cliente.post("/api/lotes", json={"producto_id": "P001", "fecha": "2026-12-20", "cantidad": 5,
                                                "segundos_carga": seg, "hoy": HOY}).status_code == 200
    # sin tiempo o con un tiempo absurdo (pestaña olvidada) no se registra
    cliente.post("/api/lotes", json={"producto_id": "P001", "fecha": "2026-12-20", "cantidad": 5, "hoy": HOY})
    cliente.post("/api/lotes", json={"producto_id": "P001", "fecha": "2026-12-20", "cantidad": 5,
                                     "segundos_carga": 99999, "hoy": HOY})
    c = cliente.get(f"/api/resultados?hoy={HOY}").json()["carga"]
    assert (c["lotes"], c["mediana_segundos"], c["mas_lento_segundos"]) == (3, 18.0, 30.0)
    assert c["a_mano"]["lotes"] == 3 and c["con_foto"]["lotes"] == 0


def test_lo_evitado_por_dia_suma_lo_mismo_que_el_total(cliente):
    """El gráfico de lo salvado usa la serie por día: al aprobar un descuento, lo evitado aparece ese día
    y cuadra con el total estimado de las acciones aprobadas."""
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if any(a["tipo"] == "descuento" and a.get("merma_evitada") for a in l["acciones"]))
    d = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "aprobada", "hoy": HOY})
    assert d.status_code == 200, d.text
    r = cliente.get("/api/resultados", params={"hoy": HOY, "dias": 28}).json()
    a, hoy = r["acciones"], r["serie"][-1]
    assert a["aprobadas"] == 1 and hoy["fecha"] == HOY and hoy["merma_evitada"] > 0
    assert sum(d["merma_evitada"] for d in r["serie"]) == a["merma_evitada_estimada"] == hoy["merma_evitada"]
    assert sum(d["ganancia_neta"] for d in r["serie"]) == a["ganancia_neta_estimada"]
