"""Ajustes comunes de las pruebas."""
import pytest

from app import riesgo, seguridad


@pytest.fixture(autouse=True)
def demo_en_dia_fijo(monkeypatch):
    """Las pruebas usan el minimarket de ejemplo en su día base fijo, no corrido al día real."""
    monkeypatch.setattr(riesgo, "DEMO_A_HOY", False)


@pytest.fixture(autouse=True)
def sin_limite_de_pedidos(monkeypatch):
    """Las pruebas hacen muchos pedidos seguidos: el límite por dirección se apaga (salvo donde se prueba)."""
    monkeypatch.setattr(seguridad, "LIMITAR", False)
    seguridad._VENTANAS.clear()
    seguridad._FALLOS.clear()
    yield
    seguridad._VENTANAS.clear()
    seguridad._FALLOS.clear()
