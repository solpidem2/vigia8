# Protocolo iPhone 8 ↔ Supervisor

Transporte: HTTP/1.1 + JSON sobre la LAN. Sin TLS en la primera versión (red local
de confianza); el diseño deja el campo `esquema` para pasar a HTTPS con
certificado autofirmado cuando se despliegue fuera de la LAN.

Base URL configurable en la app: `http://<ip-del-supervisor>:8080`.

## 1. Alta de cámara

`POST /api/v1/camaras`

```json
{
  "camara_id": "cam01",
  "nombre": "Entrada",
  "rtsp": "rtsp://usuario:clave@192.168.1.50:554/stream1",
  "zona_horaria": "America/Santiago"
}
```

Respuesta `201` con `{"camara_id": "cam01", "creada": true}`.
El supervisor guarda la URL RTSP para poder pedir un frame fresco si lo necesita.
`zona_horaria` (IANA) se usa para interpretar `ts_dispositivo` y para nombrar la
carpeta de evidencia; por defecto `America/Santiago`.

## 2. Evento (iPhone → supervisor)

`POST /api/v1/eventos` · `multipart/form-data`

| Campo | Tipo | Descripción |
|---|---|---|
| `meta` | texto JSON | ver abajo |
| `frame` | JPEG | frame anotado o recortado del objeto |

```json
{
  "evento_id": "evt_20261120_221501_0007",
  "camara_id": "cam01",
  "ts_dispositivo": "2026-11-20T22:15:01.420-03:00",
  "clase": "person",
  "confianza": 0.87,
  "bbox": [x1, y1, x2, y2],
  "bbox_norm": [0.41, 0.22, 0.58, 0.71],
  "detecciones_en_frame": 3,
  "riesgo_preliminar": "medio",
  "frames_analizados": 42,
  "fps_actual": 9.4
}
```

Respuesta `200`:

```json
{
  "evento_id": "evt_20261120_221501_0007",
  "descripcion": "Una persona adulta camina hacia la puerta portando una mochila.",
  "riesgo": "bajo",
  "motivo": "Persona conocida en zona permitida, sin comportamiento anómalo.",
  "accion_sugerida": "Ninguna",
  "confianza_modelo": 0.72,
  "fuente": "vlm",
  "latencia_ms": 6400,
  "modelo": "qwen2-vl-2b",
  "pendiente": false
}
```

`fuente` es `vlm` (análisis real) o `reglas` (fallback determinista).
Con `fuente: "reglas"` el campo `confianza_modelo` vale **0.0**: ningún modelo
evaluó la imagen y no debe presentarse la confianza del detector como si lo fuera.
`pendiente: true` significa que la app ya recibió el riesgo por reglas y la
descripción enriquecida llegará por WebSocket como `{"tipo": "enriquecido", ...}`.
La app debe tratar la ausencia de campos como datos desconocidos, no como error.

**Zonas horarias:** `ts_dispositivo` se envía en ISO8601 con zona (el iPhone usa
`Z`, es decir UTC). El supervisor lo convierte a la `zona_horaria` de la cámara
antes de aplicar la regla nocturna y de fechar la evidencia. Enviar hora local
sin zona haría que la regla se dispare con 3 h de desfase.

Errores: `503` si la cola del supervisor está saturada (la app no reintenta más de
una vez y marca el evento como `sin_enriquecer`).

## 3. Alertas push (supervisor → iPhone)

`WebSocket /ws/alertas?camara_id=cam01`

```json
{"tipo": "alerta", "severidad": "alta", "texto": "Dos personas en la zona restringida", "ts": "..."}
```

El cliente reconecta con backoff exponencial (1 s, 2 s, 4 s… máx. 30 s). Si el
socket cae, la app sigue operando con YOLO local.

## 4. Evidencia

`POST /api/v1/evidencia/{evento_id}` · `multipart/form-data` con `clip` (MP4) o
`frames[]` (JPEG). El supervisor escribe en disco:

```
evidence/<camara_id>/<YYYY-MM-DD>/<evento_id>/
  meta.json
  frame.jpg
  clip.mp4
```

## 5. Salud y capacidad

`GET /api/v1/health`

```json
{"estado": "ok", "modelo": "moondream2-q4", "cola": 0, "cpu_pct": 34, "uptime_s": 8123}
```

La app consulta `health` al arrancar para decidir si ofrece el enriquecimiento.

## 6. Presupuesto de tiempo

- YOLO local: objetivo ≤ 120 ms por frame (yolov8n, 640 px, Core ML).
- Envío del evento: solo cuando cambia la clase o cada 5 s por clase presente.
- Espera máxima por la descripción: **8 s**; después se muestra `analizando…` y se
  actualiza el HUD cuando llegue (sin bloquear el video).
