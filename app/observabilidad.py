"""Trazas en MLflow, tolerantes a fallos: si MLflow no está, la API sigue respondiendo."""
from __future__ import annotations

import logging
import threading
import urllib.request
from contextlib import contextmanager

from app import config

log = logging.getLogger(__name__)


class Observabilidad:
    def __init__(self, uri: str | None = None, experimento: str | None = None, intervalo: int = 10):
        self.uri = uri or config.MLFLOW_TRACKING_URI
        self.experimento = experimento or config.MLFLOW_EXPERIMENTO_TRAZAS
        self.intervalo = intervalo
        self.disponible = False
        self._configurado = False
        self._parar = threading.Event()

    # --------------------------------------------------------------- estado
    def ping(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.uri}/health", timeout=2) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False

    def revisar(self):
        ok = self.ping()
        if ok and not self._configurado:
            self._configurar()
        if ok != self.disponible:
            log.info("MLflow %s", "disponible" if ok else "NO disponible")
            self._habilitar(ok)
        self.disponible = ok and self._configurado

    def _configurar(self):
        try:
            import mlflow

            mlflow.set_tracking_uri(self.uri)
            mlflow.set_experiment(self.experimento)
            mlflow.langchain.autolog()            # trazas de la llamada al modelo
            self._configurado = True
        except Exception as e:  # noqa: BLE001
            log.warning("no se pudo configurar MLflow: %s", e)

    def _habilitar(self, ok: bool):
        try:
            import mlflow

            if ok:
                mlflow.tracing.enable()
            else:
                mlflow.tracing.disable()          # evita esperar a un servidor caído
        except Exception:  # noqa: BLE001
            pass

    def iniciar(self):
        self.revisar()

        def ciclo():
            while not self._parar.wait(self.intervalo):
                try:
                    self.revisar()
                except Exception:  # noqa: BLE001
                    log.exception("error revisando MLflow")

        threading.Thread(target=ciclo, daemon=True, name="mlflow-health").start()

    def detener(self):
        self._parar.set()

    # ---------------------------------------------------------------- trazas
    @contextmanager
    def span(self, nombre: str, entradas: dict | None = None, tipo: str = "CHAIN"):
        """Span de MLflow si está disponible; si no, no hace nada."""
        if not self.disponible:
            yield None
            return
        try:
            import mlflow

            cm = mlflow.start_span(name=nombre, span_type=tipo)
            span = cm.__enter__()
        except Exception:  # noqa: BLE001
            yield None
            return
        try:
            if entradas is not None:
                span.set_inputs(entradas)
            yield span
        except BaseException as e:
            cm.__exit__(type(e), e, e.__traceback__)
            raise
        else:
            cm.__exit__(None, None, None)
