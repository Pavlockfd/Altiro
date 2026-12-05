"""Bloque B: límite por minuto de Gemini (429), datos que sobreviven a reinicios y decisiones guardadas."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import barras, catalogo, decisiones, inventario, lecturas, llm, resultados
from app.main import app

HOY = "2026-12-04"
JPEG = b"\xff\xd8\xff\xe0" + b"1" * 200
OK = '{"fecha_vencimiento": "2027-01-15", "texto_fecha": "15/01/27", "confianza": "alta"}'


class ClientError(Exception):          # imita google.genai.errors.ClientError
    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.code = codigo


LIMITE_MINUTO = ClientError(429, "429 RESOURCE_EXHAUSTED. Quota exceeded for metric "
                                 "generate_content_free_tier_requests, limit: 15 per minute. Please retry in 7.2s.")
LIMITE_DIA = ClientError(429, "429 RESOURCE_EXHAUSTED. Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier")


@pytest.fixture
def ia(monkeypatch):
    """Proveedor falso: cada respuesta es un texto o una excepción. Devuelve (cola, esperas registradas)."""
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "ESCENARIO", {"clave": None, "datos": None})
    esperas = []
    monkeypatch.setattr(llm.time, "sleep", esperas.append)
    llm._CACHE.clear()
    cola = []

    def falso(*a, **k):
        r = cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(llm, "_llamar", falso)
    return cola, esperas


def test_limite_por_minuto_espera_lo_que_pide_gemini_y_reintenta(ia):
    cola, esperas = ia
    cola += [LIMITE_MINUTO, OK]
    r = llm.leer_etiqueta(b"foto-429")
    assert r["ok"] and r["fecha_vencimiento"] == "2027-01-15" and not cola
    assert esperas == [pytest.approx(8.2)]          # los 7,2 s sugeridos + 1 s de margen


def test_limite_por_minuto_tiene_tope_de_espera_y_de_intentos(ia):
    cola, esperas = ia
    largo = ClientError(429, "429 RESOURCE_EXHAUSTED per minute. Please retry in 300s.")
    cola += [largo, largo, largo]
    r = llm.leer_etiqueta(b"foto-429-persistente")
    assert r["ok"] is False and r["fecha_vencimiento"] is None and "pidió esperar" in r["error"]
    assert esperas == [llm.TOPE_ESPERA_LIMITE] * 2 and not cola


def test_cuota_diaria_agotada_no_se_reintenta(ia):
    cola, esperas = ia
    cola += [LIMITE_DIA]
    r = llm.leer_etiqueta(b"foto-sin-cuota")
    assert r["ok"] is False and "cuota diaria" in r["error"] and esperas == []


def test_caidas_y_limites_se_combinan(ia):
    class ServerError(Exception):
        code = 503
    cola, esperas = ia
    cola += [ServerError("503"), LIMITE_MINUTO, OK]
    assert llm.leer_etiqueta(b"foto-mixta")["ok"] and len(esperas) == 2


# ---------------------------------------------------------------- reinicios y doble confirmación

@pytest.fixture
def cliente(monkeypatch, tmp_path, ia):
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
    monkeypatch.setattr(lecturas, "_PENDIENTES", {})
    ia[0].extend([OK] * 5)
    return TestClient(app)


def subir(cliente):
    return cliente.post(f"/api/etiqueta?hoy={HOY}", files={"foto": ("f.jpg", JPEG, "image/jpeg")}).json()


def test_lectura_pendiente_sobrevive_a_un_reinicio(cliente):
    r = subir(cliente)
    lecturas._PENDIENTES.clear()                       # simula reiniciar el servidor
    ev = cliente.get(f"/api/lecturas/{r['lectura_id']}/evaluar?producto_id=P001&hoy={HOY}")
    assert ev.status_code == 200
    c = cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar",
                     json={"producto_id": "P001", "fecha": "2027-01-15", "crear_lote": True, "cantidad": 5, "hoy": HOY})
    assert c.status_code == 200 and c.json()["lote_id"]


def test_doble_confirmacion_no_crea_dos_lotes(cliente):
    r = subir(cliente)
    datos = {"producto_id": "P001", "fecha": "2027-01-15", "crear_lote": True, "cantidad": 5, "hoy": HOY}
    assert cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar", json=datos).status_code == 200
    segunda = cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar", json=datos)
    assert segunda.status_code == 400 and "ya se confirmó" in segunda.json()["detail"]
    assert len(open(lecturas.ARCHIVO_LOTES, encoding="utf-8").readlines()) == 2   # encabezado + 1 lote


def test_lectura_inexistente(cliente):
    r = cliente.post("/api/lecturas/no-existe/confirmar", json={"fecha": "2027-01-15"})
    assert r.status_code == 400 and "no encontrada" in r.json()["detail"]


# ---------------------------------------------------------------- decisiones guardadas

def _accion(r, lote_id, tipo):
    lote = next(l for l in r["lotes"] if l["lote_id"] == lote_id)
    return next(a for a in lote["acciones"] if a["tipo"] == tipo)


def test_decision_se_guarda_y_el_tablero_la_muestra(cliente):
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if any(a["tipo"] == "descuento" for a in l["acciones"]))
    assert "decision" not in _accion(r, lote["lote_id"], "descuento")
    d = cliente.post("/api/decisiones", json={"lote_id": lote["lote_id"], "accion_tipo": "descuento",
                                              "decision": "aprobada", "hoy": HOY}).json()
    assert d["piezas"]["cartel"] and decisiones.listar()[0]["lote_id"] == lote["lote_id"]
    # "Recargar" (o reiniciar el servidor): la decisión sigue ahí y no se vuelve a sugerir como nueva
    a = _accion(cliente.get(f"/api/riesgo?hoy={HOY}").json(), lote["lote_id"], "descuento")
    assert a["decision"]["decision"] == "aprobada" and a["decision_vigente"] and a["decision"]["piezas"]
    # con la fecha de prueba en el pasado, la decisión de hoy aún no existe
    assert "decision" not in _accion(cliente.get("/api/riesgo?hoy=2026-12-03").json(), lote["lote_id"], "descuento")


def test_si_cambia_el_precio_sugerido_se_vuelve_a_preguntar(cliente):
    r = cliente.get(f"/api/riesgo?hoy={HOY}").json()
    lote = next(l for l in r["lotes"] if any(a["tipo"] == "descuento" for a in l["acciones"]))
    decisiones.registrar({"lote_id": lote["lote_id"], "accion_tipo": "descuento", "decision": "aprobada",
                          "hoy": HOY, "precio_sugerido": 1})             # se aprobó otro precio
    a = _accion(cliente.get(f"/api/riesgo?hoy={HOY}").json(), lote["lote_id"], "descuento")
    assert a["decision"] and a["decision_vigente"] is False
