"""Orquestación de una solicitud: LLM (interpretación) -> reglas (cálculo) -> mensaje."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from app import mensaje
from app.datos import Datos
from app.esquemas import Extraccion, RespuestaPedido, SolicitudPedido
from app.extractor import InfoLLM
from app.observabilidad import Observabilidad
from app.reglas import armar_pedido


class ClienteNoExiste(Exception):
    pass


@dataclass
class Detalle:
    extraccion: Extraccion
    info_llm: InfoLLM
    latencia_total_s: float


class ServicioPedidos:
    def __init__(self, datos: Datos, extractor, obs: Observabilidad | None = None):
        self.datos = datos
        self.extractor = extractor
        self.obs = obs or Observabilidad()

    def interpretar(self, sol: SolicitudPedido) -> tuple[RespuestaPedido, Detalle]:
        cliente = self.datos.clientes.get(sol.cliente_id)
        if cliente is None:
            raise ClienteNoExiste(sol.cliente_id)
        t0 = time.perf_counter()
        with self.obs.span("interpretar_pedido", sol.model_dump()) as raiz:
            with self.obs.span("interpretacion_llm", {"mensajes": sol.mensajes}, "LLM") as s1:
                ext, info = self.extractor.extraer(sol.mensajes, sol.fecha_hora)
                if s1 is not None:
                    s1.set_outputs(ext.model_dump())
                    s1.set_attributes({k: v for k, v in asdict(info).items() if k != "errores" and v is not None})
            with self.obs.span("reglas_de_negocio", {"cliente": sol.cliente_id}, "TOOL") as s2:
                res = armar_pedido(ext, cliente, sol.fecha_hora_dt, self.datos)
                if s2 is not None:
                    s2.set_outputs({"estado": res.estado, "total": res.total,
                                    "motivos": res.motivos_revision})
            resp = RespuestaPedido(
                cliente_id=sol.cliente_id, estado=res.estado, lineas=res.lineas, total=res.total,
                fecha_entrega=res.fecha_entrega, sustituciones=res.sustituciones,
                pendientes=res.pendientes, motivos_revision=res.motivos_revision,
                mensaje_cliente=mensaje.redactar(res, sol.fecha_hora_dt, self.datos),
            )
            total = time.perf_counter() - t0
            if raiz is not None:
                raiz.set_outputs(resp.model_dump())
                attrs = {"cliente_id": sol.cliente_id, "estado": resp.estado, "modelo": info.modelo,
                         "prompt": info.prompt_version, "latencia_s": round(total, 3),
                         "costo_usd": info.costo_usd, "tokens_entrada": info.tokens_entrada,
                         "tokens_salida": info.tokens_salida}
                raiz.set_attributes({k: v for k, v in attrs.items() if v is not None})
        return resp, Detalle(extraccion=ext, info_llm=info, latencia_total_s=total)
