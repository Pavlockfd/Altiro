"""Bloque D: acciones que se pueden ejecutar (cartel imprimible, WhatsApp) con el nombre del local."""
import pytest
from fastapi.testclient import TestClient

from app import barras, catalogo, decisiones, inventario, lecturas, local, recetas, resultados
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
                                    (resultados, "ARCHIVO_CARGAS", "cargas.csv"),
                                    (local, "ARCHIVO_LOCAL", "local.json"),
                                    (recetas, "ARCHIVO_PROPIAS", "recetas_propias.json")]:
        monkeypatch.setattr(modulo, nombre, tmp_path / archivo)
    monkeypatch.setattr(barras, "BUSCAR_EXTERNO", False)
    return TestClient(app)


def _lote_con(cliente, tipo):
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if any(a["tipo"] == tipo for a in l["acciones"]))
    return lote, next(a for a in lote["acciones"] if a["tipo"] == tipo)


def _aprobar(cliente, lote, tipo):
    r = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": tipo,
                                              "decision": "aprobada", "hoy": HOY})
    assert r.status_code == 200, r.text
    return r.json()["piezas"]


def test_cartel_del_pack_compara_con_el_precio_por_separado(cliente):
    lote, accion = _lote_con(cliente, "pack")
    d = _aprobar(cliente, lote, "pack")["datos"]
    # Antes el cartel decía "Antes $3.790 · HOY $4.490" (precio de un producto contra el del pack)
    assert d["precio_normal"] == accion["precio_referencia"] > d["precio_oferta"] == accion["precio_sugerido"]
    assert 0 < d["descuento"] < 1
    # el cartel y el WhatsApp nombran el pack completo, no solo el producto del lote
    assert d["producto"] == accion["producto_oferta"] and " + " in d["producto"]


def test_aviso_sin_descuento_no_inventa_precio(cliente):
    lote, _ = _lote_con(cliente, "aviso")
    texto = _aprobar(cliente, lote, "aviso")["whatsapp"]
    assert "$" not in texto and "BAJA" in texto and lote["nombre"] in texto


def test_aviso_menciona_el_descuento_aprobado_hoy(cliente):
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if {"descuento", "aviso"} <= {a["tipo"] for a in l["acciones"]})
    precio = next(a for a in lote["acciones"] if a["tipo"] == "descuento")["precio_sugerido"]
    _aprobar(cliente, lote, "descuento")
    texto = _aprobar(cliente, lote, "aviso")["whatsapp"]
    assert f"${precio:,}".replace(",", ".") in texto


def test_nombre_del_local_en_cartel_y_mensajes(cliente):
    assert cliente.put("/api/local", json={"nombre": "Almacén Doña Rosa"}).json() == {"nombre": "Almacén Doña Rosa"}
    lote, _ = _lote_con(cliente, "descuento")
    p = _aprobar(cliente, lote, "descuento")
    assert "Almacén Doña Rosa" in p["whatsapp"] and p["datos"]["local"] == "Almacén Doña Rosa"


def test_no_sugiere_donaciones(cliente):
    # AlTiro no tiene convenio con organizaciones: no recomienda donar. Lo que sobra lo decide el comercio.
    for dia in ("2026-12-04", "2026-12-05", "2026-12-06"):
        r = cliente.get(f"/api/riesgo?hoy={dia}").json()
        assert all(a["tipo"] in ("descuento", "pack", "aviso", "retirar") for l in r["lotes"] for a in l["acciones"])


def test_pagina_del_cartel(cliente):
    r = cliente.get("/cartel?lote=L0037&tipo=descuento")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]


# ------------------------------------------------------------ segunda auditoría
from datetime import date

from app import pruebas, riesgo


def test_pack_conviene_aunque_se_aplique_el_descuento_y_no_baja_del_costo(cliente):
    prod = riesgo.cargar()["productos"].set_index("producto_id")
    vistos = 0
    for dia in ("2026-12-04", "2026-12-05", "2026-12-06", "2026-12-08"):
        for l in cliente.get(f"/api/riesgo?hoy={dia}").json()["lotes"]:
            t = {a["tipo"]: a for a in l["acciones"]}
            if "pack" not in t:
                continue
            vistos += 1
            p = prod.loc[l["producto_id"]]
            comp = prod.loc[p.complemento_id]
            unidad = t["descuento"]["precio_sugerido"] if "descuento" in t else p.precio
            assert t["pack"]["precio_sugerido"] < unidad + comp.precio, l["nombre"]       # no se contradicen
            factor = riesgo.CONFIG["piso_ultimo_dia"] if l["dias_restantes"] == 0 else riesgo.CONFIG["piso_sobre_costo"]
            assert t["pack"]["precio_sugerido"] >= p.costo * factor + comp.costo, l["nombre"]   # nunca bajo el piso
    assert vistos


def test_fecha_invalida_no_cae_el_servidor(cliente):
    r = cliente.get("/api/riesgo?hoy=hola")
    assert r.status_code == 400 and "AAAA-MM-DD" in r.json()["detail"]


def test_en_un_local_real_manda_la_fecha_de_hoy(cliente, monkeypatch):
    monkeypatch.setattr(pruebas, "ACTIVO", False)
    assert cliente.get("/api/riesgo?hoy=2026-12-04").json()["hoy"] == date.today().isoformat()


def test_decision_con_valor_desconocido(cliente):
    lote, _ = _lote_con(cliente, "descuento")
    r = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "cualquiera", "hoy": HOY})
    assert r.status_code == 422


@pytest.mark.parametrize("precio", [10, -5, 99999])
def test_ajuste_de_precio_fuera_de_rango(cliente, precio):
    lote, _ = _lote_con(cliente, "descuento")
    r = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "ajustada", "precio_final": precio, "hoy": HOY})
    assert r.status_code in (400, 422) and ("piso" in r.json()["detail"] or precio < 0)


def test_ajuste_de_precio_valido_va_al_cartel(cliente):
    lote, accion = _lote_con(cliente, "descuento")
    nuevo = accion["precio_sugerido"] + 100
    assert accion["precio_minimo"] <= nuevo < accion["precio_referencia"]
    r = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "ajustada", "precio_final": nuevo, "hoy": HOY}).json()
    assert r["piezas"]["datos"]["precio_oferta"] == nuevo and r["precio_sugerido"] == accion["precio_sugerido"]


def test_precio_sin_ajustar_se_rechaza(cliente):
    lote, _ = _lote_con(cliente, "descuento")
    r = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "aprobada", "precio_final": 500, "hoy": HOY})
    assert r.status_code == 400


def test_excel_danado_da_un_mensaje_entendible(cliente):
    r = cliente.post("/api/catalogo/importar", files={"archivo": ("x.xlsx", b"no soy excel", "application/octet-stream")})
    assert r.status_code == 400 and "Excel válido" in r.json()["detail"]


def test_fecha_de_vencimiento_absurda(cliente):
    r = cliente.post("/api/lotes", json={"producto_id": "P001", "fecha": "2099-12-20", "cantidad": 3, "hoy": HOY})
    assert r.status_code == 400 and "5 años" in r.json()["detail"]


def test_whatsapp_no_dice_que_vence(cliente):
    # Al cliente se le invita a comprar; el vencimiento no se anuncia (la fecha va en el envase)
    for tipo in ("descuento", "aviso"):
        lote, _ = _lote_con(cliente, tipo)
        p = _aprobar(cliente, lote, tipo)
        assert "venc" not in p["whatsapp"].lower() and "pronto" not in p["whatsapp"].lower()
        assert "venc" not in (p.get("cartel") or "").lower()


def test_receta_propia_entra_al_whatsapp(cliente):
    lote, _ = _lote_con(cliente, "descuento")
    plato = "Mi especial de la casa"
    r = cliente.post("/api/recetas", json={"plato": plato, "ingredientes": [lote["nombre"].split(" (")[0]]})
    assert r.status_code == 200 and r.json()["plato"] == plato
    assert cliente.get("/api/recetas").json()["propias"][0]["plato"] == plato
    texto = _aprobar(cliente, lote, "descuento")["whatsapp"]
    assert "Idea para hoy: mi especial de la casa." in texto and texto.endswith("Responde BAJA para no recibir más avisos.")
    rid = cliente.get("/api/recetas").json()["propias"][0]["id"]
    assert cliente.delete(f"/api/recetas/{rid}").status_code == 200
    assert cliente.get("/api/recetas").json()["propias"] == []
    assert cliente.delete(f"/api/recetas/{rid}").status_code == 404


def test_receta_propia_se_valida(cliente):
    assert cliente.post("/api/recetas", json={"plato": "ab", "ingredientes": ["tomate"]}).status_code == 422
    assert cliente.post("/api/recetas", json={"plato": "Ensalada", "ingredientes": []}).status_code == 422
    assert cliente.post("/api/recetas", json={"plato": "Ensalada", "ingredientes": ["x"] * 9}).status_code == 422
    assert cliente.delete("/api/recetas/../local").status_code in (404, 405, 422)


def test_whatsapp_sin_emojis(cliente):
    import re
    emoji = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    for tipo in ("descuento", "aviso"):
        lote, _ = _lote_con(cliente, tipo)
        assert not emoji.search(_aprobar(cliente, lote, tipo)["whatsapp"])
