"""Pruebas del motor de reglas (politicas.md), sin modelo de lenguaje."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.esquemas import Extraccion, Mencion
from app.reglas import (armar_pedido, cantidad_en_unidades_de_venta, descuento_pct, fecha_entrega,
                        subtotal)


def M(texto, cands, cant=None, unidad="no_indicada", op="agregar"):
    return Mencion(texto=texto, candidatos=cands, cantidad=cant, unidad=unidad, operacion=op)


def pedido(datos, menciones, habitual=False, cliente="C001", fh="2026-11-23T09:00"):
    ext = Extraccion(es_pedido=True, usa_pedido_habitual=habitual, menciones=menciones)
    return armar_pedido(ext, datos.clientes[cliente], datetime.fromisoformat(fh), datos)


# ---- cálculos básicos
@pytest.mark.parametrize("cant,unidad,upe,esperado", [
    (3, "unidad_venta", 24, 3), (3, "no_indicada", 24, 3), (None, "no_indicada", 24, 1),
    (48, "unidad_suelta", 24, 2), (36, "unidad_suelta", 24, None), (1, "docena", 12, 1),
    (1, "docena", 24, None), (2.5, "unidad_venta", 24, None), (0, "unidad_venta", 24, None),
])
def test_conversion_de_unidades(cant, unidad, upe, esperado):
    assert cantidad_en_unidades_de_venta(cant, unidad, upe) == esperado


def test_descuento_mayor_porcentaje_alcanzado():
    escala = {"bebidas": [(10, 3.0), (20, 5.0)]}
    assert descuento_pct("bebidas", 9, escala) == 0
    assert descuento_pct("bebidas", 10, escala) == 3
    assert descuento_pct("bebidas", 25, escala) == 5
    assert descuento_pct("snacks", 50, escala) == 0


def test_subtotal_redondeo_mitad_hacia_arriba():
    assert subtotal(10, 156.0, 4) == Decimal("1497.60")
    assert subtotal(1, 0.125, 0) == Decimal("0.13")


@pytest.mark.parametrize("fh,esperada", [
    ("2026-11-23T09:12", date(2026, 11, 26)),   # lunes antes del corte -> jueves (no el mismo día)
    ("2026-11-25T13:59", date(2026, 11, 26)),   # miércoles antes de las 14:00 -> jueves
    ("2026-11-25T14:00", date(2026, 11, 30)),   # desde las 14:00 cuenta como jueves -> lunes
    ("2026-11-28T14:02", date(2026, 11, 30)),   # sábado tarde -> domingo -> lunes
])
def test_fecha_entrega(fh, esperada):
    assert fecha_entrega(datetime.fromisoformat(fh), ["lunes", "jueves"], 14) == esperada


# ---- políticas completas
def test_pedido_confirmado(datos):
    r = pedido(datos, [M("kola 600", ["B01"], 2, "unidad_venta"), M("energía max", ["B11"], 48, "unidad_suelta")])
    assert r.estado == "confirmado"
    assert [(l.sku, l.cantidad) for l in r.lineas] == [("B01", 2), ("B11", 4)]
    assert r.total == 840.0 and r.fecha_entrega == "2026-11-26" and r.motivos_revision == []


def test_ambiguo_no_se_elige(datos):
    r = pedido(datos, [M("kola 600", ["B01"], 2), M("aceite", ["A07", "A06"], 1, "unidad_venta")])
    assert r.estado == "requiere_revision" and [l.sku for l in r.lineas] == ["B01"]
    assert r.pendientes[0].motivo == "producto_ambiguo" and r.pendientes[0].opciones == ["A06", "A07"]


def test_no_existe_y_sku_inventado(datos):
    r = pedido(datos, [M("cerveza", [], 5), M("algo", ["ZZ99"], 1)])
    assert r.estado == "requiere_revision" and r.lineas == []
    assert [p.motivo for p in r.pendientes] == ["producto_no_existe", "producto_no_existe"]


def test_cantidad_no_convertible(datos):
    r = pedido(datos, [M("kola 600", ["B01"], 36, "unidad_suelta")])
    assert r.lineas == [] and r.pendientes[0].motivo == "cantidad_no_convertible"


def test_sumas_correcciones_y_quitas(datos):
    r = pedido(datos, [M("kola", ["B01"], 2), M("kola", ["B01"], 1), M("nutri", ["A14"], 3),
                       M("nutri", ["A14"], 5, op="corregir"), M("energía", ["B11"], 1),
                       M("energía", ["B11"], op="quitar")])
    assert {(l.sku, l.cantidad) for l in r.lineas} == {("B01", 3), ("A14", 5)}


def test_agotado_con_y_sin_sustituto(datos):
    r = pedido(datos, [M("aceite palma", ["A07"], 2), M("café inst", ["A13"], 1)])
    assert [(s.sku_solicitado, s.sku_entregado, s.cantidad) for s in r.sustituciones] == [("A07", "A06", 2)]
    assert [l.sku for l in r.lineas] == ["A06"]
    assert r.pendientes[0].motivo == "agotado_sin_sustituto" and r.pendientes[0].opciones == ["A13"]


def test_lo_de_siempre_ignora_cancelados_y_combina(datos):
    r = pedido(datos, [M("energía", ["B11"], op="quitar"), M("kola", ["B01"], 1)], habitual=True)
    # último entregado = PED-2 (A07 x1 -> sustituto A06, B11 x3); PED-3 cancelado no cuenta
    assert {(l.sku, l.cantidad) for l in r.lineas} == {("A06", 1), ("B01", 1)}
    assert r.sustituciones[0].sku_solicitado == "A07"


def test_credito_excedido(datos):
    r = pedido(datos, [M("kola", ["B01"], 1)], cliente="C900")    # 900 + 120 > 1000
    assert r.estado == "requiere_revision" and r.motivos_revision == ["credito_excedido"]
    assert r.total == 120.0 and len(r.lineas) == 1


def test_fuera_de_alcance(datos):
    ext = Extraccion(es_pedido=False, usa_pedido_habitual=False, menciones=[])
    r = armar_pedido(ext, datos.clientes["C001"], datetime(2026, 11, 23, 9), datos)
    assert r.estado == "fuera_de_alcance" and r.lineas == [] and r.total == 0 and r.fecha_entrega is None
