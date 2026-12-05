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
    assert (m["lotes_retirados"], m["unidades_botadas"], m["unidades_donadas"]) == (1, 3, 2)
    assert m["costo_botado"] == round(3 * costo)
    assert r["serie"][-1]["botadas"] == 3 and r["por_categoria"][0]["categoria"] == vencido["categoria"]
    # con la fecha en el pasado, ese retiro aún no ocurrió
    assert cliente.get(f"/api/resultados?hoy={HOY}").json()["merma_real"]["lotes_retirados"] == 0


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
