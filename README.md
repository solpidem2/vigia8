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
                                     PC i5 (FastAPI + VLM local)
```

## Estado, sin adornos

| Parte | Estado |
|---|---|
| Supervisor (FastAPI + VLM + reglas + evidencia) | ✅ **56 pruebas**, probado con un VLM real |
| Gateway RTSP → MJPEG | ✅ verificado con video sintético (49 frames / 5 s) |
| Integración extremo a extremo | ✅ verificado, 69 frames / 3 eventos |
| App iOS (SwiftUI, 10 archivos) | ✅ **compilada en CI** (run `51500367809`): modelos YOLOv8n / YOLOv8s / YOLO26n seleccionables, umbrales de confianza e IoU, zoom y cámara IP/trasera/frontal |
| CI (6 trabajos en `solpidem2/vigia8`) | ✅ 56 tests, sintaxis, ONNX, exportación Core ML de 3 modelos y build Xcode |
| IPA sin firmar | ✅ **`dist/Vigia8.ipa`** (29,93 MB, con 3 modelos `.mlmodelc`; SHA-256 `E8D7085C…19CA`) |
| Instalación en el iPhone 8 | ✅ probada por el usuario con la versión anterior; la nueva (modelos, IoU, zoom) debe reinstalarse |

El detalle de qué se ejecutó y qué no está en
**[docs/verificacion.md](docs/verificacion.md)**. Es el documento que hay que leer
antes de confiar en esto.

**Fuentes de video:** en Ajustes se elige entre **cámara IP (gateway MJPEG)**, **cámara trasera del iPhone** y **cámara frontal del iPhone**. En los dos modos de cámara del teléfono no se usa go2rtc; el detector, overlay y envío de eventos/frames al supervisor funcionan igual. El supervisor recibe eventos e imágenes (no video en vivo).

## Probarlo en un minuto (sin cámara ni iPhone)

```powershell
.\tools\laboratorio.ps1
```

Levanta un stream sintético, el gateway y el supervisor, y muestra las URLs. Es la
forma más rápida de ver el sistema funcionando.

Para el camino RTSP de verdad (el de tu cámara), ver
[docs/runbook.md](docs/runbook.md#probar-el-camino-rtsp-verificado).

## Lo que falta, y son tres cosas tuyas

```powershell
# 1. Compilar (gratis, repositorio público)
.\tools\gh\bin\gh.exe auth login
.\tools\publicar.ps1

# 2. Instalar en el iPhone 8
#    iTunes + iCloud de Apple, Sideloadly, Apple ID gratuito
#    ver docs/runbook.md

# 3. Configurar la cámara
#    editar tools\go2rtc.yaml con usuario, clave, IP y ruta del stream
```

Sin el paso 1, todo lo relativo a la app iOS es código sin ejecutar. Es la deuda
grande del proyecto y está concentrada en un solo sitio.

## Estructura

| Carpeta | Qué hay |
|---|---|
| [ios/](ios/) | App SwiftUI: stream MJPEG, detector Core ML, overlay, eventos, clips |
| [supervisor/](supervisor/) | FastAPI + VLM local + reglas + evidencia |
| [tools/](tools/) | Laboratorio, verificadores, exportación, empaquetado |
| [docs/](docs/) | Arquitectura, protocolo, ADRs, runbook, mediciones |

## Documentación

- **[docs/verificacion.md](docs/verificacion.md)** — qué está probado y qué no.
- **[docs/runbook.md](docs/runbook.md)** — de cero a la app instalada.
- **[docs/operacion.md](docs/operacion.md)** — uso diario y diagnóstico.
- **[docs/protocolo.md](docs/protocolo.md)** — contrato iPhone ↔ supervisor.
- **[docs/mediciones.md](docs/mediciones.md)** — números reales, no estimaciones.
- **[docs/fine-tuning.md](docs/fine-tuning.md)** — clases propias con tu 3060.
- **[docs/triage-ci.md](docs/triage-ci.md)** — si el primer build falla.
- **Decisiones:** [ADR 0001](docs/adr/0001-build-sin-mac.md) (compilar sin Mac) ·
  [0002](docs/adr/0002-supervisor-local.md) (reglas + VLM) ·
  [0003](docs/adr/0003-video-y-modelo-iphone8.md) (video y FP16) ·
  [0004](docs/adr/0004-deteccion-mlmodel-directo.md) (detección con `MLModel`).

## Privacidad

Nada sale de tu red. El video se procesa en el teléfono y las descripciones en tu
PC. No hay servicios en la nube en el camino de los datos.
