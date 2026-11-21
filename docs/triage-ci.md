# Primer build: guía de triaje

El CI **nunca se ha ejecutado**. Cuando lo hagas, lo más probable es que falle en
algo pequeño. Esta guía sirve para resolverlo rápido.

## Cómo mirar el log

```powershell
.\tools\gh\bin\gh.exe run list
.\tools\gh\bin\gh.exe run view --log-failed
```

Los errores de Swift se ven así: `ruta/Archivo.swift:42:15: error: ...`. La línea
suele ser más fiable que el mensaje.

## Fallos probables y arreglo

### 1. El modelo no está

```
Falta ios/Resources/yolov8n.mlpackage: revisar el job coreml
```

El job `coreml` falló antes. Míralo: `pip install ultralytics coremltools` puede
tardar; si el export falla, el mensaje suele ser claro (versión de coremltools o
de numpy). Arreglo rápido: fijar `ultralytics==8.4.*` y `coremltools>=9`.

### 2. XcodeGen no entiende el proyecto

```
error: Spec validation error
```

Casi siempre es una ruta de `sources` que no existe, o una clave mal escrita.
Compruébalo en local con la ayuda del mensaje: nombra el campo exacto.

### 3. Errores de concurrencia estricta

```
error: call to main actor-isolated ... in a synchronous nonisolated context
```

Si aparecen **como error** y no como aviso, es que el proyecto se compiló en modo
Swift 6. El workflow pasa `SWIFT_VERSION=5.0`; si aún así ocurre, mira
`project.yml` → `settings.base.SWIFT_VERSION`.

### 4. `Cannot find ... in scope`

Casi seguro falta un `import`. Los que usamos:

| Archivo | Imports |
|---|---|
| `Detector.swift` | CoreML, CoreVideo, Foundation, UIKit |
| `GrabadorClip.swift` | AVFoundation, CoreGraphics, Foundation, ImageIO |
| `FuenteMJPEG.swift` | CoreGraphics, Foundation, ImageIO, UIKit |
| `ClienteSupervisor.swift` | CoreGraphics, Foundation, UIKit |
| `ContenidoView.swift` | SwiftUI, UIKit |

### 5. Firna / team

```
Signing for "Vigia8" requires a development team.
```

El workflow ya pasa `CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO`. Si vuelve
a aparecer, es que un ajuste del `.xcodeproj` lo re-activa: hay que ponerlo en
`project.yml`, no solo en la línea de `xcodebuild`.

### 6. No encuentra el esquema

```
xcodebuild: error: The project ... does not contain a scheme named "Vigia8"
```

Ya está declarado en `project.yml` → `schemes:`. Si se renombró el target, hay que
renombrar también ahí.

### 7. Destino no válido

```
error: Unable to find a destination matching the provided destination specifier
```

Se usa `generic/platform=iOS`, que no depende de simuladores. Si falla, revisar
que `-sdk iphoneos` siga presente.

### 8. Errores de API en Swift (los más probables)

Son los que no puedo detectar sin compilador. Los candidatos, por archivo:

| Archivo | Punto delicado |
|---|---|
| `Detector.swift` | `MLMultiArray.dataPointer.bindMemory`, `MLFeatureValue(pixelBuffer:)`, `imageConstraint` |
| `GrabadorClip.swift` | `AVAssetWriterInputPixelBufferAdaptor.pixelBufferPool`, `finishWriting {}` |
| `FuenteMJPEG.swift` | conformidad `URLSessionDataDelegate` en `NSObject` |
| `ClienteSupervisor.swift` | `URLSessionWebSocketTask.receive()` con `async` |

Ninguno es exótico, pero un `throws`/`optional` mal puesto da error de tipos.

## Qué hacer cuando falle

Pégame el bloque `--log-failed`. Con el mensaje exacto el arreglo es cuestión de
minutos; sin él, cualquier cambio es adivinar.

## Lo que ya está validado en local

| Comprobación | Herramienta | Estado |
|---|---|---|
| Sintaxis de los 9 archivos Swift | `tools/verificar_swift.py` (tree-sitter) | 0 problemas |
| Símbolos cruzados entre archivos | chequeo de definiciones | todos definidos |
| YAML del workflow | `actionlint` 1.7.12 | sin errores |
| 48 pruebas del supervisor | `unittest` | OK |
| Autoprueba de iou/letterbox/nms | `verificar_detector.py` | 9/9 |
| Camino con VLM real | llama.cpp + SmolVLM | OK (3200 ms) |
