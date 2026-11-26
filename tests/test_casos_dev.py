"""Valida el motor de reglas contra las respuestas esperadas publicadas (mensajes_dev.jsonl).

La interpretación se toma de la respuesta esperada (oráculo), así se prueban precios, descuentos,
sustituciones, historial, crédito, fechas y estado sin llamar al modelo. Se omite si no están los datos.
"""
import json
import os
import re
from datetime import datetime

import pytest

from app.esquemas import Extraccion, Mencion
from app.reglas import armar_pedido

DATA = os.getenv("DATA_DIR", "/data")
DEV = os.path.join(DATA, "ejemplos", "mensajes_dev.jsonl")
pytestmark = pytest.mark.skipif(not os.path.exists(DEV), reason="sin datos publicados")
HAB = re.compile(r"siempre|otra vez|vez pasada|[uú]ltimo pedido|cada semana", re.I)


def _casos():
    if not os.path.exists(DEV):
        return []
    rutas = [DEV] + [os.path.join(os.path.dirname(__file__), "..", "eval", "casos_propios.jsonl")]
    return [json.loads(l) for r in rutas if os.path.exists(r) for l in open(r, encoding="utf-8") if l.strip()]


def oraculo(caso, datos):
    e, ent = caso["esperado"], caso["entrada"]
    if e["estado"] == "fuera_de_alcance":
        return Extraccion(es_pedido=False, usa_pedido_habitual=False, menciones=[])
    inv = {s["sku_entregado"]: s["sku_solicitado"] for s in e["sustituciones"]}
    sol = {}
    for l in e["lineas"]:
        if l["sku"] in inv:
            q = sum(x["cantidad"] for x in e["sustituciones"] if x["sku_entregado"] == l["sku"])
            sol[inv[l["sku"]]] = q
            if l["cantidad"] > q:
                sol[l["sku"]] = l["cantidad"] - q
        else:
            sol[l["sku"]] = l["cantidad"]
    for p in e["pendientes"]:
        if p["motivo"] == "agotado_sin_sustituto":
            sol[p["opciones"][0]] = 1
    hab = bool(HAB.search(" ".join(ent["mensajes"])))
    men = []
    M = lambda s, q, op: Mencion(texto=s, candidatos=[s], cantidad=q, unidad="unidad_venta", operacion=op)
    if hab:
        base = dict(datos.ultimo_pedido_entregado(ent["cliente_id"]))
        men += [M(s, None, "quitar") for s in base if s not in sol]
        men += [M(s, q, "agregar" if s not in base else "corregir") for s, q in sol.items()
                if s not in base or base[s] != q]
    else:
        men += [M(s, q, "agregar") for s, q in sol.items()]
    for p in e["pendientes"]:
        if p["motivo"] in ("producto_ambiguo", "producto_no_existe"):
            men.append(Mencion(texto=p["texto"], candidatos=p["opciones"], cantidad=1,
                               unidad="no_indicada", operacion="agregar"))
        if p["motivo"] == "cantidad_no_convertible":
            men.append(Mencion(texto=p["texto"], candidatos=p["opciones"], cantidad=0.5,
                               unidad="unidad_venta", operacion="agregar"))
    return Extraccion(es_pedido=True, usa_pedido_habitual=hab, menciones=men)


@pytest.fixture(scope="module")
def datos_reales():
    from app.datos import cargar
    return cargar(DATA)


@pytest.mark.parametrize("caso", _casos(), ids=lambda c: c["id"])
def test_reglas_reproducen_respuesta_esperada(caso, datos_reales):
    ent, e = caso["entrada"], caso["esperado"]
    r = armar_pedido(oraculo(caso, datos_reales), datos_reales.clientes[ent["cliente_id"]],
                     datetime.fromisoformat(ent["fecha_hora"]), datos_reales)
    assert r.estado == e["estado"]
    assert sorted((l.sku, l.cantidad, float(l.descuento_pct), l.subtotal) for l in r.lineas) == \
        sorted((l["sku"], l["cantidad"], float(l["descuento_pct"]), l["subtotal"]) for l in e["lineas"])
    assert r.total == pytest.approx(e["total"], abs=0.005)
    assert r.fecha_entrega == e["fecha_entrega"]
    assert sorted(r.motivos_revision) == sorted(e["motivos_revision"])
    assert sorted((s.sku_solicitado, s.sku_entregado, s.cantidad) for s in r.sustituciones) == \
        sorted((s["sku_solicitado"], s["sku_entregado"], s["cantidad"]) for s in e["sustituciones"])
