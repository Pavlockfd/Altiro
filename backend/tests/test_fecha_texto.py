"""Interpretación de la fecha transcrita por la IA (sin llamar a Gemini)."""
import pytest

from app import llm


@pytest.mark.parametrize("texto, esperado", [
    ("VENC:11/07/30", ("2030-07-11", False)),
    ("V:22/03/27", ("2027-03-22", False)),
    ("04/11/2028", ("2028-11-04", False)),
    ("18 05 27 19:14 CP01", ("2027-05-18", False)),
    ("1408 27 19:24", ("2027-08-14", False)),
    ("220227 6A", ("2027-02-22", False)),
    ("08-09-2027 M1", ("2027-09-08", False)),
    ("09 DIC 26 07:01", ("2026-12-09", False)),
    ("Consumir antes de: 03/03/2028", ("2028-03-03", False)),
    ("2028.06.30", ("2028-06-30", False)),
    ("02 2029", ("2029-02-01", True)),
    ("MAY 2027", ("2027-05-01", True)),
    ("EXP 09/2030", ("2030-09-01", True)),
    ("05/27", ("2027-05-01", True)),
])
def test_formatos(texto, esperado):
    assert llm.fecha_desde_texto(texto) == esperado


@pytest.mark.parametrize("texto", [None, "", "L325G2 02:09", "14:25", "31/02/27"])
def test_no_inventa(texto):
    assert llm.fecha_desde_texto(texto) is None


def test_texto_corrige_dia_mes_invertido(monkeypatch):
    # Caso real (lata): la IA transcribe "VENC: 11/07/30" pero lo interpreta como 7 de noviembre
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2030-11-07", "texto_fecha": "VENC: 11/07/30",
                         "texto_leido": "ELAB: 11/07/26 VENC: 11/07/30", "confianza": "alta"})
    assert r["fecha_vencimiento"] == "2030-07-11"
    assert r["confianza"] == "alta"           # etiqueta chilena: el orden día/mes no está en duda
    assert r["discrepancia_texto"] == {"fecha_ia": "2030-11-07", "fecha_texto": "2030-07-11"}


def test_invertida_en_ingles_se_revisa(monkeypatch):
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2030-11-07", "texto_fecha": "BEST BEFORE 11/07/30",
                         "confianza": "alta"})
    assert r["fecha_ambigua"] and r["confianza"] == "media"


def test_discrepancia_de_otro_tipo_se_revisa(monkeypatch):
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2027-03-23", "texto_fecha": "V:22/03/27", "confianza": "alta"})
    assert r["fecha_vencimiento"] == "2027-03-22" and r["confianza"] == "media"


def test_texto_solo_mes_corrige_dia(monkeypatch):
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2027-05-01", "solo_mes_anio": False, "texto_fecha": "05/27",
                         "confianza": "alta"})
    assert r["fecha_vencimiento"] == "2027-05-31" and r["solo_mes_anio"]


def test_mes_anio_con_anio_corto_siempre_se_revisa(monkeypatch):
    # Caso real: en "18 05 27" la IA transcribió solo "05 27" y lo dio como mayo 2027 con confianza alta
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2027-05-01", "solo_mes_anio": True, "texto_fecha": "05 27",
                         "confianza": "alta"})
    assert r["confianza"] == "media"


def test_coincide_no_altera(monkeypatch):
    monkeypatch.setattr(llm, "VALIDAR_TEXTO", True)
    r = llm._normalizar({"fecha_vencimiento": "2027-03-22", "texto_fecha": "V:22/03/27", "confianza": "alta"})
    assert r["fecha_vencimiento"] == "2027-03-22" and r["confianza"] == "alta" and "discrepancia_texto" not in r
