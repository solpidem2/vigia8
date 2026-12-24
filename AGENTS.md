# Proyecto: Vigía 8 — supervisión visual en iPhone 8 con YOLOv8

App iOS para **iPhone 8** que consume video de una **cámara IP (RTSP)** en la LAN,
ejecuta **YOLOv8n en Core ML on-device**, dibuja las detecciones y delega la
**descripción semántica y el juicio de riesgo** a un **supervisor local** que corre
en una PC aparte (Intel i5 de 5.ª generación, solo CPU).

## Estado

- Fase: **MVP escrito y verificado en lo que no requiere hardware**.
- Fecha de arranque: 2026-11-20.
- Dueño: usuario (Claudio) + agente DSH como Lead.
- **Antes de afirmar nada, leer [docs/verificacion.md](docs/verificacion.md)**:
  separa lo ejecutado de lo meramente escrito.

### Hecho y verificado

- `supervisor/` — FastAPI + reglas + cliente VLM + caché + evidencia. **56 tests en verde**
  (VLM contra `llama-server` falso, contrato Swift↔Python, zonas horarias,
  registro persistente, purga, no-bloqueo ante VLM mudo, enriquecido por WebSocket,
  subida de clips y **control de calidad de descripciones**).
- Gateway **go2rtc 1.9.15 verificado** de punta a punta con un MJPEG sintético:
  ~10 fps, 282 KB en 4 s, 39 frames JPEG válidos.
- **Integración completa probada** (`tools/simular_iphone.py`): stream → parseo de
  frames → POST → supervisor → evidencia en disco. 49 frames, 4 eventos, evidencia de 9 → 21 archivos.
- `ios/` — app SwiftUI compilada en CI (10 archivos): stream MJPEG, cámara trasera/frontal del iPhone, **modelos YOLOv8n / YOLOv8s / YOLO26n** seleccionables, umbrales de confianza e IoU, **zoom digital**, detector Core ML, overlay, eventos, WS,
  y **clips MP4** (`GrabadorClip`: buffer circular de JPEG + `AVAssetWriter`) que se
  suben al supervisor cuando el riesgo no es bajo. Probada por el usuario en el
  iPhone 8 (funciona; detecciones con cajas/nombres correctos pero recall bajo;
  añadidos modelos y umbrales en el run `51500367809`).
- `supervisor/` — endpoint `POST /api/v1/evidencia/{evento_id}` para clips y frames extra.
- ADR 0001 (build sin Mac), 0002 (supervisor híbrido), 0003 (video y modelo),
  **0004 (detección con `MLModel` directo, no Vision)**.
- **VLM real verificado**: `llama-server` b12600 + SmolVLM-256M-Q8_0 con el
  supervisor. `vision: true`, primera respuesta 3200 ms, segunda 14 ms (caché),
  `fuente: "vlm"` 2/2. Calidad insuficiente para producción (ver
  [docs/mediciones.md](docs/mediciones.md)).
- **Verificación sin Mac**: `tools/verificar_swift.py` (tree-sitter) revisa la sintaxis
  de los 10 archivos Swift; `tools/verificar_detector.py --autoprueba` valida
  iou/letterbox/nms. Ambos corren en el CI junto a las 56 pruebas del supervisor.
- **CI ejecutado en `solpidem2/vigia8` (2026-12-23/24)**: todos los jobs en verde,
  incluido `build` en **`macos-26-intel`** (run `51500367809`, con cámara
  trasera/frontal, selector IP/trasera/frontal, modelos YOLOv8n/YOLOv8s/YOLO26n
  embebidos, umbrales de confianza e IoU expuestos y zoom digital). IPA sin firmar:
  **`dist/Vigia8.ipa`** (29,93 MB, SHA-256 `E8D7085C…19CA`, `com.claudio.vigia8`,
  iOS 16.0, 3 × `mlmodelc`, ARM64).
  El `.mlpackage` real devuelve salidas 2D `(N,80)` y `(N,4)`; `Detector.swift`
  acepta 2D y 3D.
- Estructura del CI: `lint-workflow` (actionlint + enlaces), `pruebas-supervisor`,
  `sintaxis-swift` + miembros, `verificar-detector`, `coreml` (Ubuntu) y `build`
  `macos-26-intel`, depende de `coreml`).

### Pendiente (bloqueado por hardware o por el usuario)

- **Instalar el IPA actualizado** (detección mejorada) en el iPhone 8 con Sideloadly; la versión anterior ya se probó en el dispositivo y funciona.
- Probar con la cámara RTSP real (URL y credenciales).
- Levantar el VLM en la PC i5 y medir latencia real.
- Clips de video: compilados en el IPA; falta probarlos en el iPhone.
- WebRTC/WHEP (fase 2; el MVP usa MJPEG).
- **Hecho en run `51500367809`**: `iouThreshold` ya se expone en Ajustes (junto a `confidenceThreshold`), con default 0.70; el zoom digital (1x–5x) se controla con un slider en Ajustes y en el visor, y se aplica recortando el centro del frame para visor, detector y evidencia (el clip guardado conserva el frame completo).

## Restricciones duras

| Restricción | Consecuencia |
|---|---|
| iPhone 8 / A11 / 2 GB RAM / iOS ≤ 16.7.x | target iOS 16.0, modelo n (nano), 640 px por defecto, vigilar memoria y throttling |
| No hay Mac ni Xcode local (Windows 11) | build y conversión Core ML **en runner macOS en la nube** (GitHub Actions) + sideload |
| Supervisor: i5 5.ª gen, sin GPU, sin AVX-512 | VLM pequeño cuantizado, análisis **por evento**, no por frame |
| Video por RTSP de cámara IP | decodificación en el iPhone; el gateway en LAN puede convertir a WebRTC |
| Privacidad | por defecto nada sale a internet; supervisor 100 % local |

## Arquitectura

```
  [Cámara IP] --RTSP/TCP--> [Gateway go2rtc en LAN]
                                   |
                                   | WebRTC / MJPEG-WS
                                   v
                        +-----------------------+
                        |  iPhone 8 (Vigía 8)   |
                        |  - decode HW          |
                        |  - YOLOv8n Core ML    |
                        |  - overlay + HUD      |
                        |  - envío de eventos   |
                        +-----------+-----------+
                                    | HTTP POST /evento (JPEG + metadatos)
                                    | WebSocket /alertas (push)
                                    v
                        +-----------------------+
                        |  Supervisor (PC i5)   |
                        |  - FastAPI            |
                        |  - VLM pequeño (GGUF) |
                        |  - reglas + cola      |
                        |  - evidencia en disco |
                        +-----------------------+
```

Modo degradado: si el gateway no está disponible, la app apunta **directo al RTSP**
de la cámara (MobileVLCKit) o a un archivo de video local para pruebas.

## Módulos del repositorio

```
ios/            App SwiftUI (proyecto Xcode generado con XcodeGen)
  Sources/App      ciclo de vida, ajustes
  Sources/Video    cliente WHEP/WebRTC, modo RTSP directo, gestor de frames
  Sources/Inference detector Core ML, letterbox, NMS, temporización
  Sources/Network   cliente del supervisor, cola de eventos, reintentos
  Sources/UI        overlay de cajas, panel de riesgo, historial
supervisor/     Servicio FastAPI + VLM (PC i5)
tools/          scripts de diagnóstico RTSP, exportación Core ML, build
models/         yolov8n.pt / .mlpackage (no versionar binarios grandes)
docs/           arquitectura, protocolo, ADRs, runbook
samples/        videos y frames de prueba
evidence/       salida local de eventos (git-ignored)
```

## Protocolo resumido

Ver [docs/protocolo.md](docs/protocolo.md). Regla de oro: **el iPhone nunca espera
bloqueado** al supervisor; si hay timeout se muestra el resultado de YOLO y se
descarta el enriquecimiento.

## Convenciones de trabajo

- Todo cambio de arquitectura se registra en `docs/adr/`.
- Nada de credenciales en el repositorio: `.env` local + `.env.example`.
- El modelo YOLOv8 se referencia por ruta configurable; no se hardcodea.
- Idioma de UI y de documentación: español.
- **Nunca `git add -A` sin mirar**: los binarios descargados (`.gguf`, llama.cpp,
  actionlint) van a `.gitignore`. Ya pasó una vez: se versionaron 266 MB de modelos
  y hubo que reescribir la historia. `.git` debe quedar en ~150 KB.

## Decisiones abiertas

1. Versión exacta de iOS del iPhone 8.
2. Cuenta con la que se firma la app (Apple ID gratis + Sideloadly, o 99 USD/año).
3. Cámara concreta: URL RTSP, códec (debe ser H.264) y zona horaria.
4. Núcleos/RAM de la PC i5: decide entre Qwen2-VL-2B y SmolVLM-500M.
5. Retención: días de evidencia en la PC (hoy 30 por defecto) y en el iPhone (hoy los clips se borran tras subirse).
