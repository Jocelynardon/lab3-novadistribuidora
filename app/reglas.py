"""Motor de reglas del negocio (politicas.md). Código determinista y probado: el LLM no calcula nada.

Recibe la interpretación del mensaje (Extraccion) y produce el pedido: líneas, sustituciones,
pendientes, precios con descuento, total, crédito, fecha de entrega y estado.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app import config
from app.datos import Cliente, Datos
from app.esquemas import Extraccion, Linea, Pendiente, Sustitucion

DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]


def _sin_tildes(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


# ------------------------------------------------------------------ cálculos
def redondear(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def descuento_pct(categoria: str, cantidad: int, escala: dict[str, list[tuple[int, float]]]) -> float:
    """Mayor porcentaje de la categoría cuyo mínimo se alcanza (0 si ninguno)."""
    pct = 0.0
    for minimo, p in escala.get(categoria, []):
        if cantidad >= minimo:
            pct = max(pct, p)
    return pct


def subtotal(cantidad: int, precio: float, pct: float) -> Decimal:
    bruto = Decimal(cantidad) * Decimal(str(precio)) * (Decimal(100) - Decimal(str(pct))) / Decimal(100)
    return redondear(bruto)


def fecha_entrega(fecha_hora: datetime, dias_visita: list[str], hora_corte: int | None = None) -> date:
    """Primera visita de la ruta posterior a la fecha de recepción; desde la hora de corte
    el pedido se considera recibido al día siguiente."""
    hora_corte = config.HORA_CORTE if hora_corte is None else hora_corte
    recibido = fecha_hora.date() + timedelta(days=1 if fecha_hora.hour >= hora_corte else 0)
    visitas = {DIAS.index(_sin_tildes(d)) for d in dias_visita if _sin_tildes(d) in DIAS}
    if not visitas:
        raise ValueError("el cliente no tiene días de visita válidos")
    d = recibido + timedelta(days=1)
    while d.weekday() not in visitas:
        d += timedelta(days=1)
    return d


def cantidad_en_unidades_de_venta(cantidad: float | None, unidad: str, upe: int) -> int | None:
    """Convierte a unidades de venta. None si la conversión no es exacta (no se redondea)."""
    if cantidad is None:
        return 1                                   # sin cantidad -> 1 unidad de venta
    if unidad == "docena":
        cantidad = cantidad * 12
        unidad = "unidad_suelta"
    if unidad == "unidad_suelta":
        if cantidad <= 0 or abs(cantidad - round(cantidad)) > 1e-9 or round(cantidad) % upe != 0:
            return None
        return int(round(cantidad)) // upe
    # unidad de venta o no indicada
    if cantidad <= 0 or abs(cantidad - round(cantidad)) > 1e-9:
        return None
    return int(round(cantidad))


# ------------------------------------------------------------------ resultado
@dataclass
class Resultado:
    estado: str
    lineas: list[Linea] = field(default_factory=list)
    total: float = 0.0
    fecha_entrega: str | None = None
    sustituciones: list[Sustitucion] = field(default_factory=list)
    pendientes: list[Pendiente] = field(default_factory=list)
    motivos_revision: list[str] = field(default_factory=list)
    credito_disponible: float = 0.0


def _num(x: float) -> float | int:
    return int(x) if float(x).is_integer() else float(x)


def armar_pedido(ext: Extraccion, cliente: Cliente, fecha_hora: datetime, datos: Datos) -> Resultado:
    prods = datos.productos
    if not ext.es_pedido:
        return Resultado(estado="fuera_de_alcance")

    pedidos: dict[str, int] = {}             # sku solicitado -> cantidad (orden de aparición)
    pendientes: list[Pendiente] = []

    def agregar_pendiente(motivo: str, texto: str, opciones: list[str]):
        if not any(p.motivo == motivo and p.texto == texto and p.opciones == opciones for p in pendientes):
            pendientes.append(Pendiente(motivo=motivo, texto=texto, opciones=opciones))

    # 1) "Lo de siempre": último pedido entregado
    if ext.usa_pedido_habitual:
        previo = datos.ultimo_pedido_entregado(cliente.cliente_id)
        if previo:
            for sku, cant in previo:
                pedidos[sku] = pedidos.get(sku, 0) + cant
        else:
            agregar_pendiente("producto_ambiguo", "lo de siempre (sin pedidos entregados previos)", [])

    # 2) Menciones, en orden: agregar suma, corregir reemplaza, quitar elimina
    for m in ext.menciones:
        cands = list(dict.fromkeys(c.strip().upper() for c in m.candidatos if c and c.strip()))
        cands = [c for c in cands if c in prods]          # nunca se inventa un sku
        texto = (m.texto or "").strip() or "(sin texto)"

        if m.operacion == "quitar":
            for c in cands:
                pedidos.pop(c, None)
            continue
        if not cands:
            agregar_pendiente("producto_no_existe", texto, [])
            continue
        if len(cands) > 1 and m.operacion == "corregir":
            ya = [c for c in cands if c in pedidos]
            if len(ya) == 1:                               # corrige algo ya pedido: no es ambiguo
                cands = ya
        if len(cands) > 1:
            agregar_pendiente("producto_ambiguo", texto, sorted(cands))
            continue

        sku = cands[0]
        if m.cantidad is not None and m.cantidad <= 0:
            if m.operacion == "corregir":
                pedidos.pop(sku, None)
            continue
        cant = cantidad_en_unidades_de_venta(m.cantidad, m.unidad, prods[sku].unidades_por_empaque)
        if cant is None:
            if m.operacion == "corregir":
                pedidos.pop(sku, None)
            agregar_pendiente("cantidad_no_convertible", texto, [sku])
            continue
        if m.operacion == "corregir":
            pedidos[sku] = cant
        else:
            pedidos[sku] = pedidos.get(sku, 0) + cant

    # 3) Disponibilidad y sustitutos
    entregar: dict[str, int] = {}
    sustituciones: list[Sustitucion] = []
    for sku, cant in pedidos.items():
        p = prods[sku]
        if p.disponible:
            entregar[sku] = entregar.get(sku, 0) + cant
            continue
        sus = prods.get(p.sustituto_sku) if p.sustituto_sku else None
        if sus is not None and sus.disponible:
            entregar[sus.sku] = entregar.get(sus.sku, 0) + cant
            sustituciones.append(Sustitucion(sku_solicitado=sku, sku_entregado=sus.sku, cantidad=cant))
        else:
            agregar_pendiente("agotado_sin_sustituto", p.nombre, [sku])

    # 4) Precios, descuentos y total
    lineas: list[Linea] = []
    total = Decimal(0)
    for sku, cant in entregar.items():
        p = prods[sku]
        pct = descuento_pct(p.categoria, cant, datos.escala)
        st = subtotal(cant, p.precio, pct)
        total += st
        lineas.append(Linea(sku=sku, cantidad=cant, precio_unitario=_num(p.precio),
                            descuento_pct=_num(pct), subtotal=float(st)))
    total_f = float(redondear(total))

    if not lineas and not pendientes:
        return Resultado(estado="fuera_de_alcance")

    # 5) Crédito
    motivos = list(dict.fromkeys(p.motivo for p in pendientes))
    disponible = cliente.limite_credito - cliente.saldo_pendiente
    if Decimal(str(cliente.saldo_pendiente)) + total > Decimal(str(cliente.limite_credito)):
        motivos.append("credito_excedido")

    estado = "requiere_revision" if motivos else "confirmado"
    return Resultado(
        estado=estado, lineas=lineas, total=total_f,
        fecha_entrega=fecha_entrega(fecha_hora, cliente.dias_visita).isoformat(),
        sustituciones=sustituciones, pendientes=pendientes, motivos_revision=motivos,
        credito_disponible=disponible,
    )
