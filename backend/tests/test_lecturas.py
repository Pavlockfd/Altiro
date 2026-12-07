"""Pruebas del flujo foto de la fecha -> producto -> confirmación humana. Ninguna llama a Gemini (se simula)."""
import io
import json
import shutil
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import barras, catalogo, lecturas, llm, riesgo
from app.main import app

HOY = "2026-12-04"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200     # basta con la firma de un JPEG


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "ESPERAS_REINTENTO", (0, 0))
    monkeypatch.setattr(lecturas, "ARCHIVO_LECTURAS", tmp_path / "lecturas.jsonl")
    monkeypatch.setattr(lecturas, "ARCHIVO_LOTES", tmp_path / "lotes_cargados.csv")
    monkeypatch.setattr(lecturas, "ARCHIVO_PENDIENTES", tmp_path / "pendientes.jsonl")
    monkeypatch.setattr(catalogo, "ARCHIVO_IMPORTADO", tmp_path / "catalogo_importado.csv")
    monkeypatch.setattr(barras, "BUSCAR_EXTERNO", False)          # sin internet en las pruebas
    llm._CACHE.clear()
    return TestClient(app)


def ia_responde(monkeypatch, respuesta: dict):
    llamadas = []

    def falso(*a, **k):
        llamadas.append(1)
        return json.dumps(respuesta)
    monkeypatch.setattr(llm, "_llamar", falso)
    return llamadas


def subir(cliente, contenido=JPEG, nombre="foto.jpg"):
    return cliente.post(f"/api/etiqueta?hoy={HOY}", files={"foto": (nombre, contenido, "image/jpeg")})


def png_codigo(codigo: str) -> bytes:
    import zxingcpp
    from PIL import Image
    import numpy as np
    img = Image.fromarray(np.array(zxingcpp.create_barcode(codigo, zxingcpp.BarcodeFormat.EAN13).to_image(scale=3)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- precios

def test_redondeo_nunca_sube_ni_promete_de_mas():
    prod = pd.read_csv(riesgo.DATA / "productos.csv")
    for precio in list(prod["precio"]) + [190, 350, 450, 790, 1000, 1190]:
        for d in riesgo.CONFIG["escalera_descuentos"]:
            nuevo = riesgo.redondear_precio(precio * (1 - d))
            assert nuevo < precio, (precio, d, nuevo)
            assert 1 - nuevo / precio >= d - 1e-9, (precio, d, nuevo)   # el descuento real nunca es menor


def test_detalle_muestra_descuento_real():
    r = riesgo.analizar(date.fromisoformat(HOY))
    prod = riesgo.cargar()["productos"].set_index("producto_id")
    for l in r["lotes"]:
        for a in l["acciones"]:
            if a["tipo"] == "descuento":
                real = round(100 * (1 - a["precio_sugerido"] / prod.loc[l["producto_id"], "precio"]))
                assert f"({real}% menos)" in a["detalle"]


# ---------------------------------------------------------------- validación de archivos

def test_archivo_invalido_se_rechaza_sin_gastar_cuota(cliente, monkeypatch):
    llamadas = ia_responde(monkeypatch, {})
    assert subir(cliente, b"hola, esto es texto", "nota.txt").status_code == 415
    assert subir(cliente, b"").status_code == 400
    monkeypatch.setattr("app.main.MAX_FOTO_MB", 0.0001)
    assert subir(cliente).status_code == 413
    assert not llamadas


# ---------------------------------------------------------------- lectura de la fecha

def test_ambiguedad_solo_en_etiquetas_en_ingles():
    assert not llm._es_ambigua("V:02/04/27", "V:02/04/27 LOTE 12")                 # chilena: día/mes
    assert not llm._es_ambigua("02/04/27", "Consumir antes de 02/04/27")
    assert llm._es_ambigua("03/04/26", "BEST BEFORE 03/04/26")                       # importado en inglés
    assert not llm._es_ambigua("13/04/26", "BEST BEFORE 13/04/26")                   # 13 no puede ser mes
    assert not llm._es_ambigua("03 ENE 27", "BEST BEFORE 03 ENE 27")                 # mes en letras


def test_solo_mes_y_anio_no_inventa_el_dia(cliente, monkeypatch):
    ia_responde(monkeypatch, {"fecha_vencimiento": "2027-05-01", "solo_mes_anio": True,
                              "texto_fecha": "MAY 2027", "confianza": "alta"})
    r = subir(cliente).json()
    assert r["fecha_vencimiento"] == "2027-05-31" and "último día del mes" in r["info"][0]


def test_elaboracion_posterior_al_vencimiento_alerta(cliente, monkeypatch):
    ia_responde(monkeypatch, {"fecha_vencimiento": "2028-02-29", "fecha_elaboracion": "2028-08-31",
                              "texto_fecha": "VEN:29/02/2028", "confianza": "alta"})
    r = subir(cliente).json()
    assert r["revisar"] and r["fecha_precargada"] is None and any("elaboración" in a for a in r["alertas"])


def test_alertas_segun_producto_elegido():
    hoy = date.fromisoformat(HOY)
    lect = {"fecha_vencimiento": "2027-06-01", "confianza": "alta"}
    yogur = {"nombre": "Yogur", "vida_util_dias": 18}
    lata = {"nombre": "Jurel", "vida_util_dias": 1095}
    assert lecturas.alertas_fecha(lect, yogur, hoy)                    # 6 meses es raro para un yogur
    assert lecturas.alertas_fecha(lect, lata, hoy) == []               # normal para una conserva
    assert lecturas.alertas_fecha({"fecha_vencimiento": "2026-11-01", "confianza": "alta"}, lata, hoy)  # pasada
    assert lecturas.alertas_fecha({"fecha_vencimiento": None}, lata, hoy)                               # sin fecha
    assert lecturas.alertas_fecha({"fecha_vencimiento": "2027-06-01", "confianza": "media"}, lata, hoy)


# ---------------------------------------------------------------- catálogo

def test_importar_excel_con_columnas_cualquiera(cliente):
    planilla = pd.DataFrame({"Descripción": ["Jurel San José 425 g", "Yogur Colun mora 120 g", "Pan de molde blanco"],
                             "Cód. Barras": ["7801234567893", "7802920000978", ""],
                             "Precio Venta": ["$1.990", "450", "2.190"]})
    buf = io.BytesIO()
    planilla.to_excel(buf, index=False)
    url = "/api/catalogo/importar"
    previa = cliente.post(url, files={"archivo": ("lista.xlsx", buf.getvalue())}).json()
    assert previa["columnas_detectadas"]["nombre"] == "Descripción"
    assert previa["productos_nuevos"] == 2 and previa["ya_existian"] == 1        # el pan ya estaba
    assert previa["importado"] is False and not catalogo.ARCHIVO_IMPORTADO.exists()
    r = cliente.post(url + "?confirmar=true", files={"archivo": ("lista.xlsx", buf.getvalue())}).json()
    assert r["importado"]
    jurel = catalogo.buscar_por_codigo("7801234567893")
    assert jurel["categoria"] == "Conservas" and jurel["vida_util_dias"] == 1095   # deducidos del nombre
    assert catalogo.listar("colun")[0]["codigo_barras"] == "7802920000978"


def test_importar_csv_latin1_con_punto_y_coma(cliente):
    csv = "Producto;Precio;Familia\nLeche Soprole 1 L;1.190;Lácteos\n".encode("latin-1")
    r = cliente.post("/api/catalogo/importar?confirmar=true", files={"archivo": ("lista.csv", csv)}).json()
    assert r["productos_nuevos"] == 1 and r["muestra"][0]["precio"] == 1190


def test_planilla_sin_columna_de_nombre_se_explica(cliente):
    csv = b"precio;costo\n100;50\n"
    r = cliente.post("/api/catalogo/importar", files={"archivo": ("x.csv", csv)})
    assert r.status_code == 400 and "nombre" in r.json()["detail"]


def test_agregar_producto_nuevo_y_no_duplicar_codigo(cliente):
    p = cliente.post("/api/productos", json={"nombre": "Atún Coliseo 112 g", "codigo_barras": "7802920000978"}).json()
    assert p["producto_id"].startswith("C") and p["categoria"] == "Conservas"
    otra = cliente.post("/api/productos", json={"nombre": "Otro nombre", "codigo_barras": "7802920000978"}).json()
    assert otra["producto_id"] == p["producto_id"]


# ---------------------------------------------------------------- código de barras

def test_digito_verificador():
    assert catalogo.ean_valido("7802920000978")
    assert not catalogo.ean_valido("7802920000979")      # un dígito mal leído se detecta
    assert catalogo.ean_valido("96385074")                # EAN-8


def test_codigo_de_barras_lector_local_sin_ia(cliente, monkeypatch):
    llamadas = ia_responde(monkeypatch, {"codigo": "0000000000000"})
    cliente.post("/api/productos", json={"nombre": "Yogur Colun mora", "codigo_barras": "7802920000978"})
    r = cliente.post("/api/codigo-barras", files={"foto": ("c.png", png_codigo("7802920000978"), "image/png")}).json()
    assert r["codigo"] == "7802920000978" and r["origen"] == "lector" and r["producto"]["nombre"] == "Yogur Colun mora"
    assert not llamadas                                   # el lector local no gasta cuota


def test_codigo_de_barras_respaldo_ia_validado(cliente, monkeypatch):
    ia_responde(monkeypatch, {"codigo": "7802920000978"})
    r = cliente.post("/api/codigo-barras", files={"foto": ("c.jpg", JPEG + b"x", "image/jpeg")}).json()
    assert r["codigo"] == "7802920000978" and r["origen"] == "ia" and r["producto"] is None
    llm._CACHE.clear()
    ia_responde(monkeypatch, {"codigo": "7802920000979"})                 # dígito verificador malo
    r = cliente.post("/api/codigo-barras", files={"foto": ("c.jpg", JPEG + b"y", "image/jpeg")}).json()
    assert r["codigo"] is None



def test_codigo_leido_en_vivo_por_la_camara(cliente, monkeypatch):
    """La cámara en vivo lee el código en el celular y solo pregunta qué producto es: sin foto y sin IA."""
    llamadas = ia_responde(monkeypatch, {"codigo": "0000000000000"})
    cliente.post("/api/productos", json={"nombre": "Yogur Colun mora", "codigo_barras": "7802920000978"})
    r = cliente.get("/api/codigo-barras/7802920000978").json()
    assert r["codigo"] == "7802920000978" and r["origen"] == "camara" and r["producto"]["nombre"] == "Yogur Colun mora"
    assert not llamadas
    # un código mal leído (dígito verificador malo) o que no es un código no elige ningún producto
    assert cliente.get("/api/codigo-barras/7802920000979").status_code == 422
    assert cliente.get("/api/codigo-barras/abc").status_code == 422
    assert cliente.get("/api/codigo-barras/123").status_code == 422

# ---------------------------------------------------------------- confirmación, lote y métricas

def test_confirmar_corrige_y_crea_lote(cliente, monkeypatch, tmp_path):
    ia_responde(monkeypatch, {"fecha_vencimiento": "2026-12-10", "texto_fecha": "VENCE 10/12/26", "confianza": "alta"})
    r = subir(cliente).json()
    assert r["fecha_precargada"] == "2026-12-10" and not r["revisar"]
    ev = cliente.get(f"/api/lecturas/{r['lectura_id']}/evaluar?producto_id=P003&hoy={HOY}").json()
    assert ev["alertas"] == []
    reg = cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar", json={
        "producto_id": "P003", "producto_origen": "lista", "fecha": "2026-12-11", "fecha_mostrada": "2026-12-10",
        "crear_lote": True, "cantidad": 5, "hoy": HOY}).json()
    assert reg["ia"]["fecha"] == "2026-12-10" and reg["final"]["fecha"] == "2026-12-11"   # ambos guardados
    assert reg["fecha_ia_correcta"] is False and reg["lote_id"] == "F0001"
    assert cliente.get("/api/metricas-lectura").json()["total"]["n"] == 1

    for n in ("productos", "ventas", "lotes", "clientes"):          # el lote creado entra al análisis
        shutil.copy(riesgo.DATA / f"{n}.csv", tmp_path / f"{n}.csv")
    assert "F0001" in set(riesgo.cargar(tmp_path)["lotes"]["lote_id"])


def test_no_crea_lote_vencido_ni_sin_producto(cliente, monkeypatch):
    ia_responde(monkeypatch, {"fecha_vencimiento": "2026-11-01", "confianza": "alta"})
    url = f"/api/lecturas/{subir(cliente).json()['lectura_id']}/confirmar"
    r = cliente.post(url, json={"producto_id": "P003", "fecha": "2026-11-01", "crear_lote": True,
                                "cantidad": 3, "hoy": HOY})
    assert r.status_code == 400 and "vencido" in r.json()["detail"]
    r = cliente.post(url, json={"fecha": "2026-12-20", "crear_lote": True, "cantidad": 3, "hoy": HOY})
    assert r.status_code == 400 and "producto" in r.json()["detail"]
    assert cliente.post("/api/lecturas/noexiste/confirmar", json={}).status_code == 400


def test_producto_importado_sin_ventas_se_avisa_por_fecha(cliente, monkeypatch, tmp_path):
    monkeypatch.setattr(lecturas, "ARCHIVO_LOTES", riesgo.DATA / "lotes_cargados_prueba.csv")
    p = cliente.post("/api/productos", json={"nombre": "Jurel San José 425 g"}).json()
    try:
        monkeypatch.setattr(riesgo, "cargar", _cargar_con_lote(p["producto_id"]))
        lote = next(l for l in riesgo.analizar(date.fromisoformat(HOY))["lotes"] if l["lote_id"] == "X1")
        assert lote["nivel"] == "rojo" and "se avisa por fecha" in lote["explicacion"]
        assert all(a["tipo"] != "descuento" for a in lote["acciones"])     # sin costo no se inventan descuentos
    finally:
        (riesgo.DATA / "lotes_cargados_prueba.csv").unlink(missing_ok=True)


def _cargar_con_lote(pid):
    original = riesgo.cargar

    def cargar(data_dir=riesgo.DATA):
        d = original(data_dir)
        d["lotes"] = pd.concat([d["lotes"], pd.DataFrame([{"lote_id": "X1", "producto_id": pid, "cantidad": 10,
                                                            "fecha_vencimiento": "2026-12-05", "origen_carga": "foto"}])])
        return d
    return cargar


def test_metricas_con_trampas(cliente, monkeypatch):
    def leer_y_confirmar(fecha_ia, mostrada, final, trampa, contenido):
        ia_responde(monkeypatch, {"fecha_vencimiento": fecha_ia, "confianza": "alta"})
        lid = subir(cliente, contenido).json()["lectura_id"]
        cliente.post(f"/api/lecturas/{lid}/confirmar", json={
            "fecha": final, "fecha_mostrada": mostrada, "trampa": trampa, "origen": "revision-t"})

    leer_y_confirmar("2026-12-10", "2026-12-10", "2026-12-10", False, JPEG + b"1")   # IA bien
    leer_y_confirmar("2026-12-10", "2026-10-12", "2026-12-10", True, JPEG + b"2")    # trampa detectada
    leer_y_confirmar("2026-12-10", "2026-10-12", "2026-10-12", True, JPEG + b"3")    # trampa NO detectada
    leer_y_confirmar("2026-12-10", "2026-12-10", "2026-12-15", False, JPEG + b"4")   # IA mal, sin alerta
    m = cliente.get("/api/metricas-lectura?origen=revision-t").json()
    assert m["trampas"]["n"] == 2 and m["trampas"]["detectadas"] == 1
    assert m["total"]["n"] == 3 and m["total"]["fecha_ia_correcta"] == 2    # la no detectada se excluye
    assert len(m["errores_sin_alerta"]) == 1
    assert "fecha_ia_correcta" in cliente.get("/api/lecturas.csv?origen=revision-t").text


# ---------------------------------------------------------------- caché

def test_cache_depende_del_prompt(cliente, monkeypatch):
    llamadas = ia_responde(monkeypatch, {"fecha_vencimiento": "2026-12-10", "confianza": "alta"})
    llm.leer_etiqueta(JPEG + b"c")
    llm.leer_etiqueta(JPEG + b"c")
    assert len(llamadas) == 1                       # misma foto y mismo prompt: caché
    monkeypatch.setattr(llm, "PROMPT_ETIQUETA_V2", llm.PROMPT_ETIQUETA_V2 + "\n- regla nueva")
    monkeypatch.setattr(llm, "PROMPT_ETIQUETA", llm.PROMPT_ETIQUETA + "\n- regla nueva")
    llm.leer_etiqueta(JPEG + b"c")
    assert len(llamadas) == 2                       # cambió el prompt: se vuelve a leer
