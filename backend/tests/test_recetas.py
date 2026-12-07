"""Idea de receta o antojo para el WhatsApp a suscritos (recetas.py)."""
import pytest

from app import recetas

CATALOGO = [("Carne molida 5% (500 g)", "Carnes"), ("Fideos spaghetti 400 g", "Abarrotes"), ("Tomate (kg)", "Frutas y verduras"),
            ("Cebolla (kg)", "Frutas y verduras"), ("Palta hass (kg)", "Frutas y verduras"), ("Marraqueta (kg)", "Panadería"),
            ("Yogur batido frutilla 120 g", "Lácteos"), ("Frutillas (500 g)", "Frutas y verduras"),
            ("Crema de leche 200 ml", "Lácteos"), ("Trutro de pollo (kg)", "Carnes"), ("Coca-Cola 1,5 L", "Bebidas"),
            ("Cerveza lata 470 cc", "Bebidas"), ("Chicle menta", "Snacks y galletas"),
            ("Mantequilla de maní 340 g", "Salsas y untables")]


@pytest.fixture(autouse=True)
def sin_propias(monkeypatch, tmp_path):
    monkeypatch.setattr(recetas, "ARCHIVO_PROPIAS", tmp_path / "recetas_propias.json")


def test_combina_con_lo_que_tambien_hay_que_mover():
    t = recetas.idea("Carne molida 5% (500 g)", CATALOGO, {"Tomate (kg)"}, "x")
    assert t == "Idea para hoy: tallarines a la boloñesa. ¡Aquí encuentras todo para prepararlo!"
    assert "%" not in t and "500" not in t


def test_sabor_no_es_ingrediente():
    # "Yogur batido frutilla" se toma solo: no es frutilla para una receta
    assert recetas.tipo("Yogur batido frutilla 120 g", "Lácteos") == "solo"
    t = recetas.idea("Frutillas (500 g)", CATALOGO, set(), "x")
    assert "yogur batido" not in t


def test_no_ofrece_receta_si_falta_lo_principal():
    # pastel de choclo necesita choclo: el catálogo no lo tiene
    for semilla in "abcdefgh":
        assert "pastel de choclo" not in (recetas.idea("Trutro de pollo (kg)", CATALOGO, set(), semilla) or "")


@pytest.mark.parametrize("nombre,categoria", [("Chicle menta", "Snacks y galletas"),
                                              ("Mantequilla de maní 340 g", "Salsas y untables"),
                                              ("Cerveza lata 470 cc", "Bebidas"), ("Vino tinto 750 ml", "Bebidas")])
def test_golosinas_y_alcohol_sin_idea(nombre, categoria):
    assert recetas.idea(nombre, CATALOGO, set(), "x", categoria) is None


def test_bebida_lleva_antojo_y_respeta_la_marca():
    t = recetas.idea("Coca-Cola 1,5 L", CATALOGO, set(), "x", "Bebidas")
    assert "bien helado" in t and "Coca-Cola" in t and "1,5" not in t


def test_receta_propia_tiene_prioridad():
    recetas.agregar("Palta rellena de la casa", ["palta"])
    assert recetas.idea("Palta hass (kg)", CATALOGO, set(), "x").startswith("Idea para hoy: palta rellena de la casa.")
    with pytest.raises(ValueError):
        recetas.agregar("Algo", [])


def test_clasicos_bien_escritos():
    base = recetas._base()
    assert len(base["recetas"]) >= 60
    for r in base["recetas"]:
        assert r["plato"] and 1 <= len(r["usa"]) <= recetas.MAX_INGREDIENTES
        assert all(recetas._grupo(g)[0] for g in r["usa"])


def test_carne_molida_no_es_cualquier_carne():
    for semilla in "abcdefgh":
        t = recetas.idea("Carne molida 5% (500 g)", CATALOGO, set(), semilla) or ""
        assert not any(p in t for p in ("lomo saltado", "bistec", "barros luco", "carbonada"))


def test_mensajes_sin_emojis():
    import re
    emoji = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
    base = recetas._base()
    assert not any(emoji.search(a["frase"]) for a in base["antojos"])
    assert not any(emoji.search(r["plato"]) for r in base["recetas"])


def test_el_producto_es_ingrediente_principal():
    # en "ensalada de lechuga con tomate" la palta es opcional: para mover palta no sirve esa receta
    cat = CATALOGO + [("Lechuga escarola (u)", "Frutas y verduras")]
    for semilla in "abcdefgh":
        t = recetas.idea("Palta hass (kg)", cat, {"Lechuga escarola (u)", "Tomate (kg)"}, semilla)
        assert "palta" in t or "guacamole" in t, t


def test_no_promete_todo_si_falta_algo_de_la_casa():
    # el kuchen lleva harina y huevos: si el local no los vende, no dice "aquí encuentras todo"
    t = recetas.idea("Duraznos (kg)", [("Duraznos (kg)", "Frutas y verduras")], set(), "x") or ""
    assert "Aquí encuentras todo" not in t
