"""Fixtures sin modelo de lenguaje ni MLflow: datos pequeños en memoria y extractor falso."""
from __future__ import annotations

import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.datos import Cliente, Datos, Producto  # noqa: E402
from app.esquemas import Extraccion  # noqa: E402
from app.extractor import ErrorExtraccion, InfoLLM  # noqa: E402

DATA_DIR = os.getenv("DATA_DIR", "/data")


def P(sku, nombre, cat, unidad, upe, precio, disp=True, sus=None):
    return Producto(sku, nombre, nombre.split()[0], cat, "", unidad, upe, precio, disp, sus)


@pytest.fixture
def datos() -> Datos:
    productos = {p.sku: p for p in [
        P("B01", "Kola Norte 600 ml", "bebidas", "fardo", 24, 120.0),
        P("B02", "Kola Norte 1.5 L", "bebidas", "fardo", 12, 144.0),
        P("B03", "Kola Norte 3 L", "bebidas", "fardo", 6, 132.0, False, "B02"),
        P("A06", "Aceite Girasol Dorado 750 ml", "abarrotes", "caja", 12, 228.0),
        P("A07", "Aceite Palma Real 750 ml", "abarrotes", "caja", 12, 192.0, False, "A06"),
        P("A13", "Café Altura Instantáneo 50 g", "abarrotes", "caja", 24, 360.0, False),
        P("A14", "Nutrimezcla 450 g", "abarrotes", "caja", 12, 156.0),
        P("B11", "Energía Max 473 ml", "bebidas", "fardo", 12, 150.0),
        P("L03", "Cloro Blancura 1 L", "limpieza", "caja", 12, 108.0),
    ]}
    escala = {"bebidas": [(10, 3.0), (20, 5.0)], "abarrotes": [(5, 2.0), (10, 4.0)],
              "limpieza": [(6, 3.0), (12, 5.0)]}
    clientes = {
        "C001": Cliente("C001", "Tienda La Bendición", "Marta", ["lunes", "jueves"], 8000, 1200),
        "C900": Cliente("C900", "Tienda Sin Crédito", "Ana", ["miércoles", "sábado"], 1000, 900),
    }
    historial = pd.DataFrame([
        ("PED-1", "C001", "2026-11-12", "B01", 2, "entregado"),
        ("PED-2", "C001", "2026-11-16", "A07", 1, "entregado"),
        ("PED-2", "C001", "2026-11-16", "B11", 3, "entregado"),
        ("PED-3", "C001", "2026-11-19", "L03", 9, "cancelado"),
    ], columns=["pedido_id", "cliente_id", "fecha_entrega", "sku", "cantidad", "estado"])
    return Datos(productos=productos, sinonimos={}, escala=escala, clientes=clientes, historial=historial)


class ExtractorFalso:
    """Devuelve una extracción fija (o falla), sin llamar a ningún modelo."""

    es_falso = True
    modelo = "falso"

    def __init__(self, extraccion: Extraccion | None = None, falla: bool = False):
        self.extraccion = extraccion or Extraccion(es_pedido=False, usa_pedido_habitual=False, menciones=[])
        self.falla = falla
        self.llamadas = []

    def extraer(self, mensajes, fecha_hora):
        self.llamadas.append((mensajes, fecha_hora))
        if self.falla:
            raise ErrorExtraccion("modelo caído")
        return self.extraccion, InfoLLM(modelo="falso", prompt_version="test")


class ObsFalsa:
    def __init__(self, disponible=True):
        self.disponible = disponible

    def span(self, *a, **k):
        from contextlib import nullcontext
        return nullcontext(None)

    def iniciar(self):
        pass

    def detener(self):
        pass
