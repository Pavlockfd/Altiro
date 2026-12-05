from datetime import date

from app import riesgo, llm

HOY = date(2026, 12, 4)


def test_analisis_basico():
    r = riesgo.analizar(HOY)
    assert r["resumen"]["lotes_analizados"] > 0
    assert r["resumen"]["lotes_en_riesgo"] > 0


def test_precio_nunca_bajo_piso():
    r = riesgo.analizar(HOY)
    prod = riesgo.cargar()["productos"].set_index("producto_id")
    for l in r["lotes"]:
        costo = prod.loc[l["producto_id"], "costo"]
        piso = costo * (riesgo.CONFIG["piso_ultimo_dia"] if l["dias_restantes"] == 0
                        else riesgo.CONFIG["piso_sobre_costo"])
        for a in l["acciones"]:
            if a["tipo"] == "descuento":
                assert a["precio_sugerido"] >= piso, l
                assert a["precio_sugerido"] < prod.loc[l["producto_id"], "precio"]  # solo baja


def test_lotes_vencidos_no_se_ofrecen():
    r = riesgo.analizar(HOY)
    assert all(l["dias_restantes"] >= 0 for l in r["lotes"])


def test_mensaje_no_inventa_precios():
    d = {"producto": "Yogur", "precio_normal": 2190, "precio_oferta": 1590, "tipo_accion": "descuento"}
    malo = {"whatsapp": "Yogur a $990!!", "cartel": "Yogur $1.590"}
    out = llm._verificar_precios(malo, d)
    assert "$990" not in out["whatsapp"] and out["alertas"]


def test_tope_diario_cae_a_respaldo(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "MAX_DIARIO", 0)
    r = llm.leer_etiqueta(b"foto-de-prueba")
    assert r["requiere_confirmacion"] and "respaldo" in r["modo"]
    assert r["ok"] is False and r["fecha_vencimiento"] is None and "límite diario" in r["error"]


class ServerError(Exception):     # imita google.genai.errors.ServerError
    code = 503


def _proveedor_falso(monkeypatch, respuestas):
    """Simula al proveedor: cada elemento es un texto a devolver o una excepción a lanzar."""
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "ESPERAS_REINTENTO", (0, 0))
    cola = list(respuestas)

    def falso(*a, **k):
        r = cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(llm, "_llamar", falso)
    return cola


def test_falla_pasajera_se_reintenta(monkeypatch):
    ok = '{"fecha_vencimiento": "2026-12-20", "confianza": "alta"}'
    cola = _proveedor_falso(monkeypatch, [ServerError("503"), ok])
    r = llm.leer_etiqueta(b"foto-reintento")
    assert r["ok"] and r["fecha_vencimiento"] == "2026-12-20" and not cola


def test_falla_persistente_no_inventa_fecha(monkeypatch):
    _proveedor_falso(monkeypatch, [ServerError("503")] * 3)
    r = llm.leer_etiqueta(b"foto-caida")
    assert r["ok"] is False and r["fecha_vencimiento"] is None and r["error"]
    assert "2026-12-12" not in str(r)
    # el error no queda en caché: el siguiente intento vuelve a llamar a la IA
    _proveedor_falso(monkeypatch, ['{"fecha_vencimiento": null}'])
    assert llm.leer_etiqueta(b"foto-caida")["ok"]


def test_sin_fecha_o_fecha_invalida_avisa(monkeypatch):
    malo = '{"fecha_vencimiento": "2026-02-31", "confianza": "alta"}'
    _proveedor_falso(monkeypatch, [malo])
    r = llm.leer_etiqueta(b"foto-fecha-mala")
    assert r["fecha_vencimiento"] is None and r["confianza"] == "baja" and "a mano" in r["aviso"]
