# Herramientas

Scripts de verificación y puesta a punto. Todos se ejecutan desde la raíz del
repositorio.

| Archivo | Para qué sirve | Requisitos |
|---|---|---|
| `laboratorio.ps1` | Levanta **todo** en una máquina: MJPEG sintético + go2rtc + supervisor. Muestra las URLs que hay que poner en la app. | venv del supervisor, `go2rtc.exe` |
| `empaquetar_supervisor.ps1` | Genera `dist\vigia8-supervisor.zip` (código + deps + docs) para copiar el supervisor a la PC i5. | — |
| `verificar_swift.py` | Comprueba la **sintaxis** de `ios/Sources` sin macOS (tree-sitter). Atrapa llaves sin cerrar y declaraciones truncadas; no sustituye al compilador. | `tree-sitter`, `tree-sitter-swift` |
| `verificar_miembros.py` | Comprueba que cada `motor.x` / `ajustes.x` que usa la UI existe en su tipo. Detecta renombrados olvidados. | — |
| `verificar_mlpackage.py` | Verifica que el `.mlpackage` exportado cumple el contrato de la app (`image`, `confidence`, `coordinates`). Solo macOS. | `coremltools` |
| `verificar_detector.py` | Exporta YOLOv8n a ONNX, decodifica la salida **a mano** y la compara con Ultralytics. Demuestra el layout `[1, 84, 8400]` y el mapeo de coordenadas. `--autoprueba` valida iou/letterbox/nms sin torch. | `torch`, `ultralytics`, `onnx`, `onnxruntime` |
| `export_coreml.py` | Exporta el modelo a `.mlpackage` (solo macOS/Linux). Lo usa el CI. | `ultralytics[export-coreml]` |
| `simular_iphone.py` | Consume el MJPEG del gateway y postea eventos al supervisor: prueba el sistema completo sin iPhone. | `httpx` |
| `mock_mjpeg.py` | Genera un stream MJPEG sintético con un objeto en movimiento. | `pillow` |
| `publicar.ps1` | Crea el repositorio en GitHub y lanza el primer build. | `gh` autenticado |

## Ejemplos

```powershell
# ¿La sintaxis Swift está sana?
.\supervisor\.venv\Scripts\python.exe tools\verificar_swift.py --autoprueba
.\supervisor\.venv\Scripts\python.exe tools\verificar_swift.py

# ¿Entendemos bien la salida del detector?
.\.venv\Scripts\python.exe tools\verificar_detector.py

# Sistema completo sin cámara ni iPhone
.\supervisor\.venv\Scripts\python.exe tools\mock_mjpeg.py --puerto 8099
.\tools\go2rtc.exe -config tools\go2rtc.test.yaml
.\supervisor\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8080 --workers 1
.\supervisor\.venv\Scripts\python.exe tools\simular_iphone.py --stream "http://127.0.0.1:1985/api/stream.mjpeg?src=test"
```

## Configuración de go2rtc

- `go2rtc.yaml` — plantilla para la cámara real (sustituir usuario, clave e IP).
- `go2rtc.test.yaml` — apunta al MJPEG sintético del puerto 8099 y publica RTSP en 8554.
- `go2rtc.rtsp.yaml` — segunda instancia que **consume RTSP** y sirve MJPEG en 1986:
  sirve para verificar el camino de la cámara sin cámara.
