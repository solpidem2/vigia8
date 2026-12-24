# Verificación — qué está probado y cómo

Registro honesto de lo que se ha ejecutado, con qué comando y con qué resultado.
Última pasada: **2026-12-23**.

## Probado ejecutando

| Qué | Cómo se comprobó | Resultado |
|---|---|---|
| **56 pruebas del supervisor** | `python -m unittest discover -s tests` | OK (21,8 s) |
| **VLM real** (llama.cpp + SmolVLM-256M) | `tools/probar_vlm_real.py` | `vision: true`, `fuente: vlm` 2/2, 3200 ms la primera, 14 ms con caché |
| **Gateway MJPEG** | go2rtc 1.9.15 + mock | 39 frames JPEG en 4 s (~10 fps) |
| **Gateway RTSP** | dos instancias go2rtc encadenadas | 49 frames JPEG en 5 s (~10 fps), sin pérdidas |
| **Integración completa** | `tools/simular_iphone.py` | 69 frames, 69 JPEG, 3 eventos, 7 s |
| **Evidencia en disco** | tras las pruebas | `evidence/<camara>/<fecha>/<evento>/{meta,frame,analisis}.json` |
| **No-bloqueo ante VLM mudo** | `tests/test_cola.py` | respuesta en < 1,5 s, evidencia guardada igual |
| **Enriquecido por WebSocket** | `tests/test_ws.py` | llega `tipo: enriquecido` |
| **Sintaxis Swift** | `tools/verificar_swift.py` | 10 archivos, 0 problemas |
| **Miembros de la UI** | `tools/verificar_miembros.py` | 48 usos, todos declarados |
| **Decodificación YOLO** | `tools/verificar_detector.py --autoprueba` | 9/9 (iou, letterbox, nms) |
| **Workflow de CI** | `actionlint 1.7.12` | 0 errores, 6 trabajos |
| **CI real en GitHub** | run `51500367809` en `solpidem2/vigia8` (`macos-26-intel`) | 56 tests, sintaxis Swift (10 archivos), ONNX, exportación+contrato de **YOLOv8n/YOLOv8s/YOLO26n** y **build Xcode con modelos seleccionables, umbrales y zoom** en verde |
| **IPA sin firmar** | artefacto `vigia8-ipa` descargado | ~29,93 MB; `com.claudio.vigia8`; iOS 16.0; **3 × 14 entradas `mlmodelc`**; ARM64; sin `_CodeSignature` |
| **Contrato de los `.mlpackage`** | `tools/verificar_mlpackage.py` en CI (3 modelos) | entradas `image`/`iouThreshold`/`confidenceThreshold`; salidas 2D `(N,80)` y `(N,4)` |
| **Paquete del supervisor** | extraer + importar | 12 endpoints cargados |
| **Python sintaxis** | `python -m compileall` | 0 errores |

Los verificadores de Swift y de miembros **se validan a sí mismos** (`--autoprueba`):
se les da código roto a propósito y deben detectarlo. Un vérificador que siempre
dice «ok» no vale nada.

## No probado (y por qué)

| Qué | Por qué no | Riesgo |
|---|---|---|
| Ejecución en el iPhone 8 | probada por el usuario con la versión anterior: la app funciona, cámara y detección activas | medio: la detección se percibió "algo torpe" y con recall bajo; modelos y umbrales nuevos compilados en `51500367809`, falta retest |
| Detección real en el dispositivo | probada por el usuario (sin métricas formales de FPS/precisión) | medio: falta medir aciertos y FPS con YOLOv8s/YOLO26n |
| Handshake con la cámara | falta URL y credenciales | bajo: transporte verificado |
| Core ML en el A11 | necesita medir en dispositivo | medio: FPS y térmica estimados |
| Clips MP4 | compilados; falta probar en dispositivo | medio |
| Qwen2-VL-2B en el i5 | falta acceso a ese equipo | bajo: el circuito ya funcionó con 256M |

## Cómo repetir todo

```powershell
# 1. Sintaxis y coherencia del Swift
.\supervisor\.venv\Scripts\python.exe tools\verificar_swift.py --autoprueba
.\supervisor\.venv\Scripts\python.exe tools\verificar_swift.py
.\supervisor\.venv\Scripts\python.exe tools\verificar_miembros.py --autoprueba
.\supervisor\.venv\Scripts\python.exe tools\verificar_miembros.py

# 2. Matemática del detector
.\supervisor\.venv\Scripts\python.exe tools\verificar_detector.py --autoprueba

# 3. Pruebas del supervisor
cd supervisor ; .\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 4. Workflow
.\tools\actionlint\actionlint.exe -no-color .github\workflows\ios.yml

# 5. Sistema completo sin cámara
.\tools\laboratorio.ps1
```

## Lo que este documento no puede decir

Ninguna de estas comprobaciones sustituye a ejecutar la app en el teléfono. Todo lo
relativo al iPhone y a Core ML es **código escrito con cuidado, no código probado**.
La diferencia importa y conviene no olvidarla al leer el resto de la documentación.
