# Vigía 8

Supervisión visual con **YOLOv8n en un iPhone 8** y un **supervisor de IA local**.

El iPhone consume el video de una cámara IP (a través de un gateway en la LAN),
corre el detector **en el propio teléfono** con Core ML, dibuja las cajas y, cuando
algo merece atención, manda el frame al supervisor. El supervisor —una PC modesta
sin GPU— responde en lenguaje natural qué está pasando y qué tan grave es.

```
Cámara IP --RTSP--> go2rtc --MJPEG--> iPhone 8 (YOLOv8n Core ML)
                                            |
                                            | POST /api/v1/eventos
                                            v
                                     PC i5 (FastAPI + VLM)
```

## Piezas

| Carpeta | Qué es |
|---|---|
| [ios/](ios/) | App SwiftUI para iPhone 8 (iOS 16): video, detección, overlay, red |
| [supervisor/](supervisor/) | Servicio FastAPI + VLM local + reglas + evidencia |
| [tools/](tools/) | Exportación del modelo, configuración de go2rtc |
| [docs/](docs/) | Arquitectura, protocolo, ADRs y runbook |

## Empezar

1. Lee [docs/runbook.md](docs/runbook.md): el orden importa.
2. Levanta el supervisor: `cd supervisor && uvicorn app.main:app --host 0.0.0.0 --port 8080`
3. Compila la app en GitHub Actions y fírmala con Sideloadly ([ADR 0001](docs/adr/0001-build-sin-mac.md)).
4. Configura las dos URLs en el engranaje de la app.

## Decisiones de diseño

- [ADR 0001](docs/adr/0001-build-sin-mac.md) — compilar y firmar sin Mac.
- [ADR 0002](docs/adr/0002-supervisor-local.md) — reglas instantáneas + VLM diferido.
- [ADR 0003](docs/adr/0003-video-y-modelo-iphone8.md) — MJPEG/WebRTC y FP16 en el A11.
- [ADR 0004](docs/adr/0004-deteccion-mlmodel-directo.md) — detección con `MLModel` directo y decodificación del pipeline.

## Estado

MVP escrito y supervisor probado (17 tests). Pendiente: compilar en CI, instalar en
el dispositivo y probar con la cámara real. Ver [AGENTS.md](AGENTS.md).
