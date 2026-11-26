"""Configuración desde variables de entorno (ver .env.example)."""
import os

DATA_DIR = os.getenv("DATA_DIR", "/data")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
LLM_MODELO = os.getenv("LLM_MODELO", "google/gemini-2.5-flash")
# Método de salida estructurada de LangChain: function_calling | json_schema | json_mode
LLM_METODO_SALIDA = os.getenv("LLM_METODO_SALIDA", "function_calling")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "40"))
LLM_REINTENTOS = int(os.getenv("LLM_REINTENTOS", "2"))
PROMPT_VERSION = os.getenv("PROMPT_VERSION", "v2")

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
MLFLOW_EXPERIMENTO_TRAZAS = os.getenv("MLFLOW_EXPERIMENTO_TRAZAS", "novadistribuidora-servicio")

HORA_CORTE = int(os.getenv("HORA_CORTE", "14"))
