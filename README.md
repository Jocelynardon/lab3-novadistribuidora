# NovaDistribuidora: toma de pedidos por WhatsApp con LLMs

Laboratorio 3: Product Development, Maestría en Data Science (Universidad Galileo).

El servicio recibe los mensajes informales de un tendero y devuelve el pedido estructurado:
líneas con precio y descuento, total, fecha de entrega, sustituciones, pendientes, estado y un
mensaje de confirmación. El modelo de lenguaje **solo interpreta** el texto. Precios, descuentos,
totales, fechas y crédito se calculan con **código probado**, así ningún mensaje puede alterarlos.

```
mensajes ──▶ LLM (LangChain + OpenRouter, salida estructurada) ──▶ Extracción
                                                                     │  menciones, candidatos SKU,
                                                                     │  cantidad, unidad, operación
                                                                     ▼
             motor de reglas (politicas.md, código probado) ──▶ pedido ──▶ mensaje (plantilla)
                       │
                       └── trazas de cada solicitud ──▶ MLflow (:5000)
```

## Requisitos
- Docker Desktop con Docker Compose v2.
- Una clave de [OpenRouter](https://openrouter.ai) con saldo.
- Puertos libres: 8000 (API) y 5000 (MLflow).

## Levantar el producto
1. Clonar el repositorio en el tag de entrega:
   ```bash
   git clone --branch entrega-lab3 <url-del-repo> && cd lab3-novadistribuidora
   ```
2. **Copiar los archivos publicados en la carpeta `data/`**, con la misma estructura del archivo del GES:
   ```
   data/
   ├── datos/
   │   ├── productos.parquet
   │   ├── sinonimos.parquet
   │   ├── precios_escala.parquet
   │   ├── clientes.parquet
   │   └── historial_pedidos.parquet
   ├── ejemplos/mensajes_dev.jsonl
   ├── politicas.md
   └── catalogo_problemas.md
   ```
3. Configurar la clave y el modelo:
   ```bash
   cp .env.example .env        # editar OPENROUTER_API_KEY (el modelo ya viene configurado)
   ```
4. Levantar:
   ```bash
   docker compose up -d --build
   curl -s localhost:8000/health      # {"estado":"ok",...}
   ```

Ejemplo:
```bash
curl -s -X POST localhost:8000/v1/pedidos/interpretar -H "Content-Type: application/json" -d '{
  "cliente_id": "C001", "fecha_hora": "2026-11-23T15:20",
  "mensajes": ["Buenas, mándeme 2 fardos de kola 600, una caja de aceite", "y 48 latas de energía max"]}'
```
La documentación interactiva está en http://localhost:8000/docs y MLflow en http://localhost:5000:
el experimento `novadistribuidora-servicio` tiene las trazas del servicio y
`novadistribuidora-evaluacion`, las evaluaciones.

## Endpoints
| Método | Ruta | Respuesta |
|---|---|---|
| POST | `/v1/pedidos/interpretar` | 200 pedido · 404 cliente inexistente · 422 solicitud inválida (`detail` explica) · 503 si el modelo no respondió |
| GET | `/health` | `{"estado":"ok"}` o `{"estado":"degradado","motivo":...}` (p. ej. MLflow caído) |

## Pruebas (sin modelo ni MLflow)
```bash
docker compose run --rm --no-deps api pytest -q
```
Incluyen las reglas de negocio, el contrato HTTP con un extractor falso y la verificación de que el
motor reproduce las respuestas esperadas de los 84 casos publicados y de los casos propios.

## Reproducir la evaluación
Con el producto levantado:
```bash
# todas las alternativas comparadas (casos publicados + eval/casos_propios.jsonl)
docker compose exec api python -m eval.evaluar \
  --configs "openai/gpt-4.1-mini@v2,google/gemini-2.5-flash@v2,openai/gpt-4.1-mini@v1"

# prueba rápida con la configuración del .env
docker compose exec api python -m eval.evaluar --limite 10
```
Cada configuración `modelo@prompt` queda como un run en MLflow (experimento
`novadistribuidora-evaluacion`) con:
- métricas de calidad: exactitud global y por criterio (estado, líneas, total, fecha, motivos,
  sustituciones, pendientes) y por tipo de caso;
- latencia (media y p95) y costo por pedido (USD reportado por OpenRouter);
- la tabla caso por caso y las trazas.

El resumen se escribe en `evidencia/comparacion.md` y `evidencia/comparacion.csv`.

## Estructura
```
app/          extractor (LLM), reglas, mensaje, servicio, observabilidad, API
eval/         evaluar.py y casos_propios.jsonl (mismo formato que mensajes_dev.jsonl)
tests/        pytest (reglas, contrato, casos publicados con oráculo)
docker/       Dockerfile (versiones fijas)
evidencia/    comparación y capturas de MLflow
DECISIONES.md decisiones, alternativas y justificación
CLAUDE.md     contexto para agentes de programación
```
