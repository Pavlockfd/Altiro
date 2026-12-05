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


def test_lotes_vencidos_se_retiran_no_se_ofrecen():
    r = riesgo.analizar(date(2026, 12, 8))
    for l in r["lotes"]:
        if l["dias_restantes"] < 0:
            assert l["nivel"] == "vencido" and all(a["tipo"] == "retirar" for a in l["acciones"])
        else:
            assert l["nivel"] != "vencido"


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


# ------------------------------------------------------------ cifras honestas del descuento
import pandas as pd


def _sugerir(cantidad, vende_sin, demanda, precio=1000, costo=500):
    p = pd.Series({"nombre": "Prueba", "categoria": "Panadería", "precio": precio, "costo": costo,
                   "complemento_id": None})
    item = riesgo.LoteEnRiesgo(
        lote_id="X", producto_id="X", nombre="Prueba", categoria="Panadería", cantidad=cantidad,
        fecha_vencimiento="2026-12-06", dias_restantes=2, vence_en="vence en 2 días", cantidad_inicial=cantidad,
        stock_origen="estimado", fecha_stock=None, venta_esperada=vende_sin, unidades_en_riesgo=cantidad - vende_sin,
        costo_merma=(cantidad - vende_sin) * costo, nivel="rojo", explicacion="")
    clientes = pd.DataFrame({"acepta_avisos": [False], "intereses": ["ninguno"]})
    return riesgo.sugerir_acciones(item, p, pd.DataFrame(index=[]), demanda, 2, clientes, riesgo.CONFIG)


def test_ganancia_neta_descuenta_lo_que_se_deja_de_cobrar():
    a = next(a for a in _sugerir(cantidad=40, vende_sin=10, demanda=10) if a.tipo == "descuento")
    vendidas = 10 + a.unidades_rescatadas
    # caja con descuento (todas las vendidas al precio rebajado) menos caja sin hacer nada (10 a precio normal)
    # (unidades_rescatadas viene redondeada a 1 decimal: se tolera esa diferencia)
    assert abs(a.ganancia_neta - (vendidas * a.precio_sugerido - 10 * 1000)) <= 0.06 * a.precio_sugerido
    assert abs(a.merma_evitada - a.unidades_rescatadas * 500) <= 0.05 * 500


def test_no_sugiere_descuento_que_deja_menos_caja_que_no_hacer_nada():
    # Se venderían 18 de 20 sin hacer nada: rebajar todo el lote para salvar 2 deja menos plata
    assert not any(a.tipo == "descuento" for a in _sugerir(cantidad=20, vende_sin=18, demanda=18))


def test_resumen_trae_cifras_comparables_y_el_supuesto():
    s = riesgo.analizar(HOY)["resumen"]
    assert 0 < s["merma_evitable"] <= s["merma_estimada_sin_accion"]
    assert s["ganancia_neta_descuentos"] > 0 and "supuesto" in s["supuesto"]
