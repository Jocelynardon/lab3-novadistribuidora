"""Interpretación de los mensajes con LangChain + OpenRouter, con salida estructurada."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from app import config, prompts
from app.datos import Datos
from app.esquemas import Extraccion

log = logging.getLogger(__name__)


class ErrorExtraccion(Exception):
    pass


@dataclass
class InfoLLM:
    modelo: str
    prompt_version: str
    latencia_s: float = 0.0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float | None = None
    intentos: int = 0
    errores: list[str] = field(default_factory=list)


class ExtractorLLM:
    def __init__(self, datos: Datos, modelo: str | None = None, prompt_version: str | None = None,
                 metodo: str | None = None):
        from langchain_openai import ChatOpenAI

        self.modelo = modelo or config.LLM_MODELO
        self.prompt_version = prompt_version or config.PROMPT_VERSION
        self.metodo = metodo or config.LLM_METODO_SALIDA
        self.sistema = prompts.sistema(datos, self.prompt_version)
        llm = ChatOpenAI(
            model=self.modelo,
            api_key=config.OPENROUTER_API_KEY or "sin-clave",
            base_url=config.OPENROUTER_BASE_URL,
            temperature=0,
            timeout=config.LLM_TIMEOUT,
            max_retries=config.LLM_REINTENTOS,
            extra_body={"usage": {"include": True}},          # OpenRouter devuelve el costo
            default_headers={"X-Title": "NovaDistribuidora pedidos"},
        )
        self.cadena = llm.with_structured_output(Extraccion, method=self.metodo, include_raw=True)

    def extraer(self, mensajes: list[str], fecha_hora: str) -> tuple[Extraccion, InfoLLM]:
        from langchain_core.messages import HumanMessage, SystemMessage

        info = InfoLLM(modelo=self.modelo, prompt_version=self.prompt_version)
        entrada = [SystemMessage(content=self.sistema),
                   HumanMessage(content=prompts.usuario(mensajes, fecha_hora))]
        t0 = time.perf_counter()
        for intento in range(2):                       # un reintento si la salida no es válida
            info.intentos = intento + 1
            try:
                r = self.cadena.invoke(entrada)
            except Exception as e:  # noqa: BLE001
                info.errores.append(f"{type(e).__name__}: {str(e)[:200]}")
                log.warning("fallo del modelo (%s): %s", self.modelo, e)
                continue
            _acumular_uso(info, r.get("raw"))
            if r.get("parsed") is not None:
                info.latencia_s = time.perf_counter() - t0
                return r["parsed"], info
            info.errores.append(f"salida no válida: {str(r.get('parsing_error'))[:200]}")
        info.latencia_s = time.perf_counter() - t0
        raise ErrorExtraccion("; ".join(info.errores) or "sin respuesta del modelo")


def _acumular_uso(info: InfoLLM, raw) -> None:
    if raw is None:
        return
    um = getattr(raw, "usage_metadata", None) or {}
    info.tokens_entrada += int(um.get("input_tokens", 0) or 0)
    info.tokens_salida += int(um.get("output_tokens", 0) or 0)
    tu = (getattr(raw, "response_metadata", None) or {}).get("token_usage") or {}
    costo = tu.get("cost") if isinstance(tu, dict) else None
    if costo is not None:
        info.costo_usd = (info.costo_usd or 0.0) + float(costo)
