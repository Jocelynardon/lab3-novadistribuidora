"""Evaluación reproducible en MLflow: calidad, latencia y costo de varias configuraciones.

Uso (dentro del contenedor de la API):
    python -m eval.evaluar --configs "openai/gpt-4.1-mini@v2,google/gemini-2.5-flash@v2,openai/gpt-4.1-mini@v1"
    python -m eval.evaluar --limite 10            # prueba rápida con la configuración del .env

Cada configuración "modelo@prompt" es un run de MLflow (experimento novadistribuidora-evaluacion)
con métricas agregadas, métricas por tipo de caso, la tabla caso por caso y las trazas.
Al final escribe evidencia/comparacion.csv y evidencia/comparacion.md.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from app import config
from app.datos import datos as cargar_datos
from app.esquemas import SolicitudPedido
from app.extractor import ExtractorLLM
from app.observabilidad import Observabilidad
from app.servicio import ServicioPedidos

log = logging.getLogger("evaluar")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASOS_DEFECTO = [os.path.join(config.DATA_DIR, "ejemplos", "mensajes_dev.jsonl"),
                 os.path.join(RAIZ, "eval", "casos_propios.jsonl")]
EXPERIMENTO = os.getenv("MLFLOW_EXPERIMENTO_EVAL", "novadistribuidora-evaluacion")


# ------------------------------------------------------------- calificación
def calificar(resp: dict | None, esp: dict) -> dict:
    """Calificadores con código: cada criterio vale 1 si coincide con la respuesta esperada."""
    if resp is None:
        return {k: 0.0 for k in ("estado", "lineas", "total", "fecha", "motivos", "sustituciones",
                                 "pendientes", "exacto", "lineas_f1")}
    la = {(l["sku"], l["cantidad"]) for l in resp["lineas"]}
    lb = {(l["sku"], l["cantidad"]) for l in esp["lineas"]}
    tp = len(la & lb)
    f1 = 1.0 if not la and not lb else (2 * tp / (len(la) + len(lb)) if (la or lb) else 0.0)
    pa = sorted((p["motivo"], tuple(sorted(p.get("opciones", [])))) for p in resp["pendientes"])
    pb = sorted((p["motivo"], tuple(sorted(p.get("opciones", [])))) for p in esp["pendientes"])
    s = {
        "estado": float(resp["estado"] == esp["estado"]),
        "lineas": float(sorted((l["sku"], l["cantidad"], round(l["subtotal"], 2)) for l in resp["lineas"])
                        == sorted((l["sku"], l["cantidad"], round(l["subtotal"], 2)) for l in esp["lineas"])),
        "total": float(abs(resp["total"] - esp["total"]) < 0.01),
        "fecha": float(resp["fecha_entrega"] == esp["fecha_entrega"]),
        "motivos": float(sorted(resp["motivos_revision"]) == sorted(esp["motivos_revision"])),
        "sustituciones": float(sorted((x["sku_solicitado"], x["sku_entregado"], x["cantidad"]) for x in resp["sustituciones"])
                               == sorted((x["sku_solicitado"], x["sku_entregado"], x["cantidad"]) for x in esp["sustituciones"])),
        "pendientes": float(pa == pb),
        "lineas_f1": f1,
    }
    s["exacto"] = float(all(s[k] == 1.0 for k in ("estado", "lineas", "total", "fecha", "motivos",
                                                  "sustituciones", "pendientes")))
    return s


# -------------------------------------------------------------------- costo
_PRECIOS: dict[str, tuple[float, float]] | None = None


def precio_tokens(modelo: str) -> tuple[float, float] | None:
    """Precio USD por token (entrada, salida) publicado por OpenRouter; respaldo si la respuesta no trae costo."""
    global _PRECIOS
    if _PRECIOS is None:
        _PRECIOS = {}
        try:
            with urllib.request.urlopen(f"{config.OPENROUTER_BASE_URL}/models", timeout=15) as r:
                for m in json.loads(r.read())["data"]:
                    p = m.get("pricing", {})
                    _PRECIOS[m["id"]] = (float(p.get("prompt", 0)), float(p.get("completion", 0)))
        except Exception as e:  # noqa: BLE001
            log.warning("no se pudo leer la lista de precios de OpenRouter: %s", e)
    return _PRECIOS.get(modelo)


# --------------------------------------------------------------- ejecución
def cargar_casos(rutas: list[str]) -> list[dict]:
    casos = []
    for r in rutas:
        if os.path.exists(r):
            casos += [json.loads(l) for l in open(r, encoding="utf-8") if l.strip()]
        else:
            log.warning("no existe %s", r)
    return casos


def correr_config(modelo: str, prompt: str, casos: list[dict], hilos: int, obs: Observabilidad,
                  vista_genai: bool = False) -> tuple[dict, list[dict]]:
    import mlflow

    d = cargar_datos()
    srv = ServicioPedidos(d, ExtractorLLM(d, modelo=modelo, prompt_version=prompt), obs)

    def uno(caso):
        sol = SolicitudPedido(**caso["entrada"])
        t0 = time.perf_counter()
        try:
            resp, det = srv.interpretar(sol)
            r = resp.model_dump()
            info = det.info_llm
            costo = info.costo_usd
            if costo is None:
                pt = precio_tokens(modelo)
                costo = pt and info.tokens_entrada * pt[0] + info.tokens_salida * pt[1]
            fila = {"latencia_s": det.latencia_total_s, "tokens_entrada": info.tokens_entrada,
                    "tokens_salida": info.tokens_salida, "costo_usd": costo or 0.0, "error": ""}
        except Exception as e:  # noqa: BLE001
            r = None
            fila = {"latencia_s": time.perf_counter() - t0, "tokens_entrada": 0, "tokens_salida": 0,
                    "costo_usd": 0.0, "error": f"{type(e).__name__}: {str(e)[:150]}"}
        notas = calificar(r, caso["esperado"])
        return {"id": caso["id"], "tipo": caso.get("tipo", ""), **notas, **fila,
                "respuesta": json.dumps(r, ensure_ascii=False) if r else "",
                "esperado": json.dumps(caso["esperado"], ensure_ascii=False)}

    nombre = f"{modelo}@{prompt}"
    with mlflow.start_run(run_name=nombre):
        mlflow.set_tags({"modelo": modelo, "prompt": prompt, "metodo_salida": config.LLM_METODO_SALIDA})
        mlflow.log_params({"modelo": modelo, "prompt_version": prompt, "n_casos": len(casos),
                           "metodo_salida": config.LLM_METODO_SALIDA, "temperatura": 0})
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=hilos) as ex:
            filas = list(ex.map(uno, casos))
        duracion = time.perf_counter() - t0

        lat = sorted(f["latencia_s"] for f in filas if not f["error"]) or [0.0]
        res = {
            "config": nombre, "modelo": modelo, "prompt": prompt, "n": len(filas),
            **{f"acc_{k}": statistics.mean(f[k] for f in filas)
               for k in ("exacto", "estado", "lineas", "total", "fecha", "motivos", "sustituciones",
                         "pendientes", "lineas_f1")},
            "errores": sum(1 for f in filas if f["error"]),
            "latencia_media_s": statistics.mean(lat),
            "latencia_p50_s": lat[len(lat) // 2],
            "latencia_p95_s": lat[min(len(lat) - 1, int(0.95 * len(lat)))],
            "costo_total_usd": sum(f["costo_usd"] for f in filas),
            "costo_por_pedido_usd": sum(f["costo_usd"] for f in filas) / max(len(filas), 1),
            "tokens_entrada_medio": statistics.mean(f["tokens_entrada"] for f in filas),
            "tokens_salida_medio": statistics.mean(f["tokens_salida"] for f in filas),
            "duracion_total_s": duracion,
        }
        mlflow.log_metrics({k: float(v) for k, v in res.items() if isinstance(v, (int, float))})
        for tipo in sorted({f["tipo"] for f in filas}):
            sub = [f for f in filas if f["tipo"] == tipo]
            mlflow.log_metric(f"exacto_tipo_{tipo}", statistics.mean(f["exacto"] for f in sub))
        mlflow.log_table({k: [f[k] for f in filas] for k in filas[0]}, artifact_file="resultados_por_caso.json")
        if vista_genai:
            _evaluacion_genai(casos[:20], filas[:20])     # muestra: la vista es lenta con muchos casos
    return res, filas


def _evaluacion_genai(casos: list[dict], filas: list[dict]):
    """Registra también la evaluación en la vista 'Evaluations' de MLflow (opcional)."""
    try:
        import mlflow
        from mlflow.genai.scorers import scorer

        def hacer(nombre):
            @scorer(name=nombre)
            def _s(outputs, expectations) -> float:
                return calificar(outputs or None, expectations["pedido_esperado"])[nombre]
            return _s

        datos = [{"inputs": c["entrada"], "outputs": json.loads(f["respuesta"]) if f["respuesta"] else {},
                  "expectations": {"pedido_esperado": c["esperado"]}} for c, f in zip(casos, filas)]
        mlflow.genai.evaluate(data=datos, scorers=[hacer(k) for k in
                                                   ("exacto", "estado", "lineas", "total", "fecha", "motivos")])
    except Exception as e:  # noqa: BLE001
        log.info("evaluación genai omitida: %s", e)


def escribir_evidencia(resultados: list[dict], todas: dict[str, list[dict]]):
    out = os.path.join(RAIZ, "evidencia")
    os.makedirs(out, exist_ok=True)
    cols = ["config", "n", "acc_exacto", "acc_estado", "acc_lineas", "acc_total", "acc_fecha", "acc_motivos",
            "acc_pendientes", "acc_lineas_f1", "errores", "latencia_media_s", "latencia_p95_s",
            "costo_por_pedido_usd", "costo_total_usd", "tokens_entrada_medio", "tokens_salida_medio"]
    with open(os.path.join(out, "comparacion.csv"), "w", encoding="utf-8") as f:
        f.write(",".join(cols) + "\n")
        for r in resultados:
            f.write(",".join(str(round(r[c], 5)) if isinstance(r[c], float) else str(r[c]) for c in cols) + "\n")
    with open(os.path.join(out, "comparacion.md"), "w", encoding="utf-8") as f:
        f.write("# Comparación de configuraciones\n\n")
        f.write("| Configuración | Exacto | Estado | Líneas | Total | Fecha | Motivos | Latencia media (s) | p95 (s) | Costo/pedido (USD) | Errores |\n")
        f.write("|---|---|---|---|---|---|---|---|---|---|---|\n")
        for r in resultados:
            f.write(f"| `{r['config']}` | {r['acc_exacto']:.1%} | {r['acc_estado']:.1%} | {r['acc_lineas']:.1%} | "
                    f"{r['acc_total']:.1%} | {r['acc_fecha']:.1%} | {r['acc_motivos']:.1%} | "
                    f"{r['latencia_media_s']:.2f} | {r['latencia_p95_s']:.2f} | {r['costo_por_pedido_usd']:.5f} | "
                    f"{r['errores']} |\n")
        f.write("\n## Casos fallidos por configuración\n")
        for nombre, filas in todas.items():
            malos = [x for x in filas if x["exacto"] < 1]
            f.write(f"\n### `{nombre}` ({len(malos)} de {len(filas)})\n\n")
            for x in malos:
                fallas = [k for k in ("estado", "lineas", "total", "fecha", "motivos", "sustituciones", "pendientes")
                          if x[k] < 1]
                f.write(f"- {x['id']} ({x['tipo']}): {', '.join(fallas) or x['error']}\n")
    with open(os.path.join(out, "resultados_por_caso.json"), "w", encoding="utf-8") as f:
        json.dump(todas, f, ensure_ascii=False, indent=1)
    print(f"Evidencia escrita en {out}/comparacion.md")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default=f"{config.LLM_MODELO}@{config.PROMPT_VERSION}",
                    help="lista separada por comas de modelo@prompt (prompt: v1 o v2)")
    ap.add_argument("--casos", default=",".join(CASOS_DEFECTO))
    ap.add_argument("--limite", type=int, default=0, help="usar solo los primeros N casos")
    ap.add_argument("--hilos", type=int, default=4)
    ap.add_argument("--vista-genai", action="store_true",
                    help="registrar además una muestra en la vista Evaluations de MLflow (lento)")
    a = ap.parse_args()

    import mlflow

    obs = Observabilidad(experimento=EXPERIMENTO)
    obs.revisar()
    if not obs.disponible:
        raise SystemExit(f"MLflow no está disponible en {config.MLFLOW_TRACKING_URI}")
    mlflow.set_experiment(EXPERIMENTO)
    casos = cargar_casos(a.casos.split(","))
    if a.limite:
        casos = casos[: a.limite]
    print(f"{len(casos)} casos")

    resultados, todas = [], {}
    for c in a.configs.split(","):
        modelo, _, prompt = c.strip().partition("@")
        prompt = prompt or "v2"
        print(f"\n=== {modelo} @ {prompt} ===")
        res, filas = correr_config(modelo, prompt, casos, a.hilos, obs, a.vista_genai)
        resultados.append(res)
        todas[res["config"]] = filas
        print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in res.items()}, indent=1))
    escribir_evidencia(resultados, todas)


if __name__ == "__main__":
    main()
