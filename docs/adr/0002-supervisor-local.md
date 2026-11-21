# ADR 0002 — Supervisor local: reglas instantáneas + VLM diferido

- **Fecha:** 2026-11-20
- **Estado:** aceptada
- **Contexto:** la PC supervisora es un i5 de 5.ª generación, sin GPU y sin AVX-512.
  Un VLM en CPU rinde entre 3 y 30 s por imagen según tamaño, así que no puede
  sostener análisis por frame ni bloquear la interfaz.

## Decisión

**Arquitectura híbrida en dos capas:**

1. **Reglas instantáneas (0 ms, en el iPhone):** el riesgo preliminar se calcula
   con la salida de YOLO (clase, confianza, tamaño/normalized bbox, zona horaria de
   la cámara). Esto llena el HUD inmediatamente.
2. **VLM diferido (3–30 s, en la PC):** solo para los eventos relevantes, devuelve
   la descripción en lenguaje natural, el riesgo revisado y la acción sugerida. El
   iPhone nunca espera: actualiza la tarjeta cuando llega la respuesta.

**Stack del supervisor:**

- `llama-server` de llama.cpp con soporte multimodal (`mtmd`) como **proceso
  aparte**, en el puerto 9931.
- **FastAPI + uvicorn con 1 worker** delante, puerto 8080: `asyncio.Queue(maxsize=8)`,
  semáforo de 1 inferencia simultánea, caché en disco por `sha256` del JPEG (TTL
  24 h), `httpx` con timeout de 25 s, `503` cuando la cola está llena.
- Salida forzada a JSON con gramática (`--jinja -jf schema.json`) y **validación
  Pydantic** con un reintento y caída al fallback de reglas (`fuente: "reglas"`).

**Modelo según el hardware real (pendiente de confirmar núcleos):**

| Hardware | Modelo | Quant | s/imagen (≤100 tok) |
|---|---|---|---|
| i5-6500 (4C/4T) | Qwen2-VL-2B-Instruct | Q4_K_M | ~9–18 s @384–768 px |
| i5-5200U (2C/4T, 15 W) | SmolVLM-500M-Instruct | Q8_0 | ~7–11 s @768 px |
| i5-5200U, mínima latencia | SmolVLM-256M | Q8_0 | ~4–6 s @768 px |

`Qwen2-VL-2B` es la única opción ≤2B con español nativo y licencia Apache-2.0.
Los SmolVLM son más rápidos pero responden mejor en inglés: el prompt pide español
explícito y, si la salida no es española, se marca `idioma: "en"` para no fingir
calidad.

## Medición real (2026-11-20)

Probado con `llama-server` b12600 + **SmolVLM-256M-Q8_0** en el equipo de
desarrollo (ver [mediciones](../mediciones.md)):

- El circuito completo funciona: imagen → prompt → JSON validado → respuesta con
  `fuente: "vlm"`, 2 de 2 veces.
- Primera respuesta **3200 ms**, segunda **14 ms** (caché).
- **Calidad insuficiente**: ante una escena con una persona, respondió
  `"person"` / `"persona"`. Repite la clase del detector en vez de describir.

Conclusión: el 256M sirve para validar la plomería, **no para producción**. En el
i5 hay que usar Qwen2-VL-2B (Q4_K_M) si tiene 4 núcleos, o SmolVLM-500M/2.2B como
mínimo.

## Consecuencias

- La app **no bloquea** el pipeline de video esperando al VLM: timeout duro de 8 s
  en la UI, con reintento en segundo plano y caché local del último resultado.
- El servidor reserva un núcleo: `-t 3` en 4C, `-t 2` en 2C/4T, prioridad baja.
- Si el VLM no está disponible, el sistema **sigue siendo útil**: detección y
  riesgo por reglas, descripción ausente marcada explícitamente.
- La calidad de la descripción es la de un modelo de 2B: sirve para "qué hay y qué
  tan raro es", no para narrativa detallada.

## Alternativas descartadas

| Opción | Motivo |
|---|---|
| MiniCPM-V 2.6 (8B) | 45–70 s por imagen en este CPU |
| API en la nube | rompe el requisito de privacidad y añade coste; queda como opción configurable |
| VLM por frame | inviable: satura la CPU y añade latencia inútil |
