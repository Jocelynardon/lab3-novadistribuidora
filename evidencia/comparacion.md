# Comparación de configuraciones

| Configuración | Exacto | Estado | Líneas | Total | Fecha | Motivos | Latencia media (s) | p95 (s) | Costo/pedido (USD) | Errores |
|---|---|---|---|---|---|---|---|---|---|---|
| `openai/gpt-4.1-mini@v2` | 94.3% | 97.2% | 94.3% | 94.3% | 100.0% | 95.3% | 1.50 | 2.12 | 0.00059 | 0 |
| `google/gemini-2.5-flash@v2` | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 1.18 | 1.70 | 0.00066 | 0 |
| `openai/gpt-4.1-mini@v1` | 82.1% | 86.8% | 84.9% | 84.9% | 96.2% | 84.9% | 1.48 | 2.02 | 0.00039 | 4 |

## Casos fallidos por configuración

### `openai/gpt-4.1-mini@v2` (6 de 106)

- D015 (sin_cantidad): estado, lineas, total, motivos, pendientes
- D039 (no_existe): lineas, total, motivos, pendientes
- D040 (habitual): lineas, total, motivos, pendientes
- D054 (correccion): estado, lineas, total, motivos, pendientes
- D063 (simple): estado, lineas, total, motivos, pendientes
- P014 (varios_mensajes): lineas, total, sustituciones

### `google/gemini-2.5-flash@v2` (0 de 106)


### `openai/gpt-4.1-mini@v1` (19 de 106)

- D001 (unidades): estado, lineas, total, motivos, pendientes
- D008 (ambiguo): estado, motivos, pendientes
- D009 (simple): estado, lineas, total, motivos, pendientes
- D014 (ambiguo): pendientes
- D029 (credito): estado, lineas, total, fecha, motivos, sustituciones, pendientes
- D031 (habitual): lineas, total, motivos, pendientes
- D034 (simple): estado, lineas, total, motivos, pendientes
- D035 (simple): estado, lineas, total, fecha, motivos, sustituciones, pendientes
- D039 (no_existe): lineas, total, motivos, pendientes
- D045 (no_existe): estado, motivos, pendientes
- D047 (varios_mensajes): estado, lineas, total, fecha, motivos, sustituciones, pendientes
- D054 (correccion): estado, lineas, total, motivos, pendientes
- D056 (unidades): estado, lineas, total, motivos, pendientes
- D057 (simple): estado, lineas, total, motivos, pendientes
- D070 (correccion): estado, lineas, total, motivos, pendientes
- D084 (unidades): lineas, total
- P003 (unidades): estado, lineas, total, motivos, pendientes
- P011 (habitual): estado, lineas, total, fecha, motivos, sustituciones, pendientes
- P014 (varios_mensajes): lineas, total, sustituciones
