# Contexto del proyecto (para agentes de programación)

Asistente que convierte mensajes de WhatsApp de tenderos en pedidos para **NovaDistribuidora**
(Laboratorio 3, Product Development). Stack: LangChain + OpenRouter (salida estructurada),
FastAPI (puerto 8000), MLflow 3 (trazas y evaluación), Docker Compose.

## Arquitectura (no romper esta separación)
1. `app/extractor.py`: el LLM **solo interpreta** el texto y devuelve `Extraccion` (esquema en
   `app/esquemas.py`): menciones con candidatos SKU, cantidad, unidad y operación
   (agregar/corregir/quitar), más `es_pedido` y `usa_pedido_habitual`. Nunca precios ni cálculos.
2. `app/reglas.py`: motor determinista de `politicas.md`: conversión de unidades, "lo de siempre",
   agotados/sustitutos, descuentos por escala, redondeo mitad-arriba, crédito, fecha de entrega, estado.
3. `app/mensaje.py`: confirmación al cliente por plantilla, a partir del pedido calculado.
4. `app/servicio.py`: orquesta y crea spans; `app/observabilidad.py`: MLflow tolerante a caídas.
5. `app/main.py`: contrato del Anexo (422 con `detail` en texto, 404 cliente inexistente).

## Reglas
- Cambios a políticas → `app/reglas.py` + prueba en `tests/test_reglas.py`. El motor debe seguir
  reproduciendo los 84 casos publicados (`tests/test_casos_dev.py`).
- Cambios a instrucciones del modelo → `app/prompts.py` (nueva versión) y re-evaluar con `eval/evaluar.py`.
- Las pruebas no deben llamar al modelo ni requerir MLflow: `docker compose run --rm api pytest -q`.
- Datos (`data/`) y credenciales (`.env`) nunca van al repositorio.
