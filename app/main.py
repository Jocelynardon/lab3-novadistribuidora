"""API FastAPI (contrato del Anexo)."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app import config
from app.esquemas import RespuestaPedido, SolicitudPedido
from app.extractor import ErrorExtraccion
from app.servicio import ClienteNoExiste, ServicioPedidos

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("api")


def _explicar(exc) -> str:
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

    def _leer_json(crudo: bytes):
        """Acepta UTF-8 y, como respaldo, texto en codificación de Windows (cp1252)."""
        for cod in ("utf-8", "cp1252", "latin-1"):
            try:
                return json.loads(crudo.decode(cod))
            except UnicodeDecodeError:
                continue
        raise ValueError("no se pudo decodificar el texto")

    @app.post("/v1/pedidos/interpretar", response_model=RespuestaPedido,
              openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
                  "schema": SolicitudPedido.model_json_schema()}}}})
    async def interpretar(request: Request):
        try:
            cuerpo = _leer_json(await request.body())
        except (ValueError, json.JSONDecodeError):
            return JSONResponse(status_code=422, content={"detail": "el cuerpo no es un JSON válido"})
        if not isinstance(cuerpo, dict):
            return JSONResponse(status_code=422, content={"detail": "el cuerpo debe ser un objeto JSON"})
        try:
            sol = SolicitudPedido.model_validate(cuerpo)
        except ValidationError as e:
            return JSONResponse(status_code=422, content={"detail": _explicar(e)})
        return await run_in_threadpool(_atender, sol)

    def _atender(sol: SolicitudPedido):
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
