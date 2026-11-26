"""Modelos Pydantic: contrato HTTP (Anexo) y salida estructurada del LLM."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Motivo = Literal["producto_ambiguo", "producto_no_existe", "agotado_sin_sustituto",
                 "cantidad_no_convertible", "credito_excedido"]
Estado = Literal["confirmado", "requiere_revision", "fuera_de_alcance"]


# ------------------------------------------------------------------ solicitud
class SolicitudPedido(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cliente_id: str = Field(min_length=1, max_length=20)
    fecha_hora: str
    mensajes: list[str] = Field(min_length=1, max_length=30)

    @field_validator("cliente_id")
    @classmethod
    def _cliente(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("cliente_id no puede estar vacío")
        return v

    @field_validator("fecha_hora")
    @classmethod
    def _fecha(cls, v: str) -> str:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", v or ""):
            raise ValueError("fecha_hora debe tener el formato AAAA-MM-DDTHH:MM")
        try:
            datetime.fromisoformat(v)
        except ValueError:
            raise ValueError(f"fecha_hora no es una fecha válida: {v}")
        return v[:16]

    @field_validator("mensajes")
    @classmethod
    def _mensajes(cls, v: list[str]) -> list[str]:
        if any(not isinstance(m, str) for m in v):
            raise ValueError("cada mensaje debe ser texto")
        if all(not m.strip() for m in v):
            raise ValueError("los mensajes están vacíos")
        if sum(len(m) for m in v) > 8000:
            raise ValueError("los mensajes son demasiado largos (máx. 8000 caracteres)")
        return v

    @property
    def fecha_hora_dt(self) -> datetime:
        return datetime.fromisoformat(self.fecha_hora)


# ------------------------------------------------------------------ respuesta
class Linea(BaseModel):
    sku: str
    cantidad: int
    precio_unitario: float
    descuento_pct: float
    subtotal: float


class Sustitucion(BaseModel):
    sku_solicitado: str
    sku_entregado: str
    cantidad: int


class Pendiente(BaseModel):
    motivo: Motivo
    texto: str
    opciones: list[str] = Field(default_factory=list)


class RespuestaPedido(BaseModel):
    cliente_id: str
    estado: Estado
    lineas: list[Linea]
    total: float
    fecha_entrega: Optional[str]
    sustituciones: list[Sustitucion]
    pendientes: list[Pendiente]
    motivos_revision: list[Motivo]
    mensaje_cliente: str


# ------------------------------------------------- salida estructurada del LLM
class Mencion(BaseModel):
    """Un producto mencionado en los mensajes, tal como lo entendió el modelo."""

    texto: str = Field(description="El producto tal como lo escribió el cliente, sin la cantidad. "
                                   "Ej.: 'kola 600', 'papel higiénico', 'cerveza'.")
    candidatos: list[str] = Field(description="SKUs del catálogo que pueden corresponder a 'texto'. "
                                              "Uno solo si no hay duda; varios si es ambiguo; [] si la "
                                              "distribuidora no vende ese producto.")
    cantidad: Optional[float] = Field(description="Número que pidió el cliente; null si no dijo cantidad.")
    unidad: Literal["unidad_venta", "unidad_suelta", "docena", "no_indicada"] = Field(
        description="unidad_venta: fardo/caja/display/quintal (o diminutivos); unidad_suelta: botellas, "
                    "latas, bolsas, sobres, unidades, paquetes sueltos; docena: docenas; no_indicada: "
                    "el cliente no dijo la unidad.")
    operacion: Literal["agregar", "corregir", "quitar"] = Field(
        description="agregar: pide el producto; corregir: cambia explícitamente la cantidad que ya había "
                    "pedido ('mejor que sean 5'); quitar: pide que no se incluya ('sin las papalinas').")


class Extraccion(BaseModel):
    """Interpretación de los mensajes de un cliente (sin precios ni cálculos)."""

    es_pedido: bool = Field(description="false si los mensajes no piden productos (consultas, "
                                        "agradecimientos, reclamos, saludos).")
    usa_pedido_habitual: bool = Field(description="true si pide 'lo de siempre', 'lo mismo de la otra vez', "
                                                  "'mi pedido de cada semana' o similar.")
    menciones: list[Mencion] = Field(default_factory=list,
                                     description="Productos mencionados, en el orden en que aparecen.")
