"""API FastAPI (contrato del Anexo)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import config
from app.esquemas import RespuestaPedido, SolicitudPedido
from app.extractor import ErrorExtraccion
from app.servicio import ClienteNoExiste, ServicioPedidos

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")


def _explicar(exc: RequestValidationError) -> str:
    partes = []
    for e in exc.errors():
        campo = ".".join(str(x) for x in e.get("loc", []) if x != "body") or "cuerpo"
        msg = e.get("msg", "valor inválido").replace("Value error, ", "")
        if e.get("type") == "missing":
            msg = "campo obligatorio"
        elif e.get("type") == "too_short" and campo == "mensajes":
            msg = "la lista de mensajes no puede estar vacía"
        elif e.get("type") == "json_invalid":
            msg = "el cuerpo no es un JSON válido"
        partes.append(f"{campo}: {msg}")
    return "; ".join(partes) or "solicitud inválida"


def crear_app(servicio: ServicioPedidos | None = None, iniciar_obs: bool = True) -> FastAPI:
    estado = {"servicio": servicio}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if estado["servicio"] is None:
            from app.datos import datos
            from app.extractor import ExtractorLLM
            from app.observabilidad import Observabilidad

            d = datos()
            estado["servicio"] = ServicioPedidos(d, ExtractorLLM(d), Observabilidad())
        if iniciar_obs:
            estado["servicio"].obs.iniciar()
        yield
        if iniciar_obs:
            estado["servicio"].obs.detener()

    app = FastAPI(title="NovaDistribuidora - pedidos por WhatsApp", version="1.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def _validacion(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": _explicar(exc)})

    @app.post("/v1/pedidos/interpretar", response_model=RespuestaPedido)
    def interpretar(sol: SolicitudPedido):
        try:
            resp, det = estado["servicio"].interpretar(sol)
        except ClienteNoExiste:
            return JSONResponse(status_code=404, content={"detail": f"el cliente '{sol.cliente_id}' no existe"})
        except ErrorExtraccion as e:
            log.error("no se pudo interpretar: %s", e)
            return JSONResponse(status_code=503, content={
                "detail": "el modelo de lenguaje no respondió; intente de nuevo en unos segundos"})
        log.info("pedido %s -> %s (%.2fs, %s)", sol.cliente_id, resp.estado,
                 det.latencia_total_s, det.info_llm.modelo)
        return resp

    @app.get("/health")
    def health():
        s = estado["servicio"]
        problemas = []
        if not config.OPENROUTER_API_KEY and not getattr(s.extractor, "es_falso", False):
            problemas.append("falta OPENROUTER_API_KEY")
        if not s.obs.disponible:
            problemas.append("MLflow no disponible")
        if problemas:
            return {"estado": "degradado", "motivo": "; ".join(problemas), "modelo": s.extractor.modelo}
        return {"estado": "ok", "modelo": s.extractor.modelo}

    return app


app = crear_app()
