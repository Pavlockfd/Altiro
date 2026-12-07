"""Panel de pruebas: IA simulada por escenario, vuelta a cero y separación de las métricas reales."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import barras, catalogo, decisiones, lecturas, llm, pruebas, resultados
from app.main import app

HOY = "2026-12-04"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "PROVEEDOR_CONFIGURADO", "gemini")
    monkeypatch.setattr(llm, "ESCENARIO", {"clave": None, "datos": None})
    monkeypatch.setattr(lecturas, "ARCHIVO_LECTURAS", tmp_path / "lecturas.jsonl")
    monkeypatch.setattr(lecturas, "ARCHIVO_LOTES", tmp_path / "lotes_cargados.csv")
    monkeypatch.setattr(lecturas, "ARCHIVO_PENDIENTES", tmp_path / "pendientes.jsonl")
    monkeypatch.setattr(decisiones, "ARCHIVO_DECISIONES", tmp_path / "decisiones.jsonl")
    monkeypatch.setattr(catalogo, "ARCHIVO_IMPORTADO", tmp_path / "catalogo_importado.csv")
    monkeypatch.setattr(resultados, "ARCHIVO_CARGAS", tmp_path / "cargas.csv")
    monkeypatch.setattr(barras, "BUSCAR_EXTERNO", False)
    monkeypatch.setattr(llm, "_llamar", lambda *a, **k: pytest.fail("la simulación no debe llamar a la IA"))
    return TestClient(app)


def simular(cliente, escenario):
    assert cliente.post("/api/pruebas/ia", json={"modo": "simulada", "escenario": escenario}).status_code == 200


def subir(cliente):
    return cliente.post(f"/api/etiqueta?hoy={HOY}", files={"foto": ("f.jpg", JPEG, "image/jpeg")}).json()


def test_escenarios_usan_la_fecha_de_prueba_y_no_gastan_cuota(cliente):
    antes = llm.uso()["llamadas_hoy"]
    simular(cliente, "pronto")
    r = subir(cliente)
    assert r["ok"] and r["fecha_vencimiento"] == "2026-12-06" and r["modo"] == "simulada"
    assert r["texto_fecha"] == "V:06/12/26" and "SIMULACIÓN" in r["aviso_simulacion"]
    simular(cliente, "vencida")
    assert "ya pasó" in " ".join(subir(cliente)["alertas"]).lower() or subir(cliente)["revisar"]
    simular(cliente, "mes_anio")
    r = subir(cliente)
    assert r["solo_mes_anio"] and r["fecha_vencimiento"] == "2027-06-30"   # 4 dic + 200 días = jun 2027
    assert llm.uso()["llamadas_hoy"] == antes


def test_todos_los_escenarios_responden_sin_romper(cliente):
    for clave in pruebas.ESCENARIOS:
        simular(cliente, clave)
        r = subir(cliente)
        if clave == "error":
            assert r["ok"] is False and r["fecha_vencimiento"] is None and "SIMULACIÓN" in r["error"]
        else:
            assert r["ok"] and "lectura_id" in r


def test_simuladas_no_cuentan_en_la_precision(cliente):
    simular(cliente, "normal")
    r = subir(cliente)
    cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar",
                 json={"fecha": r["fecha_vencimiento"], "origen": "revision", "hoy": HOY})
    assert len(lecturas.listar()) == 1
    assert cliente.get("/api/metricas-lectura").json()["total"]["n"] == 0


def test_volver_a_ia_real_y_errores(cliente):
    simular(cliente, "normal")
    assert cliente.post("/api/pruebas/ia", json={"modo": "real"}).json()["ia"]["modo"] == "real"
    assert cliente.post("/api/pruebas/ia", json={"modo": "simulada", "escenario": "x"}).status_code == 400
    llm.PROVEEDOR_CONFIGURADO = "mock"
    assert cliente.post("/api/pruebas/ia", json={"modo": "real"}).status_code == 400


def test_volver_a_cero_y_catalogo_de_ejemplo(cliente):
    simular(cliente, "normal")
    r = subir(cliente)
    cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar",
                 json={"producto_id": "P001", "fecha": r["fecha_vencimiento"], "crear_lote": True,
                       "cantidad": 5, "hoy": HOY})
    decisiones.registrar({"lote_id": "L0001", "accion_tipo": "aviso", "decision": "aprobada", "hoy": HOY})
    e = cliente.get("/api/pruebas/estado").json()
    assert e["lotes"]["cargados"] == 1 and e["lecturas"]["guardadas"] == 1

    r = cliente.post("/api/pruebas/reiniciar",
                     json={"que": ["lotes", "lecturas", "decisiones", "cache", "catalogo_ejemplo"]}).json()
    assert r["estado"]["lotes"]["cargados"] == 0 and r["estado"]["lecturas"]["guardadas"] == 0
    assert decisiones.listar() == [] and r["estado"]["catalogo"]["importados"] > 20
    assert r["estado"]["lotes"]["demo"] > 0                      # los datos base nunca se borran


def test_codigo_de_prueba_lo_reconoce_el_lector(cliente):
    cliente.post("/api/pruebas/reiniciar", json={"que": ["catalogo_ejemplo"]})
    png = cliente.get("/api/pruebas/codigo-ejemplo.png").content
    r = cliente.post("/api/codigo-barras", files={"foto": ("c.png", png, "image/png")}).json()
    assert r["codigo"] == "0041789002977" and r["origen"] == "lector" and "Maruchan" in r["producto"]["nombre"]
    assert cliente.get("/api/pruebas/codigo-ejemplo.png?codigo=123").status_code == 400


def test_reiniciar_demo_borra_lo_hecho_y_deja_el_historial(cliente, monkeypatch, tmp_path):
    from app import inventario, local, ventas
    for modulo, nombre, archivo in [(inventario, "ARCHIVO_CONTEOS", "conteos.csv"),
                                    (inventario, "ARCHIVO_CIERRES", "cierres.csv"),
                                    (ventas, "ARCHIVO", "ventas_cargadas.csv"),
                                    (local, "ARCHIVO_LOCAL", "local.json")]:
        monkeypatch.setattr(modulo, nombre, tmp_path / archivo)
    pruebas.cargar_historial()
    local.guardar({"nombre": "Almacén de prueba"})
    historial = (len(decisiones.listar()), len(inventario.cierres()))
    # lo que haría un juez: aprobar, contar, retirar, vender y cargar un lote con foto
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()["lotes"]
    riesgo_ = next(l for l in r if l["nivel"] != "vencido")
    despues = "2026-12-07"   # a los 3 días hay vencidos para retirar
    vencido = next(l for l in cliente.get(f"/api/riesgo?hoy={despues}").json()["lotes"] if l["nivel"] == "vencido")
    cliente.post("/api/decisiones", json={"lote_id": riesgo_["lote_id"], "accion_tipo": "aviso", "decision": "aprobada", "hoy": HOY})
    cliente.post(f"/api/lotes/{riesgo_['lote_id']}/conteo", json={"cantidad": 1, "hoy": HOY})
    assert cliente.post(f"/api/lotes/{vencido['lote_id']}/cierre",
                        json={"motivo": "retirado", "botadas": 1, "donadas": 0, "hoy": despues}).status_code == 200
    assert len(inventario.cierres()) == historial[1] + 1
    cliente.post("/api/ventas/caja", json={"producto_id": "P001", "unidades": 2, "hoy": HOY})
    simular(cliente, "normal")
    s = subir(cliente)
    cliente.post(f"/api/lecturas/{s['lectura_id']}/confirmar",
                 json={"producto_id": "P001", "fecha": s["fecha_vencimiento"], "crear_lote": True, "cantidad": 5, "hoy": HOY})
    assert len(decisiones.listar()) > historial[0] and len(inventario.conteos()) == 1

    hecho = cliente.post("/api/pruebas/reiniciar", json={"que": ["demo"]}).json()["borrado"]
    assert hecho and "historial" in hecho[0]
    assert (len(decisiones.listar()), len(inventario.cierres())) == historial      # el historial queda entero
    assert all(d["lote_id"].startswith("H") for d in decisiones.listar())
    assert len(inventario.conteos()) == 0 and not ventas.ARCHIVO.exists() and lecturas.listar() == []
    assert all(str(x).startswith("H") for x in pd.read_csv(lecturas.ARCHIVO_LOTES)["lote_id"])
    assert local.leer()["nombre"] == "Almacén de prueba"                            # el nombre del local se mantiene
    # y la tarea vuelve a estar pendiente, como para un juez nuevo
    assert riesgo_["lote_id"] in {l["lote_id"] for l in cliente.get(f"/api/riesgo?hoy={HOY}").json()["lotes"]}


def test_panel_desactivable(cliente, monkeypatch):
    monkeypatch.setattr(pruebas, "ACTIVO", False)
    assert cliente.get("/api/pruebas/estado").status_code == 404
    assert cliente.get("/api/uso-ia").json()["panel_pruebas"] is False
