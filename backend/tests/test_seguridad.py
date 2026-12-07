"""Seguridad: cada prueba repite un ataque real que se probó contra la app y comprueba que ahora falla.

Ninguna llama a Gemini (la IA se simula).
"""
import io
import json
import threading
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import archivos, barras, catalogo, decisiones, inventario, lecturas, llm, resultados, seguridad
from app.main import app

HOY = "2026-12-04"
JPEG = b"\xff\xd8\xff\xe0" + b"7" * 200
LECTURA_OK = json.dumps({"fecha_vencimiento": "2027-01-15", "texto_fecha": "15/01/27", "confianza": "alta"})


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
    monkeypatch.setattr(lecturas, "_PENDIENTES", {})
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    monkeypatch.setattr(llm, "ESCENARIO", {"clave": None, "datos": None})
    monkeypatch.setattr(llm, "_llamar", lambda *a, **k: LECTURA_OK)
    llm._CACHE.clear()
    return TestClient(app)


@pytest.fixture
def con_clave(monkeypatch):
    monkeypatch.setattr(seguridad, "CLAVE", "clave-del-local-123")


def subir(cliente, contenido=JPEG):
    r = cliente.post(f"/api/etiqueta?hoy={HOY}", files={"foto": ("f.jpg", contenido, "image/jpeg")})
    return r


# ---------------------------------------------------------------- 1. host y otros sitios

def test_host_ajeno_se_rechaza(cliente):
    """DNS rebinding: una página maliciosa apunta su dominio a este servidor."""
    r = cliente.get("/api/riesgo", headers={"host": "atacante.example"})
    assert r.status_code == 400


def test_localhost_e_ip_se_aceptan(cliente):
    for host in ("localhost:8000", "127.0.0.1:8000", "192.168.1.20:8000", "[::1]:8000"):
        assert cliente.get("/api/salud", headers={"host": host}).status_code == 200, host


def test_hosting_chequeo_de_salud_y_nombre_escrito_de_cualquier_forma(cliente, monkeypatch):
    """El chequeo interno del hosting entra con cualquier nombre, pero solo a /api/salud."""
    assert cliente.get("/api/salud", headers={"host": "interno.render:10000"}).status_code == 200
    assert cliente.get("/api/riesgo", headers={"host": "interno.render:10000"}).status_code == 400
    for escrito in ("https://altiro-x.onrender.com/", " altiro-x.onrender.com:443 ", "ALTIRO-X.onrender.com"):
        assert seguridad._nombre_host(escrito) == "altiro-x.onrender.com", escrito
    monkeypatch.setattr(seguridad, "HOSTS", {"altiro-x.onrender.com"})
    assert cliente.get(f"/api/riesgo?hoy={HOY}", headers={"host": "altiro-x.onrender.com:10000"}).status_code == 200


@pytest.mark.parametrize("cab", [{"origin": "https://atacante.example"}, {"origin": "null"},
                                 {"sec-fetch-site": "cross-site"}])
def test_otro_sitio_no_puede_modificar_datos(cliente, cab):
    """CSRF: un sitio ajeno no puede borrar ni aprobar nada usando el navegador del encargado."""
    r = cliente.post("/api/pruebas/reiniciar", json={"que": ["decisiones"]}, headers=cab)
    assert r.status_code == 403


def test_mismo_origen_si_puede(cliente):
    r = cliente.post("/api/pruebas/reiniciar", json={"que": ["decisiones"]},
                     headers={"origin": "http://testserver", "sec-fetch-site": "same-origin"})
    assert r.status_code == 200


def test_sin_cors(cliente):
    r = cliente.options("/api/pruebas/reiniciar", headers={"origin": "https://atacante.example",
                                                           "access-control-request-method": "POST"})
    assert r.status_code in (403, 405) and "access-control-allow-origin" not in r.headers
    r = cliente.get("/api/riesgo", headers={"origin": "https://atacante.example"})
    assert "access-control-allow-origin" not in r.headers


# ---------------------------------------------------------------- 2. clave de acceso

def test_sin_sesion_no_se_ven_datos(cliente, con_clave):
    assert cliente.get("/api/riesgo").status_code == 401
    assert cliente.get("/api/catalogo").status_code == 401
    r = cliente.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/entrar")
    assert cliente.get("/entrar").status_code == 200          # la pantalla de entrada sí es pública
    assert cliente.get("/api/salud").status_code == 200


def test_clave_incorrecta_y_correcta(cliente, con_clave, monkeypatch):
    monkeypatch.setattr("asyncio.sleep", lambda s: _nada())
    assert cliente.post("/api/sesion", json={"clave": "adivinando"}).status_code == 401
    r = cliente.post("/api/sesion", json={"clave": "clave-del-local-123"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert cliente.get("/api/riesgo").status_code == 200       # el cliente guarda la cookie


async def _nada():
    return None


def test_cookie_falsificada_o_vencida(cliente, con_clave):
    falsa = f"{int(time.time()) + 3600}.{'0' * 64}"
    assert cliente.get("/api/riesgo", cookies={seguridad.COOKIE: falsa}).status_code == 401
    vencida = str(int(time.time()) - 10)
    vencida = f"{vencida}.{seguridad._firma(vencida)}"
    assert cliente.get("/api/riesgo", cookies={seguridad.COOKIE: vencida}).status_code == 401
    buena = seguridad.crear_sesion()
    assert cliente.get("/api/riesgo", cookies={seguridad.COOKIE: buena}).status_code == 200


def test_cambiar_la_clave_cierra_todas_las_sesiones(cliente, con_clave, monkeypatch):
    token = seguridad.crear_sesion()
    monkeypatch.setattr(seguridad, "CLAVE", "otra-clave-nueva-456")
    assert cliente.get("/api/riesgo", cookies={seguridad.COOKIE: token}).status_code == 401


def test_adivinar_la_clave_tiene_limite(cliente, con_clave, monkeypatch):
    monkeypatch.setattr(seguridad, "LIMITAR", True)
    monkeypatch.setattr("asyncio.sleep", lambda s: _nada())
    estados = [cliente.post("/api/sesion", json={"clave": f"intento{i}"}).status_code for i in range(12)]
    assert estados[:10] == [401] * 10 and estados[10:] == [429, 429]


def test_muchos_fallos_desde_muchas_direcciones(con_clave, monkeypatch):
    monkeypatch.setattr(seguridad, "LIMITAR", True)
    for _ in range(seguridad.MAX_FALLOS):
        seguridad.anotar_fallo()
    assert seguridad.demasiados_fallos()


# ---------------------------------------------------------------- 3. avalanchas y tamaños

def test_avalancha_de_pedidos_recibe_429(cliente, monkeypatch):
    monkeypatch.setattr(seguridad, "LIMITAR", True)
    monkeypatch.setattr(seguridad, "LIMITES", [("/api/", False, 5, 60)])
    estados = [cliente.get("/api/uso-ia").status_code for _ in range(7)]
    assert estados == [200] * 5 + [429, 429]
    r = cliente.get("/api/uso-ia")
    assert int(r.headers["retry-after"]) > 0
    assert cliente.get("/api/salud").status_code == 200      # el vigilante siempre puede preguntar si está vivo


def test_cuerpo_gigante_se_corta_sin_leerlo(cliente):
    r = cliente.post("/api/decisiones", content=b"x" * (200 * 1024), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_cuerpo_gigante_sin_largo_declarado_se_corta(cliente):
    def trozos():
        for _ in range(100):
            yield b"x" * 4096
    r = cliente.post("/api/decisiones", content=trozos(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_texto_gigante_en_un_campo_se_rechaza(cliente):
    r = subir(cliente).json()
    c = cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar",
                     json={"producto_id": "P001", "fecha": "2027-01-15", "responsable": "A" * 5000, "hoy": HOY})
    assert c.status_code == 422 and "responsable" in c.json()["detail"]


def test_fecha_absurda_no_cuelga_el_servidor(cliente):
    inicio = time.monotonic()
    assert cliente.get("/api/riesgo?hoy=9999-12-31").status_code == 400
    assert cliente.get("/api/riesgo?hoy=0001-01-01").status_code == 400
    assert time.monotonic() - inicio < 2


def test_imagen_bomba_se_rechaza(cliente):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("1", (12000, 12000)).save(buf, "PNG")           # pesa KB, abierta ocuparía cientos de MB
    r = cliente.post(f"/api/codigo-barras?hoy={HOY}", files={"foto": ("b.png", buf.getvalue(), "image/png")})
    assert r.status_code == 413


def test_foto_grande_se_achica_antes_de_leer_el_codigo():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("L", (6000, 6000), 255).save(buf, "JPEG")
    inicio = time.monotonic()
    assert barras.decodificar_local(buf.getvalue()) == []
    assert time.monotonic() - inicio < 5


def test_excel_bomba_zip_se_rechaza_sin_abrirlo(cliente):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<x/>")
        z.writestr("xl/worksheets/sheet1.xml", b"0" * (80 * 1024 * 1024))   # 80 MB que comprimen a ~80 KB
    assert len(buf.getvalue()) < 1024 * 1024
    inicio = time.monotonic()
    r = cliente.post("/api/catalogo/importar", files={"archivo": ("bomba.xlsx", buf.getvalue(), "application/zip")})
    assert r.status_code == 400 and "demasiado grande" in r.json()["detail"]
    assert time.monotonic() - inicio < 3


def test_planilla_con_demasiadas_filas(cliente):
    filas = "nombre\n" + "".join(f"Producto {i}\n" for i in range(catalogo.MAX_FILAS + 10))
    r = cliente.post("/api/catalogo/importar", files={"archivo": ("muchas.csv", filas.encode(), "text/csv")})
    assert r.status_code == 400 and "filas" in r.json()["detail"]


# ---------------------------------------------------------------- 4. datos dañados y carreras

def test_archivos_danados_no_botan_el_tablero(cliente):
    lecturas.ARCHIVO_LECTURAS.write_text('{"lectura_id": "x", "ia": {}}\n{roto\n[1,2]\n', encoding="utf-8")
    decisiones.ARCHIVO_DECISIONES.write_text('{"lote_id": "L0001", "accion_tipo"\n"texto"\n', encoding="utf-8")
    inventario.ARCHIVO_CONTEOS.write_text("lote_id,fecha,cantidad,responsable,registrado\n"
                                          "L0001,no-es-fecha,abc,x,y\nL0002,2026-12-01,5,a,b,c,d,e\n"
                                          "L0003,2026-12-0", encoding="utf-8")
    inventario.ARCHIVO_CIERRES.write_text("lote_id,fecha\n\x00\x00basura", encoding="utf-8")
    resultados.ARCHIVO_CARGAS.write_text("\xff\xfe basura sin encabezado", encoding="latin-1")
    lecturas.ARCHIVO_LOTES.write_text("lote_id,producto_id,cantidad,fecha_vencimiento,origen_carga,fecha_stock\n"
                                      "F0001,P001,xx,2027-01-01,foto,\nF0002,P001,5,mañana,foto,\n", encoding="utf-8")
    for ruta in ("/api/riesgo", "/api/resultados", "/api/metricas-lectura", "/api/lecturas.csv"):
        assert cliente.get(f"{ruta}?hoy={HOY}").status_code == 200, ruta


def test_escritura_cortada_no_estropea_la_siguiente(cliente, tmp_path):
    ruta = tmp_path / "x.jsonl"
    ruta.write_text('{"a": 1}\n{"b": 2', encoding="utf-8")            # se cortó la luz a mitad de línea
    archivos.anexar_json(ruta, {"c": 3})
    assert archivos.leer_json(ruta) == [{"a": 1}, {"c": 3}]


def test_confirmaciones_simultaneas_crean_un_solo_lote(cliente):
    lid = subir(cliente).json()["lectura_id"]
    estados = []

    def confirmar():
        r = cliente.post(f"/api/lecturas/{lid}/confirmar",
                         json={"producto_id": "P001", "fecha": "2027-01-15", "crear_lote": True, "cantidad": 3,
                               "hoy": HOY})
        estados.append(r.status_code)
    hilos = [threading.Thread(target=confirmar) for _ in range(10)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(estados) == [200] + [400] * 9
    assert len(lecturas.ARCHIVO_LOTES.read_text(encoding="utf-8").strip().splitlines()) == 2   # encabezado + 1


def test_id_de_lote_no_se_repite_si_hay_una_linea_danada(cliente):
    lecturas.ARCHIVO_LOTES.write_text("lote_id,producto_id,cantidad,fecha_vencimiento,origen_carga,fecha_stock\n"
                                      "F0007,P001,3,2027-01-15,foto,2026-12-04\nbasura,,\n", encoding="utf-8")
    lote = lecturas._crear_lote(catalogo.obtener("P001"), 2, "2027-01-20", __import__("datetime").date(2026, 12, 4))
    assert lote == "F0008"


def test_lectura_id_inventado_no_recorre_el_disco(cliente):
    for lid in ("../../etc/passwd", "x" * 39, "ABCDEF123456"):
        r = cliente.post(f"/api/lecturas/{lid}/confirmar", json={"fecha": "2027-01-15"})
        assert r.status_code in (400, 404, 422), lid


# ---------------------------------------------------------------- 5. planillas y cabeceras

def test_formulas_no_se_ejecutan_al_abrir_la_planilla(cliente):
    r = subir(cliente).json()
    cliente.post(f"/api/lecturas/{r['lectura_id']}/confirmar",
                 json={"archivo": '=HYPERLINK("http://atacante.example","clic")', "fecha": "2027-01-15", "hoy": HOY})
    texto = cliente.get("/api/lecturas.csv").text
    assert "'=HYPERLINK" in texto and ";=HYPERLINK" not in texto


def test_cabeceras_de_seguridad(cliente):
    r = cliente.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    # el lector de códigos (WebAssembly) puede compilarse, pero eval() de JavaScript sigue prohibido
    assert "'wasm-unsafe-eval'" in r.headers["content-security-policy"]
    assert "'unsafe-eval'" not in r.headers["content-security-policy"].replace("'wasm-unsafe-eval'", "")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "server" not in r.headers
    assert cliente.get("/api/riesgo").headers["cache-control"] == "no-store"


def test_errores_no_muestran_detalles_internos(cliente, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("C:\\ruta\\secreta clave=abc")
    monkeypatch.setattr("app.riesgo.analizar", falla)
    r = TestClient(app, raise_server_exceptions=False).get("/api/riesgo")
    assert r.status_code == 500 and "secreta" not in r.text and "Traceback" not in r.text

