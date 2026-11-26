"""Mensaje de confirmación al cliente, generado con plantilla a partir del pedido calculado.

Se arma con código (no con el LLM) para que sea siempre coherente con las líneas, el total y la
fecha calculados, y para que nunca prometa productos agotados ni pendientes.
"""
from __future__ import annotations

from datetime import date, datetime

from app.datos import Datos
from app.reglas import Resultado

PLURAL = {"fardo": "fardos", "caja": "cajas", "display": "displays", "quintal": "quintales"}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def saludo(fecha_hora: datetime) -> str:
    h = fecha_hora.hour
    return "¡Buenos días!" if h < 12 else "¡Buenas tardes!" if h < 19 else "¡Buenas noches!"


def _unidad(n: int, unidad: str) -> str:
    return f"{n} {unidad if n == 1 else PLURAL.get(unidad, unidad + 's')}"


def _lista(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def fecha_larga(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"el {DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def redactar(res: Resultado, fecha_hora: datetime, datos: Datos) -> str:
    hola = saludo(fecha_hora)
    if res.estado == "fuera_de_alcance":
        return (f"{hola} Gracias por escribirnos. Este canal es para tomar pedidos; "
                "un asesor le atenderá su consulta en breve.")
    p = datos.productos
    partes = [hola]
    if res.lineas:
        items = [f"{_unidad(l.cantidad, p[l.sku].unidad_venta)} de {p[l.sku].nombre}" for l in res.lineas]
        partes.append(f"Recibimos su pedido: {_lista(items)}.")
    else:
        partes.append("Recibimos su mensaje.")
    for s in res.sustituciones:
        partes.append(f"{p[s.sku_solicitado].nombre} está agotado; en su lugar le enviamos "
                      f"{p[s.sku_entregado].nombre}.")
    if res.pendientes:
        textos = list(dict.fromkeys(f"«{x.texto}»" for x in res.pendientes))
        partes.append(f"Sobre {_lista(textos)}, un asesor le confirmará en breve.")
    if "credito_excedido" in res.motivos_revision:
        partes.append("Un asesor revisará su crédito antes de despachar el pedido.")
    if res.lineas:
        partes.append(f"Total: Q{res.total:,.2f}.")
        if res.estado == "confirmado":
            partes.append(f"Se entrega {fecha_larga(res.fecha_entrega)}.")
        else:
            partes.append(f"Entrega prevista {fecha_larga(res.fecha_entrega)}, sujeta a la confirmación del asesor.")
    partes.append("¡Gracias!")
    return " ".join(partes)
