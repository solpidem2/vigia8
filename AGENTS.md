# Proyecto: Vigía 8 — supervisión visual en iPhone 8 con YOLOv8

App iOS para **iPhone 8** que consume video de una **cámara IP (RTSP)** en la LAN,
ejecuta **YOLOv8n en Core ML on-device**, dibuja las detecciones y delega la
**descripción semántica y el juicio de riesgo** a un **supervisor local** que corre
en una PC aparte (Intel i5 de 5.ª generación, solo CPU).

## Estado

- Fase: **MVP escrito** — supervisor probado (17 tests), app iOS con MJPEG + Core ML.
- Fecha de arranque: 2026-11-20.
- Dueño: usuario (Claudio) + agente DSH como Lead.

### Hecho

- `supervisor/` — FastAPI + reglas + cliente VLM + caché + evidencia. 17 tests en verde.
- `ios/` — app SwiftUI: stream MJPEG, detector Core ML, overlay, envío de eventos, WS.
- ADR 0001 (build sin Mac), 0002 (supervisor híbrido), 0003 (video y modelo).
- `.github/workflows/ios.yml` — exporta Core ML y compila `.ipa` sin firmar.
- `docs/protocolo.md`, `docs/runbook.md`, `tools/go2rtc.yaml`, `tools/export_coreml.py`.

### Pendiente

- Compilar en CI (requiere subir el repo a GitHub).
- Instalar en el iPhone 8 (requiere Apple ID + Sideloadly).
- Levantar el VLM en la PC i5 y medir latencia real.
- Implementar WebRTC/WHEP (fase 2; el MVP usa MJPEG).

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
                        |  - ring buffer clip   |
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

## Decisiones abiertas

1. Versión exacta de iOS del iPhone 8.
2. Ruta de compilación/firma (cuenta gratis + AltStore vs. cuenta de pago).
3. Modelo concreto del supervisor (a la espera del benchmark en CPU).
4. Dónde se guarda la evidencia (iPhone, PC o ambos).
5. Credenciales y URL RTSP de la cámara real.
