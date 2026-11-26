"""Carga de los datos publicados (parquet; acepta CSV como alternativa)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd

from app import config


def _leer(nombre: str, data_dir: str) -> pd.DataFrame:
    for base in (os.path.join(data_dir, "datos"), data_dir):
        p = os.path.join(base, f"{nombre}.parquet")
        if os.path.exists(p):
            try:
                return pd.read_parquet(p)
            except ImportError:      # sin pyarrow: se intenta con CSV
                pass
        c = os.path.join(base, f"{nombre}.csv")
        if os.path.exists(c):
            return pd.read_csv(c)
    raise FileNotFoundError(f"No se encontró {nombre}.parquet en {data_dir}/datos")


def _bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "si", "sí")
    return bool(v)


@dataclass
class Producto:
    sku: str
    nombre: str
    marca: str
    categoria: str
    presentacion: str
    unidad_venta: str
    unidades_por_empaque: int
    precio: float
    disponible: bool
    sustituto_sku: str | None


@dataclass
class Cliente:
    cliente_id: str
    nombre_tienda: str
    propietario: str
    dias_visita: list[str]
    limite_credito: float
    saldo_pendiente: float


@dataclass
class Datos:
    productos: dict[str, Producto]
    sinonimos: dict[str, list[str]]                  # sku -> alias
    escala: dict[str, list[tuple[int, float]]]       # categoria -> [(minimo, pct)] ordenado
    clientes: dict[str, Cliente]
    historial: pd.DataFrame
    _ultimo: dict[str, list[tuple[str, int]]] = field(default_factory=dict)

    def ultimo_pedido_entregado(self, cliente_id: str) -> list[tuple[str, int]]:
        """Líneas (sku, cantidad) del último pedido con estado 'entregado' del cliente."""
        if cliente_id in self._ultimo:
            return self._ultimo[cliente_id]
        h = self.historial
        h = h[(h["cliente_id"] == cliente_id) & (h["estado"] == "entregado")]
        if h.empty:
            lineas: list[tuple[str, int]] = []
        else:
            ultimo = h.sort_values(["fecha_entrega", "pedido_id"]).iloc[-1]["pedido_id"]
            filas = h[h["pedido_id"] == ultimo]
            lineas = [(str(r.sku), int(r.cantidad)) for r in filas.itertuples()]
        self._ultimo[cliente_id] = lineas
        return lineas


def cargar(data_dir: str | None = None) -> Datos:
    d = data_dir or config.DATA_DIR
    p = _leer("productos", d)
    productos = {}
    for r in p.to_dict("records"):
        sus = r.get("sustituto_sku")
        sus = None if sus is None or (isinstance(sus, float) and pd.isna(sus)) or str(sus).strip() == "" else str(sus)
        productos[str(r["sku"])] = Producto(
            sku=str(r["sku"]), nombre=str(r["nombre"]), marca=str(r["marca"]),
            categoria=str(r["categoria"]), presentacion=str(r["presentacion"]),
            unidad_venta=str(r["unidad_venta"]), unidades_por_empaque=int(r["unidades_por_empaque"]),
            precio=float(r["precio"]), disponible=_bool(r["disponible"]), sustituto_sku=sus)

    s = _leer("sinonimos", d)
    sinonimos: dict[str, list[str]] = {}
    for r in s.itertuples():
        sinonimos.setdefault(str(r.sku), []).append(str(r.alias))

    e = _leer("precios_escala", d)
    escala: dict[str, list[tuple[int, float]]] = {}
    for r in e.itertuples():
        escala.setdefault(str(r.categoria), []).append((int(r.cantidad_minima), float(r.descuento_pct)))
    for k in escala:
        escala[k].sort()

    c = _leer("clientes", d)
    clientes = {}
    for r in c.to_dict("records"):
        dias = r["dias_visita"]
        dias = list(dias) if not isinstance(dias, str) else [x.strip() for x in dias.split(",")]
        clientes[str(r["cliente_id"])] = Cliente(
            cliente_id=str(r["cliente_id"]), nombre_tienda=str(r["nombre_tienda"]),
            propietario=str(r["propietario"]), dias_visita=[x.strip().lower() for x in dias],
            limite_credito=float(r["limite_credito"]), saldo_pendiente=float(r["saldo_pendiente"]))

    h = _leer("historial_pedidos", d)
    h["fecha_entrega"] = h["fecha_entrega"].astype(str)
    return Datos(productos=productos, sinonimos=sinonimos, escala=escala, clientes=clientes, historial=h)


@lru_cache(maxsize=1)
def datos() -> Datos:
    return cargar()
