# Mediciones reales

Todo lo de este documento se midió en esta máquina, no es estimación.

## Equipo de medición

| | |
|---|---|
| CPU | Intel i7-12650H (10 núcleos, 16 hilos) |
| RAM | 15,6 GB |
| GPU | RTX 3060 Laptop 6 GB (no se usó: el VLM corrió en CPU) |
| Red | ~150–310 KB/s |

> El supervisor objetivo es un i5 de 5.ª generación, bastante más lento. Estas
> cifras son el **mejor caso**; en el i5 hay que multiplicar por 2–3.

## Gateway go2rtc 1.9.15

Prueba con MJPEG sintético (`tools/mock_mjpeg.py`), 4 segundos de captura:

| Métrica | Resultado |
|---|---|
| Bytes recibidos | 282 029 |
| Frames JPEG válidos (`FF D8`) | 39 |
| Cadencia | ~10 fps |
| Formato | `multipart/x-mixed-replace`, cabecera `--frame` |

## Integración completa sin iPhone

`tools/simular_iphone.py` contra go2rtc + supervisor (sin VLM):

| Métrica | Resultado |
|---|---|
| Frames leídos | 58 |
| JPEG completos | 58 de 58 |
| Eventos enviados | 4 |
| Evidencia escrita | 12 archivos nuevos |
| Latencia con VLM caído (sin caché de fallo) | 1516–2050 ms |
| Latencia con VLM caído (tras el arreglo) | **4–6 ms** |

## VLM real: llama.cpp + SmolVLM-256M

- `llama-server` build b12600 (`1.0.0-dev`), CPU, `-t 4`.
- Modelo: `SmolVLM-256M-Instruct-Q8_0.gguf` (166,9 MB) + `mmproj` (99,0 MB).
- `--jinja`, puerto 9931, `-c 4096`.

| Métrica | Resultado |
|---|---|
| `/props` → `modalities.vision` | `true` ✔ |
| Primera respuesta (incluye arranque del cache) | **3200 ms** |
| Segunda respuesta (misma imagen) | **14 ms** (acierto de caché) |
| `fuente` devuelta | `vlm` en 2/2 |

**Calidad observada:** para una escena con una figura humana, el modelo respondió
`descripcion: "person"` y `motivo: "persona"`. El JSON es válido, pero el modelo se
limita a repetir la clase del detector.

**Conclusión:** el fontanero completo funciona (imagen → prompt → JSON validado →
respuesta enriquecida), pero **SmolVLM-256M es demasiado pequeño** para aportar
descripciones útiles. Confirma lo que decía la investigación: en el i5 conviene
**Qwen2-VL-2B (Q4_K_M)** si el equipo tiene 4 núcleos, o como mínimo
SmolVLM-500M/2.2B. El 256M solo sirve para verificar el circuito.

**Consecuencia de producto:** a partir de esta medición el supervisor marca esas
respuestas con el aviso `descripcion_pobre` (`supervisor/app/calidad.py`) y la app
muestra "descripción poco fiable (modelo pequeño)" en lugar de presentar `"person"`
como si describiera la escena. Cubierto por `tests/test_calidad.py` y
`tests/test_ws.py::test_descripcion_pobre_llega_marcada`.

## Contrato HTTP observado

- `POST /v1/chat/completions` con `response_format: {"type":"json_schema", ...}`
  **se acepta** por llama.cpp y por Ollama 0.40 (probado con `qwen3.5:2b`).
- Pitfall encontrado: con un modelo que "piensa" (Qwen3) y `max_tokens` bajo, el
  presupuesto se consume en el razonamiento y `content` llega **vacío**. Por eso el
  cliente pide 256 tokens y envía `chat_template_kwargs.enable_thinking = false`.
- Si el servidor devolviera `400` por el `response_format`, el cliente reintenta
  una vez sin él.

## Problemas de red encontrados

- `winget install ffmpeg` se quedó colgado más de 20 minutos.
- `gyan.dev` falla con `SEC_E_DECRYPT_FAILURE` (TLS) en esta red.
- `llama-server -hf …` no muestra progreso y se cuelga; descargar el GGUF con
  `curl` y pasar `-m` / `--mmproj` es más fiable.
- `curl` en segundo plano con `--retry-all-errors` se quedó sin escribir; las
  descargas grandes conviene hacerlas en primer plano por tramos con `-C -`.
